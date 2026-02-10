from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from pymongo import ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database

from app.models.connections import GoogleConnectionStatus
from app.services.mongo import get_db
from app.services.token_encryption import decrypt_token, encrypt_token
from app.services.utils import validate_object_id


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _col(db: Optional[Database] = None) -> Collection:
    return _db(db)["google_connections"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _with_id(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    out = dict(doc)
    out["id"] = str(out.pop("_id"))
    return out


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
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    status = GoogleConnectionStatus.CONNECTED.value if success else GoogleConnectionStatus.ERROR.value
    update: dict[str, Any] = {
        "status": status,
        "sync_error": None if success else (error_message or "Unknown sync error"),
        "updated_at": now,
    }
    if success:
        update["last_sync_at"] = now
    doc = _col(db).find_one_and_update(
        {"project_id": project_id},
        {"$set": update},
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
            "sync_error": None,
            "scopes": [],
        }
    return {
        "status": connection.get("status", GoogleConnectionStatus.NOT_CONNECTED.value),
        "gsc_property_url": connection.get("gsc_property_url"),
        "last_sync_at": connection.get("last_sync_at"),
        "sync_error": connection.get("sync_error"),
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
