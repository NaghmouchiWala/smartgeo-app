from __future__ import annotations

import asyncio
import os
from datetime import timedelta
from typing import Any

from pymongo import ReturnDocument
from pymongo.database import Database

from app.services.confidence_engine import record_publish_result
from app.services.mongo import get_db
from app.services.utils import get_logger, parse_datetime_optional, utc_now, validate_object_id, with_id
from app.services.worker_heartbeat import mark_worker_heartbeat


logger = get_logger(__name__)

COLLECTION = "measurement_jobs"

STATUS_PENDING = "pending"
STATUS_VALIDATED = "validated"
STATUS_NEUTRAL = "neutral"
STATUS_REGRESSED = "regressed"
STATUS_INCONCLUSIVE = "inconclusive"

POLL_SECONDS = int(os.getenv("MEASUREMENT_WORKER_POLL_SECONDS", "1800"))
BATCH_SIZE = int(os.getenv("MEASUREMENT_WORKER_BATCH_SIZE", "50"))
RECRAWL_CHECK_DELAY_MINUTES = int(os.getenv("MEASUREMENT_RECRAWL_CHECK_DELAY_MINUTES", "20"))
GSC_CHECK_DELAY_DAYS = int(os.getenv("MEASUREMENT_GSC_CHECK_DELAY_DAYS", "28"))

_worker_task: asyncio.Task | None = None
_worker_stop_event: asyncio.Event | None = None


def _db(db: Database | None = None) -> Database:
    return db if db is not None else get_db()


def _worker_enabled() -> bool:
    return os.getenv("MEASUREMENT_WORKER_ENABLED", "1").lower() not in {"0", "false", "no", "off"}


async def start_measurement_worker() -> None:
    global _worker_task, _worker_stop_event
    if not _worker_enabled():
        mark_worker_heartbeat("measurement", status="disabled", details={"reason": "MEASUREMENT_WORKER_ENABLED"})
        logger.info("Measurement worker disabled by MEASUREMENT_WORKER_ENABLED")
        return
    if _worker_task and not _worker_task.done():
        return
    _worker_stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(_worker_loop(_worker_stop_event))
    mark_worker_heartbeat("measurement", status="running", details={"poll_seconds": POLL_SECONDS})
    logger.info("Measurement worker started (poll=%ds)", POLL_SECONDS)


async def stop_measurement_worker() -> None:
    global _worker_task, _worker_stop_event
    if _worker_stop_event is not None:
        _worker_stop_event.set()
    if _worker_task is not None:
        await _worker_task
    _worker_task = None
    _worker_stop_event = None
    mark_worker_heartbeat("measurement", status="stopped")
    logger.info("Measurement worker stopped")


async def _worker_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            mark_worker_heartbeat("measurement", status="running", details={"poll_seconds": POLL_SECONDS})
            processed = process_measurement_checkpoints()
            if processed:
                logger.info("Measurement worker processed %d job(s)", processed)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Measurement worker tick failed: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=POLL_SECONDS)
            break
        except asyncio.TimeoutError:
            pass


