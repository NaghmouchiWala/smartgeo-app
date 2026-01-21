# backend/app/services/features.py
from __future__ import annotations

from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import DESCENDING

from app.models.page_features import PageFeatures, utc_now
from app.services.mongo import get_db


def _collection(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database["page_features"]


def upsert_features(page_id: str, url: str, extracted: dict, db: Optional[Database] = None) -> str:
    """
    Store (or replace) features for a page_id.
    1 doc per page_id (unique index).
    Returns extracted_at ISO string for traceability.
    """
    # validate ObjectId format early
    try:
        ObjectId(page_id)
    except (InvalidId, TypeError):
        raise ValueError("Invalid page id")

    col = _collection(db)

    extracted_at = utc_now()
    doc = PageFeatures(
        page_id=page_id,
        url=url,
        extracted_at=extracted_at,
        **extracted,
    ).to_mongo()

    col.update_one({"page_id": page_id}, {"$set": doc}, upsert=True)
    return extracted_at.isoformat()



def get_features_by_page_id(page_id: str, db: Optional[Database] = None) -> dict | None:
    try:
        ObjectId(page_id)
    except (InvalidId, TypeError):
        raise ValueError("Invalid page id")

    col = _collection(db)
    doc = col.find_one({"page_id": page_id})
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def list_features(limit: int = 20, offset: int = 0, db: Optional[Database] = None) -> list[dict]:
    col = _collection(db)
    cursor = (
        col.find({})
        .sort("extracted_at", DESCENDING)
        .skip(offset)
        .limit(limit)
    )
    items: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        items.append(doc)
    return items
