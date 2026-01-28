# backend/app/services/indexes.py
from __future__ import annotations

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from app.services.mongo import get_db
from app.services.utils import get_logger


logger = get_logger(__name__)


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

        # NEW: history collection (append-only)
        page_features_history = db["page_features_history"]

        # Query: history for a page sorted by latest extraction
        page_features_history.create_index(
            [("page_id", ASCENDING), ("extracted_at", DESCENDING)],
            name="ix_pfh_page_id_extracted_at_desc",
        )

        # Optional: global sorting by extracted_at if you ever list history globally
        page_features_history.create_index(
            [("extracted_at", DESCENDING)],
            name="ix_pfh_extracted_at_desc",
        )

        # --- AUDITS (latest) ---
        page_audits = db["page_audits"]

        # One audit per page (latest)
        page_audits.create_index(
            [("page_id", ASCENDING)],
            unique=True,
            name="ux_page_audits_page_id",
        )

        # Sort audits by creation date (latest first)
        page_audits.create_index(
            [("created_at", DESCENDING)],
            name="ix_page_audits_created_at_desc",
        )

        # --- AUDITS HISTORY ---
        page_audits_history = db["page_audits_history"]

        # History per page sorted by date
        page_audits_history.create_index(
            [("page_id", ASCENDING), ("created_at", DESCENDING)],
            name="ix_page_audits_history_page_id_created_at_desc",
        )

        # --- ACTIONS ---
        actions = db["actions"]

        # One latest action per (page_id, type)
        actions.create_index(
            [("page_id", ASCENDING), ("type", ASCENDING)],
            unique=True,
            name="ux_actions_page_id_type",
        )

        # Filter/list by status quickly
        actions.create_index(
            [("status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_actions_status_updated_at_desc",
        )

        # --- GSC METRICS (Sprint 4) ---
        gsc_latest = db["gsc_metrics_latest"]
        gsc_latest.create_index(
            [("page_id", ASCENDING)],
            unique=True,
            name="ux_gsc_latest_page_id",
        )
        gsc_latest.create_index(
            [("updated_at", DESCENDING)],
            name="ix_gsc_latest_updated_at_desc",
        )

        gsc_history = db["gsc_metrics_history"]
        # Unique constraint to prevent duplicate (page_id, date) on re-ingestion
        gsc_history.create_index(
            [("page_id", ASCENDING), ("date", ASCENDING)],
            unique=True,
            name="ux_gsc_history_page_id_date",
        )
        # Sorting index for queries
        gsc_history.create_index(
            [("page_id", ASCENDING), ("date", DESCENDING)],
            name="ix_gsc_history_page_id_date_desc",
        )
        gsc_history.create_index(
            [("created_at", DESCENDING)],
            name="ix_gsc_history_created_at_desc",
        )



    except PyMongoError as e:
        logger.error("ensure_indexes failed: %s", e)
