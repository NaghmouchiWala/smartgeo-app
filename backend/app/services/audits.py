# backend/app/services/audits.py
from __future__ import annotations

from typing import Optional

from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import DESCENDING

from app.services.mongo import get_db
from app.services.utils import validate_object_id


LATEST_COLLECTION = "page_audits"
HISTORY_COLLECTION = "page_audits_history"


def _latest_collection(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database[LATEST_COLLECTION]


def _history_collection(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database[HISTORY_COLLECTION]


def upsert_audit(audit: dict, db: Optional[Database] = None) -> str:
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

    latest_col = _latest_collection(db)
    history_col = _history_collection(db)

    # Upsert latest by page_id
    latest_col.update_one({"page_id": page_id}, {"$set": audit}, upsert=True)

    # Append history snapshot
    res = history_col.insert_one(dict(audit))
    return str(res.inserted_id)


def get_audit_by_page_id(page_id: str, db: Optional[Database] = None) -> dict | None:
    validate_object_id(page_id, "page_id")

    col = _latest_collection(db)
    doc = col.find_one({"page_id": page_id})
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def list_audits(limit: int = 20, offset: int = 0, db: Optional[Database] = None) -> list[dict]:
    col = _latest_collection(db)
    cursor = (
        col.find({})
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
    return items
