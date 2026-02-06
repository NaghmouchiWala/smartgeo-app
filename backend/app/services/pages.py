# backend/app/services/pages.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from hashlib import sha256

from pymongo import DESCENDING
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from pymongo import ReturnDocument

from app.models.page import Page
from app.services.mongo import get_db
from app.services.utils import validate_object_id, get_logger


logger = get_logger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _collection(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database["pages"]


class DuplicateUrlError(Exception):
    """Raised when inserting a page with an URL that already exists."""
    def __init__(
        self, 
        message: str, 
        index_name: str | None = None, 
        key_value: dict | None = None,
        existing_id: str | None = None,
    ):
        super().__init__(message)
        self.index_name = index_name
        self.key_value = key_value
        self.existing_id = existing_id  # ID of the existing document (if found)


def create_page(page: Page, db: Optional[Database] = None) -> str:
    """
    Insert a raw page snapshot into MongoDB.
    Backend guarantees ingestion timestamps.
    
    Raises DuplicateUrlError if (project_id, url) already exists.
    The error includes existing_id if the duplicate document can be found.
    """
    col = _collection(db)
    doc = page.to_mongo()

    now = utc_now()
    doc.setdefault("created_at", now)
    doc.setdefault("updated_at", now)

    try:
        result = col.insert_one(doc)
        return str(result.inserted_id)
    except DuplicateKeyError as e:
        # Extract index name and key from error for debugging
        # e.details = {'keyPattern': {...}, 'keyValue': {...}, ...}
        details = getattr(e, 'details', {}) or {}
        index_name = None
        key_value = details.get('keyValue')
        
        # Try to get index name from error message
        error_msg = str(e)
        if 'index:' in error_msg:
            # Format: "... index: index_name dup key: ..."
            try:
                index_name = error_msg.split('index:')[1].split('dup key')[0].strip()
            except (IndexError, AttributeError):
                pass
        
        # Try to find the existing document ID for actionable debugging
        existing_id = None
        try:
            existing_doc = col.find_one(
                {"project_id": page.project_id, "url": page.url},
                {"_id": 1}  # Only fetch _id for efficiency
            )
            if existing_doc:
                existing_id = str(existing_doc["_id"])
        except Exception as lookup_err:
            logger.warning(f"Failed to lookup existing doc after DuplicateKeyError: {lookup_err}")
        
        logger.warning(
            f"DuplicateKeyError on page insert: "
            f"project_id={page.project_id}, url={page.url}, "
            f"index={index_name}, keyValue={key_value}, existing_id={existing_id}"
        )
        
        raise DuplicateUrlError(
            f"URL already exists: {page.url}",
            index_name=index_name,
            key_value=key_value,
            existing_id=existing_id,
        )



def get_page_by_id(page_id: str, db: Optional[Database] = None) -> dict | None:
    """
    Fetch a FULL page document by Mongo _id.
    Returns None if not found.
    Raises InvalidObjectIdError if page_id is not a valid ObjectId.
    """
    oid = validate_object_id(page_id, "page_id")

    col = _collection(db)
    doc = col.find_one({"_id": oid})
    if doc is None:
        return None

    doc["id"] = str(doc.pop("_id"))
    return doc


def get_page_access_info_by_id(page_id: str, db: Optional[Database] = None) -> dict | None:
    """
    Fetch only the fields needed for authorization (project_id) and lightweight usage (url).
    Avoids pulling full HTML content.
    """
    oid = validate_object_id(page_id, "page_id")

    col = _collection(db)
    doc = col.find_one({"_id": oid}, {"project_id": 1, "url": 1})
    if doc is None:
        return None

    doc["id"] = str(doc.pop("_id"))
    return doc


def get_page_html_by_id(page_id: str, db: Optional[Database] = None) -> dict | None:
    """
    Fetch only url + html for a page by Mongo _id.
    Returns None if not found.
    Raises InvalidObjectIdError if page_id is not a valid ObjectId.
    """
    oid = validate_object_id(page_id, "page_id")

    col = _collection(db)
    doc = col.find_one({"_id": oid}, {"url": 1, "html": 1, "project_id": 1})
    if doc is None:
        return None

    doc["id"] = str(doc.pop("_id"))
    return doc


def get_page_by_url(
    project_id: str,
    url: str,
    db: Optional[Database] = None,
) -> dict | None:
    """
    Fetch a page by project_id + URL.
    Returns None if not found.
    Used for re-bootstrap scenarios where we need to find existing page.
    """
    col = _collection(db)
    doc = col.find_one({"project_id": project_id, "url": url})
    if doc is None:
        return None

    doc["id"] = str(doc.pop("_id"))
    return doc


def upsert_page_latest(
    *,
    project_id: str,
    url: str,
    html: str,
    source: str,
    status_code: int | None,
    url_requested: str | None,
    url_fetched: str | None,
    content_type: str | None,
    content_length: int | None,
    html_truncated: bool,
    html_sha256: str | None = None,
    db: Optional[Database] = None,
) -> str:
    """
    Upsert latest page snapshot by (project_id, url).
    Used by crawl pipeline to make scans rerunnable and idempotent.
    """
    validate_object_id(project_id, "project_id")
    now = utc_now()
    col = _collection(db)
    digest = html_sha256 or sha256(html.encode("utf-8", errors="ignore")).hexdigest()

    doc = col.find_one_and_update(
        {"project_id": project_id, "url": url},
        {
            "$setOnInsert": {"created_at": now},
            "$set": {
                "url": url,
                "project_id": project_id,
                "html": html,
                "source": source,
                "status_code": status_code,
                "url_requested": url_requested,
                "url_fetched": url_fetched,
                "content_type": content_type,
                "content_length": content_length,
                "html_truncated": html_truncated,
                "html_sha256": digest,
                "updated_at": now,
            },
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return str(doc["_id"])


def list_pages(
    project_id: str,
    limit: int = 20,
    offset: int = 0,
    db: Optional[Database] = None,
) -> list[dict]:
    """
    List pages for a specific project with pagination.
    Sorted by created_at DESC (latest first).
    Excludes html to avoid big payloads.
    
    Args:
        project_id: Required - filter by project for multi-tenant isolation
    """
    col = _collection(db)
    
    query = {"project_id": project_id}

    cursor = (
        col.find(query, {"html": 0})
        .sort("created_at", DESCENDING)
        .skip(offset)
        .limit(limit)
    )

    docs: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        docs.append(doc)

    return docs
