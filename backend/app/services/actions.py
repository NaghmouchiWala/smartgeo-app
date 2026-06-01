from __future__ import annotations
from datetime import datetime
from time import perf_counter
from typing import Optional, Any
import copy
import hashlib
import re
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import ASCENDING, DESCENDING
from app.services.mongo import get_db
from app.services.audit_engine import ENGINE_VERSION
from app.services.action_quality import mark_action_needs_reaudit
from app.services.business_context import ACTION_CRAWL_ACCESS_BLOCKER, enrich_action_with_business_context
from app.services.cms_connections import get_cms_connection
from app.services.cms_write_policy import resolve_action_write_policy
from app.services.confidence_engine import (
    compute_confidence_level,
    record_approval,
    record_rejection,
)
from app.services.recommendation_readiness import (
    READINESS_ALL,
    READINESS_NEEDS_APPROVAL,
    classify_recommendation_readiness,
    normalize_readiness_filter,
    readiness_matches,
)
from app.services.template_detection import build_template_group_key, detect_template_fingerprint
from app.services.utils import stable_json, updated_at_sort_key, utc_now, validate_object_id, with_id, get_logger


COLLECTION = "actions"
logger = get_logger(__name__)

STATUS_PROPOSED = "PROPOSED"
STATUS_APPROVED = "APPROVED"
STATUS_REJECTED = "REJECTED"
STATUS_APPLIED = "APPLIED"
SCAN_SCOPE_LATEST_COMPLETED = "latest_completed"
SCAN_SCOPE_ALL_CURRENT = "all_current"

FINAL_STATUSES = {STATUS_APPROVED, STATUS_APPLIED}
ALLOWED_SEVERITIES = {"LOW", "MEDIUM", "HIGH"}
ALLOWED_EASES = {"EASY", "MEDIUM", "HARD"}
PRIORITIZED_SORT_FIELDS = {"priority_score", "business_value_score", "updated_at", "clicks"}
PRIORITIZED_SORT_DIRECTIONS = {"asc", "desc"}
PRIORITIZED_SCAN_SCOPES = {SCAN_SCOPE_LATEST_COMPLETED, SCAN_SCOPE_ALL_CURRENT}
_LATEST_COMPLETED_EXCLUDED_SOURCES = {"post_apply_recrawl"}
_PRIORITY_SCORE_WINDOW_MULTIPLIER = 4
_PRIORITY_SCORE_WINDOW_MIN = 200
_PRIORITY_SCORE_WINDOW_MAX = 1000
_READINESS_FILTER_WINDOW_MAX = 2500
_COMMERCE_URL_RE = r"/(?:produit|product|products|categorie-produit|category|categories|collection|collections|shop)(?:/|$)"
_TECHNICAL_FOUNDATION_ACTIONS = ["SET_HTML_LANG", "SET_VIEWPORT", "SET_CANONICAL", "ADD_H1"]
_AI_READINESS_ACTIONS = [
    "ADD_TLDR_SUMMARY",
    "ADD_CITATION_SOURCES",
    "ADD_STATISTICS",
    "ADD_AUTHOR_EXPERTISE",
    "UPDATE_CONTENT_FRESHNESS",
    "ADD_TABLE_OF_CONTENTS",
    "ADD_DEFINITION_LIST",
    "IMPROVE_ENTITY_COVERAGE",
    "ADD_ENTITY_DEFINITIONS",
]


def _with_current_display_summaries(action: dict[str, Any]) -> dict[str, Any]:
    """Return a copy with volatile display summaries aligned to the current payload."""
    action_type = str(action.get("type") or "")
    if action_type not in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"}:
        return action
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    proposed = str(payload.get("proposed") or "").strip()
    if not proposed:
        return action

    existing_summary = str(action.get("value_summary") or "").strip()
    if "Proposed length:" in existing_summary:
        base_summary = existing_summary.split("Proposed length:", 1)[0].strip()
    else:
        base_summary = "Improve the meta description so search snippets are clearer and more compelling."
    if not base_summary:
        base_summary = "Improve the meta description so search snippets are clearer and more compelling."

    current = str(payload.get("current") or "").strip()
    if current:
        value_summary = f"{base_summary} Proposed length: {len(proposed)} chars ({len(proposed) - len(current):+d} vs current)."
    else:
        value_summary = f"{base_summary} Proposed length: {len(proposed)} chars."

    if value_summary == existing_summary:
        return action
    updated = dict(action)
    updated["value_summary"] = value_summary
    return updated

_TEMPLATE_GENERIC_SEGMENTS = {
    "categorie",
    "categorie-produit",
    "categories",
    "category",
    "collection",
    "collections",
    "product",
    "products",
    "produit",
    "produits",
    "shop",
    "store",
    "boutique",
    # Locale codes
    "fr",
    "en",
    "ar",
    "de",
    "es",
    "it",
    "pt",
    "nl",
    # CMS boilerplate path segments
    "accueil",
    "home",
    "index",
    "page",
    "pages",
    "blog",
    "post",
    "posts",
    "article",
    "articles",
    "catalogue",
    "catalog",
    "www",
}
_TEMPLATE_TYPE_LABELS = {
    "article": "Article pages",
    "category": "Category pages",
    "guide": "Guide pages",
    "landing": "Landing pages",
    "other": "Similar pages",
    "product": "Product pages",
    "support": "Support pages",
    "utility": "Utility pages",
}
_utc_now = utc_now
_stable_json = stable_json


def _visible_action_filter() -> dict[str, Any]:
    return {
        "$or": [
            {"quality_gate.visible": {"$ne": False}},
            {"quality_gate": {"$exists": False}},
        ]
    }


def _merge_and_filter_visible(query: dict[str, Any]) -> dict[str, Any]:
    visible_filter = _visible_action_filter()
    if "$and" in query:
        query["$and"].append(visible_filter)
    else:
        query["$and"] = [visible_filter]
    return query


def _manual_only_action_filter() -> dict[str, Any]:
    return {
        "$and": [
            {"automation_level": {"$ne": "manual_only"}},
            {"business_context.action_plan.automation_level": {"$ne": "manual_only"}},
            {"payload.manual_only": {"$ne": True}},
        ]
    }


def _is_manual_only_action(action: dict[str, Any]) -> bool:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    business = action.get("business_context") if isinstance(action.get("business_context"), dict) else {}
    action_plan = business.get("action_plan") if isinstance(business.get("action_plan"), dict) else {}
    return (
        action.get("automation_level") == "manual_only"
        or action_plan.get("automation_level") == "manual_only"
        or payload.get("manual_only") is True
    )


def _merge_and_filter_reviewable(query: dict[str, Any]) -> dict[str, Any]:
    manual_filter = _manual_only_action_filter()
    if "$and" in query:
        query["$and"].append(manual_filter)
    else:
        query["$and"] = [manual_filter]
    return query


def _preserve_stored_business_baseline(
    *,
    stored_context: Any,
    refreshed_context: Any,
) -> dict[str, Any] | None:
    if not isinstance(refreshed_context, dict):
        return None
    merged = dict(refreshed_context)
    if isinstance(stored_context, dict) and isinstance(stored_context.get("baseline"), dict):
        identity_keys = ("category", "outcome", "grouping_scope", "business_fingerprint")
        has_stored_identity = any(stored_context.get(key) is not None for key in identity_keys)
        if has_stored_identity:
            same_identity = all(
                stored_context.get(key) == refreshed_context.get(key)
                for key in identity_keys
                if stored_context.get(key) is not None or refreshed_context.get(key) is not None
            )
            if not same_identity:
                return merged
        merged["baseline"] = stored_context["baseline"]
    return merged


def _col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[COLLECTION]


