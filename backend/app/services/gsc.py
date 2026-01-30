from __future__ import annotations

from datetime import datetime, timezone, date
from typing import Optional

from pymongo.collection import Collection
from pymongo.database import Database

from app.services.mongo import get_db
from app.services.utils import validate_object_id


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _latest_col(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database["gsc_metrics_latest"]


def _history_col(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database["gsc_metrics_history"]


def upsert_gsc_metrics_for_page(
    *,
    page_id: str,
    url: str,
    clicks: float | int | None,
    impressions: float | int | None,
    ctr: float | None,
    position: float | int | None,
    metrics_date: date | None = None,
    db: Optional[Database] = None,
) -> None:
    """
    Store GSC metrics using latest + history pattern.
    This function does not call Google APIs; it only persists values.
    """
    validate_object_id(page_id, "page_id")

    now = _utc_now()
    latest = _latest_col(db)
    history = _history_col(db)

    # Clamp CTR to [0, 1] to handle inconsistent data
    ctr_val = None
    if ctr is not None:
        ctr_val = max(0.0, min(1.0, float(ctr)))

    doc = {
        "page_id": page_id,
        "url": url,
        "clicks": 0.0 if clicks is None else float(clicks),
        "impressions": 0.0 if impressions is None else float(impressions),
        "ctr": ctr_val,
        "position": None if position is None else float(position),
        "updated_at": now,
    }

    latest.update_one(
        {"page_id": page_id}, 
        {
            "$set": doc,
            "$setOnInsert": {"created_at": now},  # preserve first insertion time
        }, 
        upsert=True
    )

    # History: upsert on (page_id, date) to avoid duplicates on re-run
    date_str = metrics_date.isoformat() if metrics_date else now.date().isoformat()
    hist_doc = dict(doc)
    hist_doc["date"] = date_str
    hist_doc["updated_at"] = now  # track last update
    history.update_one(
        {"page_id": page_id, "date": date_str},
        {
            "$set": hist_doc,
            "$setOnInsert": {"created_at": now},  # preserve first insertion time
        },
        upsert=True,
    )


def get_gsc_metrics_latest(page_id: str, db: Optional[Database] = None) -> dict | None:
    validate_object_id(page_id, "page_id")

    doc = _latest_col(db).find_one({"page_id": page_id})
    if not doc:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def get_gsc_metrics_bulk(page_ids: list[str], db: Optional[Database] = None) -> dict[str, dict]:
    """
    Bulk fetch GSC metrics for multiple page_ids.
    Returns a dict mapping page_id -> metrics document.
    
    Performance: Single query with $in instead of N queries.
    """
    if not page_ids:
        return {}
    
    col = _latest_col(db)
    cursor = col.find({"page_id": {"$in": page_ids}})
    
    result: dict[str, dict] = {}
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        result[doc["page_id"]] = doc
    
    return result
