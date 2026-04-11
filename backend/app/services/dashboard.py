from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from pymongo.collection import Collection
from pymongo.database import Database

from app.services.actions import (
    STATUS_APPLIED,
    STATUS_APPROVED,
    STATUS_PROPOSED,
    STATUS_REJECTED,
    list_actions_with_priority,
)
from app.services.impact_summary_service import get_overview_measured_impact_state
from app.services.mongo import get_db
from app.services.search_visibility_service import get_overview_search_visibility_state
from app.services.utils import parse_datetime_or, updated_at_sort_key, utc_now, validate_object_id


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


def _gsc_latest_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["gsc_metrics_latest"]


def _gsc_history_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["gsc_metrics_history"]


def _crawl_jobs_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["crawl_jobs"]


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


def _priority_sort_key(action: dict[str, Any]) -> tuple[float, datetime]:
    return (
        float(action.get("priority_score") or 0),
        updated_at_sort_key(action.get("updated_at")),
    )


def _load_prioritized_actions(
    *,
    project_id: str,
    statuses: list[str],
    db: Optional[Database] = None,
    limit_per_status: int = 1000,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for status in statuses:
        items.extend(
            list_actions_with_priority(
                project_id=project_id,
                status=status,
                limit=limit_per_status,
                offset=0,
                db=db,
            )
        )
    items.sort(key=_priority_sort_key, reverse=True)
    return items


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
    page_query: dict[str, Any] = {"project_id": project_id}
    if search:
        page_query["url"] = {"$regex": re.escape(search), "$options": "i"}

    raw_pages = list(_pages_col(db).find(page_query, {"html": 0}))
    if not raw_pages:
        return {"items": [], "total": 0}

    page_ids = [str(doc["_id"]) for doc in raw_pages]

    audits_map: dict[str, dict[str, Any]] = {
        audit.get("page_id"): audit
        for audit in _audits_col(db).find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "score": 1, "issues": 1},
        )
    }

    features_map: dict[str, str] = {}
    for feature in _features_col(db).find(
        {"project_id": project_id, "page_id": {"$in": page_ids}},
        {"page_id": 1, "title": 1},
    ):
        title = feature.get("title")
        if isinstance(title, str) and title.strip():
            features_map[feature.get("page_id")] = title.strip()

    gsc_map: dict[str, dict[str, Any]] = {
        metrics.get("page_id"): metrics
        for metrics in _gsc_latest_col(db).find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "clicks": 1, "impressions": 1, "position": 1},
        )
    }

    proposed_counts: Counter[str] = Counter()
    pipeline = [
        {"$match": {"project_id": project_id, "status": STATUS_PROPOSED, "page_id": {"$in": page_ids}}},
        {"$group": {"_id": "$page_id", "count": {"$sum": 1}}},
    ]
    for row in _actions_col(db).aggregate(pipeline):
        proposed_counts[row["_id"]] = int(row.get("count", 0))

    enriched: list[dict[str, Any]] = []
    for page_doc in raw_pages:
        page_id = str(page_doc["_id"])
        audit_doc = audits_map.get(page_id, {})
        gsc_doc = gsc_map.get(page_id, {})

        score = int(round(float(audit_doc.get("score") or _score_from_status_code(page_doc.get("status_code")))))
        issues = audit_doc.get("issues")
        issues_count = len(issues) if isinstance(issues, list) else int(proposed_counts.get(page_id, 0))

        clicks = int(float(gsc_doc.get("clicks") or 0))
        impressions = int(float(gsc_doc.get("impressions") or 0))
        position_raw = gsc_doc.get("position")
        position = float(position_raw) if isinstance(position_raw, (float, int)) else 0.0

        enriched.append(
            {
                "id": page_id,
                "url": page_doc.get("url", ""),
                "title": features_map.get(page_id) or _derive_title(page_doc.get("url", "")),
                "seo_score": score,
                "health_status": _health_status(score),
                "issues_count": issues_count,
                "last_crawled": page_doc.get("updated_at") or page_doc.get("created_at"),
                "clicks": clicks,
                "impressions": impressions,
                "position": round(position, 2),
            }
        )

    reverse = order.lower() != "asc"
    sort_key = sort_by.lower()
    if sort_key == "url":
        enriched.sort(key=lambda item: str(item.get("url", "")).lower(), reverse=reverse)
    elif sort_key in {"score", "seo_score"}:
        enriched.sort(key=lambda item: int(item.get("seo_score", 0)), reverse=reverse)
    elif sort_key == "clicks":
        enriched.sort(key=lambda item: int(item.get("clicks", 0)), reverse=reverse)
    elif sort_key == "impressions":
        enriched.sort(key=lambda item: int(item.get("impressions", 0)), reverse=reverse)
    elif sort_key == "position":
        enriched.sort(key=lambda item: float(item.get("position", 0.0)), reverse=reverse)
    elif sort_key == "issues_count":
        enriched.sort(key=lambda item: int(item.get("issues_count", 0)), reverse=reverse)
    else:
        enriched.sort(key=lambda item: parse_datetime_or(item.get("last_crawled"), utc_now()), reverse=reverse)

    total = len(enriched)
    paged = enriched[offset : offset + limit]
    return {"items": paged, "total": total}


