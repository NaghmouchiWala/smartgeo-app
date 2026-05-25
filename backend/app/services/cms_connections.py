from __future__ import annotations

import json
from typing import Any, Optional

from pymongo import DESCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database

from app.models.connections import CmsConnectionStatus
from app.services.mongo import get_db
from app.services.token_encryption import decrypt_token, encrypt_token
from app.services.utils import utc_now, validate_object_id, with_id
_utc_now = utc_now
_with_id = with_id


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _connections(db: Optional[Database] = None) -> Collection:
    return _db(db)["cms_connections"]


def _mappings(db: Optional[Database] = None) -> Collection:
    return _db(db)["cms_page_mappings"]


def upsert_cms_connection(
    *,
    project_id: str,
    user_id: str,
    cms_type: str,
    base_url: str,
    auth_method: str,
    credentials: dict[str, str],
    capabilities: list[str] | None = None,
    seo_provider: str | None = None,
    seo_provider_details: dict[str, Any] | None = None,
    companion_installed: bool = False,
    companion_compatible: bool = False,
    companion_version: str | None = None,
    companion_capabilities: list[str] | None = None,
    companion_error: str | None = None,
    status: CmsConnectionStatus = CmsConnectionStatus.CONNECTED,
    sync_error: str | None = None,
    db: Optional[Database] = None,
) -> dict:
    validate_object_id(project_id, "project_id")
    validate_object_id(user_id, "user_id")
    now = _utc_now()
    encrypted_credentials = encrypt_token(json.dumps(credentials))
    doc = _connections(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$setOnInsert": {"created_at": now},
            "$set": {
                "project_id": project_id,
                "user_id": user_id,
                "cms_type": cms_type,
                "base_url": base_url,
                "auth_method": auth_method,
                "credentials_encrypted": encrypted_credentials,
                "status": status.value,
                "sync_error": sync_error,
                "capabilities": list(capabilities or []),
                "seo_provider": seo_provider,
                "seo_provider_details": dict(seo_provider_details or {}),
                "companion_installed": bool(companion_installed),
                "companion_compatible": bool(companion_compatible),
                "companion_version": companion_version,
                "companion_capabilities": list(companion_capabilities or []),
                "companion_error": companion_error,
                "updated_at": now,
            },
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc) or {}


def get_cms_connection(project_id: str, db: Optional[Database] = None) -> dict | None:
    validate_object_id(project_id, "project_id")
    return _with_id(_connections(db).find_one({"project_id": project_id}))


def get_cms_credentials(project_id: str, db: Optional[Database] = None) -> dict[str, str] | None:
    connection = get_cms_connection(project_id, db=db)
    if connection is None:
        return None
    if str(connection.get("auth_method") or "") == "demo_seed":
        return {"demo_mode": "true"}
    encrypted = connection.get("credentials_encrypted")
    if not encrypted:
        return None
    decoded = decrypt_token(str(encrypted))
    raw = json.loads(decoded)
    if not isinstance(raw, dict):
        return None
    return {str(k): str(v) for k, v in raw.items()}


def set_cms_sync_result(
    *,
    project_id: str,
    success: bool,
    sync_error: str | None = None,
    seo_provider: str | None = None,
    seo_provider_details: dict[str, Any] | None = None,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    status = CmsConnectionStatus.CONNECTED.value if success else CmsConnectionStatus.ERROR.value
    update: dict[str, Any] = {
        "status": status,
        "sync_error": None if success else (sync_error or "Unknown sync error"),
        "updated_at": now,
    }
    if success:
        update["last_sync_at"] = now
    if seo_provider is not None:
        update["seo_provider"] = seo_provider
        update["seo_provider_details"] = dict(seo_provider_details or {})
    doc = _connections(db).find_one_and_update(
        {"project_id": project_id},
        {"$set": update},
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc)


def set_cms_companion_status(
    *,
    project_id: str,
    companion_installed: bool,
    companion_compatible: bool,
    companion_version: str | None = None,
    companion_capabilities: list[str] | None = None,
    companion_error: str | None = None,
    seo_provider: str | None = None,
    seo_provider_details: dict[str, Any] | None = None,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    update_fields: dict[str, Any] = {
        "companion_installed": bool(companion_installed),
        "companion_compatible": bool(companion_compatible),
        "companion_version": companion_version,
        "companion_capabilities": list(companion_capabilities or []),
        "companion_error": companion_error,
        "updated_at": _utc_now(),
    }
    if seo_provider is not None:
        update_fields["seo_provider"] = seo_provider
        update_fields["seo_provider_details"] = dict(seo_provider_details or {})
    doc = _connections(db).find_one_and_update(
        {"project_id": project_id},
        {"$set": update_fields},
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc)


def disconnect_cms_connection(project_id: str, db: Optional[Database] = None) -> None:
    validate_object_id(project_id, "project_id")
    now = _utc_now()
    _connections(db).update_one(
        {"project_id": project_id},
        {
            "$set": {
                "status": CmsConnectionStatus.DISCONNECTED.value,
                "credentials_encrypted": None,
                "sync_error": None,
                "seo_provider": None,
                "seo_provider_details": {},
                "companion_installed": False,
                "companion_compatible": False,
                "companion_version": None,
                "companion_capabilities": [],
                "companion_error": None,
                "updated_at": now,
            }
        },
    )
    _mappings(db).update_many(
        {"project_id": project_id},
        {"$set": {"sync_status": "STALE", "updated_at": now}},
    )


def upsert_cms_mapping(
    *,
    project_id: str,
    page_id: str,
    mapping: dict[str, Any],
    sync_status: str = "SYNCED",
    db: Optional[Database] = None,
) -> dict:
    validate_object_id(project_id, "project_id")
    validate_object_id(page_id, "page_id")
    now = _utc_now()
    doc = _mappings(db).find_one_and_update(
        {"project_id": project_id, "page_id": page_id},
        {
            "$setOnInsert": {"created_at": now},
            "$set": {
                "project_id": project_id,
                "page_id": page_id,
                "url": mapping.get("url", ""),
                "cms_type": mapping.get("cms_type", "wordpress"),
                "cms_resource_type": mapping.get("cms_resource_type", "page"),
                "cms_resource_id": mapping.get("cms_resource_id", ""),
                "cms_resource_slug": mapping.get("cms_resource_slug", ""),
                "cms_title": mapping.get("cms_title", ""),
                "cms_updated_at": mapping.get("cms_updated_at"),
                "cms_offer": mapping.get("cms_offer") if isinstance(mapping.get("cms_offer"), dict) else {},
                "cms_excerpt": mapping.get("cms_excerpt", ""),
                "cms_media": [item for item in mapping.get("cms_media") or [] if isinstance(item, dict)],
                "sync_status": sync_status,
                "updated_at": now,
            },
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return _with_id(doc) or {}


def list_cms_mappings(
    *,
    project_id: str,
    limit: int = 20,
    offset: int = 0,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    query = {"project_id": project_id}
    total = _mappings(db).count_documents(query)
    rows = list(_mappings(db).find(query).sort("updated_at", DESCENDING).skip(offset).limit(limit))
    items: list[dict[str, Any]] = []
    for row in rows:
        normalized = with_id(row)
        if normalized is not None:
            items.append(normalized)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_cms_mapping_by_page(
    *,
    project_id: str,
    page_id: str,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(project_id, "project_id")
    validate_object_id(page_id, "page_id")
    return _with_id(_mappings(db).find_one({"project_id": project_id, "page_id": page_id}))

