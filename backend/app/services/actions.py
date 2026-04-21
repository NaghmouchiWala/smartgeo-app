from __future__ import annotations
from datetime import datetime
from time import perf_counter
from typing import Optional, Any
import hashlib
import re
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import ASCENDING, DESCENDING
from app.services.mongo import get_db
from app.services.audit_engine import ENGINE_VERSION
from app.services.action_quality import mark_action_needs_reaudit
from app.services.cms_connections import get_cms_connection
from app.services.cms_write_policy import resolve_action_write_policy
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
PRIORITIZED_SORT_FIELDS = {"priority_score", "updated_at", "clicks"}
PRIORITIZED_SORT_DIRECTIONS = {"asc", "desc"}
PRIORITIZED_SCAN_SCOPES = {SCAN_SCOPE_LATEST_COMPLETED, SCAN_SCOPE_ALL_CURRENT}
_PRIORITY_SCORE_WINDOW_MULTIPLIER = 4
_PRIORITY_SCORE_WINDOW_MIN = 200
_PRIORITY_SCORE_WINDOW_MAX = 1000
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
    *,
    scan_scope: str = SCAN_SCOPE_ALL_CURRENT,
    db: Optional[Database] = None,
) -> dict[str, int]:
    """Return {status: count} for all statuses in a project."""
    scope_filter, _ = _build_scan_scope_filter(project_id=project_id, scan_scope=scan_scope, db=db)
    match_query: dict[str, Any] = {"project_id": project_id}
    match_query.update(scope_filter)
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
    search: str | None = None,
    action_type: str | None = None,
    sort_by: str = "priority_score",
    sort_dir: str = "desc",
    scan_scope: str = SCAN_SCOPE_ALL_CURRENT,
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
    logged_status = status if status is not None else "ALL"
    q, latest_completed_job = _build_prioritized_query(
        project_id=project_id,
        status=status,
        search=search,
        action_type=action_type,
        scan_scope=normalized_scan_scope,
        db=db,
    )
    total = _col(db).count_documents(q)

    db_started = perf_counter()
    seeded_gsc_metrics_map: dict[str, dict[str, Any]] = {}
    if normalized_sort_by == "updated_at":
        mongo_direction = DESCENDING if normalized_sort_dir == "desc" else 1
        cursor = _col(db).find(q).sort("updated_at", mongo_direction).skip(offset).limit(limit)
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
            {"$skip": offset},
            {"$limit": limit},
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
            limit=limit,
            offset=offset,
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
        geo_signals = geo_signals_map.get(page_id) if page_id else None
        nlp_signals = nlp_signals_map.get(page_id) if page_id else None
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
        doc["gsc_metrics"] = {
            "clicks": gsc_metrics.get("clicks") if gsc_metrics else None,
            "impressions": gsc_metrics.get("impressions") if gsc_metrics else None,
            "position": gsc_metrics.get("position") if gsc_metrics else None,
        }
    scoring_ms = round((perf_counter() - score_started) * 1000, 2)

    serialize_started = perf_counter()
    if normalized_sort_by == "priority_score":
        actions.sort(
            key=lambda item: (
                float(item.get("priority_score") or 0),
                updated_at_sort_key(item.get("updated_at")),
            ),
            reverse=normalized_sort_dir == "desc",
        )
        paged_actions = actions[offset : offset + limit]
    else:
        paged_actions = actions
    serialize_ms = round((perf_counter() - serialize_started) * 1000, 2)

    logger.info(
        "prioritized_actions project_id=%s status=%s scan_scope=%s sort_by=%s sort_dir=%s search=%s total=%s returned=%s timings_ms=%s",
        project_id,
        logged_status,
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


def build_prioritized_actions_payload(
    *,
    project_id: str,
    status: str | None = None,
    limit: int = 20,
    offset: int = 0,
    search: str | None = None,
    action_type: str | None = None,
    sort_by: str = "priority_score",
    sort_dir: str = "desc",
    scan_scope: str = SCAN_SCOPE_ALL_CURRENT,
    include_status_counts: bool = False,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    items, total, listing_context = list_actions_with_priority(
        status=None if status == "ALL" else status,
        project_id=project_id,
        limit=limit,
        offset=offset,
        search=search,
        action_type=action_type,
        sort_by=sort_by,
        sort_dir=sort_dir,
        scan_scope=scan_scope,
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
        "scan_scope": listing_context["scan_scope"],
        "listing_context": listing_context,
    }
    if include_status_counts:
        payload["status_counts"] = count_actions_by_status(project_id, scan_scope=scan_scope, db=db)
    return payload


def _build_prioritized_query(
    *,
    project_id: str,
    status: str | None,
    search: str | None,
    action_type: str | None,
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
    tokens = [token for token in re.split(r"\s+", (search or "").strip()) if token]
    if tokens:
        search_fields = ("url", "type", "rationale", "problem_summary", "value_summary")
        q["$and"] = [
            {
                "$or": [
                    {field: {"$regex": re.escape(token), "$options": "i"}}
                    for field in search_fields
                ]
            }
            for token in tokens
        ]
    return q, latest_completed_job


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

    if all("write_policy" in item and "needs_reaudit" in item for item in items):
        return items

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
        enriched_item = dict(item)
        enriched_item["write_policy"] = policy
        enriched_item["needs_reaudit"] = mark_action_needs_reaudit(enriched_item, current_engine_version=ENGINE_VERSION)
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