def create_measurement_job(
    *,
    project_id: str,
    action: dict[str, Any],
    execution: dict[str, Any],
    db: Database | None = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    execution_id = str(execution.get("id") or execution.get("_id") or "")
    if not execution_id:
        raise ValueError("execution id is required")
    validate_object_id(execution_id, "execution_id")
    action_id = str(action.get("id") or action.get("_id") or execution.get("action_id") or "")
    if action_id:
        validate_object_id(action_id, "action_id")

    now = utc_now()
    applied_at = parse_datetime_optional(execution.get("applied_at")) or now
    business = action.get("business_context") if isinstance(action.get("business_context"), dict) else {}
    baseline = business.get("baseline") if isinstance(business.get("baseline"), dict) else {}
    doc = _db(db)[COLLECTION].find_one_and_update(
        {"project_id": project_id, "execution_id": execution_id},
        {
            "$set": {
                "project_id": project_id,
                "execution_id": execution_id,
                "action_id": action_id,
                "page_id": str(action.get("page_id") or execution.get("page_id") or ""),
                "url": str(action.get("url") or execution.get("url") or ""),
                "action_type": str(action.get("type") or execution.get("action_type") or ""),
                "template_fingerprint": str(action.get("template_fingerprint") or business.get("template_fingerprint") or ""),
                "template_group_key": str(action.get("template_group_key") or business.get("template_group_key") or ""),
                "cms_type": str(execution.get("cms_type") or ""),
                "applied_at": applied_at,
                "baseline": baseline,
                "before_snapshot": execution.get("before_snapshot") or {},
                "after_snapshot": execution.get("after_snapshot") or {},
                "status": STATUS_PENDING,
                "verdict": STATUS_PENDING,
                "checkpoints.reaudit_due_at": applied_at + timedelta(minutes=RECRAWL_CHECK_DELAY_MINUTES),
                "checkpoints.gsc_due_at": applied_at + timedelta(days=GSC_CHECK_DELAY_DAYS),
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return with_id(doc) or {}


def process_measurement_checkpoints(*, db: Database | None = None, limit: int = BATCH_SIZE) -> int:
    database = _db(db)
    now = utc_now()
    cursor = database[COLLECTION].find(
        {
            "status": STATUS_PENDING,
            "$or": [
                {"checkpoints.reaudit_due_at": {"$lte": now}, "checkpoints.reaudit_checked_at": {"$exists": False}},
                {"checkpoints.gsc_due_at": {"$lte": now}, "checkpoints.gsc_checked_at": {"$exists": False}},
            ],
        }
    ).sort("applied_at", 1).limit(limit)
    processed = 0
    for job in cursor:
        _process_one_job(job, db=database)
        processed += 1
    return processed


def _process_one_job(job: dict[str, Any], *, db: Database) -> None:
    now = utc_now()
    set_fields: dict[str, Any] = {"updated_at": now}
    verdict = str(job.get("verdict") or STATUS_PENDING)

    if not ((job.get("checkpoints") or {}).get("reaudit_checked_at")):
        reaudit_verdict = _compute_reaudit_verdict(job, db=db)
        set_fields["checkpoints.reaudit_checked_at"] = now
        set_fields["checkpoints.reaudit_verdict"] = reaudit_verdict
        verdict = _merge_verdict(verdict, reaudit_verdict)

    checkpoints = job.get("checkpoints") if isinstance(job.get("checkpoints"), dict) else {}
    gsc_due = parse_datetime_optional(checkpoints.get("gsc_due_at"))
    if gsc_due is not None and gsc_due <= now and not checkpoints.get("gsc_checked_at"):
        gsc_verdict = _compute_gsc_verdict(job, db=db)
        set_fields["checkpoints.gsc_checked_at"] = now
        set_fields["checkpoints.gsc_verdict"] = gsc_verdict
        verdict = _merge_verdict(verdict, gsc_verdict)

    set_fields["verdict"] = verdict
    set_fields["status"] = verdict if verdict in {STATUS_VALIDATED, STATUS_NEUTRAL, STATUS_REGRESSED, STATUS_INCONCLUSIVE} else STATUS_PENDING

    db[COLLECTION].update_one({"_id": job["_id"]}, {"$set": set_fields})
    if set_fields["status"] != STATUS_PENDING:
        record_publish_result(
            project_id=str(job.get("project_id") or ""),
            action_type=str(job.get("action_type") or ""),
            template_fingerprint=str(job.get("template_fingerprint") or ""),
            cms_type=str(job.get("cms_type") or ""),
            verdict=str(set_fields["status"]),
            measured_at=now,
            db=db,
        )


def _merge_verdict(current: str, incoming: str) -> str:
    if incoming == STATUS_REGRESSED or current == STATUS_REGRESSED:
        return STATUS_REGRESSED
    if incoming == STATUS_VALIDATED or current == STATUS_VALIDATED:
        return STATUS_VALIDATED
    if incoming == STATUS_NEUTRAL or current == STATUS_NEUTRAL:
        return STATUS_NEUTRAL
    if incoming == STATUS_INCONCLUSIVE or current == STATUS_INCONCLUSIVE:
        return STATUS_INCONCLUSIVE
    return STATUS_PENDING


def _compute_reaudit_verdict(job: dict[str, Any], *, db: Database) -> str:
    page_id = str(job.get("page_id") or "")
    if not page_id:
        return STATUS_INCONCLUSIVE
    audit = db["page_audits"].find_one({"project_id": job.get("project_id"), "page_id": page_id})
    features = db["page_features"].find_one({"project_id": job.get("project_id"), "page_id": page_id})
    if not audit and not features:
        return STATUS_INCONCLUSIVE
    after_value = str((job.get("after_snapshot") or {}).get("value") or "").strip()
    if after_value:
        haystack = " ".join(
            str(value or "")
            for value in [
                (features or {}).get("title"),
                (features or {}).get("meta_description"),
                (features or {}).get("h1"),
            ]
        )
        if after_value and after_value in haystack:
            return STATUS_VALIDATED
    score = audit.get("score") if isinstance(audit, dict) else None
    if isinstance(score, (int, float)) and score >= 70:
        return STATUS_NEUTRAL
    return STATUS_INCONCLUSIVE


def _compute_gsc_verdict(job: dict[str, Any], *, db: Database) -> str:
    page_id = str(job.get("page_id") or "")
    if not page_id:
        return STATUS_INCONCLUSIVE
    latest = db["gsc_metrics_latest"].find_one({"project_id": job.get("project_id"), "page_id": page_id})
    if not latest:
        return STATUS_INCONCLUSIVE
    baseline = job.get("baseline") if isinstance(job.get("baseline"), dict) else {}
    before_clicks = float(baseline.get("clicks_28d") or 0)
    before_ctr = baseline.get("ctr_28d")
    after_clicks = float(latest.get("clicks") or 0)
    after_ctr = latest.get("ctr")
    if before_clicks <= 0 and after_clicks <= 0:
        return STATUS_INCONCLUSIVE
    if after_clicks >= before_clicks * 1.05:
        return STATUS_VALIDATED
    if before_ctr is not None and after_ctr is not None and float(after_ctr) + 0.002 < float(before_ctr):
        return STATUS_REGRESSED
    if after_clicks < before_clicks * 0.8:
        return STATUS_REGRESSED
    return STATUS_NEUTRAL


def get_measurement_summary(*, project_id: str, db: Database | None = None) -> dict[str, int]:
    validate_object_id(project_id, "project_id")
    result = {
        STATUS_PENDING: 0,
        STATUS_VALIDATED: 0,
        STATUS_NEUTRAL: 0,
        STATUS_REGRESSED: 0,
        STATUS_INCONCLUSIVE: 0,
    }
    pipeline = [
        {"$match": {"project_id": project_id}},
        {"$group": {"_id": "$status", "count": {"$sum": 1}}},
    ]
    for row in _db(db)[COLLECTION].aggregate(pipeline):
        key = str(row.get("_id") or STATUS_PENDING)
        if key in result:
            result[key] = int(row.get("count") or 0)
    return result
