from __future__ import annotations

from datetime import datetime, timezone, date, timedelta
from typing import Optional

from pymongo.errors import ConfigurationError, OperationFailure, PyMongoError
from pymongo.collection import Collection
from pymongo.database import Database

from app.services.mongo import get_client, get_db
from app.services.env import is_prod_env
from app.services.utils import get_logger
from app.services.utils import validate_object_id
logger = get_logger(__name__)
LATEST_WINDOW_DAYS = 28


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _latest_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database["gsc_metrics_latest"]


def _history_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database["gsc_metrics_history"]


def _clamp_ctr(ctr: float | None) -> float | None:
    if ctr is None:
        return None
    return max(0.0, min(1.0, float(ctr)))


def _base_metrics_doc(
    *,
    page_id: str,
    url: str,
    project_id: str,
    clicks: float | int | None,
    impressions: float | int | None,
    ctr: float | None,
    position: float | int | None,
    updated_at: datetime,
) -> dict:
    return {
        "page_id": page_id,
        "url": url,
        "project_id": project_id,
        "clicks": 0.0 if clicks is None else float(clicks),
        "impressions": 0.0 if impressions is None else float(impressions),
        "ctr": _clamp_ctr(ctr),
        "position": None if position is None else float(position),
        "updated_at": updated_at,
    }


