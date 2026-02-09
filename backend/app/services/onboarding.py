from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from pymongo import DESCENDING
from pymongo.database import Database

from app.services.crawl_jobs import (
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_QUEUED,
    STATUS_RUNNING,
    create_crawl_job,
    JOB_LEASE_SECONDS,
    list_crawl_jobs,
)
from app.services.crawl_queue import count_job_urls
from app.services.mongo import get_db
from app.services.utils import validate_object_id


QUICK_SCAN_MAX_URLS = 50
STALE_QUEUED_SECONDS = 120


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _is_active_job_stale(job: dict[str, Any]) -> bool:
    now = _utc_now()
    status = job.get("status")
    lease_expires_at = _as_utc(job.get("lease_expires_at"))
    updated_at = _as_utc(job.get("updated_at"))

    if status == STATUS_RUNNING and lease_expires_at is not None and lease_expires_at <= now:
        return True

    if status == STATUS_QUEUED:
        if updated_at is None:
            return True
        if now - updated_at > timedelta(seconds=STALE_QUEUED_SECONDS):
            return True

    return False


def _mark_job_failed(job_id: str, db: Optional[Database] = None) -> None:
    oid = validate_object_id(job_id, "job_id")
    now = _utc_now()
    _db(db)["crawl_jobs"].update_one(
        {"_id": oid, "status": {"$in": [STATUS_QUEUED, STATUS_RUNNING]}},
        {
            "$set": {
                "status": STATUS_FAILED,
                "finished_at": now,
                "updated_at": now,
                "lease_expires_at": None,
                "locked_by": None,
            }
        },
    )


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _get_active_job(project_id: str, db: Optional[Database] = None) -> dict[str, Any] | None:
    validate_object_id(project_id, "project_id")
    doc = _db(db)["crawl_jobs"].find_one(
        {
            "project_id": project_id,
            "status": {"$in": [STATUS_QUEUED, STATUS_RUNNING]},
        },
        sort=[("created_at", DESCENDING)],
    )
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def launch_quick_scan(
    *,
    project_id: str,
    user_id: str,
    plan: str,
    base_url: str,
    db: Optional[Database] = None,
) -> tuple[dict[str, Any], bool]:
    """
    Launch a capped crawl job used by onboarding.

    Returns:
        (job, created)
        - created=True: new quick scan job created.
        - created=False: existing active job reused.
    """
    active_job = _get_active_job(project_id, db=db)
    if active_job is not None:
        if _is_active_job_stale(active_job):
            _mark_job_failed(active_job["id"], db=db)
        else:
            return active_job, False

    payload: dict[str, Any] = {
        "strategy": "HYBRID",
        "max_urls_total": QUICK_SCAN_MAX_URLS,
        "max_depth": 2,
        "concurrency": 3,
        "allow_subdomains": False,
        "respect_robots": True,
        "sitemap_only": False,
        "crawl_discovery_budget_ratio": 0.3,
        "params_policy": {
            "mode": "allowlist",
            "allow_params": ["page", "p", "paged"],
            "pagination_max": 10,
        },
    }
    job = create_crawl_job(
        project_id=project_id,
        created_by_user_id=user_id,
        plan=plan,
        base_url=base_url,
        payload=payload,
        db=db,
    )
    return job, True


def get_onboarding_status(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    jobs = list_crawl_jobs(project_id=project_id, limit=1, offset=0, db=db)
    if not jobs:
        return {
            "step": "PROJECT_CREATED",
            "progress": 0,
            "error": None,
            "job_id": None,
            "pages_scanned": 0,
            "actions_generated": 0,
        }

    latest = jobs[0]
    latest_status = latest.get("status")
    stats = latest.get("stats") or {}
    queued_total = int(stats.get("queued_total") or 0)
    if queued_total <= 0:
        queued_total = count_job_urls(job_id=latest["id"], db=db)
    fetched_ok = int(stats.get("fetched_ok") or 0)
    actions_created = int(stats.get("actions_created") or 0)

    if latest_status in {STATUS_QUEUED, STATUS_RUNNING}:
        now = _utc_now()
        updated_at = _as_utc(latest.get("updated_at"))
        lease_expires_at = _as_utc(latest.get("lease_expires_at"))
        if (
            latest_status == STATUS_QUEUED
            and updated_at is not None
            and now - updated_at > timedelta(seconds=STALE_QUEUED_SECONDS)
        ):
            _mark_job_failed(latest["id"], db=db)
            return {
                "step": "SCAN_FAILED",
                "progress": 0,
                "error": "Quick scan is queued too long. Check backend worker, then retry from Crawl.",
                "job_id": latest["id"],
                "pages_scanned": fetched_ok,
                "actions_generated": actions_created,
            }
        if (
            latest_status == STATUS_RUNNING
            and lease_expires_at is not None
            and lease_expires_at <= now
        ):
            _mark_job_failed(latest["id"], db=db)
            return {
                "step": "SCAN_FAILED",
                "progress": 0,
                "error": "Quick scan worker appears offline. Retry from Crawl.",
                "job_id": latest["id"],
                "pages_scanned": fetched_ok,
                "actions_generated": actions_created,
            }

        progress = round((fetched_ok / max(queued_total, 1)) * 100) if queued_total > 0 else 0
        progress = max(0, min(progress, 99))
        return {
            "step": "SCAN_RUNNING",
            "progress": progress,
            "error": None,
            "job_id": latest["id"],
            "pages_scanned": fetched_ok,
            "actions_generated": actions_created,
        }

    if latest_status == STATUS_DONE:
        return {
            "step": "SCAN_DONE",
            "progress": 100,
            "error": None,
            "job_id": latest["id"],
            "pages_scanned": fetched_ok,
            "actions_generated": actions_created,
        }

    if latest_status == STATUS_FAILED:
        return {
            "step": "SCAN_FAILED",
            "progress": 0,
            "error": "Quick scan failed.",
            "job_id": latest["id"],
            "pages_scanned": fetched_ok,
            "actions_generated": actions_created,
        }

    return {
        "step": "PROJECT_CREATED",
        "progress": 0,
        "error": None,
        "job_id": latest["id"],
        "pages_scanned": fetched_ok,
        "actions_generated": actions_created,
    }
