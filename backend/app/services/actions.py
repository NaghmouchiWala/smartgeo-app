from __future__ import annotations
from datetime import datetime
from typing import Optional, Any
import hashlib
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import DESCENDING
from app.services.mongo import get_db
from app.services.utils import stable_json, updated_at_sort_key, utc_now, validate_object_id, with_id


COLLECTION = "actions"

STATUS_PROPOSED = "PROPOSED"
STATUS_APPROVED = "APPROVED"
STATUS_REJECTED = "REJECTED"
STATUS_APPLIED = "APPLIED"

FINAL_STATUSES = {STATUS_APPROVED, STATUS_APPLIED}
ALLOWED_SEVERITIES = {"LOW", "MEDIUM", "HIGH"}
ALLOWED_EASES = {"EASY", "MEDIUM", "HARD"}
_utc_now = utc_now
_stable_json = stable_json


def _col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[COLLECTION]


def _database(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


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
    raw = stable_json(base).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _get_source_rule_value(action: dict[str, Any], key: str) -> str | None:
    source_rule = action.get("source_rule")
    if not isinstance(source_rule, dict):
        return None
    value = source_rule.get(key)
    if not isinstance(value, str):
        return None
    normalized = value.strip().upper()
    return normalized or None


def upsert_action_proposals(
    page_id: str,
    url: str,
    actions: list[dict[str, Any]],
    project_id: str,
    source_audit_history_id: Optional[str] = None,
    db: Optional[Database] = None,
) -> list[str]:
    """
    Upsert actions as "latest proposal" per (page_id, type).
    - If action is already APPROVED/APPLIED -> keep it (do not overwrite).
    - If REJECTED -> allow re-propose (set back to PROPOSED).
    
    Args:
        project_id: Required - links actions to a project for multi-tenant isolation
        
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

        # Current behavior: 1 action per (project_id, page_id, type) for multi-tenant isolation
        existing = col.find_one({"project_id": project_id, "page_id": page_id, "type": a_type})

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
            "project_id": project_id,  # Multi-tenant isolation
            "type": a_type,
            "target": target,
            "payload": payload,
            "fingerprint": fingerprint,
            "rationale": a.get("rationale"),
            "source": a.get("source"),
            "source_rule": a.get("source_rule"),
            "geo_score_context": a.get("geo_score_context"),
            "debug_context": a.get("debug_context"),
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
    oid = validate_object_id(action_id, "action_id")
    return with_id(_col(db).find_one({"_id": oid}))


def count_actions(
    project_id: str,
    status: Optional[str] = None,
    db: Optional[Database] = None,
) -> int:
    """Count actions for a project, optionally filtered by status."""
    q: dict[str, Any] = {"project_id": project_id}
    if status:
        q["status"] = status
    return _col(db).count_documents(q)


def count_actions_by_status(
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, int]:
    """Return {status: count} for all statuses in a project."""
    pipeline = [
        {"$match": {"project_id": project_id}},
        {"$group": {"_id": "$status", "count": {"$sum": 1}}},
    ]
    result = {STATUS_PROPOSED: 0, STATUS_APPROVED: 0, STATUS_REJECTED: 0, STATUS_APPLIED: 0}
    for doc in _col(db).aggregate(pipeline):
        if doc["_id"] in result:
            result[doc["_id"]] = doc["count"]
    result["ALL"] = sum(result.values())
    return result


def count_actions_by_type(
    project_id: str,
    status: Optional[str] = None,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    """Return [{type, count}] grouped by action type."""
    q: dict[str, Any] = {"project_id": project_id}
    if status:
        q["status"] = status
    pipeline = [
        {"$match": q},
        {"$group": {"_id": "$type", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
    ]
    return [{"type": doc["_id"], "count": doc["count"]} for doc in _col(db).aggregate(pipeline)]


def list_actions(
    project_id: str,
    status: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
    db: Optional[Database] = None,
) -> list[dict]:
    """
    List actions for a specific project.
    
    Args:
        project_id: Required - filter by project for multi-tenant isolation
    """
    q: dict[str, Any] = {"project_id": project_id}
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
        normalized = with_id(doc)
        if normalized is not None:
            items.append(normalized)
    return items

def approve_action(action_id: str, db: Optional[Database] = None) -> dict | None:
    oid = validate_object_id(action_id, "action_id")

    doc = _col(db).find_one({"_id": oid})
    if doc is None:
        return None

    # Guard: only PROPOSED or REJECTED actions can be approved.
    # APPLIED actions must not be re-approved (would allow re-execution).
    if doc.get("status") not in {STATUS_PROPOSED, STATUS_REJECTED}:
        return with_id(doc)

    now = _utc_now()
    _col(db).update_one(
        {"_id": oid},
        {
            "$set": {"status": STATUS_APPROVED, "approved_at": now, "updated_at": now},
            "$unset": {"rejected_at": "", "rejection_reason": ""},
        },
    )
    return get_action(action_id, db=db)




def reject_action(action_id: str, reason: Optional[str] = None, db: Optional[Database] = None) -> dict | None:
    oid = validate_object_id(action_id, "action_id")

    doc = _col(db).find_one({"_id": oid})
    if doc is None:
        return None

    # Guard: only PROPOSED or APPROVED actions can be rejected.
    # APPLIED actions must be rolled back first, not rejected.
    if doc.get("status") not in {STATUS_PROPOSED, STATUS_APPROVED}:
        return with_id(doc)

    now = _utc_now()
    set_fields: dict[str, Any] = {"status": STATUS_REJECTED, "rejected_at": now, "updated_at": now}
    unset_fields: dict[str, str] = {"approved_at": ""}
    if reason:
        set_fields["rejection_reason"] = reason
    else:
        unset_fields["rejection_reason"] = ""

    _col(db).update_one({"_id": oid}, {"$set": set_fields, "$unset": unset_fields})
    return get_action(action_id, db=db)


def batch_approve_actions(
    action_ids: list[str],
    project_id: str,
    db: Optional[Database] = None,
) -> dict:
    """Approve multiple actions at once. Returns counts of updated and skipped."""

    now = _utc_now()
    total_requested = len(action_ids)
    oids: list[Any] = []
    seen: set[Any] = set()
    for aid in action_ids:
        try:
            oid = validate_object_id(aid, "action_id")
        except Exception:
            continue
        if oid in seen:
            continue
        seen.add(oid)
        oids.append(oid)

    if not oids:
        return {"updated": 0, "skipped": total_requested, "total": total_requested}

    # Only update actions that belong to the project and are in PROPOSED status
    result = _col(db).update_many(
        {
            "_id": {"$in": oids},
            "project_id": project_id,
            "status": STATUS_PROPOSED,
        },
        {"$set": {"status": STATUS_APPROVED, "approved_at": now, "updated_at": now}},
    )
    updated = result.modified_count
    return {"updated": updated, "skipped": total_requested - updated, "total": total_requested}


def batch_reject_actions(
    action_ids: list[str],
    project_id: str,
    reason: Optional[str] = None,
    db: Optional[Database] = None,
) -> dict:
    """Reject multiple actions at once. Returns counts of updated and skipped."""

    now = _utc_now()
    total_requested = len(action_ids)
    oids: list[Any] = []
    seen: set[Any] = set()
    for aid in action_ids:
        try:
            oid = validate_object_id(aid, "action_id")
        except Exception:
            continue
        if oid in seen:
            continue
        seen.add(oid)
        oids.append(oid)

    if not oids:
        return {"updated": 0, "skipped": total_requested, "total": total_requested}

    set_fields: dict[str, Any] = {"status": STATUS_REJECTED, "rejected_at": now, "updated_at": now}
    if reason:
        set_fields["rejection_reason"] = reason

    result = _col(db).update_many(
        {
            "_id": {"$in": oids},
            "project_id": project_id,
            "status": STATUS_PROPOSED,
        },
        {"$set": set_fields},
    )
    updated = result.modified_count
    return {"updated": updated, "skipped": total_requested - updated, "total": total_requested}


def list_actions_with_priority(
    project_id: str,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    db: Optional[Database] = None,
) -> list[dict]:
    """
    List actions enriched with priority score from GSC metrics.
    Returns actions sorted by priority_score DESC (highest first).
    
    Actions without GSC metrics get a default low score.
    
    Performance: Uses bulk fetch ($in) for GSC metrics to avoid N+1 queries.
    
    Args:
        project_id: Required - filter by project for multi-tenant isolation
        status: Filter by status (default: PROPOSED)
    """
    from app.services.gsc import get_gsc_metrics_bulk
    from app.services.priority_scorer import calculate_priority_score_v2
    
    # 1) Get actions (default to PROPOSED if no status filter)
    q: dict[str, Any] = {"project_id": project_id, "status": status or STATUS_PROPOSED}
    
    # Fetch more than (limit + offset) to allow for sorting before pagination
    fetch_limit = (limit + offset) * 2
    # Sort by updated_at DESC to leverage compound index (project_id, status, updated_at)
    cursor = _col(db).find(q).sort("updated_at", DESCENDING).limit(fetch_limit)
    
    actions: list[dict] = []
    page_ids: list[str] = []
    seen_page_ids: set[str] = set()  # O(1) lookup for dedup
    
    for doc in cursor:
        normalized = with_id(doc)
        if normalized is None:
            continue
        actions.append(normalized)
        page_id = doc.get("page_id")
        if page_id and page_id not in seen_page_ids:
            seen_page_ids.add(page_id)
            page_ids.append(page_id)
    
    # 2) Bulk fetch mapping + GSC metrics for all page_ids (avoids N+1)
    gsc_metrics_map = get_gsc_metrics_bulk(page_ids, project_id=project_id, db=db) if page_ids else {}
    database = _database(db)
    cms_resource_type_map: dict[str, str] = {}
    if page_ids:
        for row in database["cms_page_mappings"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "cms_resource_type": 1},
        ):
            page_id = str(row.get("page_id") or "")
            if page_id:
                cms_resource_type_map[page_id] = str(row.get("cms_resource_type") or "")

    # Parallel bulk fetch for GEO and NLP signals (independent queries).
    # Uses ThreadPoolExecutor to overlap MongoDB I/O wait.
    def _fetch_geo() -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for item in database["geo_signals_latest"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {
                "page_id": 1,
                "geo_total_score": 1,
                "answer_first_score": 1,
                "citation_readiness_score": 1,
                "entity_coverage_score": 1,
                "freshness_score": 1,
                "structure_score": 1,
            },
        ):
            pid = item.get("page_id")
            if pid:
                result[str(pid)] = item
        return result

    def _fetch_nlp() -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for item in database["nlp_signals_latest"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "intent": 1},
        ):
            pid = item.get("page_id")
            if pid:
                result[str(pid)] = item
        return result

    if page_ids:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            geo_future = pool.submit(_fetch_geo)
            nlp_future = pool.submit(_fetch_nlp)
            geo_signals_map = geo_future.result()
            nlp_signals_map = nlp_future.result()
    else:
        geo_signals_map: dict[str, dict[str, Any]] = {}
        nlp_signals_map: dict[str, dict[str, Any]] = {}
    
    # 3) Compute priority score for each action
    for doc in actions:
        page_id = doc.get("page_id")
        gsc_metrics = gsc_metrics_map.get(page_id) if page_id else None
        
        geo_signals = geo_signals_map.get(str(page_id)) if page_id else None
        nlp_signals = nlp_signals_map.get(str(page_id)) if page_id else None
        score_result = calculate_priority_score_v2(
            action=doc,
            gsc_metrics=gsc_metrics,
            geo_signals=geo_signals,
            nlp_signals=nlp_signals,
        )

        doc["priority_score"] = score_result["score"]
        doc["priority_raw"] = score_result["raw_score"]
        doc["priority_components"] = score_result.get("components")
        doc["gsc_metrics"] = {
            "clicks": gsc_metrics.get("clicks") if gsc_metrics else None,
            "impressions": gsc_metrics.get("impressions") if gsc_metrics else None,
            "position": gsc_metrics.get("position") if gsc_metrics else None,
        }
        doc["cms_resource_type"] = cms_resource_type_map.get(str(page_id), "")
    
    # 4) Sort by priority_score DESC, then updated_at DESC (tie-breaker for stable ordering)
    actions.sort(
        key=lambda x: (
            x.get("priority_score", 0),
            updated_at_sort_key(x.get("updated_at")),
        ),
        reverse=True,
    )

    return actions[offset : offset + limit]


def build_prioritized_actions_payload(
    *,
    project_id: str,
    status: str | None = None,
    limit: int = 20,
    offset: int = 0,
    include_status_counts: bool = False,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    if status == "ALL":
        per_status_limit = max(limit + offset, 1000)
        all_items: list[dict[str, Any]] = []
        for allowed_status in (STATUS_PROPOSED, STATUS_APPROVED, STATUS_REJECTED, STATUS_APPLIED):
            all_items.extend(
                list_actions_with_priority(
                    status=allowed_status,
                    project_id=project_id,
                    limit=per_status_limit,
                    offset=0,
                    db=db,
                )
            )
        all_items.sort(
            key=lambda item: (
                float(item.get("priority_score", 0)),
                updated_at_sort_key(item.get("updated_at")),
            ),
            reverse=True,
        )
        items = all_items[offset : offset + limit]
        total = count_actions(project_id, db=db)
    else:
        items = list_actions_with_priority(
            status=status,
            project_id=project_id,
            limit=limit,
            offset=offset,
            db=db,
        )
        total = count_actions(project_id, status=status or STATUS_PROPOSED, db=db)

    payload: dict[str, Any] = {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "status": status or STATUS_PROPOSED,
        "project_id": project_id,
        "sorted_by": "priority_score",
    }
    if include_status_counts:
        payload["status_counts"] = count_actions_by_status(project_id, db=db)
    return payload


def _infer_severity_from_action(action: dict) -> str:
    """
    Infer severity for priority scoring.

    Prefer audit metadata when available: source_rule.severity.
    Fallback to action.type heuristic for backward compatibility.
    """
    source_severity = _get_source_rule_value(action, "severity")
    if source_severity in ALLOWED_SEVERITIES:
        return source_severity

    action_type = action.get("type", "")
    
    # HIGH: critical for rankings and CTR
    high_severity_types = {"UPDATE_TITLE", "ADD_H1", "SET_CANONICAL"}
    # MEDIUM: important but less direct impact
    medium_severity_types = {"UPDATE_META_DESCRIPTION", "SET_HTML_LANG"}
    
    if action_type in high_severity_types:
        return "HIGH"
    if action_type in medium_severity_types:
        return "MEDIUM"
    return "LOW"


def _infer_ease_from_action(action: dict) -> str:
    """
    Infer ease of fix for priority scoring.

    Prefer audit metadata when available: source_rule.ease_of_fix.
    Fallback to action.type heuristic for backward compatibility.
    """
    source_ease = _get_source_rule_value(action, "ease_of_fix")
    if source_ease in ALLOWED_EASES:
        return source_ease

    action_type = action.get("type", "")
    
    # EASY: simple text or meta changes
    easy_types = {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION", "SET_CANONICAL", "SET_HTML_LANG"}
    
    return "EASY" if action_type in easy_types else "MEDIUM"
