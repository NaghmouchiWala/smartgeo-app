# backend/app/services/pages.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import DESCENDING
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.models.page import Page
from app.services.mongo import get_db


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _collection(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database["pages"]


class DuplicateUrlError(Exception):
    """Raised when inserting a page with an URL that already exists."""
    pass


def create_page(page: Page, db: Optional[Database] = None) -> str:
    """
    Insert a raw page snapshot into MongoDB.
    Backend guarantees ingestion timestamps.
    """
    col = _collection(db)
    doc = page.to_mongo()

    now = utc_now()
    doc.setdefault("created_at", now)
    doc.setdefault("updated_at", now)

    try:
        result = col.insert_one(doc)
        return str(result.inserted_id)
    except DuplicateKeyError:
        raise DuplicateUrlError("URL already exists")



def get_page_by_id(page_id: str, db: Optional[Database] = None) -> dict | None:
    """
    Fetch a FULL page document by Mongo _id.
    Returns None if not found.
    Raises ValueError if page_id is not a valid ObjectId.
    """
    try:
        oid = ObjectId(page_id)
    except (InvalidId, TypeError):
        raise ValueError("Invalid page id")

    col = _collection(db)
    doc = col.find_one({"_id": oid})
    if doc is None:
        return None

    doc["id"] = str(doc.pop("_id"))
    return doc


def get_page_html_by_id(page_id: str, db: Optional[Database] = None) -> dict | None:
    """
    Fetch only url + html for a page by Mongo _id.
    Returns None if not found.
    Raises ValueError if page_id is not a valid ObjectId.
    """
    try:
        oid = ObjectId(page_id)
    except (InvalidId, TypeError):
        raise ValueError("Invalid page id")

    col = _collection(db)
    doc = col.find_one({"_id": oid}, {"url": 1, "html": 1})
    if doc is None:
        return None

    doc["id"] = str(doc.pop("_id"))
    return doc


def list_pages(
    limit: int = 20,
    offset: int = 0,
    db: Optional[Database] = None,
) -> list[dict]:
    """
    List pages with basic pagination.
    Sorted by created_at DESC (latest first).
    Excludes html to avoid big payloads.
    """
    col = _collection(db)

    cursor = (
        col.find({}, {"html": 0})
        .sort("created_at", DESCENDING)
        .skip(offset)
        .limit(limit)
    )

    docs: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        docs.append(doc)

    return docs
