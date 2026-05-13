from __future__ import annotations

from typing import Any

from pymongo.database import Database

from app.services.mongo import get_db
from app.services.utils import utc_now


WORKER_NAMES = ("crawl", "schedule", "gsc_sync", "measurement")


def _db(db: Database | None = None) -> Database:
    return db if db is not None else get_db()


def mark_worker_heartbeat(
    worker: str,
    *,
    status: str = "running",
    db: Database | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    if worker not in WORKER_NAMES:
        return
    now = utc_now()
    update: dict[str, Any] = {
        "worker": worker,
        "status": status,
        "last_seen_at": now,
        "updated_at": now,
    }
    if details:
        update["details"] = {
            key: value
            for key, value in details.items()
            if key in {"reason", "processed", "error_count", "poll_seconds"}
        }
    try:
        _db(db)["worker_heartbeats"].update_one(
            {"worker": worker},
            {"$set": update, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )
    except Exception:
        return


def get_worker_heartbeats(*, db: Database | None = None) -> dict[str, Any]:
    try:
        rows = list(_db(db)["worker_heartbeats"].find({}, {"_id": 0, "worker": 1, "status": 1, "last_seen_at": 1}))
    except Exception:
        rows = []
    by_worker = {str(row.get("worker")): row for row in rows if row.get("worker")}
    return {
        name: by_worker.get(name, {"worker": name, "status": "not_started", "last_seen_at": None})
        for name in WORKER_NAMES
    }
