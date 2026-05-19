from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

from pymongo import ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database

from app.models.connections import GoogleConnectionStatus
from app.services.mongo import get_db
from app.services.token_encryption import decrypt_token, encrypt_token
from app.services.utils import parse_datetime_optional, utc_now, validate_object_id, with_id
_utc_now = utc_now
_with_id = with_id
GOOGLE_SYNC_TIMEOUT_MINUTES = 30


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _col(db: Optional[Database] = None) -> Collection:
    return _db(db)["google_connections"]


def _clear_stale_sync_if_needed(connection: dict[str, Any], *, db: Optional[Database] = None) -> dict[str, Any]:
    if not connection or not bool(connection.get("sync_in_progress")):
        return connection

    started_at = parse_datetime_optional(connection.get("sync_started_at"))
    if started_at is None:
        return connection

    cutoff = _utc_now() - timedelta(minutes=GOOGLE_SYNC_TIMEOUT_MINUTES)
    if started_at >= cutoff:
        return connection

    now = _utc_now()
    status = connection.get("status", GoogleConnectionStatus.CONNECTED.value)
    sync_error = "A previous Google Search Console sync timed out. Start a new sync."
    doc = _col(db).find_one_and_update(
        {"project_id": connection.get("project_id")},
        {
            "$set": {
                "status": status,
                "sync_in_progress": False,
                "sync_started_at": None,
                "sync_error": sync_error,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc) or {
        **connection,
        "status": status,
        "sync_in_progress": False,
        "sync_started_at": None,
        "sync_error": sync_error,
        "updated_at": now,
    }


def get_google_connection(project_id: str, db: Optional[Database] = None) -> dict | None:
    validate_object_id(project_id, "project_id")
    return _with_id(_col(db).find_one({"project_id": project_id}))


def upsert_google_tokens(
    *,
    project_id: str,
    user_id: str,
    access_token: str,
    refresh_token: str | None,
    token_expiry: datetime | None,
    scopes: list[str] | None,
    db: Optional[Database] = None,
) -> dict:
    validate_object_id(project_id, "project_id")
    validate_object_id(user_id, "user_id")
    now = _utc_now()
    encrypted_access = encrypt_token(access_token)
    existing = _col(db).find_one({"project_id": project_id}, {"refresh_token_encrypted": 1})
    if refresh_token:
        encrypted_refresh = encrypt_token(refresh_token)
    else:
        encrypted_refresh = existing.get("refresh_token_encrypted") if existing else None

    doc = _col(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$setOnInsert": {"created_at": now},
            "$set": {
                "project_id": project_id,
                "user_id": user_id,
                "access_token_encrypted": encrypted_access,
                "refresh_token_encrypted": encrypted_refresh,
                "token_expiry": token_expiry,
                "scopes": list(scopes or []),
                "status": GoogleConnectionStatus.CONNECTED.value,
                "sync_error": None,
                "sync_in_progress": False,
                "sync_started_at": None,
                "updated_at": now,
            },
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc) or {}


def update_google_tokens(
    *,
    project_id: str,
    access_token: str,
    refresh_token: str | None,
    token_expiry: datetime | None,
    scopes: list[str] | None,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    set_doc: dict[str, Any] = {
        "access_token_encrypted": encrypt_token(access_token),
        "token_expiry": token_expiry,
        "scopes": list(scopes or []),
        "status": GoogleConnectionStatus.CONNECTED.value,
        "sync_error": None,
        "sync_in_progress": False,
        "sync_started_at": None,
        "updated_at": now,
    }
    if refresh_token:
        set_doc["refresh_token_encrypted"] = encrypt_token(refresh_token)
    doc = _col(db).find_one_and_update(
        {"project_id": project_id},
        {"$set": set_doc},
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc)


def set_google_property(
    *,
    project_id: str,
    gsc_property_url: str,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    doc = _col(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$set": {
                "gsc_property_url": gsc_property_url,
                "status": GoogleConnectionStatus.CONNECTED.value,
                "sync_error": None,
                "sync_in_progress": False,
                "sync_started_at": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc)


def set_google_sync_result(
    *,
    project_id: str,
    success: bool,
    error_message: str | None = None,
    sync_summary: dict[str, Any] | None = None,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    status = GoogleConnectionStatus.CONNECTED.value if success else GoogleConnectionStatus.ERROR.value
    update: dict[str, Any] = {
        "status": status,
        "sync_error": None if success else (error_message or "Unknown sync error"),
        "sync_in_progress": False,
        "sync_started_at": None,
        "updated_at": now,
    }
    if success:
        update["last_sync_at"] = now
        if sync_summary is not None:
            update["last_sync_summary"] = sanitize_sync_summary(sync_summary)
    doc = _col(db).find_one_and_update(
        {"project_id": project_id},
        {"$set": update},
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc)


def sanitize_sync_summary(summary: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "rows_fetched",
        "pages_matched",
        "pages_updated",
        "history_points_written",
        "chunks_processed",
        "start_date",
        "end_date",
    }
    sanitized: dict[str, Any] = {}
    for key in allowed:
        value = summary.get(key)
        if key in {"start_date", "end_date"} and value is not None:
            sanitized[key] = str(value)
        elif isinstance(value, (int, float, str, bool)) or value is None:
            sanitized[key] = value
    unmatched = summary.get("unmatched_urls")
    sanitized["unmatched_top_count"] = len(unmatched) if isinstance(unmatched, list) else 0
    return sanitized


_sanitize_sync_summary = sanitize_sync_summary


def set_google_sync_started(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    doc = _col(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$set": {
                "status": GoogleConnectionStatus.CONNECTED.value,
                "sync_in_progress": True,
                "sync_started_at": now,
                "sync_error": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc)


def claim_google_sync_start(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    stale_cutoff = now - timedelta(minutes=GOOGLE_SYNC_TIMEOUT_MINUTES)
    doc = _col(db).find_one_and_update(
        {
            "project_id": project_id,
            "status": GoogleConnectionStatus.CONNECTED.value,
            "gsc_property_url": {"$nin": [None, ""]},
            "$or": [
                {"sync_in_progress": {"$ne": True}},
                {"sync_started_at": None},
                {"sync_started_at": {"$lte": stale_cutoff}},
            ],
        },
        {
            "$set": {
                "status": GoogleConnectionStatus.CONNECTED.value,
                "sync_in_progress": True,
                "sync_started_at": now,
                "sync_error": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc)


def revoke_google_connection(project_id: str, db: Optional[Database] = None) -> dict | None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    doc = _col(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$set": {
                "status": GoogleConnectionStatus.REVOKED.value,
                "access_token_encrypted": None,
                "refresh_token_encrypted": None,
                "token_expiry": None,
                "sync_in_progress": False,
                "sync_started_at": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc)


def get_google_status(project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    connection = get_google_connection(project_id, db=db)
    if connection is None:
        return {
            "status": GoogleConnectionStatus.NOT_CONNECTED.value,
            "gsc_property_url": None,
            "last_sync_at": None,
            "last_sync_summary": {},
            "sync_error": None,
            "syncing": False,
            "sync_started_at": None,
            "scopes": [],
        }
    connection = _clear_stale_sync_if_needed(connection, db=db)
    return {
        "status": connection.get("status", GoogleConnectionStatus.NOT_CONNECTED.value),
        "gsc_property_url": connection.get("gsc_property_url"),
        "last_sync_at": connection.get("last_sync_at"),
        "last_sync_summary": connection.get("last_sync_summary") or {},
        "sync_error": connection.get("sync_error"),
        "syncing": bool(connection.get("sync_in_progress")),
        "sync_started_at": connection.get("sync_started_at"),
        "scopes": connection.get("scopes", []),
    }


def get_google_credentials(project_id: str, db: Optional[Database] = None) -> dict[str, Any] | None:
    connection = get_google_connection(project_id, db=db)
    if connection is None:
        return None

    access_enc = connection.get("access_token_encrypted")
    refresh_enc = connection.get("refresh_token_encrypted")
    access = decrypt_token(access_enc) if access_enc else None
    refresh = decrypt_token(refresh_enc) if refresh_enc else None
    if not access:
        return None
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_expiry": connection.get("token_expiry"),
        "scopes": connection.get("scopes", []),
        "gsc_property_url": connection.get("gsc_property_url"),
        "status": connection.get("status"),
    }