def upsert_gsc_history_for_page_day(
    *,
    page_id: str,
    url: str,
    project_id: str,
    clicks: float | int | None,
    impressions: float | int | None,
    ctr: float | None,
    position: float | int | None,
    metrics_date: date,
    db: Optional[Database] = None,
) -> None:
    validate_object_id(page_id, "page_id")
    validate_object_id(project_id, "project_id")

    now = _utc_now()
    history = _history_col(db)
    hist_doc = _base_metrics_doc(
        page_id=page_id,
        url=url,
        project_id=project_id,
        clicks=clicks,
        impressions=impressions,
        ctr=ctr,
        position=position,
        updated_at=now,
    )
    hist_doc["date"] = metrics_date.isoformat()
    history.update_one(
        {"page_id": page_id, "date": hist_doc["date"]},
        {
            "$set": hist_doc,
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )


def upsert_gsc_latest_for_page(
    *,
    page_id: str,
    url: str,
    project_id: str,
    clicks: float | int | None,
    impressions: float | int | None,
    ctr: float | None,
    position: float | int | None,
    window_start_date: date | None = None,
    window_end_date: date | None = None,
    days_aggregated: int | None = None,
    db: Optional[Database] = None,
) -> None:
    validate_object_id(page_id, "page_id")
    validate_object_id(project_id, "project_id")

    now = _utc_now()
    latest = _latest_col(db)
    doc = _base_metrics_doc(
        page_id=page_id,
        url=url,
        project_id=project_id,
        clicks=clicks,
        impressions=impressions,
        ctr=ctr,
        position=position,
        updated_at=now,
    )
    if window_start_date is not None:
        doc["window_start_date"] = window_start_date.isoformat()
    if window_end_date is not None:
        doc["window_end_date"] = window_end_date.isoformat()
    if days_aggregated is not None:
        doc["days_aggregated"] = int(days_aggregated)
    latest.update_one(
        {"page_id": page_id},
        {
            "$set": doc,
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )


def rebuild_gsc_latest_for_project(
    *,
    project_id: str,
    as_of_date: date | None = None,
    lookback_days: int = LATEST_WINDOW_DAYS,
    db: Optional[Database] = None,
) -> dict[str, int]:
    validate_object_id(project_id, "project_id")
    latest = _latest_col(db)
    history = _history_col(db)

    window_end = as_of_date or _utc_now().date()
    window_start = window_end - timedelta(days=max(1, lookback_days) - 1)
    window_start_iso = window_start.isoformat()
    window_end_iso = window_end.isoformat()

    latest.delete_many({"project_id": project_id})

    pipeline = [
        {
            "$match": {
                "project_id": project_id,
                "date": {"$gte": window_start_iso, "$lte": window_end_iso},
            }
        },
        {
            "$project": {
                "page_id": 1,
                "url": 1,
                "clicks": {"$toDouble": {"$ifNull": ["$clicks", 0]}},
                "impressions": {"$toDouble": {"$ifNull": ["$impressions", 0]}},
                "position": {
                    "$cond": [
                        {"$in": [{"$type": "$position"}, ["double", "int", "long", "decimal"]]},
                        {"$toDouble": "$position"},
                        None,
                    ]
                },
            }
        },
        {
            "$project": {
                "page_id": 1,
                "url": 1,
                "clicks": 1,
                "impressions": 1,
                "weighted_position_sum": {
                    "$cond": [
                        {"$and": [{"$ne": ["$position", None]}, {"$gt": ["$impressions", 0]}]},
                        {"$multiply": ["$position", "$impressions"]},
                        0,
                    ]
                },
            }
        },
        {
            "$group": {
                "_id": "$page_id",
                "url": {"$first": "$url"},
                "clicks": {"$sum": "$clicks"},
                "impressions": {"$sum": "$impressions"},
                "weighted_position_sum": {"$sum": "$weighted_position_sum"},
                "rows_count": {"$sum": 1},
            }
        },
    ]

    pages_updated = 0
    for row in history.aggregate(pipeline):
        page_id = str(row.get("_id") or "")
        if not page_id:
            continue
        clicks = float(row.get("clicks") or 0.0)
        impressions = float(row.get("impressions") or 0.0)
        ctr = (clicks / impressions) if impressions > 0 else 0.0
        weighted_position_sum = float(row.get("weighted_position_sum") or 0.0)
        position = (weighted_position_sum / impressions) if impressions > 0 and weighted_position_sum > 0 else None
        upsert_gsc_latest_for_page(
            page_id=page_id,
            url=str(row.get("url") or ""),
            project_id=project_id,
            clicks=clicks,
            impressions=impressions,
            ctr=ctr,
            position=position,
            window_start_date=window_start,
            window_end_date=window_end,
            days_aggregated=int(row.get("rows_count") or 0),
            db=db,
        )
        pages_updated += 1

    return {"pages_updated": pages_updated}


def upsert_gsc_metrics_for_page(
    *,
    page_id: str,
    url: str,
    project_id: str,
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
    validate_object_id(project_id, "project_id")

    now = _utc_now()
    metrics_day = metrics_date or now.date()
    history = _history_col(db)
    latest = _latest_col(db)
    doc = _base_metrics_doc(
        page_id=page_id,
        url=url,
        project_id=project_id,
        clicks=clicks,
        impressions=impressions,
        ctr=ctr,
        position=position,
        updated_at=now,
    )
    hist_doc = dict(doc)
    hist_doc["date"] = metrics_day.isoformat()

    client = get_client()
    try:
        with client.start_session() as session:
            with session.start_transaction():
                latest.update_one(
                    {"page_id": page_id},
                    {
                        "$set": {
                            **doc,
                            "window_start_date": metrics_day.isoformat(),
                            "window_end_date": metrics_day.isoformat(),
                            "days_aggregated": 1,
                        },
                        "$setOnInsert": {"created_at": now},
                    },
                    upsert=True,
                    session=session,
                )
                history.update_one(
                    {"page_id": page_id, "date": hist_doc["date"]},
                    {
                        "$set": hist_doc,
                        "$setOnInsert": {"created_at": now},
                    },
                    upsert=True,
                    session=session,
                )
    except (ConfigurationError, OperationFailure, PyMongoError) as e:
        if is_prod_env():
            logger.warning("Mongo transactions unavailable for GSC metrics; falling back: %s", e)
        upsert_gsc_latest_for_page(
            page_id=page_id,
            url=url,
            project_id=project_id,
            clicks=clicks,
            impressions=impressions,
            ctr=ctr,
            position=position,
            window_start_date=metrics_day,
            window_end_date=metrics_day,
            days_aggregated=1,
            db=db,
        )
        upsert_gsc_history_for_page_day(
            page_id=page_id,
            url=url,
            project_id=project_id,
            clicks=clicks,
            impressions=impressions,
            ctr=ctr,
            position=position,
            metrics_date=metrics_day,
            db=db,
        )


def get_gsc_metrics_latest(
    page_id: str,
    *,
    project_id: str | None = None,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(page_id, "page_id")
    if not project_id:
        if is_prod_env():
            raise ValueError("project_id is required in production for get_gsc_metrics_latest()")
    else:
        validate_object_id(project_id, "project_id")

    col = _latest_col(db)
    doc = None
    if project_id:
        doc = col.find_one({"page_id": page_id, "project_id": project_id})
    if doc is None and not is_prod_env():
        # Backward-compatible fallback while older data is backfilled.
        doc = col.find_one({"page_id": page_id, "project_id": {"$exists": False}})
        if doc is None:
            doc = col.find_one({"page_id": page_id, "project_id": None})
    if not doc:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def get_gsc_metrics_bulk(
    page_ids: list[str],
    *,
    project_id: str | None = None,
    db: Optional[Database] = None,
) -> dict[str, dict]:
    """
    Bulk fetch GSC metrics for multiple page_ids.
    Returns a dict mapping page_id -> metrics document.

    Multi-tenant defense-in-depth:
    - In production, project_id is required.
    - When provided, queries are filtered by project_id.
    """
    if not page_ids:
        return {}

    if not project_id and is_prod_env():
        raise ValueError("project_id is required in production for get_gsc_metrics_bulk()")
    if project_id:
        validate_object_id(project_id, "project_id")

    col = _latest_col(db)
    query: dict = {"page_id": {"$in": page_ids}}
    if project_id:
        query["project_id"] = project_id

    cursor = col.find(query)

    result: dict[str, dict] = {}
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        result[doc["page_id"]] = doc
    
    return result
