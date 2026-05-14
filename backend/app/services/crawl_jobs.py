from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from pymongo import DESCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.config.limits import get_limit
from app.services.crawl_queue import enqueue_url
from app.services.mongo import get_db
from app.services.url_policy import normalize_seed_url
from app.services.utils import parse_datetime_optional, validate_object_id


COLLECTION = "crawl_jobs"

STATUS_QUEUED = "QUEUED"
STATUS_RUNNING = "RUNNING"
STATUS_DONE = "DONE"
STATUS_FAILED = "FAILED"
STATUS_CANCELLED = "CANCELLED"

TERMINAL_STATUSES = {STATUS_DONE, STATUS_FAILED, STATUS_CANCELLED}

JOB_HEARTBEAT_SECONDS = 15
JOB_LEASE_SECONDS = 90

# Keep list queries lightweight: sample arrays can be large and are not used by
# the public list response. Keep `lease_expires_at` for onboarding stale checks.
LIST_CRAWL_JOBS_PROJECTION: dict[str, int] = {
    "errors_sample": 0,
    "missing_from_sitemap_sample": 0,
    "not_crawlable_from_sitemap_sample": 0,
    "locked_by": 0,
    "heartbeat_at": 0,
}


def _col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[COLLECTION]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _build_default_config(plan: str, base_url: str) -> dict[str, Any]:
    normalized_seed = normalize_seed_url(base_url) or base_url
    return {
        "max_urls_total": get_limit(plan, "crawl_max_urls_total"),
        "max_depth": 3,
        "concurrency": get_limit(plan, "crawl_concurrency"),
        "allow_subdomains": False,
        "respect_robots": True,
        "sitemap_only": False,
        "mobile": False,
        "discovery_mode": "HYBRID",
        "crawl_discovery_budget_ratio": get_limit(plan, "crawl_discovery_budget_ratio"),
        "params_policy": {
            "mode": "allowlist",
            "allow_params": ["page", "p", "paged"],
            "pagination_max": 10,
        },
        "seed_url": normalized_seed,
    }


def _empty_stats() -> dict[str, Any]:
    return {
        "discovered_total": 0,
        "queued_total": 0,
        "fetched_ok": 0,
        "pages_loaded": 0,
        "failed": 0,
        "skipped": 0,
        "extracted_done": 0,
        "audits_done": 0,
        "actions_created": 0,
        "action_candidates_total": 0,
        "action_surfaced_total": 0,
        "action_suppressed_total": 0,
        "action_suppressed_by_gate_total": 0,
        "action_filtered_by_config_total": 0,
        "action_filtered_by_payload_total": 0,
        "sitemap_discovered": 0,
        "crawl_discovered": 0,
        "noise_rejected_count": 0,
        "missing_from_sitemap_count": 0,
        "not_crawlable_from_sitemap_count": 0,
        "sitemap_queued": 0,
        "crawl_queued": 0,
        "sitemap_audited": 0,
        "crawl_audited": 0,
        "both_sources_audited": 0,
        "sitemap_noise_rejected": 0,
        "unreliable_snapshots": 0,
        "error_snapshots": 0,
        "render_attempted": 0,
        "render_succeeded": 0,
        "render_required": 0,
        "render_budget_exhausted": 0,
        "render_priority_high": 0,
        "render_priority_normal": 0,
        "render_priority_low": 0,
        "consecutive_fail": 0,
    }


