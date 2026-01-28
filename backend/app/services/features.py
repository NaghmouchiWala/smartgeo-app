# backend/app/services/features.py
from __future__ import annotations

from typing import Optional

from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import DESCENDING

from app.models.page_features import PageFeatures, utc_now
from app.services.mongo import get_db
from app.services.utils import validate_object_id


LATEST_COLLECTION = "page_features"
HISTORY_COLLECTION = "page_features_history"


def _latest_collection(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database[LATEST_COLLECTION]


def _history_collection(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database[HISTORY_COLLECTION]

def _fill_defaults(doc: dict) -> dict:
    # must-have defaults
    doc.setdefault("html_lang", None)
    doc.setdefault("charset", None)
    doc.setdefault("viewport", None)
    doc.setdefault("og_tags_count", 0)
    doc.setdefault("twitter_tags_count", 0)

    # flags defaults
    doc.setdefault("title_missing", doc.get("title") is None)
    doc.setdefault("meta_description_missing", doc.get("meta_description") is None)
    doc.setdefault("multiple_h1", (doc.get("h1_count") or 0) > 1)

    # keep errors/jsonld consistent
    doc.setdefault("jsonld_types", [])
    doc.setdefault("jsonld_contexts", [])
    doc.setdefault("jsonld_items_count", 0)
    doc.setdefault("errors", [])
    doc.setdefault("parser_version", "1.2")

    return doc



def upsert_features(page_id: str, url: str, extracted: dict, db: Optional[Database] = None) -> str:
    """
    Store (or replace) features for a page_id in LATEST collection (1 doc per page_id),
    and ALSO append to HISTORY collection (one doc per extraction).
    Returns extracted_at ISO string for traceability.
    """
    validate_object_id(page_id, "page_id")

    latest_col = _latest_collection(db)
    history_col = _history_collection(db)

    extracted_at = utc_now()

    # Build doc using the dataclass (keeps your previous behavior)
    doc = PageFeatures(
        page_id=page_id,
        url=url,
        extracted_at=extracted_at,
        **extracted,
    ).to_mongo()

    # 1) Upsert latest
    latest_col.update_one({"page_id": page_id}, {"$set": doc}, upsert=True)

    # 2) Append history (do NOT include _id from latest; this is a fresh insert)
    history_doc = dict(doc)  # shallow copy
    history_col.insert_one(history_doc)

    return extracted_at.isoformat()


def get_features_by_page_id(page_id: str, db: Optional[Database] = None) -> dict | None:
    validate_object_id(page_id, "page_id")

    col = _latest_collection(db)
    doc = col.find_one({"page_id": page_id})
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    doc = _fill_defaults(doc)
    return doc


def list_features(limit: int = 20, offset: int = 0, db: Optional[Database] = None) -> list[dict]:
    col = _latest_collection(db)
    cursor = (
        col.find({})
        .sort("extracted_at", DESCENDING)
        .skip(offset)
        .limit(limit)
    )
    items: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        doc = _fill_defaults(doc)
        items.append(doc)
    return items


def list_features_history(page_id: str, limit: int = 20, db: Optional[Database] = None) -> list[dict]:
    """
    Return last N feature snapshots for the given page_id, sorted by extracted_at desc.
    """
    validate_object_id(page_id, "page_id")

    col = _history_collection(db)
    cursor = (
        col.find({"page_id": page_id})
        .sort("extracted_at", DESCENDING)
        .limit(limit)
    )
    items: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        doc = _fill_defaults(doc)
        items.append(doc)
    return items

