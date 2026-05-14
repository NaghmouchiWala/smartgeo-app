from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from time import perf_counter
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from pymongo.collection import Collection
from pymongo.database import Database

from app.services.actions import (
    SCAN_SCOPE_LATEST_COMPLETED,
    STATUS_APPLIED,
    STATUS_APPROVED,
    STATUS_PROPOSED,
    STATUS_REJECTED,
    enrich_actions_with_write_policy,
    list_actions_with_priority,
)
from app.services.action_quality import mark_action_needs_reaudit
from app.services.audit_engine import ENGINE_VERSION
from app.services.impact_summary_service import get_overview_measured_impact_state
from app.services.mongo import get_db
from app.services.search_visibility_service import get_overview_search_visibility_state
from app.services.utils import get_logger, parse_datetime_or, updated_at_sort_key, utc_now, validate_object_id, with_id


logger = get_logger(__name__)

ISSUE_SUPPRESSION_REASON_LABELS = {
    "unreliable_snapshot": "Page evidence was not reliable enough",
    "error_snapshot": "The page loaded as an error or blocked response",
}


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _pages_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["pages"]


def _features_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["page_features"]


def _audits_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["page_audits"]


def _actions_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["actions"]


def _executions_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["action_executions"]


def _gsc_latest_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["gsc_metrics_latest"]


def _gsc_history_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["gsc_metrics_history"]


def _crawl_jobs_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["crawl_jobs"]


def _issue_visibility_summary(
    *,
    visible_issues_total: int,
    hidden_issues: Counter[str],
    unreliable_pages: int,
) -> dict[str, Any]:
    hidden_total = int(sum(hidden_issues.values()))
    return {
        "listed_issues_total": int(visible_issues_total),
        "hidden_issues_total": hidden_total,
        "unreliable_pages": int(unreliable_pages),
        "hidden_by_reason": [
            {
                "code": reason,
                "label": ISSUE_SUPPRESSION_REASON_LABELS.get(reason, "Hidden by audit quality checks"),
                "count": int(count),
            }
            for reason, count in sorted(hidden_issues.items())
        ],
    }


def _derive_title(url: str) -> str:
    try:
        parsed = urlparse(url)
    except ValueError:
        return url

    path = (parsed.path or "/").strip("/")
    if not path:
        return parsed.hostname or url
    segment = path.split("/")[-1]
    cleaned = segment.replace("-", " ").replace("_", " ").strip()
    return cleaned.capitalize() if cleaned else (parsed.hostname or url)


def _build_search_token_match(query: str) -> dict[str, Any] | None:
    tokens = [token for token in re.split(r"\s+", query.strip()) if token]
    if not tokens:
        return None
    return {
        "$and": [
            {
                "$or": [
                    {"url": {"$regex": re.escape(token), "$options": "i"}},
                    {"title": {"$regex": re.escape(token), "$options": "i"}},
                ]
            }
            for token in tokens
        ]
    }


def _score_from_status_code(status_code: Any) -> int:
    if not isinstance(status_code, int):
        return 60
    if 200 <= status_code < 300:
        return 80
    if 300 <= status_code < 400:
        return 70
    if 400 <= status_code < 500:
        return 45
    if status_code >= 500:
        return 35
    return 60


def _health_status(score: int) -> Literal["good", "warning", "critical"]:
    if score >= 80:
        return "good"
    if score >= 50:
        return "warning"
    return "critical"


