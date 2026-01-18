# backend/app/services/pages.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pymongo.collection import Collection
from pymongo.database import Database

from app.models.page import Page
from app.services.mongo import get_db


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _collection(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database["pages"]


def create_page(page: Page, db: Optional[Database] = None) -> str:
    """
    Insert a raw page snapshot into MongoDB.
    Returns the inserted document id as string.
    """
    col = _collection(db)
    doc = page.to_mongo()
    result = col.insert_one(doc)
    return str(result.inserted_id)
