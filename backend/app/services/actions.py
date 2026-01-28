from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional, Any
import hashlib
import json

from bson import ObjectId
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import DESCENDING

from app.services.mongo import get_db
from app.services.utils import validate_object_id


COLLECTION = "actions"

STATUS_PROPOSED = "PROPOSED"
STATUS_APPROVED = "APPROVED"
STATUS_REJECTED = "REJECTED"
STATUS_APPLIED = "APPLIED"

FINAL_STATUSES = {STATUS_APPROVED, STATUS_APPLIED}


def _col(db: Optional[Database] = None) -> Collection:
    database = db or get_db()
    return database[COLLECTION]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _stable_json(obj: Any) -> str:
    """
    JSON string with stable key ordering (for hashing).
    Fallback to str() for non-serializable values.
    """
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))


def _compute_fingerprint(action_type: str, target: dict[str, Any], payload: dict[str, Any]) -> str:
    """
    Deterministic fingerprint for a proposal content.
    This does NOT affect current uniqueness logic (still (page_id, type)),
    but is stored for future-proofing (multi-actions per type).
    """
    base = {
        "type": action_type,
        "target": target or {},
        "payload": payload or {},
    }
    raw = _stable_json(base).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def upsert_action_proposals(
    page_id: str,
    url: str,
    actions: list[dict[str, Any]],
    source_audit_history_id: Optional[str] = None,
    db: Optional[Database] = None,
) -> list[str]:
    """
    Upsert actions as "latest proposal" per (page_id, type).
    - If action is already APPROVED/APPLIED -> keep it (do not overwrite).
    - If REJECTED -> allow re-propose (set back to PROPOSED).
    Returns list of action document ids (as strings).
    """
    validate_object_id(page_id, "page_id")

    col = _col(db)
    now = _utc_now()
    ids: list[str] = []

    for a in actions:
        a_type = a.get("type")
        if not a_type:
            continue

        target = a.get("target") or {"page_id": page_id, "url": url}
        payload = a.get("payload") or {}
        fingerprint = _compute_fingerprint(a_type, target, payload)

        # Current behavior: 1 action per (page_id, type)
        existing = col.find_one({"page_id": page_id, "type": a_type})

        if existing and existing.get("status") in FINAL_STATUSES:
            # Keep approved/applied actions untouched
            ids.append(str(existing["_id"]))
            continue

        # ✅ Skip DB write if same proposal already exists and is still PROPOSED
        if existing and existing.get("status") == STATUS_PROPOSED:
            existing_fp = existing.get("fingerprint")
            if existing_fp == fingerprint:
                # Same content, keep timestamps untouched
                ids.append(str(existing["_id"]))
                continue



        doc = {
            "page_id": page_id,
            "url": url,
            "type": a_type,
            "target": target,
            "payload": payload,
            "fingerprint": fingerprint,
            "rationale": a.get("rationale"),
            "status": STATUS_PROPOSED,
            "source_audit_history_id": source_audit_history_id,
            "updated_at": now,
        }

        if existing is None:
            doc["created_at"] = now
            res = col.insert_one(doc)
            ids.append(str(res.inserted_id))
        else:
            # If it was REJECTED or PROPOSED, refresh proposal and set PROPOSED
            col.update_one(
                {"_id": existing["_id"]},
                {
                    "$set": doc,
                    "$unset": {
                        "rejected_at": "",
                        "rejection_reason": "",
                        "approved_at": "",
                        "applied_at": "",
                    },
                },
            )
            ids.append(str(existing["_id"]))

    return ids


def get_action(action_id: str, db: Optional[Database] = None) -> dict | None:
    try:
        oid = ObjectId(action_id)
    except (InvalidId, TypeError):
        raise ValueError("Invalid action id")

    doc = _col(db).find_one({"_id": oid})
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def list_actions(
    status: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
    db: Optional[Database] = None,
) -> list[dict]:
    q: dict[str, Any] = {}
    if status:
        q["status"] = status

    cursor = (
        _col(db)
        .find(q)
        .sort("updated_at", DESCENDING)
        .skip(offset)
        .limit(limit)
    )

    items: list[dict] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        items.append(doc)
    return items


def approve_action(action_id: str, db: Optional[Database] = None) -> dict | None:
    doc = get_action(action_id, db=db)
    if doc is None:
        return None

    now = _utc_now()
    _col(db).update_one(
        {"_id": ObjectId(action_id)},
        {"$set": {"status": STATUS_APPROVED, "approved_at": now, "updated_at": now}},
    )
    return get_action(action_id, db=db)


def reject_action(action_id: str, reason: Optional[str] = None, db: Optional[Database] = None) -> dict | None:
    doc = get_action(action_id, db=db)
    if doc is None:
        return None

    now = _utc_now()
    set_fields: dict[str, Any] = {"status": STATUS_REJECTED, "rejected_at": now, "updated_at": now}
    if reason:
        set_fields["rejection_reason"] = reason

    _col(db).update_one({"_id": ObjectId(action_id)}, {"$set": set_fields})
    return get_action(action_id, db=db)