def get_project_overview_stats(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    actions_col = _actions_col(db)

    pending_actions = actions_col.count_documents({"project_id": project_id, "status": STATUS_PROPOSED})
    approved_actions = actions_col.count_documents({"project_id": project_id, "status": STATUS_APPROVED})
    applied_actions = actions_col.count_documents({"project_id": project_id, "status": STATUS_APPLIED})
    total_actions = actions_col.count_documents({"project_id": project_id})

    prioritized = _load_prioritized_actions(
        project_id=project_id,
        statuses=[STATUS_PROPOSED, STATUS_APPROVED, STATUS_APPLIED, STATUS_REJECTED],
        db=db,
        limit_per_status=1000,
    )
    proposed_prioritized = [item for item in prioritized if item.get("status") == STATUS_PROPOSED]

    gsc_latest = list(_gsc_latest_col(db).find({"project_id": project_id}, {"clicks": 1, "impressions": 1}))
    total_clicks = int(sum(float(item.get("clicks") or 0) for item in gsc_latest))
    total_impressions = int(sum(float(item.get("impressions") or 0) for item in gsc_latest))
    avg_priority_score = (
        round(sum(float(item.get("priority_score") or 0) for item in prioritized) / len(prioritized))
        if prioritized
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

    issues_counter = Counter(item.get("type", "UNKNOWN") for item in proposed_prioritized)
    issues_by_type = [
        {"type": issue_type, "count": count}
        for issue_type, count in issues_counter.most_common(8)
    ]

    quick_wins = []
    for action in proposed_prioritized[:5]:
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

    return {
        "seo_health_score": seo_health_score,
        "kpis": {
            "pending_actions": pending_actions,
            "approved_actions": approved_actions,
            "applied_actions": applied_actions,
            "total_clicks": total_clicks,
            "total_impressions": total_impressions,
            "avg_priority_score": avg_priority_score,
        },
        "traffic_trend": traffic_trend,
        "issues_by_type": issues_by_type,
        "quick_wins": quick_wins,
        "indexability_summary": indexability_summary,
        "measured_impact": get_overview_measured_impact_state(project_id=project_id, db=db),
        "search_visibility": get_overview_search_visibility_state(project_id=project_id, db=db),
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
    audits = list(_audits_col(db).find({"project_id": project_id}, {"page_id": 1, "score": 1, "issues": 1, "indexability_status": 1}))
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
        }

    scores = [int(round(float(item.get("score") or 0))) for item in audits]
    audit_score = round(sum(scores) / len(scores)) if scores else 0

    severity_counter: Counter[str] = Counter({"fatal": 0, "critical": 0, "high": 0, "medium": 0, "low": 0})
    grouped: dict[str, dict[str, Any]] = {}
    for audit in audits:
        page_id = audit.get("page_id")
        issues = audit.get("issues")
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
    }


def get_project_sidebar_counts(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, int]:
    validate_object_id(project_id, "project_id")
    pending_actions = _actions_col(db).count_documents({"project_id": project_id, "status": STATUS_PROPOSED})
    total_pages = _pages_col(db).count_documents({"project_id": project_id})
    active_crawls = _crawl_jobs_col(db).count_documents(
        {"project_id": project_id, "status": {"$in": ["QUEUED", "RUNNING"]}}
    )
    return {
        "pending_actions": int(pending_actions),
        "total_pages": int(total_pages),
        "active_crawls": int(active_crawls),
    }
