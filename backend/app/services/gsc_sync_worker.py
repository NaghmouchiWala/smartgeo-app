from __future__ import annotations

import asyncio
import os
import random
from datetime import timedelta
from typing import Any

from app.models.connections import GoogleConnectionStatus
from app.services.google_connections import (
    claim_google_sync_start,
    get_google_credentials,
    sanitize_sync_summary,
    set_google_sync_result,
)
from app.services.gsc_sync import sync_gsc_metrics_for_project
from app.services.mongo import get_db
from app.services.utils import get_logger, parse_datetime_optional, utc_now
from app.services.worker_heartbeat import mark_worker_heartbeat


logger = get_logger(__name__)

POLL_SECONDS = int(os.getenv("GSC_SYNC_WORKER_POLL_SECONDS", "3600"))
SYNC_INTERVAL_HOURS = int(os.getenv("GSC_SYNC_WORKER_INTERVAL_HOURS", "6"))
BATCH_SIZE = int(os.getenv("GSC_SYNC_WORKER_BATCH_SIZE", "25"))
PROJECT_JITTER_SECONDS = float(os.getenv("GSC_SYNC_WORKER_PROJECT_JITTER_SECONDS", "3"))

_worker_task: asyncio.Task | None = None
_worker_stop_event: asyncio.Event | None = None


def _worker_enabled() -> bool:
    return os.getenv("GSC_SYNC_WORKER_ENABLED", "1").lower() not in {"0", "false", "no", "off"}


async def start_gsc_sync_worker() -> None:
    global _worker_task, _worker_stop_event
    if not _worker_enabled():
        mark_worker_heartbeat("gsc_sync", status="disabled", details={"reason": "GSC_SYNC_WORKER_ENABLED"})
        logger.info("GSC sync worker disabled by GSC_SYNC_WORKER_ENABLED")
        return
    if _worker_task and not _worker_task.done():
        return
    _worker_stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(_worker_loop(_worker_stop_event))
    mark_worker_heartbeat("gsc_sync", status="running", details={"poll_seconds": POLL_SECONDS})
    logger.info("GSC sync worker started (poll=%ds interval=%sh)", POLL_SECONDS, SYNC_INTERVAL_HOURS)


async def stop_gsc_sync_worker() -> None:
    global _worker_task, _worker_stop_event
    if _worker_stop_event is not None:
        _worker_stop_event.set()
    if _worker_task is not None:
        await _worker_task
    _worker_task = None
    _worker_stop_event = None
    mark_worker_heartbeat("gsc_sync", status="stopped")
    logger.info("GSC sync worker stopped")


def _due_connection_filter() -> dict[str, Any]:
    cutoff = utc_now() - timedelta(hours=max(1, SYNC_INTERVAL_HOURS))
    return {
        "status": GoogleConnectionStatus.CONNECTED.value,
        "gsc_property_url": {"$nin": [None, ""]},
        "$or": [
            {"sync_in_progress": {"$ne": True}},
            {"sync_started_at": {"$lte": utc_now() - timedelta(minutes=35)}},
        ],
        "$and": [
            {
                "$or": [
                    {"last_sync_at": {"$exists": False}},
                    {"last_sync_at": None},
                    {"last_sync_at": {"$lte": cutoff}},
                ]
            }
        ],
    }


async def _worker_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            mark_worker_heartbeat("gsc_sync", status="running", details={"poll_seconds": POLL_SECONDS})
            processed = await process_due_gsc_syncs()
            if processed:
                logger.info("GSC sync worker processed %d project(s)", processed)
        except Exception as exc:  # noqa: BLE001
            logger.exception("GSC sync worker tick failed: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=POLL_SECONDS)
            break
        except asyncio.TimeoutError:
            pass


async def process_due_gsc_syncs(*, limit: int | None = None) -> int:
    db = get_db()
    rows = list(
        db["google_connections"]
        .find(_due_connection_filter(), {"project_id": 1, "last_sync_at": 1, "sync_started_at": 1})
        .sort("last_sync_at", 1)
        .limit(int(limit or BATCH_SIZE))
    )
    processed = 0
    for row in rows:
        project_id = str(row.get("project_id") or "")
        if not project_id:
            continue
        if PROJECT_JITTER_SECONDS > 0:
            await asyncio.sleep(random.uniform(0, PROJECT_JITTER_SECONDS))
        processed += await asyncio.to_thread(_sync_one_project, project_id)
    return processed


def _sync_one_project(project_id: str) -> int:
    db = get_db()
    started = claim_google_sync_start(project_id=project_id, db=db)
    if not started:
        return 0
    try:
        credentials = get_google_credentials(project_id, db=db)
        if not credentials or not credentials.get("gsc_property_url"):
            set_google_sync_result(
                project_id=project_id,
                success=False,
                error_message="Google Search Console credentials or property are missing.",
                db=db,
            )
            return 1
        result = sync_gsc_metrics_for_project(
            project_id=project_id,
            access_token=str(credentials.get("access_token") or ""),
            refresh_token=credentials.get("refresh_token"),
            token_expiry=parse_datetime_optional(credentials.get("token_expiry")),
            scopes=list(credentials.get("scopes") or []),
            property_url=str(credentials.get("gsc_property_url") or ""),
            db=db,
        )
        set_google_sync_result(project_id=project_id, success=True, sync_summary=result, db=db)
        logger.info("GSC auto-sync complete project_id=%s result=%s", project_id, sanitize_sync_summary(result))
    except Exception as exc:  # noqa: BLE001
        set_google_sync_result(project_id=project_id, success=False, error_message=str(exc)[:500], db=db)
        logger.warning("GSC auto-sync failed project_id=%s error=%s", project_id, exc)
    return 1
