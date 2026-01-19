# backend/app/services/indexes.py
from __future__ import annotations

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from app.services.mongo import get_db


def ensure_indexes() -> None:
    """
    Create MongoDB indexes needed for Sprint 1.
    Idempotent: safe to call multiple times.
    """
    db = get_db()
    pages = db["pages"]

    try:
        # Unique URL to avoid duplicates (important for ingestion).
        pages.create_index([("url", ASCENDING)], unique=True, name="ux_pages_url")

        # For sorting/pagination by creation time (latest first).
        pages.create_index([("created_at", DESCENDING)], name="ix_pages_created_at_desc")

    except PyMongoError as e:
        # In Sprint 1, simple print is enough (later: proper logging)
        print(f"[mongo] ensure_indexes failed: {e}")
