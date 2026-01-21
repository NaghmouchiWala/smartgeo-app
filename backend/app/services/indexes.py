# backend/app/services/indexes.py
from __future__ import annotations

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from app.services.mongo import get_db


def ensure_indexes() -> None:
    """
    Create MongoDB indexes needed for the project.
    Idempotent: safe to call multiple times.
    """
    db = get_db()

    try:
   
        pages = db["pages"]

        # Unique URL to avoid duplicates
        pages.create_index(
            [("url", ASCENDING)],
            unique=True,
            name="ux_pages_url",
        )

        # Sort pages by creation date (latest first)
        pages.create_index(
            [("created_at", DESCENDING)],
            name="ix_pages_created_at_desc",
        )

        
        page_features = db["page_features"]

        # One features document per page
        page_features.create_index(
            [("page_id", ASCENDING)],
            unique=True,
            name="ux_page_features_page_id",
        )

        # Sort features by extraction time
        page_features.create_index(
            [("extracted_at", DESCENDING)],
            name="ix_page_features_extracted_at_desc",
        )

    except PyMongoError as e:
       
        print(f"[mongo] ensure_indexes failed: {e}")