def _database(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def suppress_source_job_content_actions_for_crawl_blocker(
    *,
    project_id: str,
    source_job_id: str,
    db: Optional[Database] = None,
) -> int:
    """
    When a crawl is unreliable at site level, only the crawl/access diagnostic
    should remain visible. Page-level content actions from the same run would
    overstate certainty and violate the conservative recommendation contract.
    """
    if not project_id or not source_job_id:
        return 0
    now = utc_now()
    result = _col(db).update_many(
        {
            "project_id": project_id,
            "source_job_id": source_job_id,
            "type": {"$ne": ACTION_CRAWL_ACCESS_BLOCKER},
            "$or": [
                {"quality_gate.visible": {"$ne": False}},
                {"quality_gate": {"$exists": False}},
            ],
        },
        {
            "$set": {
                "quality_gate.visible": False,
                "quality_gate.suppression_reason": "sitewide_unreliable_crawl",
                "quality_gate.publish_eligible": False,
                "publish_eligible": False,
                "suppression_reason": "sitewide_unreliable_crawl",
                "updated_at": now,
            }
        },
    )
    return int(getattr(result, "modified_count", 0) or 0)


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
    source_job_id: Optional[str] = None,
    source_job_completed_at: Optional[datetime] = None,
    source_scan_kind: Optional[str] = None,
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
        incoming_engine_version = str(a.get("engine_version") or ENGINE_VERSION)
        quality_gate = a.get("quality_gate") if isinstance(a.get("quality_gate"), dict) else None
        business_context = a.get("business_context") if isinstance(a.get("business_context"), dict) else None
        context_evidence = (business_context or {}).get("evidence")
        context_quality = context_evidence.get("quality") if isinstance(context_evidence, dict) else {}
        page_type = str(a.get("page_type") or (context_quality or {}).get("page_type") or "other")
        template_fingerprint = a.get("template_fingerprint") or detect_template_fingerprint(url=url, page_type=page_type)
        template_group_key = a.get("template_group_key") or build_template_group_key(
            action={**a, "url": url, "page_type": page_type, "template_fingerprint": template_fingerprint},
            business_context=business_context,
        )

        # Current behavior: 1 action per (project_id, page_id, type) for multi-tenant isolation
        existing = col.find_one({"project_id": project_id, "page_id": page_id, "type": a_type})
        provenance_updates = {
            "source_audit_history_id": source_audit_history_id,
            "source_job_id": source_job_id,
            "source_job_completed_at": source_job_completed_at,
            "source_scan_kind": source_scan_kind,
        }

        if existing and existing.get("status") in FINAL_STATUSES:
            update_fields: dict[str, Any] = {"updated_at": now}
            if mark_action_needs_reaudit(existing, current_engine_version=incoming_engine_version):
                update_fields["needs_reaudit"] = True
            existing_source_job_id = str(existing.get("source_job_id") or "").strip() or None
            if source_job_id and existing_source_job_id != source_job_id:
                update_fields["superseded_by_job_id"] = source_job_id
                update_fields["superseded_at"] = now
            if source_job_completed_at is not None:
                update_fields["source_job_completed_at"] = source_job_completed_at
            if update_fields:
                col.update_one(
                    {"_id": existing["_id"]},
                    {"$set": update_fields},
                )
            # Keep approved/applied actions untouched
            ids.append(str(existing["_id"]))
            continue

        # ✅ Skip DB write if same proposal already exists and is still PROPOSED
        if existing and existing.get("status") == STATUS_PROPOSED:
            existing_fp = existing.get("fingerprint")
            if existing_fp == fingerprint and str(existing.get("engine_version") or "") == incoming_engine_version:
                col.update_one(
                    {"_id": existing["_id"]},
                    {
                        "$set": {
                            **provenance_updates,
                            "updated_at": now,
                            "needs_reaudit": False,
                            "quality_gate": quality_gate,
                            "business_context": business_context,
                            "business_value_score": a.get("business_value_score"),
                            "business_fingerprint": a.get("business_fingerprint"),
                            "template_fingerprint": template_fingerprint,
                            "template_group_key": template_group_key,
                            "automation_level": a.get("automation_level"),
                            "risk_level": a.get("risk_level"),
                            "snapshot_reliable": a.get("snapshot_reliable"),
                            "page_type_reliable": a.get("page_type_reliable"),
                            "payload_safe": a.get("payload_safe"),
                            "publish_eligible": a.get("publish_eligible"),
                            "suppression_reason": a.get("suppression_reason"),
                            "llm_validated": a.get("llm_validated"),
                        },
                        "$unset": {
                            "superseded_by_job_id": "",
                            "superseded_at": "",
                        },
                    },
                )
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
            "page_type": a.get("page_type"),
            "page_type_source": a.get("page_type_source"),
            "page_type_confirmed": a.get("page_type_confirmed"),
            "problem_summary": a.get("problem_summary"),
            "value_summary": a.get("value_summary"),
            "field_modified": a.get("field_modified"),
            "recommendation_confidence": a.get("recommendation_confidence"),
            "title_change_class": a.get("title_change_class"),
            "title_strategy": a.get("title_strategy"),
            "title_value_score": a.get("title_value_score"),
            "entity_coverage_gain": a.get("entity_coverage_gain"),
            "quality_gate": quality_gate,
            "business_context": business_context,
            "business_value_score": a.get("business_value_score"),
            "business_fingerprint": a.get("business_fingerprint"),
            "template_fingerprint": template_fingerprint,
            "template_group_key": template_group_key,
            "automation_level": a.get("automation_level"),
            "risk_level": a.get("risk_level"),
            "snapshot_reliable": a.get("snapshot_reliable"),
            "page_type_reliable": a.get("page_type_reliable"),
            "payload_safe": a.get("payload_safe"),
            "publish_eligible": a.get("publish_eligible"),
            "suppression_reason": a.get("suppression_reason"),
            "llm_validated": a.get("llm_validated"),
            "engine_version": incoming_engine_version,
            "needs_reaudit": False,
            "status": STATUS_PROPOSED,
            "source_audit_history_id": source_audit_history_id,
            "source_job_id": source_job_id,
            "source_job_completed_at": source_job_completed_at,
            "source_scan_kind": source_scan_kind,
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
                        "superseded_by_job_id": "",
                        "superseded_at": "",
                    },
                },
            )
            ids.append(str(existing["_id"]))

    return ids


def get_action(action_id: str, db: Optional[Database] = None) -> dict | None:
    oid = validate_object_id(action_id, "action_id")
    action = with_id(_col(db).find_one({"_id": oid}))
    if not action:
        return None
    return _with_current_display_summaries(action)


def count_actions(
    project_id: str,
    status: Optional[str] = None,
    db: Optional[Database] = None,
) -> int:
    """Count actions for a project, optionally filtered by status."""
    q: dict[str, Any] = {"project_id": project_id}
    if status:
        q["status"] = status
    _merge_and_filter_visible(q)
    return _col(db).count_documents(q)