def get_project_pages_snapshot(
    *,
    project_id: str,
    limit: int = 20,
    offset: int = 0,
    search: str | None = None,
    sort_by: str = "seo_score",
    order: str = "desc",
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    fallback_score_expr: dict[str, Any] = {
        "$switch": {
            "branches": [
                {
                    "case": {
                        "$and": [
                            {"$gte": [{"$ifNull": ["$status_code", -1]}, 200]},
                            {"$lt": [{"$ifNull": ["$status_code", -1]}, 300]},
                        ]
                    },
                    "then": 80,
                },
                {
                    "case": {
                        "$and": [
                            {"$gte": [{"$ifNull": ["$status_code", -1]}, 300]},
                            {"$lt": [{"$ifNull": ["$status_code", -1]}, 400]},
                        ]
                    },
                    "then": 70,
                },
                {
                    "case": {
                        "$and": [
                            {"$gte": [{"$ifNull": ["$status_code", -1]}, 400]},
                            {"$lt": [{"$ifNull": ["$status_code", -1]}, 500]},
                        ]
                    },
                    "then": 45,
                },
                {
                    "case": {"$gte": [{"$ifNull": ["$status_code", -1]}, 500]},
                    "then": 35,
                },
            ],
            "default": 60,
        }
    }
    base_pipeline: list[dict[str, Any]] = [
        {"$match": {"project_id": project_id}},
        {
            "$project": {
                "project_id": 1,
                "url": 1,
                "status_code": 1,
                "updated_at": 1,
                "created_at": 1,
            }
        },
        {"$addFields": {"page_id": {"$toString": "$_id"}}},
        {
            "$lookup": {
                "from": "page_features",
                "let": {"page_id": "$page_id"},
                "pipeline": [
                    {
                        "$match": {
                            "project_id": project_id,
                            "$expr": {"$eq": ["$page_id", "$$page_id"]},
                        }
                    },
                    {"$project": {"title": 1, "_id": 0}},
                    {"$limit": 1},
                ],
                "as": "feature_docs",
            }
        },
        {
            "$lookup": {
                "from": "page_audits",
                "let": {"page_id": "$page_id"},
                "pipeline": [
                    {
                        "$match": {
                            "project_id": project_id,
                            "$expr": {"$eq": ["$page_id", "$$page_id"]},
                        }
                    },
                    {"$project": {"score": 1, "issues": 1, "visible_issues": 1, "_id": 0}},
                    {"$limit": 1},
                ],
                "as": "audit_docs",
            }
        },
        {
            "$lookup": {
                "from": "gsc_metrics_latest",
                "let": {"page_id": "$page_id"},
                "pipeline": [
                    {
                        "$match": {
                            "project_id": project_id,
                            "$expr": {"$eq": ["$page_id", "$$page_id"]},
                        }
                    },
                    {"$project": {"clicks": 1, "impressions": 1, "position": 1, "_id": 0}},
                    {"$limit": 1},
                ],
                "as": "gsc_docs",
            }
        },
        {
            "$lookup": {
                "from": "actions",
                "let": {"page_id": "$page_id"},
                "pipeline": [
                    {
                        "$match": {
                            "project_id": project_id,
                            "status": STATUS_PROPOSED,
                            "$expr": {"$eq": ["$page_id", "$$page_id"]},
                        }
                    },
                    {"$count": "count"},
                ],
                "as": "proposed_docs",
            }
        },
        {
            "$addFields": {
                "feature_title": {"$ifNull": [{"$arrayElemAt": ["$feature_docs.title", 0]}, ""]},
                "audit_doc": {"$ifNull": [{"$arrayElemAt": ["$audit_docs", 0]}, {}]},
                "gsc_doc": {"$ifNull": [{"$arrayElemAt": ["$gsc_docs", 0]}, {}]},
                "proposed_count": {"$ifNull": [{"$arrayElemAt": ["$proposed_docs.count", 0]}, 0]},
            }
        },
        {"$addFields": {"audit_issues": {"$ifNull": ["$audit_doc.visible_issues", "$audit_doc.issues"]}}},
        {
            "$addFields": {
                "title": "$feature_title",
                "seo_score": {"$toInt": {"$round": [{"$ifNull": ["$audit_doc.score", fallback_score_expr]}, 0]}},
                "issues_count": {
                    "$cond": [
                        {"$isArray": "$audit_issues"},
                        {"$size": "$audit_issues"},
                        "$proposed_count",
                    ]
                },
                "last_crawled": {"$ifNull": ["$updated_at", "$created_at"]},
                "clicks": {"$toInt": {"$ifNull": ["$gsc_doc.clicks", 0]}},
                "impressions": {"$toInt": {"$ifNull": ["$gsc_doc.impressions", 0]}},
                "position": {"$ifNull": ["$gsc_doc.position", 0.0]},
            }
        },
    ]

    query = (search or "").strip()
    search_match = _build_search_token_match(query)
    if search_match:
        base_pipeline.append(
            {
                "$match": search_match
            }
        )

    reverse = order.lower() != "asc"
    sort_key = sort_by.lower()
    if sort_key == "url":
        sort_spec: dict[str, int] = {"url": -1 if reverse else 1, "_id": 1}
    elif sort_key in {"score", "seo_score"}:
        sort_spec = {"seo_score": -1 if reverse else 1, "url": 1}
    elif sort_key == "clicks":
        sort_spec = {"clicks": -1 if reverse else 1, "url": 1}
    elif sort_key == "impressions":
        sort_spec = {"impressions": -1 if reverse else 1, "url": 1}
    elif sort_key == "position":
        sort_spec = {"position": -1 if reverse else 1, "url": 1}
    elif sort_key == "issues_count":
        sort_spec = {"issues_count": -1 if reverse else 1, "url": 1}
    else:
        sort_spec = {"last_crawled": -1 if reverse else 1, "url": 1}

    pipeline = list(base_pipeline)
    pipeline.append(
        {
            "$facet": {
                "items": [
                    {"$sort": sort_spec},
                    {"$skip": max(offset, 0)},
                    {"$limit": max(limit, 0)},
                    {
                        "$project": {
                            "id": "$page_id",
                            "url": 1,
                            "title": 1,
                            "seo_score": 1,
                            "issues_count": 1,
                            "last_crawled": 1,
                            "clicks": 1,
                            "impressions": 1,
                            "position": 1,
                        }
                    },
                ],
                "total": [{"$count": "count"}],
                "summary": [
                    {
                        "$group": {
                            "_id": None,
                            "healthy": {"$sum": {"$cond": [{"$gte": ["$seo_score", 80]}, 1, 0]}},
                            "needs_attention": {
                                "$sum": {
                                    "$cond": [
                                        {"$and": [{"$gte": ["$seo_score", 60]}, {"$lt": ["$seo_score", 80]}]},
                                        1,
                                        0,
                                    ]
                                }
                            },
                            "urgent": {"$sum": {"$cond": [{"$lt": ["$seo_score", 60]}, 1, 0]}},
                        }
                    }
                ],
            }
        }
    )
    snapshot = list(_pages_col(db).aggregate(pipeline))
    bucket = snapshot[0] if snapshot else {}
    raw_items = list(bucket.get("items") or [])
    total = int(((bucket.get("total") or [{}])[0]).get("count") or 0)
    summary_row = (bucket.get("summary") or [{}])[0]
    paged = []
    for item in raw_items:
        score = int(item.get("seo_score") or 0)
        url = str(item.get("url") or "")
        position_raw = item.get("position")
        position = float(position_raw) if isinstance(position_raw, (float, int)) else 0.0
        title = str(item.get("title") or "").strip() or _derive_title(url)
        paged.append(
            {
                "id": str(item.get("id") or ""),
                "url": url,
                "title": title,
                "seo_score": score,
                "health_status": _health_status(score),
                "issues_count": int(item.get("issues_count") or 0),
                "last_crawled": item.get("last_crawled"),
                "clicks": int(item.get("clicks") or 0),
                "impressions": int(item.get("impressions") or 0),
                "position": round(position, 2),
            }
        )
    return {
        "items": paged,
        "total": total,
        "limit": limit,
        "offset": offset,
        "summary": {
            "healthy": int(summary_row.get("healthy") or 0),
            "needs_attention": int(summary_row.get("needs_attention") or 0),
            "urgent": int(summary_row.get("urgent") or 0),
        },
    }


def get_project_overview_stats(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    actions_col = _actions_col(db)
    overview_started = perf_counter()
    latest_scan_match = _latest_completed_scan_action_match(project_id=project_id, db=db)

    pending_actions = actions_col.count_documents({**latest_scan_match, "status": STATUS_PROPOSED})
    approved_actions = actions_col.count_documents({**latest_scan_match, "status": STATUS_APPROVED})
    applied_actions = actions_col.count_documents({**latest_scan_match, "status": STATUS_APPLIED})
    total_actions = actions_col.count_documents(latest_scan_match)
    approved_summary = _summarize_approved_publishability(
        project_id=project_id,
        latest_scan_match=latest_scan_match,
        db=db,
    )

    gsc_latest = list(_gsc_latest_col(db).find({"project_id": project_id}, {"clicks": 1, "impressions": 1}))
    total_clicks = int(sum(float(item.get("clicks") or 0) for item in gsc_latest))
    total_impressions = int(sum(float(item.get("impressions") or 0) for item in gsc_latest))

    # Single enrichment pass: load 25 items for avg_priority, slice top-5 for the widget.
    # Previously this was two separate list_actions_with_priority calls (limit=5 + limit=25),
    # each triggering a full enrichment + scoring pass.
    priority_items, _, _ = list_actions_with_priority(
        project_id=project_id,
        status=STATUS_PROPOSED,
        limit=25,
        offset=0,
        scan_scope=SCAN_SCOPE_LATEST_COMPLETED,
        db=db,
    )
    quick_win_items = priority_items[:5]
    avg_priority_score = (
        round(
            sum(float(item.get("priority_score") or 0) for item in priority_items) / len(priority_items)
        )
        if priority_items
        else 0
    )

    audit_docs = list(
        _audits_col(db).find(
            {"project_id": project_id},
            {"score": 1, "indexability_status": 1},
        )
    )

    # SEO Health Score: average of real audit scores with a small penalty
    # for unresolved actions so the score nudges upward as issues are fixed.
    audit_scores = [int(round(float(a.get("score") or 0))) for a in audit_docs]
    if audit_scores:
        base_score = sum(audit_scores) / len(audit_scores)
        # Penalty: lose up to 15 pts proportional to pending / total actions
        action_penalty = round((pending_actions / total_actions) * 15) if total_actions > 0 else 0
        seo_health_score = max(0, min(100, round(base_score - action_penalty)))
    else:
        seo_health_score = 0

    indexability_summary = _summarize_indexability(audit_docs)

    day_keys = []
    now = utc_now().date()
    for i in range(6, -1, -1):
        day = now - timedelta(days=i)
        day_keys.append(day.isoformat())
    trend_map = _aggregate_daily_gsc_history(project_id=project_id, day_keys=day_keys, db=db)

    traffic_trend = [
        {"date": day_key, "clicks": trend_map[day_key]["clicks"], "impressions": trend_map[day_key]["impressions"]}
        for day_key in day_keys
    ]

    issue_type_pipeline = [
        {"$match": {**latest_scan_match, "status": STATUS_PROPOSED}},
        {"$group": {"_id": "$type", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 8},
    ]
    issues_by_type = [
        {"type": str(item.get("_id") or "UNKNOWN"), "count": int(item.get("count") or 0)}
        for item in actions_col.aggregate(issue_type_pipeline)
    ]

    quick_wins = []
    for action in quick_win_items:
        score = float(action.get("priority_score") or 0)
        if score >= 80:
            impact = "High click-through improvement"
        elif score >= 60:
            impact = "Medium SEO impact"
        else:
            impact = "Low effort optimization"
        quick_wins.append(
            {
                "id": action.get("id"),
                "url": action.get("url", ""),
                "type": action.get("type", ""),
                "priority_score": round(score, 1),
                "potential_impact": impact,
            }
        )

    payload = {
        "seo_health_score": seo_health_score,
        "kpis": {
            "pending_actions": pending_actions,
            "approved_actions": approved_actions,
            "applied_actions": applied_actions,
            "total_clicks": total_clicks,
            "total_impressions": total_impressions,
            "avg_priority_score": avg_priority_score,
        },
        "recommendation_metrics": {
            "pending_actions": pending_actions,
            "approved_actions": approved_actions,
            "applied_actions": applied_actions,
            "avg_priority_score": avg_priority_score,
            "ready_to_publish_actions": approved_summary["ready_to_publish_actions"],
            "scheduled_actions": approved_summary["scheduled_actions"],
            "running_actions": approved_summary["running_actions"],
            "blocked_reaudit_actions": approved_summary["blocked_reaudit_actions"],
            "blocked_quality_gate_actions": approved_summary["blocked_quality_gate_actions"],
            "manual_review_actions": approved_summary["manual_review_actions"],
        },
        "project_search_metrics": {
            "total_clicks": total_clicks,
            "total_impressions": total_impressions,
        },
        "traffic_trend": traffic_trend,
        "issues_by_type": issues_by_type,
        "quick_wins": quick_wins,
        "indexability_summary": indexability_summary,
        "measured_impact": get_overview_measured_impact_state(project_id=project_id, db=db),
        "search_visibility": get_overview_search_visibility_state(project_id=project_id, db=db),
    }
    logger.info(
        "overview_stats project_id=%s timings_ms=%s",
        project_id,
        {"total": round((perf_counter() - overview_started) * 1000, 2)},
    )
    return payload


def _summarize_approved_publishability(
    *,
    project_id: str,
    latest_scan_match: dict[str, Any],
    db: Optional[Database] = None,
) -> dict[str, int]:
    approved_actions = [
        normalized
        for doc in _actions_col(db).find({**latest_scan_match, "status": STATUS_APPROVED})
        if (normalized := with_id(doc)) is not None
    ]
    if not approved_actions:
        return {
            "ready_to_publish_actions": 0,
            "scheduled_actions": 0,
            "running_actions": 0,
            "blocked_reaudit_actions": 0,
            "blocked_quality_gate_actions": 0,
            "manual_review_actions": 0,
        }

    enriched_actions = enrich_actions_with_write_policy(project_id=project_id, items=approved_actions, db=db)
    action_ids = [str(item.get("id") or "") for item in enriched_actions if str(item.get("id") or "")]
    active_execution_status: dict[str, str] = {}
    if action_ids:
        for row in _executions_col(db).find(
            {
                "project_id": project_id,
                "action_id": {"$in": action_ids},
                "status": {"$in": ["SCHEDULED", "APPLYING"]},
            },
            {"action_id": 1, "status": 1},
        ):
            action_id = str(row.get("action_id") or "")
            status = str(row.get("status") or "")
            if action_id and status:
                active_execution_status[action_id] = status

    summary = {
        "ready_to_publish_actions": 0,
        "scheduled_actions": 0,
        "running_actions": 0,
        "blocked_reaudit_actions": 0,
        "blocked_quality_gate_actions": 0,
        "manual_review_actions": 0,
    }
    for action in enriched_actions:
        action_id = str(action.get("id") or "")
        active_status = active_execution_status.get(action_id)
        if active_status == "SCHEDULED":
            summary["scheduled_actions"] += 1
            continue
        if active_status == "APPLYING":
            summary["running_actions"] += 1
            continue
        if _approved_action_needs_reaudit(action):
            summary["blocked_reaudit_actions"] += 1
            continue
        if _approved_action_quality_blocked(action):
            summary["blocked_quality_gate_actions"] += 1
            continue
        policy = action.get("write_policy") or {}
        if bool(policy.get("safe")) and str(policy.get("mode") or "") != "manual_review":
            summary["ready_to_publish_actions"] += 1
            continue
        summary["manual_review_actions"] += 1
    return summary


def _approved_action_needs_reaudit(action: dict[str, Any]) -> bool:
    if bool(action.get("needs_reaudit")) or bool(action.get("stale_engine")):
        return True
    return mark_action_needs_reaudit(action, current_engine_version=ENGINE_VERSION)


def _approved_action_quality_blocked(action: dict[str, Any]) -> bool:
    quality_gate = action.get("quality_gate")
    if isinstance(quality_gate, dict):
        if quality_gate.get("visible") is False:
            return True
        if quality_gate.get("snapshot_reliable") is False:
            return True
        if quality_gate.get("payload_safe") is False:
            return True
        if quality_gate.get("publish_eligible") is False:
            return True
    if action.get("snapshot_reliable") is False:
        return True
    if action.get("payload_safe") is False:
        return True
    if action.get("publish_eligible") is False:
        return True
    return False


def _latest_completed_scan_action_match(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    try:
        latest_job = _crawl_jobs_col(db).find_one(
            {
                "project_id": project_id,
                "status": "DONE",
                "stats.actions_created": {"$gt": 0},
            },
            {"finished_at": 1, "updated_at": 1},
            sort=[("finished_at", -1), ("updated_at", -1)],
        )
    except Exception:
        logger.warning("latest_completed_scan_lookup_failed project_id=%s", project_id, exc_info=True)
        return {"project_id": project_id}
    if latest_job is None:
        return {"project_id": project_id}
    return {
        "project_id": project_id,
        "source_job_id": str(latest_job["_id"]),
        "superseded_by_job_id": {"$exists": False},
    }


def _aggregate_weekly_gsc_history(
    *,
    project_id: str,
    week_starts: list[date],
    db: Optional[Database] = None,
) -> dict[date, dict[str, int]]:
    weekly_map = {week_start: {"clicks": 0, "impressions": 0} for week_start in week_starts}
    if not week_starts:
        return weekly_map

    window_start = week_starts[0]
    window_end_exclusive = week_starts[-1] + timedelta(days=7)
    window_start_dt = datetime.combine(window_start, datetime.min.time(), tzinfo=UTC)
    window_end_dt = datetime.combine(window_end_exclusive, datetime.min.time(), tzinfo=UTC)

    # Aggregate directly in Mongo to avoid loading full history in Python memory.
    pipeline = [
        {
            "$match": {
                "project_id": project_id,
                "date": {"$exists": True, "$ne": None},
            }
        },
        {
            "$project": {
                "clicks": {"$toDouble": {"$ifNull": ["$clicks", 0]}},
                "impressions": {"$toDouble": {"$ifNull": ["$impressions", 0]}},
                "parsed_date": {
                    "$switch": {
                        "branches": [
                            {"case": {"$eq": [{"$type": "$date"}, "date"]}, "then": "$date"},
                            {
                                "case": {"$eq": [{"$type": "$date"}, "string"]},
                                "then": {"$dateFromString": {"dateString": "$date", "onError": None, "onNull": None}},
                            },
                        ],
                        "default": None,
                    }
                },
            }
        },
        {"$match": {"parsed_date": {"$ne": None, "$gte": window_start_dt, "$lt": window_end_dt}}},
        {
            "$group": {
                "_id": {
                    "$dateTrunc": {
                        "date": "$parsed_date",
                        "unit": "week",
                        "startOfWeek": "monday",
                        "timezone": "UTC",
                    }
                },
                "clicks": {"$sum": "$clicks"},
                "impressions": {"$sum": "$impressions"},
            }
        },
        {"$project": {"_id": 0, "week_start": "$_id", "clicks": 1, "impressions": 1}},
    ]

    for row in _gsc_history_col(db).aggregate(pipeline):
        week_start_dt = row.get("week_start")
        if not isinstance(week_start_dt, datetime):
            continue
        week_start = week_start_dt.date()
        if week_start not in weekly_map:
            continue
        weekly_map[week_start]["clicks"] = int(round(float(row.get("clicks") or 0)))
        weekly_map[week_start]["impressions"] = int(round(float(row.get("impressions") or 0)))

    return weekly_map


def _aggregate_daily_gsc_history(
    *,
    project_id: str,
    day_keys: list[str],
    db: Optional[Database] = None,
) -> dict[str, dict[str, int]]:
    daily_map = {day_key: {"clicks": 0, "impressions": 0} for day_key in day_keys}
    if not day_keys:
        return daily_map

    window_start = date.fromisoformat(day_keys[0])
    window_end_exclusive = date.fromisoformat(day_keys[-1]) + timedelta(days=1)
    window_start_dt = datetime.combine(window_start, datetime.min.time(), tzinfo=UTC)
    window_end_dt = datetime.combine(window_end_exclusive, datetime.min.time(), tzinfo=UTC)

    pipeline = [
        {
            "$match": {
                "project_id": project_id,
                "date": {"$exists": True, "$ne": None},
            }
        },
        {
            "$project": {
                "clicks": {"$toDouble": {"$ifNull": ["$clicks", 0]}},
                "impressions": {"$toDouble": {"$ifNull": ["$impressions", 0]}},
                "parsed_date": {
                    "$switch": {
                        "branches": [
                            {"case": {"$eq": [{"$type": "$date"}, "date"]}, "then": "$date"},
                            {
                                "case": {"$eq": [{"$type": "$date"}, "string"]},
                                "then": {"$dateFromString": {"dateString": "$date", "onError": None, "onNull": None}},
                            },
                        ],
                        "default": None,
                    }
                },
            }
        },
        {"$match": {"parsed_date": {"$ne": None, "$gte": window_start_dt, "$lt": window_end_dt}}},
        {
            "$group": {
                "_id": {
                    "$dateToString": {
                        "date": "$parsed_date",
                        "format": "%Y-%m-%d",
                        "timezone": "UTC",
                    }
                },
                "clicks": {"$sum": "$clicks"},
                "impressions": {"$sum": "$impressions"},
            }
        },
        {"$project": {"_id": 0, "day_key": "$_id", "clicks": 1, "impressions": 1}},
    ]

    for row in _gsc_history_col(db).aggregate(pipeline):
        day_key = row.get("day_key")
        if not isinstance(day_key, str) or day_key not in daily_map:
            continue
        daily_map[day_key]["clicks"] = int(round(float(row.get("clicks") or 0)))
        daily_map[day_key]["impressions"] = int(round(float(row.get("impressions") or 0)))

    return daily_map


def get_project_insights_performance(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    gsc_latest = list(_gsc_latest_col(db).find({"project_id": project_id}))
    pages = list(_pages_col(db).find({"project_id": project_id}, {"url": 1}))
    page_url_map = {str(doc["_id"]): doc.get("url", "") for doc in pages}

    total_clicks = int(sum(float(item.get("clicks") or 0) for item in gsc_latest))
    total_impressions = int(sum(float(item.get("impressions") or 0) for item in gsc_latest))
    avg_ctr = round((total_clicks / total_impressions) * 100, 2) if total_impressions > 0 else 0.0
    position_values = [float(item.get("position")) for item in gsc_latest if isinstance(item.get("position"), (int, float))]
    avg_position = round(sum(position_values) / len(position_values), 2) if position_values else 0.0

    page_count = max(len(pages), 1)
    visible_pages = sum(bool(float(item.get("impressions") or 0) > 0)
                    for item in gsc_latest)
    avg_visibility = round((visible_pages / page_count) * 100, 1)

    today = datetime.now(UTC).date()
    current_week_monday = today - timedelta(days=today.weekday())
    week_starts = [current_week_monday - timedelta(weeks=i) for i in range(3, -1, -1)]
    weekly_map = _aggregate_weekly_gsc_history(project_id=project_id, week_starts=week_starts, db=db)

    weekly_performance = []
    for index, week_start in enumerate(week_starts, start=1):
        week_clicks = weekly_map[week_start]["clicks"]
        week_impressions = weekly_map[week_start]["impressions"]
        week_ctr = round((week_clicks / week_impressions) * 100, 2) if week_impressions > 0 else 0.0
        weekly_performance.append(
            {
                "week": f"Week {index}",
                "clicks": week_clicks,
                "impressions": week_impressions,
                "ctr": week_ctr,
            }
        )

    if all(item["clicks"] == 0 and item["impressions"] == 0 for item in weekly_performance):
        weekly_performance[-1]["clicks"] = total_clicks
        weekly_performance[-1]["impressions"] = total_impressions
        weekly_performance[-1]["ctr"] = avg_ctr

    top_pages = []
    for metrics in gsc_latest:
        page_id = metrics.get("page_id")
        url = metrics.get("url") or page_url_map.get(page_id, "")
        top_pages.append(
            {
                "url": url,
                "clicks": int(float(metrics.get("clicks") or 0)),
                "impressions": int(float(metrics.get("impressions") or 0)),
            }
        )
    top_pages.sort(key=lambda item: item["impressions"], reverse=True)
    top_pages = top_pages[:10]

    ctr_opportunities = []
    for page in top_pages:
        impressions = int(page["impressions"])
        clicks = int(page["clicks"])
        if impressions <= 0:
            continue
        current_ctr = (clicks / impressions) * 100
        if current_ctr >= 6.0:
            continue
        potential_ctr = min(round(current_ctr * 1.8, 2), 12.0)
        potential_clicks = int(round((impressions * potential_ctr) / 100))
        if potential_clicks <= clicks:
            continue
        ctr_opportunities.append(
            {
                "url": page["url"],
                "current_ctr": round(current_ctr, 2),
                "potential_ctr": potential_ctr,
                "impressions": impressions,
                "current_clicks": clicks,
                "potential_clicks": potential_clicks,
            }
        )
    ctr_opportunities.sort(key=lambda item: item["potential_clicks"] - item["current_clicks"], reverse=True)

    return {
        "kpis": {
            "avg_visibility": avg_visibility,
            "total_clicks": total_clicks,
            "avg_ctr": avg_ctr,
            "avg_position": avg_position,
        },
        "weekly_performance": weekly_performance,
        "top_pages": top_pages[:6],
        "ctr_opportunities": ctr_opportunities[:8],
    }


def _severity_rank(level: str) -> int:
    order = {"fatal": 5, "critical": 4, "high": 3, "medium": 2, "low": 1}
    return order.get(level, 0)


def _normalize_issue_severity(raw: str) -> str:
    value = (raw or "").strip().lower()
    if value in {"fatal", "critical", "high", "medium", "low"}:
        return value
    return "low"


def _summarize_indexability(audits: list[dict[str, Any]]) -> dict[str, int]:
    blocked = 0
    at_risk = 0
    indexable = 0

    for audit in audits:
        status = str(audit.get("indexability_status") or "").upper()
        if status == "BLOCKED":
            blocked += 1
        elif status == "AT_RISK":
            at_risk += 1
        else:
            indexable += 1

    return {
        "blocked": blocked,
        "at_risk": at_risk,
        "indexable": indexable,
    }


def get_project_audit_summary(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    audits = list(
        _audits_col(db).find(
            {"project_id": project_id},
            {
                "page_id": 1,
                "score": 1,
                "issues": 1,
                "visible_issues": 1,
                "suppressed_issues": 1,
                "auditable": 1,
                "audit_suppression_reason": 1,
                "indexability_status": 1,
                "action_candidates_total": 1,
                "action_surfaced_total": 1,
                "action_suppressed_total": 1,
            },
        )
    )
    if not audits:
        return {
            "audit_score": 0,
            "issues_by_severity": [
                {"severity": "fatal", "count": 0},
                {"severity": "critical", "count": 0},
                {"severity": "high", "count": 0},
                {"severity": "medium", "count": 0},
                {"severity": "low", "count": 0},
            ],
            "issue_details": [],
            "indexability_summary": {"blocked": 0, "at_risk": 0, "indexable": 0},
            "action_candidates_total": 0,
            "action_surfaced_total": 0,
            "action_suppressed_total": 0,
            "unreliable_audit_pages": 0,
            "suppressed_issues_total": 0,
            "suppressed_issues_by_reason": {},
            "issue_visibility": _issue_visibility_summary(
                visible_issues_total=0,
                hidden_issues=Counter(),
                unreliable_pages=0,
            ),
        }

    scores = [int(round(float(item.get("score") or 0))) for item in audits]
    audit_score = round(sum(scores) / len(scores)) if scores else 0

    severity_counter: Counter[str] = Counter({"fatal": 0, "critical": 0, "high": 0, "medium": 0, "low": 0})
    grouped: dict[str, dict[str, Any]] = {}
    for audit in audits:
        page_id = audit.get("page_id")
        issues = audit.get("visible_issues") if isinstance(audit.get("visible_issues"), list) else audit.get("issues")
        if not isinstance(issues, list):
            continue
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            severity = _normalize_issue_severity(str(issue.get("severity", "low")))
            severity_counter[severity] += 1

            issue_code = str(issue.get("code") or issue.get("message") or "unknown_issue")
            issue_type = str(issue.get("message") or issue_code)
            item = grouped.setdefault(
                issue_code,
                {
                    "id": issue_code,
                    "type": issue_type,
                    "severity": severity,
                    "affected_pages": set(),
                    "description": issue_type,
                },
            )
            if _severity_rank(severity) > _severity_rank(item["severity"]):
                item["severity"] = severity
            if page_id:
                item["affected_pages"].add(page_id)

    issue_details = [
        {
            "id": grouped_issue["id"],
            "type": grouped_issue["type"],
            "severity": grouped_issue["severity"],
            "affected_pages": len(grouped_issue["affected_pages"]),
            "description": grouped_issue["description"],
        }
        for grouped_issue in grouped.values()
    ]

    issue_details.sort(
        key=lambda item: (
            _severity_rank(str(item.get("severity", "low"))),
            int(item.get("affected_pages", 0)),
        ),
        reverse=True,
    )

    indexability_summary = _summarize_indexability(audits)
    action_candidates_total = sum(int(audit.get("action_candidates_total") or 0) for audit in audits)
    action_surfaced_total = sum(int(audit.get("action_surfaced_total") or 0) for audit in audits)
    action_suppressed_total = sum(int(audit.get("action_suppressed_total") or 0) for audit in audits)
    action_filtered_by_config_total = sum(int(audit.get("action_filtered_by_config_total") or 0) for audit in audits)
    action_filtered_by_payload_total = sum(int(audit.get("action_filtered_by_payload_total") or 0) for audit in audits)
    unreliable_audit_pages = sum(1 for audit in audits if audit.get("auditable") is False)
    suppressed_issue_counter: Counter[str] = Counter()
    for audit in audits:
        suppressed = audit.get("suppressed_issues")
        if not isinstance(suppressed, list):
            continue
        for issue in suppressed:
            if isinstance(issue, dict):
                suppressed_issue_counter[str(issue.get("suppression_reason") or "unknown")] += 1

    return {
        "audit_score": int(audit_score),
        "issues_by_severity": [
            {"severity": "fatal", "count": int(severity_counter["fatal"])},
            {"severity": "critical", "count": int(severity_counter["critical"])},
            {"severity": "high", "count": int(severity_counter["high"])},
            {"severity": "medium", "count": int(severity_counter["medium"])},
            {"severity": "low", "count": int(severity_counter["low"])},
        ],
        "issue_details": issue_details[:50],
        "indexability_summary": indexability_summary,
        "action_candidates_total": int(action_candidates_total),
        "action_surfaced_total": int(action_surfaced_total),
        "action_suppressed_total": int(action_suppressed_total),
        "action_filtered_by_config_total": int(action_filtered_by_config_total),
        "action_filtered_by_payload_total": int(action_filtered_by_payload_total),
        "unreliable_audit_pages": int(unreliable_audit_pages),
        "suppressed_issues_total": int(sum(suppressed_issue_counter.values())),
        "suppressed_issues_by_reason": dict(suppressed_issue_counter),
        "issue_visibility": _issue_visibility_summary(
            visible_issues_total=sum(severity_counter.values()),
            hidden_issues=suppressed_issue_counter,
            unreliable_pages=unreliable_audit_pages,
        ),
    }


def get_project_sidebar_counts(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, int]:
    validate_object_id(project_id, "project_id")
    action_scope = _latest_completed_scan_action_match(project_id=project_id, db=db)
    pending_actions = _actions_col(db).count_documents({**action_scope, "status": STATUS_PROPOSED})
    total_pages = _pages_col(db).count_documents({"project_id": project_id})
    active_crawls = _crawl_jobs_col(db).count_documents(
        {"project_id": project_id, "status": {"$in": ["QUEUED", "RUNNING"]}}
    )
    return {
        "pending_actions": int(pending_actions),
        "total_pages": int(total_pages),
        "active_crawls": int(active_crawls),
    }