def create_crawl_job(
    *,
    project_id: str,
    created_by_user_id: str,
    plan: str,
    base_url: str,
    payload: dict[str, Any],
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    validate_object_id(created_by_user_id, "created_by_user_id")

    config = _build_default_config(plan, base_url)
    plan_max_urls = int(get_limit(plan, "crawl_max_urls_total"))
    plan_max_concurrency = int(get_limit(plan, "crawl_concurrency"))
    source = str(payload.get("source") or "manual")
    min_urls_total = 1 if source == "post_apply_recrawl" else 10

    strategy = str(payload.get("strategy", "HYBRID")).upper()
    if strategy not in {"HYBRID", "SITEMAP_ONLY"}:
        raise ValueError("Invalid crawl strategy")

    if payload.get("max_urls_total") is not None:
        max_urls_total = int(payload["max_urls_total"])
        config["max_urls_total"] = max(min_urls_total, min(max_urls_total, plan_max_urls))

    if payload.get("max_depth") is not None:
        config["max_depth"] = max(0, min(int(payload["max_depth"]), 10))

    if payload.get("concurrency") is not None:
        concurrency = int(payload["concurrency"])
        config["concurrency"] = max(1, min(concurrency, plan_max_concurrency))

    if payload.get("allow_subdomains") is not None:
        config["allow_subdomains"] = bool(payload["allow_subdomains"])

    if payload.get("respect_robots") is not None:
        config["respect_robots"] = bool(payload["respect_robots"])

    if payload.get("sitemap_only") is not None and bool(payload["sitemap_only"]):
        strategy = "SITEMAP_ONLY"

    if payload.get("mobile") is not None:
        config["mobile"] = bool(payload["mobile"])

    discovery_mode = str(payload.get("discovery_mode") or config.get("discovery_mode") or "HYBRID").upper()
    if discovery_mode not in {"HYBRID", "REAL_CRAWL_FIRST"}:
        discovery_mode = "HYBRID"
    if strategy == "SITEMAP_ONLY":
        discovery_mode = "HYBRID"
    config["discovery_mode"] = discovery_mode

    config["sitemap_only"] = strategy == "SITEMAP_ONLY"

    if payload.get("crawl_discovery_budget_ratio") is not None:
        ratio = float(payload["crawl_discovery_budget_ratio"])
        config["crawl_discovery_budget_ratio"] = max(0.0, min(ratio, 1.0))

    if payload.get("params_policy") is not None:
        params_policy = payload.get("params_policy") or {}
        allow_params_raw = params_policy.get("allow_params") or ["page", "p", "paged"]
        allow_params = sorted(
            {
                str(value).strip().lower()
                for value in allow_params_raw
                if str(value).strip()
            }
        )
        pagination_max = int(params_policy.get("pagination_max", 10))
        config["params_policy"] = {
            "mode": "allowlist",
            "allow_params": allow_params or ["page", "p", "paged"],
            "pagination_max": max(1, min(pagination_max, 100)),
        }
    not_before_at = parse_datetime_optional(payload.get("not_before_at"))
    now = _utc_now()
    doc: dict[str, Any] = {
        "project_id": project_id,
        "created_by_user_id": created_by_user_id,
        "status": STATUS_QUEUED,
        "source": source,
        "strategy": strategy,
        "seed_url": config["seed_url"],
        "config": config,
        "stats": _empty_stats(),
        "errors_sample": [],
        "missing_from_sitemap_sample": [],
        "not_crawlable_from_sitemap_sample": [],
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "finished_at": None,
        "not_before_at": not_before_at,
        "failure_reason": None,
        "cancel_requested_at": None,
        "locked_by": None,
        "lease_expires_at": None,
        "heartbeat_at": None,
    }

    try:
        result = _col(db).insert_one(doc)
    except DuplicateKeyError as exc:
        raise ValueError("A crawl job is already active for this project") from exc

    doc["id"] = str(result.inserted_id)
    return doc


def list_crawl_jobs(
    *,
    project_id: str,
    limit: int = 20,
    offset: int = 0,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    validate_object_id(project_id, "project_id")
    cursor = (
        _col(db)
        .find({"project_id": project_id}, LIST_CRAWL_JOBS_PROJECTION)
        .sort("created_at", DESCENDING)
        .skip(offset)
        .limit(limit)
    )
    docs: list[dict[str, Any]] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        docs.append(doc)
    return docs


def get_crawl_job(
    *,
    project_id: str,
    job_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    validate_object_id(project_id, "project_id")
    oid = validate_object_id(job_id, "job_id")
    doc = _col(db).find_one({"_id": oid, "project_id": project_id})
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def request_cancel_crawl_job(
    *,
    project_id: str,
    job_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    validate_object_id(project_id, "project_id")
    oid = validate_object_id(job_id, "job_id")
    now = _utc_now()

    # Fast-path for queued jobs: cancel immediately and prevent claim.
    doc = _col(db).find_one_and_update(
        {
            "_id": oid,
            "project_id": project_id,
            "status": STATUS_QUEUED,
        },
        {
            "$set": {
                "status": STATUS_CANCELLED,
                "cancel_requested_at": now,
                "finished_at": now,
                "updated_at": now,
                "lease_expires_at": None,
                "locked_by": None,
                "failure_reason": None,
            }
        },
        return_document=ReturnDocument.AFTER,
    )

    if doc is None:
        doc = _col(db).find_one_and_update(
            {
                "_id": oid,
                "project_id": project_id,
                "status": {"$nin": list(TERMINAL_STATUSES)},
            },
            {"$set": {"cancel_requested_at": now, "updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )

    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def claim_next_job(
    *,
    worker_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    now = _utc_now()
    lease_until = now + timedelta(seconds=JOB_LEASE_SECONDS)
    query = {
        "$or": [
            {
                "status": STATUS_QUEUED,
                "cancel_requested_at": None,
                "$or": [{"not_before_at": None}, {"not_before_at": {"$lte": now}}],
            },
            {
                "status": STATUS_RUNNING,
                "lease_expires_at": {"$lt": now},
            },
        ]
    }
    update = {
        "$set": {
            "status": STATUS_RUNNING,
            "locked_by": worker_id,
            "lease_expires_at": lease_until,
            "heartbeat_at": now,
            "updated_at": now,
            "started_at": now,
            "failure_reason": None,
        }
    }
    doc = _col(db).find_one_and_update(
        query,
        update,
        sort=[("created_at", 1)],
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def find_active_crawl_job_for_project(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    validate_object_id(project_id, "project_id")
    doc = _col(db).find_one(
        {"project_id": project_id, "status": {"$in": [STATUS_QUEUED, STATUS_RUNNING]}},
        sort=[("created_at", DESCENDING)],
    )
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def find_queued_post_apply_recrawl_job(
    *,
    project_id: str,
    page_url: str,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    validate_object_id(project_id, "project_id")
    normalized_page_url = normalize_seed_url(page_url)
    if not normalized_page_url:
        return None
    doc = _col(db).find_one(
        {
            "project_id": project_id,
            "status": STATUS_QUEUED,
            "source": "post_apply_recrawl",
            "seed_url": normalized_page_url,
        },
        sort=[("created_at", DESCENDING)],
    )
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def schedule_post_apply_recrawl(
    *,
    project_id: str,
    created_by_user_id: str,
    page_url: str,
    base_url: str,
    plan: str = "free",
    applied_at: datetime | None = None,
    delay_minutes: int = 10,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    normalized_page_url = normalize_seed_url(page_url)
    if not normalized_page_url:
        return None

    active_job = find_active_crawl_job_for_project(project_id=project_id, db=db)
    if active_job is not None:
        queued = enqueue_url(
            job_id=str(active_job["id"]),
            project_id=project_id,
            raw_url=normalized_page_url,
            source="post_apply_recrawl",
            depth=0,
            params_policy=((active_job.get("config") or {}).get("params_policy") or {"mode": "allowlist", "allow_params": ["page", "p", "paged"], "pagination_max": 10}),
            max_urls_total=int((active_job.get("config") or {}).get("max_urls_total") or 0) or None,
            db=db,
        )
        if queued is not None:
            return {"mode": "enqueued", "job_id": str(active_job["id"]), "page_url": normalized_page_url}

    queued_job = find_queued_post_apply_recrawl_job(
        project_id=project_id,
        page_url=normalized_page_url,
        db=db,
    )
    if queued_job is not None:
        return {
            "mode": "already_scheduled",
            "job_id": str(queued_job["id"]),
            "page_url": normalized_page_url,
            "not_before_at": queued_job.get("not_before_at"),
        }

    trigger_at = applied_at or _utc_now()
    not_before_at = trigger_at + timedelta(minutes=delay_minutes)
    job = create_crawl_job(
        project_id=project_id,
        created_by_user_id=created_by_user_id,
        plan=plan,
        base_url=normalized_page_url or base_url,
        payload={
            "strategy": "HYBRID",
            "max_urls_total": 1,
            "max_depth": 0,
            "concurrency": 1,
            "source": "post_apply_recrawl",
            "not_before_at": not_before_at,
        },
        db=db,
    )
    return {"mode": "scheduled", "job_id": str(job["id"]), "page_url": normalized_page_url, "not_before_at": not_before_at}


def heartbeat_job(*, job_id: str, worker_id: str, db: Optional[Database] = None) -> bool:
    oid = validate_object_id(job_id, "job_id")
    now = _utc_now()
    lease_until = now + timedelta(seconds=JOB_LEASE_SECONDS)
    updated = _col(db).update_one(
        {"_id": oid, "status": STATUS_RUNNING, "locked_by": worker_id},
        {
            "$set": {
                "heartbeat_at": now,
                "lease_expires_at": lease_until,
                "updated_at": now,
            }
        },
    )
    return updated.modified_count == 1


def is_cancel_requested(*, job_id: str, db: Optional[Database] = None) -> bool:
    oid = validate_object_id(job_id, "job_id")
    doc = _col(db).find_one({"_id": oid}, {"cancel_requested_at": 1})
    return bool(doc and doc.get("cancel_requested_at"))


def increment_job_stats(
    *,
    job_id: str,
    increments: dict[str, int],
    db: Optional[Database] = None,
) -> None:
    oid = validate_object_id(job_id, "job_id")
    now = _utc_now()
    inc_payload = {f"stats.{key}": value for key, value in increments.items()}
    _col(db).update_one({"_id": oid}, {"$inc": inc_payload, "$set": {"updated_at": now}})


def set_job_stats(
    *,
    job_id: str,
    values: dict[str, Any],
    db: Optional[Database] = None,
) -> None:
    oid = validate_object_id(job_id, "job_id")
    now = _utc_now()
    set_payload = {f"stats.{key}": value for key, value in values.items()}
    set_payload["updated_at"] = now
    _col(db).update_one({"_id": oid}, {"$set": set_payload})


def append_error_sample(
    *,
    job_id: str,
    error_item: dict[str, Any],
    db: Optional[Database] = None,
) -> None:
    oid = validate_object_id(job_id, "job_id")
    _col(db).update_one(
        {"_id": oid},
        {
            "$push": {
                "errors_sample": {
                    "$each": [error_item],
                    "$slice": -50,
                }
            },
            "$set": {"updated_at": _utc_now()},
        },
    )


def finalize_job(
    *,
    job_id: str,
    status: str,
    failure_reason: str | None = None,
    db: Optional[Database] = None,
) -> bool:
    oid = validate_object_id(job_id, "job_id")
    now = _utc_now()
    result = _col(db).update_one(
        {"_id": oid, "status": STATUS_RUNNING},
        {
            "$set": {
                "status": status,
                "finished_at": now,
                "updated_at": now,
                "lease_expires_at": None,
                "locked_by": None,
                "failure_reason": (failure_reason[:500] if failure_reason else None),
            }
        },
    )
    return result.modified_count == 1


def cleanup_zombie_crawl_jobs(*, db: Optional[Database] = None) -> int:
    """
    Mark stale RUNNING crawl jobs as FAILED on startup.

    A crawl job is considered zombie when it is still RUNNING but its lease has
    already expired, which means no worker is actively heartbeating it anymore.
    QUEUED jobs are intentionally left untouched because they may still be valid
    work that should run after a restart.
    """
    now = _utc_now()
    result = _col(db).update_many(
        {
            "status": STATUS_RUNNING,
            "lease_expires_at": {"$lt": now},
        },
        {
            "$set": {
                "status": STATUS_FAILED,
                "finished_at": now,
                "updated_at": now,
                "lease_expires_at": None,
                "locked_by": None,
                "failure_reason": "Crawl worker lease expired before job recovery",
            }
        },
    )
    return int(result.modified_count)
