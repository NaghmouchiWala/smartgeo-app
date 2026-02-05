from __future__ import annotations

from datetime import datetime, timezone, date
from typing import Optional

from pymongo.errors import ConfigurationError, OperationFailure, PyMongoError
from pymongo.collection import Collection
from pymongo.database import Database

from app.services.mongo import get_client, get_db
from app.services.env import is_prod_env
from app.services.utils import get_logger
from app.services.utils import validate_object_id
logger = get_logger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _latest_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database["gsc_metrics_latest"]


def _history_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database["gsc_metrics_history"]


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
    latest = _latest_col(db)
    history = _history_col(db)

    # Clamp CTR to [0, 1] to handle inconsistent data
    ctr_val = None
    if ctr is not None:
        ctr_val = max(0.0, min(1.0, float(ctr)))

    doc = {
        "page_id": page_id,
        "url": url,
        "project_id": project_id,
        "clicks": 0.0 if clicks is None else float(clicks),
        "impressions": 0.0 if impressions is None else float(impressions),
        "ctr": ctr_val,
        "position": None if position is None else float(position),
        "updated_at": now,
    }

    # History: upsert on (page_id, date) to avoid duplicates on re-run
    date_str = metrics_date.isoformat() if metrics_date else now.date().isoformat()
    hist_doc = dict(doc)
    hist_doc["date"] = date_str
    hist_doc["updated_at"] = now  # track last update

    client = get_client()
    try:
        with client.start_session() as session:
            with session.start_transaction():
                latest.update_one(
                    {"page_id": page_id},
                    {
                        "$set": doc,
                        "$setOnInsert": {"created_at": now},
                    },
                    upsert=True,
                    session=session,
                )
                history.update_one(
                    {"page_id": page_id, "date": date_str},
                    {
                        "$set": hist_doc,
                        "$setOnInsert": {"created_at": now},
                    },
                    upsert=True,
                    session=session,
                )
    except (ConfigurationError, OperationFailure, PyMongoError) as e:
        # Less critical than features/audits: fallback is acceptable, but warn in prod.
        if is_prod_env():
            logger.warning("Mongo transactions unavailable for GSC metrics; falling back: %s", e)
        latest.update_one(
            {"page_id": page_id},
            {
                "$set": doc,
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )
        history.update_one(
            {"page_id": page_id, "date": date_str},
            {
                "$set": hist_doc,
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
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
