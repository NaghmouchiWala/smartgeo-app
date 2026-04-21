# backend/app/services/audits.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pymongo.errors import ConfigurationError, OperationFailure, PyMongoError
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import DESCENDING

from app.services.mongo import get_client, get_db
from app.services.env import is_prod_env
from app.services.utils import get_logger, validate_object_id


LATEST_COLLECTION = "page_audits"
HISTORY_COLLECTION = "page_audits_history"

logger = get_logger(__name__)


def _latest_collection(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[LATEST_COLLECTION]


def _history_collection(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[HISTORY_COLLECTION]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def upsert_audit(*, audit: dict, project_id: str, db: Optional[Database] = None) -> str:
    """
    Store audit results:
      - upsert into page_audits (latest, 1 doc per page_id)
      - insert into page_audits_history (append-only snapshots)
    Returns inserted history document id as string (traceability).
    """
    page_id = audit.get("page_id")
    if not page_id:
        raise ValueError("Missing page_id in audit")

    validate_object_id(page_id, "page_id")
    validate_object_id(project_id, "project_id")

    latest_col = _latest_collection(db)
    history_col = _history_collection(db)

    audit_doc = dict(audit)
    audit_doc["project_id"] = project_id
    now = _utc_now()

    # Standardize timestamps
    audit_created_at = audit_doc.get("created_at")
    if not isinstance(audit_created_at, datetime):
        audit_created_at = now
        audit_doc["created_at"] = audit_created_at
    audit_doc["updated_at"] = now

    history_doc = dict(audit_doc)
    history_doc["created_at"] = audit_created_at
    history_doc.pop("updated_at", None)

    client = get_client()
    try:
        with client.start_session() as session:
            for attempt in range(3):
                try:
                    with session.start_transaction():
                        latest_col.update_one(
                            {"page_id": page_id},
                            {"$set": audit_doc},
                            upsert=True,
                            session=session,
                        )

                        res = history_col.insert_one(history_doc, session=session)
                        return str(res.inserted_id)
                except PyMongoError as te:
                    has_label = getattr(te, "has_error_label", None)
                    retriable = bool(
                        has_label
                        and (te.has_error_label("TransientTransactionError") or te.has_error_label("UnknownTransactionCommitResult"))
                    )
                    if attempt < 2 and retriable:
                        continue
                    raise
    except (ConfigurationError, OperationFailure, PyMongoError) as e:
        if is_prod_env():
            raise
        logger.warning("Mongo transactions unavailable; falling back to non-atomic writes: %s", e)
        latest_col.update_one(
            {"page_id": page_id},
            {"$set": audit_doc},
            upsert=True,
        )
        res = history_col.insert_one(history_doc)
        return str(res.inserted_id)


def get_audit_by_page_id(
    page_id: str,
    *,
    project_id: str | None = None,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(page_id, "page_id")
    if not project_id:
        if is_prod_env():
            raise ValueError("project_id is required in production for get_audit_by_page_id()")
    else:
        validate_object_id(project_id, "project_id")

    col = _latest_collection(db)
    doc = None
    if project_id:
        doc = col.find_one({"page_id": page_id, "project_id": project_id})
    if doc is None and not is_prod_env():
        # Backward-compatible fallback while older data is backfilled.
        doc = col.find_one({"page_id": page_id, "project_id": {"$exists": False}})
        if doc is None:
            doc = col.find_one({"page_id": page_id, "project_id": None})
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def list_audits(project_id: str, limit: int = 20, offset: int = 0, db: Optional[Database] = None) -> list[dict]:
    validate_object_id(project_id, "project_id")

    col = _latest_collection(db)
    cursor = (
        col.find({"project_id": project_id})
        .sort("created_at", DESCENDING)
        .skip(offset)
        .limit(limit)
    )
    items: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        items.append(doc)
    return items


def list_audit_history(page_id: str, limit: int = 20, db: Optional[Database] = None) -> list[dict]:
    validate_object_id(page_id, "page_id")

    col = _history_collection(db)
    cursor = (
        col.find({"page_id": page_id})
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    items: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        items.append(doc)
    for index, item in enumerate(items):
        previous = items[index + 1] if index + 1 < len(items) else None
        if previous is None:
            item["score_delta_from_previous"] = None
            item["issues_delta_from_previous"] = None
            item["actions_delta_from_previous"] = None
            continue
        current_score = int(item.get("score") or 0)
        previous_score = int(previous.get("score") or 0)
        item["score_delta_from_previous"] = current_score - previous_score
        item["issues_delta_from_previous"] = len(item.get("issues") or []) - len(previous.get("issues") or [])
        item["actions_delta_from_previous"] = len(item.get("actions") or []) - len(previous.get("actions") or [])
    return items


def get_audit_history_context(history_id: str, limit: int = 20, db: Optional[Database] = None) -> dict | None:
    validate_object_id(history_id, "history_id")
    history_col = _history_collection(db)
    anchor = history_col.find_one({"_id": validate_object_id(history_id, "history_id")})
    if anchor is None:
        return None

    page_id = str(anchor.get("page_id") or "")
    created_at = anchor.get("created_at")
    if not page_id or not isinstance(created_at, datetime):
        anchor["id"] = str(anchor.pop("_id"))
        return {
            "anchor": anchor,
            "items": [anchor],
            "series": build_audit_history_series([anchor]),
        }

    cursor = (
        history_col.find({"page_id": page_id, "created_at": {"$lte": created_at}})
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    items: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        items.append(doc)
    for index, item in enumerate(items):
        previous = items[index + 1] if index + 1 < len(items) else None
        if previous is None:
            item["score_delta_from_previous"] = None
            item["issues_delta_from_previous"] = None
            item["actions_delta_from_previous"] = None
            continue
        current_score = int(item.get("score") or 0)
        previous_score = int(previous.get("score") or 0)
        item["score_delta_from_previous"] = current_score - previous_score
        item["issues_delta_from_previous"] = len(item.get("issues") or []) - len(previous.get("issues") or [])
        item["actions_delta_from_previous"] = len(item.get("actions") or []) - len(previous.get("actions") or [])

    return {
        "anchor": next((item for item in items if item.get("id") == history_id), items[0] if items else None),
        "items": items,
        "series": build_audit_history_series(items),
    }


def build_audit_history_series(items: list[dict]) -> list[dict]:
    series: list[dict] = []
    for item in reversed(items):
        series.append(
            {
                "created_at": item.get("created_at"),
                "score": int(item.get("score") or 0),
                "score_delta_from_previous": item.get("score_delta_from_previous"),
                "issues_count": len(item.get("issues") or []),
                "actions_count": len(item.get("actions") or []),
            }
        )
    return series