def count_actions_by_status(
    project_id: str,
    *,
    scan_scope: str = SCAN_SCOPE_ALL_CURRENT,
    db: Optional[Database] = None,
) -> dict[str, int]:
    """Return {status: count} for all statuses in a project."""
    scope_filter, _ = _build_scan_scope_filter(project_id=project_id, scan_scope=scan_scope, db=db)
    match_query: dict[str, Any] = {"project_id": project_id}
    match_query.update(scope_filter)
    _merge_and_filter_visible(match_query)
    pipeline = [
        {"$match": match_query},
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
    _merge_and_filter_visible(q)
    pipeline = [
        {"$match": q},
        {"$group": {"_id": "$type", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
    ]
    return [{"type": doc["_id"], "count": doc["count"]} for doc in _col(db).aggregate(pipeline)]


def count_suppressed_actions_by_reason(
    project_id: str,
    *,
    scan_scope: str = SCAN_SCOPE_ALL_CURRENT,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    scope_filter, _ = _build_scan_scope_filter(project_id=project_id, scan_scope=scan_scope, db=db)
    match_query: dict[str, Any] = {
        "project_id": project_id,
        "quality_gate.visible": False,
    }
    match_query.update(scope_filter)
    pipeline = [
        {"$match": match_query},
        {
            "$group": {
                "_id": {"$ifNull": ["$quality_gate.suppression_reason", "$suppression_reason"]},
                "count": {"$sum": 1},
            }
        },
        {"$sort": {"count": -1}},
    ]
    by_reason: dict[str, int] = {}
    total = 0
    for row in _col(db).aggregate(pipeline):
        reason = str(row.get("_id") or "unknown")
        count = int(row.get("count") or 0)
        by_reason[reason] = count
        total += count
    return {"total": total, "by_reason": by_reason}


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
    _merge_and_filter_visible(q)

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
    quality_gate = doc.get("quality_gate") if isinstance(doc.get("quality_gate"), dict) else {}
    if quality_gate.get("visible") is False or quality_gate.get("payload_safe") is False:
        return with_id(doc)
    if _is_manual_only_action(doc):
        return with_id(doc)
    project_id = str(doc.get("project_id") or "")
    enriched_doc = enrich_actions_with_write_policy(project_id=project_id, items=[with_id(doc) or doc], db=db)[0]
    if (enriched_doc.get("execution_readiness") or {}).get("bucket") != READINESS_NEEDS_APPROVAL:
        return with_id(doc)

    now = _utc_now()
    _col(db).update_one(
        {"_id": oid},
        {
            "$set": {"status": STATUS_APPROVED, "approved_at": now, "updated_at": now},
            "$unset": {"rejected_at": "", "rejection_reason": ""},
        },
    )
    try:
        connection = get_cms_connection(project_id, db=db) or {}
        record_approval(
            project_id=project_id,
            action_type=str(doc.get("type") or ""),
            template_fingerprint=str(doc.get("template_fingerprint") or ""),
            cms_type=str(connection.get("cms_type") or ""),
            db=_database(db),
        )
    except Exception:
        logger.warning("confidence approval signal failed action_id=%s", action_id, exc_info=True)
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
    try:
        connection = get_cms_connection(str(doc.get("project_id") or ""), db=db) or {}
        record_rejection(
            project_id=str(doc.get("project_id") or ""),
            action_type=str(doc.get("type") or ""),
            template_fingerprint=str(doc.get("template_fingerprint") or ""),
            cms_type=str(connection.get("cms_type") or ""),
            db=_database(db),
        )
    except Exception:
        logger.warning("confidence rejection signal failed action_id=%s", action_id, exc_info=True)
    return get_action(action_id, db=db)


def reopen_action(action_id: str, db: Optional[Database] = None) -> dict | None:
    oid = validate_object_id(action_id, "action_id")

    doc = _col(db).find_one({"_id": oid})
    if doc is None:
        return None

    if doc.get("status") not in {STATUS_APPROVED, STATUS_REJECTED}:
        return with_id(doc)

    now = _utc_now()
    _col(db).update_one(
        {"_id": oid},
        {
            "$set": {"status": STATUS_PROPOSED, "updated_at": now},
            "$unset": {"approved_at": "", "rejected_at": "", "rejection_reason": ""},
        },
    )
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
    approval_query: dict[str, Any] = {
            "_id": {"$in": oids},
            "project_id": project_id,
            "status": STATUS_PROPOSED,
    }
    _merge_and_filter_visible(approval_query)
    candidate_docs = [with_id(doc) or doc for doc in _col(db).find(approval_query)]
    enriched_candidates = enrich_actions_with_write_policy(project_id=project_id, items=candidate_docs, db=db)
    approved_signal_docs = [
        doc
        for doc in enriched_candidates
        if (doc.get("execution_readiness") or {}).get("bucket") == READINESS_NEEDS_APPROVAL
    ]
    approvable_oids = [validate_object_id(str(doc.get("id") or doc.get("_id") or ""), "action_id") for doc in approved_signal_docs]
    if not approvable_oids:
        return {"updated": 0, "skipped": total_requested, "total": total_requested}
    result = _col(db).update_many(
        {"_id": {"$in": approvable_oids}, "project_id": project_id, "status": STATUS_PROPOSED},
        {"$set": {"status": STATUS_APPROVED, "approved_at": now, "updated_at": now}},
    )
    updated = result.modified_count
    if updated:
        try:
            connection = get_cms_connection(project_id, db=db) or {}
            for doc in approved_signal_docs:
                record_approval(
                    project_id=project_id,
                    action_type=str(doc.get("type") or ""),
                    template_fingerprint=str(doc.get("template_fingerprint") or ""),
                    cms_type=str(connection.get("cms_type") or ""),
                    db=_database(db),
                )
        except Exception:
            logger.warning("batch confidence approval signals failed project_id=%s", project_id, exc_info=True)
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
    search: str | None = None,
    action_type: str | None = None,
    business_outcome: str | None = None,
    template_group_key: str | None = None,
    sort_by: str = "priority_score",
    sort_dir: str = "desc",
    scan_scope: str = SCAN_SCOPE_ALL_CURRENT,
    readiness: str | None = None,
    db: Optional[Database] = None,
) -> tuple[list[dict], int, dict[str, Any]]:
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

    normalized_sort_by = sort_by if sort_by in PRIORITIZED_SORT_FIELDS else "priority_score"
    normalized_sort_dir = sort_dir if sort_dir in PRIORITIZED_SORT_DIRECTIONS else "desc"
    normalized_scan_scope = scan_scope if scan_scope in PRIORITIZED_SCAN_SCOPES else SCAN_SCOPE_ALL_CURRENT
    normalized_readiness = normalize_readiness_filter(readiness)
    logged_status = status if status is not None else "ALL"
    q, latest_completed_job = _build_prioritized_query(
        project_id=project_id,
        status=status,
        search=search,
        action_type=action_type,
        business_outcome=business_outcome,
        template_group_key=template_group_key,
        scan_scope=normalized_scan_scope,
        db=db,
    )
    total = _col(db).count_documents(q)

    db_started = perf_counter()
    seeded_gsc_metrics_map: dict[str, dict[str, Any]] = {}
    fetch_offset = 0 if normalized_readiness else offset
    fetch_limit = min(_READINESS_FILTER_WINDOW_MAX, max(limit, total)) if normalized_readiness else limit

    if normalized_sort_by == "updated_at":
        mongo_direction = DESCENDING if normalized_sort_dir == "desc" else 1
        cursor = _col(db).find(q).sort("updated_at", mongo_direction).skip(fetch_offset).limit(fetch_limit)
        actions = [normalized for doc in cursor if (normalized := with_id(doc)) is not None]
    elif normalized_sort_by == "clicks":
        mongo_direction = -1 if normalized_sort_dir == "desc" else 1
        pipeline = [
            {"$match": q},
            {
                "$lookup": {
                    "from": "gsc_metrics_latest",
                    "let": {"page_id": "$page_id", "project_id": "$project_id"},
                    "pipeline": [
                        {
                            "$match": {
                                "$expr": {
                                    "$and": [
                                        {"$eq": ["$page_id", "$$page_id"]},
                                        {"$eq": ["$project_id", "$$project_id"]},
                                    ]
                                }
                            }
                        },
                        {"$project": {"_id": 0, "clicks": 1, "impressions": 1, "position": 1}},
                    ],
                    "as": "_gsc_latest",
                }
            },
            {
                "$addFields": {
                    "_sort_clicks": {"$ifNull": [{"$first": "$_gsc_latest.clicks"}, 0]},
                }
            },
            {"$sort": {"_sort_clicks": mongo_direction, "updated_at": DESCENDING}},
            {"$skip": fetch_offset},
            {"$limit": fetch_limit},
        ]
        actions = []
        for doc in _col(db).aggregate(pipeline):
            normalized = with_id(doc)
            if normalized is None:
                continue
            page_id = str(normalized.get("page_id") or "")
            gsc_latest = doc.get("_gsc_latest")
            if page_id and isinstance(gsc_latest, list) and gsc_latest:
                seeded_gsc_metrics_map[page_id] = dict(gsc_latest[0])
            normalized.pop("_gsc_latest", None)
            normalized.pop("_sort_clicks", None)
            actions.append(normalized)
    else:
        actions = _load_priority_score_candidates(
            q=q,
            limit=fetch_limit if normalized_readiness else limit,
            offset=0 if normalized_readiness else offset,
            sort_dir=normalized_sort_dir,
            total=total,
            db=db,
        )
    db_fetch_ms = round((perf_counter() - db_started) * 1000, 2)

    enrich_started = perf_counter()
    connection = get_cms_connection(project_id, db=db) or {}
    cms_type = str(connection.get("cms_type") or "")
    database = _database(db)
    page_ids: list[str] = []
    seen_page_ids: set[str] = set()
    for action in actions:
        page_id = str(action.get("page_id") or "")
        if page_id and page_id not in seen_page_ids:
            seen_page_ids.add(page_id)
            page_ids.append(page_id)

    gsc_metrics_map = dict(seeded_gsc_metrics_map)
    missing_page_ids = [page_id for page_id in page_ids if page_id not in gsc_metrics_map]
    if missing_page_ids:
        gsc_metrics_map.update(get_gsc_metrics_bulk(missing_page_ids, project_id=project_id, db=db))
    try:
        gsc_connection = database["google_connections"].find_one(
            {"project_id": project_id},
            {"_id": 0, "status": 1, "gsc_property_url": 1, "last_sync_at": 1, "sync_error": 1, "sync_in_progress": 1},
        ) or {}
    except Exception:
        gsc_connection = {}
    gsc_status = str(gsc_connection.get("status") or "")
    gsc_connected = bool(gsc_connection.get("gsc_property_url")) and gsc_status not in {
        "NOT_CONNECTED",
        "REVOKED",
        "EXPIRED",
    }
    gsc_synced = gsc_connected and bool(gsc_connection.get("last_sync_at"))

    features_map: dict[str, dict[str, Any]] = {}
    if page_ids:
        for row in database["page_features"].find({"project_id": project_id, "page_id": {"$in": page_ids}}):
            page_id = str(row.get("page_id") or "")
            if page_id:
                features_map[page_id] = row

    cms_resource_type_map: dict[str, str] = {}
    if page_ids:
        for row in database["cms_page_mappings"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "cms_resource_type": 1},
        ):
            page_id = str(row.get("page_id") or "")
            if page_id:
                cms_resource_type_map[page_id] = str(row.get("cms_resource_type") or "")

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
        geo_signals_map = {}
        nlp_signals_map = {}
    enrich_ms = round((perf_counter() - enrich_started) * 1000, 2)

    score_started = perf_counter()
    for doc in actions:
        page_id = str(doc.get("page_id") or "")
        gsc_metrics = gsc_metrics_map.get(page_id) if page_id else None
        if gsc_metrics:
            search_console_status = "synced_with_data"
            search_console_message = "Search Console baseline available"
        elif not gsc_connected:
            search_console_status = "not_connected"
            search_console_message = "Search Console not connected"
        elif not gsc_synced:
            search_console_status = "connected_not_synced"
            search_console_message = "Waiting for Search Console sync"
        else:
            search_console_status = "synced_no_page_data"
            search_console_message = "No Search Console data for this page yet"
        geo_signals = geo_signals_map.get(page_id) if page_id else None
        nlp_signals = nlp_signals_map.get(page_id) if page_id else None
        features = features_map.get(page_id) if page_id else None
        doc["cms_resource_type"] = cms_resource_type_map.get(page_id, "")
        doc["write_policy"] = resolve_action_write_policy(
            action=doc,
            cms_type=cms_type,
            resource_type=doc.get("cms_resource_type") or "page",
            cms_connection=connection,
        )
        doc["needs_reaudit"] = mark_action_needs_reaudit(doc, current_engine_version=ENGINE_VERSION)
        score_result = calculate_priority_score_v2(
            action=doc,
            gsc_metrics=gsc_metrics,
            geo_signals=geo_signals,
            nlp_signals=nlp_signals,
        )
        doc["priority_score"] = score_result["score"]
        doc["priority_raw"] = score_result["raw_score"]
        doc["priority_components"] = score_result.get("components")
        enriched_doc = enrich_action_with_business_context(
            action=doc,
            project_id=project_id,
            features=features,
            gsc_metrics=gsc_metrics,
            search_console_status=search_console_status,
            geo_signals=geo_signals,
            nlp_signals=nlp_signals,
            write_policy=doc.get("write_policy"),
        )
        refreshed_business_context = _preserve_stored_business_baseline(
            stored_context=doc.get("business_context"),
            refreshed_context=enriched_doc.get("business_context"),
        )
        doc.update(
            {
                "business_context": refreshed_business_context,
                "business_value_score": enriched_doc.get("business_value_score"),
                "business_fingerprint": (
                    refreshed_business_context.get("business_fingerprint")
                    if isinstance(refreshed_business_context, dict)
                    else enriched_doc.get("business_fingerprint")
                ),
                "template_fingerprint": enriched_doc.get("template_fingerprint"),
                "template_group_key": enriched_doc.get("template_group_key"),
                "automation_level": enriched_doc.get("automation_level"),
                "risk_level": enriched_doc.get("risk_level"),
            }
        )
        confidence = compute_confidence_level(
            project_id=project_id,
            action_type=str(doc.get("type") or ""),
            template_fingerprint=str(doc.get("template_fingerprint") or ""),
            cms_type=cms_type,
            has_cms=bool(connection),
            publishable=bool((doc.get("write_policy") or {}).get("safe")) and not _is_manual_only_action(doc),
            db=database,
        )
        doc["confidence_level"] = confidence.get("level")
        doc["confidence_reason"] = confidence.get("reason")
        doc["gsc_metrics"] = {
            "clicks": gsc_metrics.get("clicks") if gsc_metrics else None,
            "impressions": gsc_metrics.get("impressions") if gsc_metrics else None,
            "position": gsc_metrics.get("position") if gsc_metrics else None,
        }
        doc["search_console_status"] = search_console_status
        doc["search_console_message"] = search_console_message
        current_summary_doc = _with_current_display_summaries(doc)
        if current_summary_doc is not doc:
            doc["value_summary"] = current_summary_doc.get("value_summary")
        doc["execution_readiness"] = classify_recommendation_readiness(doc)
    scoring_ms = round((perf_counter() - score_started) * 1000, 2)

    serialize_started = perf_counter()
    if normalized_readiness:
        actions = [action for action in actions if readiness_matches(action, normalized_readiness)]
        total = len(actions)

    if normalized_sort_by in {"priority_score", "business_value_score"}:
        score_field = "business_value_score" if normalized_sort_by == "business_value_score" else "priority_score"
        actions.sort(
            key=lambda item: (
                float(item.get(score_field) or 0),
                updated_at_sort_key(item.get("updated_at")),
            ),
            reverse=normalized_sort_dir == "desc",
        )
        paged_actions = actions[offset : offset + limit]
    elif normalized_readiness:
        paged_actions = actions[offset : offset + limit]
    else:
        paged_actions = actions
    serialize_ms = round((perf_counter() - serialize_started) * 1000, 2)

    logger.info(
        "prioritized_actions project_id=%s status=%s readiness=%s scan_scope=%s sort_by=%s sort_dir=%s search=%s total=%s returned=%s timings_ms=%s",
        project_id,
        logged_status,
        normalized_readiness or READINESS_ALL,
        normalized_scan_scope,
        normalized_sort_by,
        normalized_sort_dir,
        bool(search and search.strip()),
        total,
        len(paged_actions),
        {
            "db_fetch": db_fetch_ms,
            "enrichment": enrich_ms,
            "scoring": scoring_ms,
            "serialization": serialize_ms,
        },
    )
    return paged_actions, total, {
        "scan_scope": normalized_scan_scope,
        "latest_completed_job_id": latest_completed_job.get("id") if latest_completed_job else None,
        "latest_completed_job_finished_at": latest_completed_job.get("finished_at") if latest_completed_job else None,
    }


def _bounded_priority_score_window(*, limit: int, offset: int, total: int) -> int:
    """
    Bound the candidate set that gets fully enriched and scored for priority ordering.

    We intentionally oversample the requested page window to keep enough headroom for
    high-priority items discovered from recent updates and click-heavy pages, while
    avoiding an unbounded full-scan on large projects.
    """
    requested_window = max(limit, offset + limit)
    candidate_limit = max(_PRIORITY_SCORE_WINDOW_MIN, requested_window * _PRIORITY_SCORE_WINDOW_MULTIPLIER)
    candidate_limit = min(candidate_limit, _PRIORITY_SCORE_WINDOW_MAX)
    return max(limit, min(total, candidate_limit))


def _load_priority_score_candidates(
    *,
    q: dict[str, Any],
    limit: int,
    offset: int,
    sort_dir: str,
    total: int,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    if total <= 0:
        return []

    candidate_limit = _bounded_priority_score_window(limit=limit, offset=offset, total=total)
    candidate_ids: list[Any] = []
    seen_ids: set[Any] = set()

    def _append_candidate(action_id: Any) -> None:
        if action_id in seen_ids:
            return
        seen_ids.add(action_id)
        candidate_ids.append(action_id)

    recent_cursor = (
        _col(db)
        .find(q, {"_id": 1})
        .sort("updated_at", DESCENDING if sort_dir == "desc" else ASCENDING)
        .limit(candidate_limit)
    )
    for row in recent_cursor:
        _append_candidate(row.get("_id"))

    clicks_pipeline = [
        {"$match": q},
        {
            "$lookup": {
                "from": "gsc_metrics_latest",
                "let": {"page_id": "$page_id", "project_id": "$project_id"},
                "pipeline": [
                    {
                        "$match": {
                            "$expr": {
                                "$and": [
                                    {"$eq": ["$page_id", "$$page_id"]},
                                    {"$eq": ["$project_id", "$$project_id"]},
                                ]
                            }
                        }
                    },
                    {"$project": {"_id": 0, "clicks": 1}},
                ],
                "as": "_gsc_latest",
            }
        },
        {"$addFields": {"_sort_clicks": {"$ifNull": [{"$first": "$_gsc_latest.clicks"}, 0]}}},
        {"$sort": {"_sort_clicks": DESCENDING if sort_dir == "desc" else ASCENDING, "updated_at": DESCENDING}},
        {"$limit": candidate_limit},
        {"$project": {"_id": 1}},
    ]
    for row in _col(db).aggregate(clicks_pipeline):
        _append_candidate(row.get("_id"))

    if not candidate_ids:
        return []

    docs_by_id = {
        doc["_id"]: doc
        for doc in _col(db).find({"_id": {"$in": candidate_ids}})
    }
    actions: list[dict[str, Any]] = []
    for action_id in candidate_ids:
        doc = docs_by_id.get(action_id)
        if doc is None:
            continue
        normalized = with_id(doc)
        if normalized is not None:
            actions.append(normalized)
    return actions


def _load_group_preview_items(
    *,
    query: dict[str, Any],
    project_id: str,
    limit: int,
    sort_by: str,
    sort_dir: str,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    """Load lightweight grouped previews without recomputing priority scores."""
    if limit <= 0:
        return []

    direction = DESCENDING if sort_dir == "desc" else ASCENDING
    if sort_by == "updated_at":
        sort_spec = [("updated_at", direction)]
    elif sort_by == "business_value_score":
        sort_spec = [("business_value_score", direction), ("updated_at", DESCENDING)]
    elif sort_by == "clicks":
        sort_spec = [("updated_at", DESCENDING)]
    else:
        sort_spec = [("business_value_score", direction), ("priority_score", direction), ("updated_at", DESCENDING)]

    docs = [
        normalized
        for doc in _col(db).find(query).sort(sort_spec).limit(limit)
        if (normalized := with_id(doc)) is not None
    ]
    return enrich_actions_with_write_policy(project_id=project_id, items=docs, db=db)


def build_prioritized_actions_payload(
    *,
    project_id: str,
    status: str | None = None,
    limit: int = 20,
    offset: int = 0,
    search: str | None = None,
    action_type: str | None = None,
    business_outcome: str | None = None,
    sort_by: str = "priority_score",
    sort_dir: str = "desc",
    scan_scope: str = SCAN_SCOPE_ALL_CURRENT,
    readiness: str | None = None,
    include_status_counts: bool = False,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    normalized_readiness = normalize_readiness_filter(readiness)
    items, total, listing_context = list_actions_with_priority(
        status=None if status == "ALL" else status,
        project_id=project_id,
        limit=limit,
        offset=offset,
        search=search,
        action_type=action_type,
        business_outcome=business_outcome,
        template_group_key=None,
        sort_by=sort_by,
        sort_dir=sort_dir,
        scan_scope=scan_scope,
        readiness=normalized_readiness,
        db=db,
    )

    payload: dict[str, Any] = {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "status": status or STATUS_PROPOSED,
        "project_id": project_id,
        "sorted_by": sort_by,
        "sort_dir": sort_dir,
        "search": search,
        "action_type": action_type,
        "business_outcome": business_outcome,
        "readiness": normalized_readiness or READINESS_ALL,
        "scan_scope": listing_context["scan_scope"],
        "listing_context": listing_context,
    }
    if include_status_counts:
        payload["status_counts"] = count_actions_by_status(
            project_id,
            scan_scope=listing_context["scan_scope"],
            db=db,
        )
        payload["quality_counts"] = {
            "suppressed": count_suppressed_actions_by_reason(
                project_id,
                scan_scope=listing_context["scan_scope"],
                db=db,
            )
        }
    return payload


def build_prioritized_action_groups_payload(
    *,
    project_id: str,
    status: str | None = None,
    search: str | None = None,
    action_type: str | None = None,
    sort_by: str = "priority_score",
    sort_dir: str = "desc",
    scan_scope: str = SCAN_SCOPE_ALL_CURRENT,
    items_per_group: int = 50,
    group_by: str = "type",
    readiness: str | None = None,
    include_status_counts: bool = False,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    """Return exact grouped recommendation counts with a bounded preview per type."""
    normalized_status = None if status == "ALL" else status
    normalized_sort_by = sort_by if sort_by in PRIORITIZED_SORT_FIELDS else "priority_score"
    normalized_sort_dir = sort_dir if sort_dir in PRIORITIZED_SORT_DIRECTIONS else "desc"
    normalized_scan_scope = scan_scope if scan_scope in PRIORITIZED_SCAN_SCOPES else SCAN_SCOPE_ALL_CURRENT
    normalized_readiness = normalize_readiness_filter(readiness)
    preview_limit = max(1, min(items_per_group, 100))

    q, latest_completed_job = _build_prioritized_query(
        project_id=project_id,
        status=normalized_status,
        search=search,
        action_type=action_type,
        business_outcome=None,
        template_group_key=None,
        scan_scope=normalized_scan_scope,
        db=db,
    )
    total = _col(db).count_documents(q)
    normalized_group_by = group_by if group_by in {"business_outcome", "template"} else "type"

    def _group_sort_value(group: dict[str, Any]) -> tuple[float, float]:
        first_item = (group.get("items") or [{}])[0] if group.get("items") else {}
        if normalized_sort_by == "clicks":
            metrics = first_item.get("gsc_metrics") if isinstance(first_item, dict) else None
            value = float((metrics or {}).get("clicks") or 0)
        elif normalized_sort_by == "updated_at":
            value = updated_at_sort_key(
                first_item.get("updated_at") if isinstance(first_item, dict) else None
            ).timestamp()
        elif normalized_sort_by == "business_value_score":
            value = float(first_item.get("business_value_score") or 0) if isinstance(first_item, dict) else 0
        else:
            value = float(first_item.get("priority_score") or 0) if isinstance(first_item, dict) else 0
        return value, float(group.get("total") or 0)

    if normalized_readiness:
        readiness_cursor = (
            _col(db)
            .find(q)
            .sort("updated_at", DESCENDING if normalized_sort_dir == "desc" else ASCENDING)
            .limit(_READINESS_FILTER_WINDOW_MAX + 1)
        )
        readiness_candidates = [
            normalized
            for doc in readiness_cursor
            if (normalized := with_id(doc)) is not None
        ]
        readiness_window_truncated = len(readiness_candidates) > _READINESS_FILTER_WINDOW_MAX
        if readiness_window_truncated:
            readiness_candidates = readiness_candidates[:_READINESS_FILTER_WINDOW_MAX]
        enriched_candidates = enrich_actions_with_write_policy(
            project_id=project_id,
            items=readiness_candidates,
            db=db,
        )
        filtered_items = [
            item
            for item in enriched_candidates
            if readiness_matches(item, normalized_readiness)
        ]
        filtered_total = len(filtered_items)
        listing_context = {
            "scan_scope": normalized_scan_scope,
            "latest_completed_job_id": latest_completed_job.get("id") if latest_completed_job else None,
            "latest_completed_job_finished_at": latest_completed_job.get("finished_at") if latest_completed_job else None,
            "readiness_window_limit": _READINESS_FILTER_WINDOW_MAX,
            "readiness_window_truncated": readiness_window_truncated,
        }
        preview_by_group: dict[str, list[dict[str, Any]]] = {}
        totals_by_group: dict[str, int] = {}
        action_types_by_group: dict[str, list[str]] = {}
        reviewable_types_by_group: dict[str, list[str]] = {}
        proposed_ids_by_group: dict[str, list[str]] = {}
        proposed_ids_truncated_by_group: dict[str, bool] = {}
        proposed_count_by_group: dict[str, int] = {}
        reviewable_count_by_group: dict[str, int] = {}

        for item in filtered_items:
            group_key = _action_group_key(item, normalized_group_by)
            if not group_key:
                continue
            totals_by_group[group_key] = totals_by_group.get(group_key, 0) + 1
            action_types_by_group.setdefault(group_key, []).append(str(item.get("type") or ""))
            if str(item.get("status") or "") == STATUS_PROPOSED:
                proposed_count_by_group[group_key] = proposed_count_by_group.get(group_key, 0) + 1
                readiness_bucket = ((item.get("execution_readiness") or {}).get("bucket") or "")
                if readiness_bucket == READINESS_NEEDS_APPROVAL:
                    reviewable_count_by_group[group_key] = reviewable_count_by_group.get(group_key, 0) + 1
                    reviewable_types_by_group.setdefault(group_key, []).append(str(item.get("type") or ""))
                    ids = proposed_ids_by_group.setdefault(group_key, [])
                    if len(ids) < 500:
                        ids.append(str(item.get("id") or item.get("_id") or ""))
                    else:
                        proposed_ids_truncated_by_group[group_key] = True
            preview = preview_by_group.setdefault(group_key, [])
            if len(preview) < preview_limit:
                preview.append(item)

        groups: list[dict[str, Any]] = []
        for group_key, group_total in totals_by_group.items():
            group_label = (
                _business_outcome_label(group_key)
                if normalized_group_by == "business_outcome"
                else _template_group_label(group_key)
                if normalized_group_by == "template"
                else None
            )
            groups.append(
                {
                    "type": group_key,
                    "group_by": normalized_group_by,
                    "group_label": group_label,
                    "group_label_source": "backend_humanized" if group_label else None,
                    "debug_group_key": group_key,
                    "total": group_total,
                    "proposed_count": proposed_count_by_group.get(group_key, 0),
                    "reviewable_count": reviewable_count_by_group.get(group_key, 0),
                    "items": preview_by_group.get(group_key, []),
                    "items_truncated": group_total > len(preview_by_group.get(group_key, [])),
                    "proposed_action_ids": proposed_ids_by_group.get(group_key, []),
                    "reviewable_action_ids": proposed_ids_by_group.get(group_key, []),
                    "proposed_action_ids_truncated": proposed_ids_truncated_by_group.get(group_key, False),
                    "action_type_counts": _count_group_values(action_types_by_group.get(group_key)),
                    "reviewable_action_type_counts": _count_group_values(reviewable_types_by_group.get(group_key)),
                }
            )

        groups.sort(key=_group_sort_value, reverse=normalized_sort_dir == "desc")
        payload: dict[str, Any] = {
            "groups": groups,
            "total": filtered_total,
            "group_count": len(groups),
            "items_per_group": preview_limit,
            "group_by": normalized_group_by,
            "status": status or STATUS_PROPOSED,
            "readiness": normalized_readiness or READINESS_ALL,
            "project_id": project_id,
            "sorted_by": normalized_sort_by,
            "sort_dir": normalized_sort_dir,
            "search": search,
            "scan_scope": normalized_scan_scope,
            "listing_context": listing_context,
        }
        if include_status_counts:
            payload["status_counts"] = count_actions_by_status(project_id, scan_scope=normalized_scan_scope, db=db)
            payload["quality_counts"] = {
                "suppressed": count_suppressed_actions_by_reason(project_id, scan_scope=normalized_scan_scope, db=db)
            }
        return payload

    if normalized_group_by == "business_outcome":
        group_field: Any = _business_outcome_group_expression()
    elif normalized_group_by == "template":
        group_field = _template_group_expression()
    else:
        group_field = "$type"

    type_rows = list(
        _col(db).aggregate(
            [
                {"$match": q},
                {
                    "$group": {
                        "_id": group_field,
                        "total": {"$sum": 1},
                        "proposed_count": {
                            "$sum": {"$cond": [{"$eq": ["$status", STATUS_PROPOSED]}, 1, 0]}
                        },
                        "action_types": {"$push": "$type"},
                    }
                },
            ]
        )
    )

    preview_candidate_limit = min(
        _PRIORITY_SCORE_WINDOW_MAX,
        max(preview_limit, preview_limit * max(len(type_rows), 1)),
    )
    preview_candidates = _load_group_preview_items(
        query=q,
        project_id=project_id,
        limit=preview_candidate_limit,
        sort_by=normalized_sort_by,
        sort_dir=normalized_sort_dir,
        db=db,
    )
    preview_by_group: dict[str, list[dict[str, Any]]] = {}
    for candidate in preview_candidates:
        candidate_group_key = _action_group_key(candidate, normalized_group_by)
        if not candidate_group_key:
            continue
        bucket = preview_by_group.setdefault(candidate_group_key, [])
        if len(bucket) < preview_limit:
            bucket.append(candidate)

    groups: list[dict[str, Any]] = []
    for row in type_rows:
        group_key = str(row.get("_id") or "")
        if not group_key:
            continue

        items = preview_by_group.get(group_key, [])
        if not items and int(row.get("total") or 0) > 0:
            # Rare fallback: a low-priority group may not appear in the global
            # preview window. Keep one bounded per-group query without doing
            # an expensive dynamic scoring pass for dashboard previews.
            fallback_q = copy.deepcopy(q)
            if normalized_group_by == "business_outcome":
                _merge_business_outcome_filter(fallback_q, group_key)
            elif normalized_group_by == "template":
                _merge_template_group_filter(fallback_q, group_key)
            else:
                fallback_q["type"] = group_key
            items = _load_group_preview_items(
                query=fallback_q,
                project_id=project_id,
                limit=preview_limit,
                sort_by=normalized_sort_by,
                sort_dir=normalized_sort_dir,
                db=db,
            )

        proposed_ids: list[str] = []
        proposed_ids_truncated = False
        reviewable_count = 0
        reviewable_action_type_counts: dict[str, int] = {}
        proposed_count = int(row.get("proposed_count") or 0)
        if proposed_count > 0:
            proposed_q = copy.deepcopy(q)
            if normalized_group_by == "business_outcome":
                _merge_business_outcome_filter(proposed_q, group_key)
            elif normalized_group_by == "template":
                _merge_template_group_filter(proposed_q, group_key)
            else:
                proposed_q["type"] = group_key
            proposed_q["status"] = STATUS_PROPOSED
            candidate_docs = [
                normalized
                for doc in _col(db).find(proposed_q).sort("updated_at", DESCENDING).limit(_READINESS_FILTER_WINDOW_MAX + 1)
                if (normalized := with_id(doc)) is not None
            ]
            proposed_ids_truncated = len(candidate_docs) > _READINESS_FILTER_WINDOW_MAX
            if proposed_ids_truncated:
                candidate_docs = candidate_docs[:_READINESS_FILTER_WINDOW_MAX]
            enriched_candidates = enrich_actions_with_write_policy(project_id=project_id, items=candidate_docs, db=db)
            reviewable_docs = [
                doc
                for doc in enriched_candidates
                if (doc.get("execution_readiness") or {}).get("bucket") == READINESS_NEEDS_APPROVAL
            ]
            reviewable_count = len(reviewable_docs)
            reviewable_action_type_counts = _count_group_values([str(doc.get("type") or "") for doc in reviewable_docs])
            proposed_ids = [str(doc.get("id") or doc.get("_id") or "") for doc in reviewable_docs[:501]]
            if len(proposed_ids) > 500:
                proposed_ids = proposed_ids[:500]
                proposed_ids_truncated = True
        action_type_counts = _count_group_values(row.get("action_types"))
        group_label = (
            _business_outcome_label(group_key)
            if normalized_group_by == "business_outcome"
            else _template_group_label(group_key)
            if normalized_group_by == "template"
            else None
        )

        groups.append(
            {
                "type": group_key,
                "group_by": normalized_group_by,
                "group_label": group_label,
                "group_label_source": "backend_humanized" if group_label else None,
                "debug_group_key": group_key,
                "total": int(row.get("total") or len(items)),
                "proposed_count": proposed_count,
                "reviewable_count": reviewable_count,
                "items": items,
                "items_truncated": int(row.get("total") or 0) > len(items),
                "proposed_action_ids": proposed_ids,
                "reviewable_action_ids": proposed_ids,
                "proposed_action_ids_truncated": proposed_ids_truncated,
                "action_type_counts": action_type_counts,
                "reviewable_action_type_counts": reviewable_action_type_counts,
            }
        )

    groups.sort(key=_group_sort_value, reverse=normalized_sort_dir == "desc")

    payload: dict[str, Any] = {
        "groups": groups,
        "total": total,
        "group_count": len(groups),
        "items_per_group": preview_limit,
        "group_by": normalized_group_by,
        "status": status or STATUS_PROPOSED,
        "readiness": normalized_readiness or READINESS_ALL,
        "project_id": project_id,
        "sorted_by": normalized_sort_by,
        "sort_dir": normalized_sort_dir,
        "search": search,
        "scan_scope": normalized_scan_scope,
        "listing_context": {
            "scan_scope": normalized_scan_scope,
            "latest_completed_job_id": latest_completed_job.get("id") if latest_completed_job else None,
            "latest_completed_job_finished_at": latest_completed_job.get("finished_at") if latest_completed_job else None,
        },
    }
    if include_status_counts:
        payload["status_counts"] = count_actions_by_status(project_id, scan_scope=normalized_scan_scope, db=db)
        payload["quality_counts"] = {
            "suppressed": count_suppressed_actions_by_reason(project_id, scan_scope=normalized_scan_scope, db=db)
        }
    return payload


def _build_prioritized_query(
    *,
    project_id: str,
    status: str | None,
    search: str | None,
    action_type: str | None,
    business_outcome: str | None,
    template_group_key: str | None,
    scan_scope: str,
    db: Optional[Database] = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    q: dict[str, Any] = {"project_id": project_id}
    scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=scan_scope,
        db=db,
    )
    q.update(scope_filter)
    if status:
        q["status"] = status
    if action_type:
        q["type"] = action_type
    if business_outcome:
        _merge_business_outcome_filter(q, business_outcome)
    if template_group_key:
        _merge_template_group_filter(q, template_group_key)
    tokens = [token for token in re.split(r"\s+", (search or "").strip()) if token]
    if tokens:
        search_fields = ("url", "type", "rationale", "problem_summary", "value_summary", "business_context.title", "business_context.user_problem")
        search_clauses = [
            {
                "$or": [
                    {field: {"$regex": re.escape(token), "$options": "i"}}
                    for field in search_fields
                ]
            }
            for token in tokens
        ]
        existing_and = q.get("$and")
        if existing_and is None:
            q["$and"] = search_clauses
        elif isinstance(existing_and, list):
            existing_and.extend(search_clauses)
        else:
            q["$and"] = [existing_and, *search_clauses]
    _merge_and_filter_visible(q)
    return q, latest_completed_job


def _business_outcome_group_expression() -> dict[str, Any]:
    stored_outcome = {"$ifNull": ["$business_context.outcome", ""]}
    commerce_snippet_case = {
        "$and": [
            {"$in": ["$type", ["UPDATE_TITLE", "UPDATE_META_DESCRIPTION"]]},
            {
                "$or": [
                    {"$in": ["$page_type", ["product", "category"]]},
                    {"$eq": ["$business_context.category", "commerce_snippet_quality"]},
                    {
                        "$regexMatch": {
                            "input": {"$ifNull": ["$url", ""]},
                            "regex": _COMMERCE_URL_RE,
                            "options": "i",
                        }
                    },
                ]
            },
        ]
    }
    derived_outcome = {
        "$switch": {
            "branches": [
                {
                    "case": commerce_snippet_case,
                    "then": "product_category_growth",
                },
                {
                    "case": {"$eq": ["$type", "ADD_ALT_TEXT"]},
                    "then": "image_accessibility",
                },
                {
                    "case": {"$eq": ["$type", "INTERNAL_LINKING_OPPORTUNITY"]},
                    "then": "internal_linking",
                },
                {
                    "case": {"$in": ["$type", ["PRODUCT_SCHEMA_QUALITY", "ADD_STRUCTURED_DATA", "ADD_FAQ_SCHEMA"]]},
                    "then": "structured_data_quality",
                },
                {
                    "case": {"$in": ["$type", _AI_READINESS_ACTIONS]},
                    "then": "ai_citation_readiness",
                },
                {
                    "case": {"$in": ["$type", ["CRAWL_ACCESS_BLOCKER", "AI_BOT_ACCESS_POLICY"]]},
                    "then": "crawl_indexing",
                },
                {
                    "case": {"$in": ["$type", _TECHNICAL_FOUNDATION_ACTIONS]},
                    "then": "technical_foundation",
                },
            ],
            "default": "template_impact",
        }
    }
    return {
        "$cond": {
            "if": {
                "$and": [
                    {"$ne": [stored_outcome, None]},
                    {"$ne": [stored_outcome, ""]},
                    {"$ne": [stored_outcome, "template_impact"]},
                ]
            },
            "then": stored_outcome,
            "else": derived_outcome,
        }
    }


def _business_category_group_expression() -> dict[str, Any]:
    stored_category = {"$ifNull": ["$business_context.category", ""]}
    derived_category = {
        "$switch": {
            "branches": [
                {
                    "case": {"$eq": [_business_outcome_group_expression(), "product_category_growth"]},
                    "then": "commerce_snippet_quality",
                },
                {"case": {"$eq": ["$type", "ADD_ALT_TEXT"]}, "then": "image_alt_quality"},
                {"case": {"$eq": ["$type", "INTERNAL_LINKING_OPPORTUNITY"]}, "then": "internal_linking"},
                {
                    "case": {"$in": ["$type", ["PRODUCT_SCHEMA_QUALITY", "ADD_STRUCTURED_DATA", "ADD_FAQ_SCHEMA"]]},
                    "then": "structured_data_quality",
                },
                {
                    "case": {"$in": ["$type", _TECHNICAL_FOUNDATION_ACTIONS]},
                    "then": "technical_page_foundation",
                },
            ],
            "default": "technical_improvement",
        }
    }
    return {
        "$cond": {
            "if": {
                "$and": [
                    {"$ne": [stored_category, None]},
                    {"$ne": [stored_category, ""]},
                    {"$ne": [stored_category, "technical_improvement"]},
                ]
            },
            "then": stored_category,
            "else": derived_category,
        }
    }


def _template_group_expression() -> dict[str, Any]:
    stored_group = {"$ifNull": ["$template_group_key", {"$ifNull": ["$business_context.template_group_key", ""]}]}
    template_from_stored = {"$arrayElemAt": [{"$split": [stored_group, "::"]}, 0]}
    template = {
        "$cond": {
            "if": {"$ne": [stored_group, ""]},
            "then": template_from_stored,
            "else": {"$ifNull": ["$template_fingerprint", {"$concat": [{"$ifNull": ["$type", "UNKNOWN"]}, "__legacy"]}]},
        }
    }
    return {
        "$concat": [
            template,
            "::",
            _business_outcome_group_expression(),
            "::",
            _business_category_group_expression(),
            "::",
            {"$ifNull": ["$type", "UNKNOWN"]},
        ]
    }


def _merge_template_group_filter(query: dict[str, Any], group_key: str) -> None:
    clauses = [
        {"template_group_key": group_key},
        {"business_context.template_group_key": group_key},
    ]
    parts = group_key.split("::")
    if len(parts) >= 4:
        template, outcome, _category, action_type = parts[0], parts[1], parts[2], parts[3]
        dynamic_clause: dict[str, Any] = {
            "type": action_type,
            "$or": [
                {"template_fingerprint": template},
                {"template_group_key": {"$regex": f"^{re.escape(template)}::"}},
                {"business_context.template_group_key": {"$regex": f"^{re.escape(template)}::"}},
            ],
        }
        if outcome:
            _merge_business_outcome_filter(dynamic_clause, outcome)
        clauses.append(dynamic_clause)
    existing_and = query.get("$and")
    if existing_and is None:
        query["$and"] = [{"$or": clauses}]
    elif isinstance(existing_and, list):
        existing_and.append({"$or": clauses})
    else:
        query["$and"] = [existing_and, {"$or": clauses}]


def _append_or_filter(query: dict[str, Any], clauses: list[dict[str, Any]]) -> None:
    existing_and = query.get("$and")
    if existing_and is None:
        query["$and"] = [{"$or": clauses}]
    elif isinstance(existing_and, list):
        existing_and.append({"$or": clauses})
    else:
        query["$and"] = [existing_and, {"$or": clauses}]


# Restore accents and prettify common French e-commerce path segments
_SEGMENT_DISPLAY_MAP: dict[str, str] = {
    "electromenager": "Électroménager",
    "telephonie": "Téléphonie",
    "telephonie-tablette": "Téléphonie & Tablettes",
    "tv-image-son": "TV, Image & Son",
    "informatique": "Informatique",
    "accessoires": "Accessoires",
    "accessoire": "Accessoires",
    "accessoire-telephonie": "Accessoires téléphone",
    "accessoires-informatique": "Accessoires informatique",
    "beaute": "Beauté",
    "bebe": "Bébé",
    "refrigerateurs": "Réfrigérateurs",
    "refrigerateur": "Réfrigérateurs",
    "climatiseur": "Climatiseurs",
    "climatiseurs": "Climatiseurs",
    "hygiene": "Hygiène",
    "sante": "Santé",
    "securite": "Sécurité",
    "epicerie": "Épicerie",
    "menage": "Ménage",
    "literie": "Literie",
    "cuisine": "Cuisine",
    "jardin": "Jardin",
    "vetements": "Vêtements",
    "chaussures": "Chaussures",
    "maison": "Maison",
    "sport": "Sport",
    "jeux": "Jeux",
    "jouets": "Jouets",
    "bricolage": "Bricolage",
    "auto": "Auto",
    "moto": "Moto",
    "animalerie": "Animalerie",
    "fourniture": "Fournitures",
    "fournitures": "Fournitures",
    "papeterie": "Papeterie",
    "bureau": "Bureau",
    "ecouteurs": "Écouteurs",
    "ecouteur": "Écouteurs",
    "ecouteur-filaire": "Écouteurs filaires",
    "haut-parleur": "Haut-parleurs",
    "casque": "Casques",
    "casque-micro": "Casques & Micro",
    "kit-bluetooth": "Kit Bluetooth",
    "audio": "Audio",
    "aspirateur": "Aspirateurs",
    "aspirateurs": "Aspirateurs",
    "micro-ondes": "Micro-ondes",
    "micro-ondes-encastrable": "Micro-ondes encastrable",
    "plaque-de-cuisson": "Plaques de cuisson",
    "lave-linge": "Lave-linge",
    "lave-vaisselle": "Lave-vaisselle",
    "imprimante": "Imprimantes",
    "imprimantes": "Imprimantes",
    "pc-portable": "PC Portables",
    "ordinateur": "Ordinateurs",
    "tablette": "Tablettes",
    "smartphone": "Smartphones",
    "anti-age-anti-fatigue": "Anti-âge & Anti-fatigue",
    "couches-adulte": "Couches adulte",
    "parapharmacie": "Parapharmacie",
    "solaire": "Solaire",
    "cheveux": "Cheveux",
    "visage": "Visage",
    "corps": "Corps",
}


def _template_group_label(group_key: str) -> str:
    """Build a human-readable label from a template group key.

    The key looks like ``page_type__/path/pattern::outcome::category::ACTION``.
    This function extracts the page type, meaningful path segments and action
    type, then assembles a label like ``Product pages / Électroménager``.
    """
    parts = group_key.split("::")
    template = parts[0]
    action_type = parts[-1] if len(parts) >= 4 else ""
    if "__" in template:
        page_type, path = template.split("__", 1)
    else:
        page_type, path = "other", template
    base_label = _TEMPLATE_TYPE_LABELS.get(page_type, f"{page_type.replace('_', ' ').title()} pages")
    segments = [
        segment.strip()
        for segment in path.strip("/").split("/")
        if segment.strip() and segment.strip() not in {"{slug}", "*"}
    ]
    named_segments = [
        _humanize_template_segment(segment)
        for segment in segments
        if not _is_technical_template_segment(segment)
    ]
    named_segments = [segment for segment in named_segments if segment]
    if named_segments:
        return f"{base_label} / {' / '.join(named_segments[:3])}"
    # When the path is all-dynamic (e.g. /produit/{slug}/{slug}/{slug}),
    # append the action type for context so groups aren't identical bare labels.
    if action_type:
        type_label = _format_action_type_label(action_type)
        if type_label:
            return f"{base_label} — {type_label}"
    return base_label


def _format_action_type_label(action_type: str) -> str:
    """Turn an action type constant into a short human label."""
    _ACTION_TYPE_LABELS = {
        "UPDATE_TITLE": "Title optimization",
        "UPDATE_META_DESCRIPTION": "Meta description",
        "ADD_ALT_TEXT": "Image alt text",
        "ADD_H1": "H1 heading",
        "SET_CANONICAL": "Canonical URL",
        "SET_HTML_LANG": "Language tag",
        "SET_VIEWPORT": "Viewport meta",
        "ADD_STRUCTURED_DATA": "Structured data",
        "ADD_FAQ_SCHEMA": "FAQ schema",
        "PRODUCT_SCHEMA_QUALITY": "Product schema",
        "INTERNAL_LINKING_OPPORTUNITY": "Internal linking",
        "CATEGORY_BUSINESS_CONTENT_GAP": "Category content",
        "CRAWL_ACCESS_BLOCKER": "Crawl blocker",
        "AI_BOT_ACCESS_POLICY": "AI bot policy",
    }
    return _ACTION_TYPE_LABELS.get(action_type, action_type.replace("_", " ").capitalize())


def _humanize_template_segment(segment: str) -> str:
    """Turn a URL path segment into a human-readable capitalized string."""
    lower = segment.lower().strip()
    # Use the accent-restored display map when available
    if lower in _SEGMENT_DISPLAY_MAP:
        return _SEGMENT_DISPLAY_MAP[lower]
    cleaned = re.sub(r"[-_]+", " ", segment).strip()
    if not cleaned:
        return ""
    return " ".join(word.upper() if len(word) <= 3 and word.isalpha() else word.capitalize() for word in cleaned.split())


def _is_technical_template_segment(segment: str) -> bool:
    """Return true for dynamic, generic or slug-like path fragments."""
    cleaned = segment.strip().lower()
    if not cleaned or cleaned in {"*", "{slug}"}:
        return True
    if cleaned in _TEMPLATE_GENERIC_SEGMENTS:
        return True
    if cleaned in _SEGMENT_DISPLAY_MAP:
        return False
    if cleaned.isdigit() or re.fullmatch(r"[a-f0-9]{8,}", cleaned):
        return True
    if "://" in cleaned or "www." in cleaned or "/" in cleaned:
        return True
    if len(cleaned) > 36:
        return True
    if re.search(r"\d", cleaned) and cleaned.count("-") >= 2:
        return True
    if cleaned.count("-") >= 4:
        return True
    return False


def _count_group_values(values: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not isinstance(values, list):
        return counts
    for value in values:
        if value is None:
            continue
        key = str(value or "").strip()
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
    return counts


def _action_group_key(action: dict[str, Any], group_by: str) -> str:
    if group_by == "type":
        return str(action.get("type") or "")
    if group_by == "template":
        return str(
            action.get("template_group_key")
            or (action.get("business_context") or {}).get("template_group_key")
            or ""
        )
    business = action.get("business_context") if isinstance(action.get("business_context"), dict) else {}
    outcome = str(business.get("outcome") or "").strip()
    if outcome and outcome not in {"template_impact", "unknown"}:
        return outcome
    action_type = str(action.get("type") or "")
    page_type = str(action.get("page_type") or "").lower()
    url = str(action.get("url") or "")
    commerce_page = page_type in {"product", "category"} or re.search(_COMMERCE_URL_RE, url, flags=re.IGNORECASE)
    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"} and commerce_page:
        return "product_category_growth"
    if action_type == "ADD_ALT_TEXT":
        return "image_accessibility"
    if action_type == "INTERNAL_LINKING_OPPORTUNITY":
        return "internal_linking"
    if action_type in {"PRODUCT_SCHEMA_QUALITY", "ADD_STRUCTURED_DATA", "ADD_FAQ_SCHEMA"}:
        return "structured_data_quality"
    if action_type in _AI_READINESS_ACTIONS:
        return "ai_citation_readiness"
    if action_type in {"CRAWL_ACCESS_BLOCKER", "AI_BOT_ACCESS_POLICY"}:
        return "crawl_indexing"
    if action.get("type") in _TECHNICAL_FOUNDATION_ACTIONS:
        return "technical_foundation"
    return "template_impact"


def _merge_business_outcome_filter(query: dict[str, Any], outcome: str) -> None:
    if outcome == "template_impact":
        clauses = [
            {
                "business_context.outcome": "template_impact",
                "type": {"$nin": _TECHNICAL_FOUNDATION_ACTIONS},
            },
            {"business_context.outcome": {"$exists": False}},
        ]
        _append_or_filter(query, clauses)
        return

    if outcome == "product_category_growth":
        _append_or_filter(
            query,
            [
                {"business_context.outcome": "product_category_growth"},
                {"business_context.category": "commerce_snippet_quality"},
                {
                    "type": {"$in": ["UPDATE_TITLE", "UPDATE_META_DESCRIPTION"]},
                    "$or": [
                        {"page_type": {"$in": ["product", "category"]}},
                        {"url": {"$regex": _COMMERCE_URL_RE, "$options": "i"}},
                    ],
                },
            ],
        )
        return

    if outcome == "image_accessibility":
        _append_or_filter(
            query,
            [
                {"business_context.outcome": "image_accessibility"},
                {"type": "ADD_ALT_TEXT"},
            ],
        )
        return

    if outcome == "internal_linking":
        _append_or_filter(query, [{"business_context.outcome": "internal_linking"}, {"type": "INTERNAL_LINKING_OPPORTUNITY"}])
        return

    if outcome == "structured_data_quality":
        _append_or_filter(
            query,
            [
                {"business_context.outcome": "structured_data_quality"},
                {"type": {"$in": ["PRODUCT_SCHEMA_QUALITY", "ADD_STRUCTURED_DATA", "ADD_FAQ_SCHEMA"]}},
            ],
        )
        return

    if outcome == "ai_citation_readiness":
        _append_or_filter(
            query,
            [
                {"business_context.outcome": "ai_citation_readiness"},
                {"type": {"$in": _AI_READINESS_ACTIONS}},
            ],
        )
        return

    if outcome == "crawl_indexing":
        _append_or_filter(
            query,
            [
                {"business_context.outcome": "crawl_indexing"},
                {"type": {"$in": ["CRAWL_ACCESS_BLOCKER", "AI_BOT_ACCESS_POLICY"]}},
            ],
        )
        return

    if outcome == "technical_foundation":
        _append_or_filter(
            query,
            [
                {"business_context.outcome": "technical_foundation"},
                {"type": {"$in": _TECHNICAL_FOUNDATION_ACTIONS}},
            ],
        )
        return

    query["business_context.outcome"] = outcome


def _business_outcome_label(outcome: str) -> str:
    labels = {
        "crawl_indexing": "Unblock crawl and indexing",
        "seo_clicks": "Win more SEO clicks",
        "product_category_growth": "Improve product and category pages",
        "image_accessibility": "Fix image alt text",
        "internal_linking": "Strengthen internal linking",
        "ai_citation_readiness": "Improve AI citation readiness",
        "structured_data_quality": "Fix structured data quality",
        "technical_foundation": "Fix technical page basics",
        "template_impact": "Review page quality fixes",
    }
    return labels.get(outcome, outcome.replace("_", " ").title())


def _build_scan_scope_filter(
    *,
    project_id: str,
    scan_scope: str,
    db: Optional[Database] = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if scan_scope != SCAN_SCOPE_LATEST_COMPLETED:
        return {}, None

    latest_completed_job = _resolve_latest_completed_job(project_id=project_id, db=db)
    if latest_completed_job is None:
        return {}, None
    return {
        "source_job_id": latest_completed_job["id"],
        "superseded_by_job_id": {"$exists": False},
    }, latest_completed_job


def _resolve_latest_completed_job(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    try:
        row = _database(db)["crawl_jobs"].find_one(
            {
                "project_id": project_id,
                "status": "DONE",
                "stats.actions_created": {"$gt": 0},
                "$or": [
                    {"source": {"$exists": False}},
                    {"source": {"$nin": list(_LATEST_COMPLETED_EXCLUDED_SOURCES)}},
                ],
            },
            {
                "finished_at": 1,
                "updated_at": 1,
                "config.max_urls_total": 1,
                "config.max_depth": 1,
            },
            sort=[("finished_at", DESCENDING), ("updated_at", DESCENDING)],
        )
    except Exception:
        logger.warning("latest_completed_job_lookup_failed project_id=%s", project_id, exc_info=True)
        return None
    normalized = with_id(row) if row is not None else None
    if normalized is None:
        return None
    config = row.get("config") if isinstance(row, dict) else None
    normalized["scan_kind"] = _scan_kind_from_job_config(config if isinstance(config, dict) else {})
    return normalized


def _scan_kind_from_job_config(config: dict[str, Any]) -> str:
    max_urls_total = int(config.get("max_urls_total", 500) or 500)
    max_depth = int(config.get("max_depth", 3) or 3)
    return "quick" if max_urls_total <= 50 and max_depth <= 2 else "deep"


def enrich_actions_with_write_policy(
    *,
    project_id: str,
    items: list[dict[str, Any]],
    cms_connection: dict[str, Any] | None = None,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    if not items:
        return items

    if all("write_policy" in item and "needs_reaudit" in item and "execution_readiness" in item for item in items):
        return [_with_current_display_summaries(item) for item in items]

    if all("write_policy" in item and "needs_reaudit" in item for item in items):
        enriched: list[dict[str, Any]] = []
        for item in items:
            enriched_item = _with_current_display_summaries(dict(item))
            enriched_item["execution_readiness"] = classify_recommendation_readiness(enriched_item)
            enriched.append(enriched_item)
        return enriched

    connection = cms_connection or get_cms_connection(project_id, db=db) or {}
    cms_type = str(connection.get("cms_type") or "")
    page_ids = [str(item.get("page_id") or "") for item in items if str(item.get("page_id") or "")]
    mapping_by_page: dict[str, dict[str, Any]] = {}
    if page_ids:
        for row in _database(db)["cms_page_mappings"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "cms_resource_type": 1, "cms_resource_id": 1},
        ):
            page_id = str(row.get("page_id") or "")
            if page_id:
                mapping_by_page[page_id] = row

    enriched: list[dict[str, Any]] = []
    for item in items:
        page_id = str(item.get("page_id") or "")
        mapping = mapping_by_page.get(page_id) or {}
        resource_type = str(mapping.get("cms_resource_type") or item.get("cms_resource_type") or "page")
        policy = resolve_action_write_policy(
            action=item,
            cms_type=cms_type,
            resource_type=resource_type,
            cms_connection=connection,
        )
        enriched_item = _with_current_display_summaries(dict(item))
        enriched_item["write_policy"] = policy
        enriched_item["needs_reaudit"] = mark_action_needs_reaudit(enriched_item, current_engine_version=ENGINE_VERSION)
        enriched_item["execution_readiness"] = classify_recommendation_readiness(enriched_item)
        enriched.append(enriched_item)
    return enriched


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
