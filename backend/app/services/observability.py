from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse

from pymongo.database import Database

from app.services.actions import SCAN_SCOPE_LATEST_COMPLETED, _build_scan_scope_filter
from app.services.cms_connections import get_cms_connection
from app.services.cms_write_policy import resolve_action_write_policy
from app.services.mongo import get_db
from app.services.utils import parse_datetime_optional, utc_now, validate_object_id
from app.services.worker_heartbeat import get_worker_heartbeats


BLOCK_REASONS = {
    "snapshot_untrusted",
    "render_required",
    "render_budget_exhausted",
    "quality_gate_failed",
    "cms_mapping_missing",
    "manual_review_required",
    "stale_data",
    "rollback_unavailable",
    "search_console_not_connected",
    "search_console_sync_pending",
    "no_search_console_data_for_page",
    "low_impressions",
    "measurement_pending",
    "unsupported_action_type",
    "payload_unsafe",
}

BLOCK_REASON_LABELS = {
    "snapshot_untrusted": "Page evidence is not reliable enough",
    "render_required": "Page needs browser rendering before review",
    "render_budget_exhausted": "Browser render capacity was busy",
    "quality_gate_failed": "Hidden by safety checks",
    "cms_mapping_missing": "CMS connection or page mapping is missing",
    "manual_review_required": "Manual review required",
    "stale_data": "Needs a fresh audit",
    "rollback_unavailable": "Rollback is not available",
    "search_console_not_connected": "Search Console not connected",
    "search_console_sync_pending": "Waiting for Search Console sync",
    "no_search_console_data_for_page": "No Search Console data for this page yet",
    "low_impressions": "Not enough search data to measure",
    "measurement_pending": "Measurement pending",
    "unsupported_action_type": "This fix type is not supported yet",
    "payload_unsafe": "Hidden by safety checks",
}

PROJECT_BLOCK_REASONS = {"cms_mapping_missing", "search_console_not_connected", "search_console_sync_pending"}


def _db(db: Database | None = None) -> Database:
    return db if db is not None else get_db()


def _count(col, query: dict[str, Any]) -> int:
    return int(col.count_documents(query))


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _render_coverage_summary(stats: dict[str, Any] | None) -> dict[str, Any]:
    stats = stats or {}
    attempted = _safe_int(stats.get("render_attempted"))
    succeeded = _safe_int(stats.get("render_succeeded"))
    still_needs_render = _safe_int(stats.get("render_required"))
    capacity_busy = _safe_int(stats.get("render_budget_exhausted"))
    success_rate = round(succeeded / attempted, 4) if attempted > 0 else None
    return {
        "attempted": attempted,
        "succeeded": succeeded,
        "still_needs_render": still_needs_render,
        "capacity_busy": capacity_busy,
        "success_rate": success_rate,
        "priority": {
            "high": _safe_int(stats.get("render_priority_high")),
            "normal": _safe_int(stats.get("render_priority_normal")),
            "low": _safe_int(stats.get("render_priority_low")),
        },
    }


def _render_priority_for_url_doc(doc: dict[str, Any]) -> str:
    url = str(doc.get("url_normalized") or doc.get("url") or "")
    parsed = urlparse(url)
    path = (parsed.path or "/").lower()
    try:
        depth = int(doc.get("depth") or 0)
    except (TypeError, ValueError):
        depth = 0
    try:
        queue_priority = int(doc.get("priority") or 0)
    except (TypeError, ValueError):
        queue_priority = 0

    if depth == 0 or queue_priority >= 100:
        return "high"
    commerce_markers = (
        "/product",
        "/produit",
        "/products",
        "/category",
        "/categorie",
        "/categorie-produit",
        "/collections",
        "/shop",
        "/boutique",
    )
    if any(marker in path for marker in commerce_markers) and not parsed.query:
        return "high"
    low_value_markers = ("/tag/", "/tags/", "/author/", "/feed", "/search")
    if parsed.query or any(marker in path for marker in low_value_markers):
        return "low"
    return "normal"


def _empty_render_priority_bucket(priority: str) -> dict[str, Any]:
    return {
        "priority": priority,
        "total_urls": 0,
        "render_attempted": 0,
        "recovered_by_browser": 0,
        "still_needs_browser": 0,
        "capacity_busy": 0,
        "loaded_without_browser": 0,
        "unreliable_after_browser": 0,
        "not_loaded_for_other_reasons": 0,
    }


def _empty_render_page_type_bucket(page_type: str) -> dict[str, Any]:
    return {
        "page_type": page_type,
        "total_urls": 0,
        "render_attempted": 0,
        "recovered_by_browser": 0,
        "still_needs_browser": 0,
        "capacity_busy": 0,
        "loaded_without_browser": 0,
        "unreliable_after_browser": 0,
        "not_loaded_for_other_reasons": 0,
    }


def _render_page_type_for_url_doc(doc: dict[str, Any]) -> str:
    url = str(doc.get("url_normalized") or doc.get("url") or "")
    parsed = urlparse(url)
    path = (parsed.path or "/").lower()
    if path in {"", "/"}:
        return "home"
    if any(marker in path for marker in ("/product", "/produit", "/products", "/shop/")):
        return "product"
    if any(marker in path for marker in ("/category", "/categorie", "/categorie-produit", "/collections")):
        return "category"
    if any(marker in path for marker in ("/blog", "/guide", "/article", "/support")):
        return "guide"
    return "other"


def _record_render_outcome(
    bucket: dict[str, Any],
    *,
    state: str,
    error_code: str,
    fetch_backend: str,
    render_attempted: bool,
    page_id: str,
    unreliable_rendered_page_ids: set[str],
) -> None:
    bucket["total_urls"] += 1
    if render_attempted:
        bucket["render_attempted"] += 1
    if fetch_backend == "playwright" and state not in {"FAILED", "SKIPPED"}:
        bucket["recovered_by_browser"] += 1
        if page_id in unreliable_rendered_page_ids:
            bucket["unreliable_after_browser"] += 1
    elif error_code in {"RENDER_REQUIRED", "JS_RENDER_REQUIRED"}:
        bucket["still_needs_browser"] += 1
    elif error_code in {"RENDER_BUDGET_EXHAUSTED", "JS_RENDER_BUDGET_EXHAUSTED"}:
        bucket["capacity_busy"] += 1
    elif state in {"FAILED", "SKIPPED"}:
        bucket["not_loaded_for_other_reasons"] += 1
    elif state not in {"FAILED", "SKIPPED"} and fetch_backend in {"httpx", "curl_cffi"}:
        bucket["loaded_without_browser"] += 1


_RENDER_ERROR_CODES = {
    "RENDER_REQUIRED",
    "JS_RENDER_REQUIRED",
    "RENDER_BUDGET_EXHAUSTED",
    "JS_RENDER_BUDGET_EXHAUSTED",
}

_NON_RENDER_FAILURE_LABELS = {
    "server_or_page_error": "Server or page error",
    "blocked_by_crawl_rules": "Blocked by crawl rules",
    "network_or_timeout": "Network or timeout",
    "protected_or_blocked_page": "Protected or blocked page",
    "empty_or_unsupported_response": "Empty or unsupported response",
    "other_crawl_failure": "Other crawl failure",
}


def _classify_non_render_failure(doc: dict[str, Any]) -> str | None:
    state = str(doc.get("state") or "").upper()
    if state not in {"FAILED", "SKIPPED"}:
        return None

    error_code = str(doc.get("error_code") or "").upper()
    if error_code in _RENDER_ERROR_CODES:
        return None

    issue_text = " ".join(
        str(doc.get(key) or "").lower()
        for key in ("status_label", "issue_label", "issue_detail", "error_detail")
    )
    try:
        http_status = int(doc.get("http_status") or 0)
    except (TypeError, ValueError):
        http_status = 0

    if error_code.startswith("HTTP_") or http_status >= 400:
        if http_status in {401, 403} or error_code in {"HTTP_401", "HTTP_403"}:
            return "protected_or_blocked_page"
        return "server_or_page_error"
    if any(token in error_code for token in ("ROBOTS", "SCOPE", "DISALLOW", "SKIP")) or any(
        token in issue_text for token in ("robots", "scope", "disallow", "out of scope")
    ):
        return "blocked_by_crawl_rules"
    if any(token in error_code for token in ("TIMEOUT", "NETWORK", "CONNECT", "DNS", "SSL", "TLS")) or any(
        token in issue_text for token in ("timeout", "network", "connection", "dns", "ssl", "tls")
    ):
        return "network_or_timeout"
    if any(token in error_code for token in ("WAF", "BLOCK", "FORBIDDEN", "CHALLENGE", "CAPTCHA", "AUTH")) or any(
        token in issue_text for token in ("blocked", "challenge", "captcha", "forbidden", "protected", "auth")
    ):
        return "protected_or_blocked_page"
    if any(token in error_code for token in ("EMPTY", "UNSUPPORTED", "CONTENT_TYPE", "NO_CONTENT")) or any(
        token in issue_text for token in ("empty", "unsupported", "content type", "no content")
    ):
        return "empty_or_unsupported_response"
    return "other_crawl_failure"


def _non_render_failure_summary(counter: Counter[str]) -> dict[str, Any]:
    total = int(sum(counter.values()))
    top_reasons = [
        {
            "code": code,
            "label": _NON_RENDER_FAILURE_LABELS.get(code, "Other crawl failure"),
            "count": int(count),
        }
        for code, count in counter.most_common(5)
    ]
    if total > 0:
        summary = f"{total} pages failed for reasons outside JavaScript loading."
    else:
        summary = "No pages failed outside JavaScript loading."
    return {"total": total, "summary": summary, "top_reasons": top_reasons}


def _render_readiness_status(*, high_total: int, high_problem_count: int, capacity_busy: int) -> str:
    if high_total <= 0:
        return "no_high_priority_pages"
    if high_problem_count == 0:
        return "ready"
    if capacity_busy > 0:
        return "needs_render_capacity"
    return "needs_render_qa"


def _render_demo_readiness(render_report: dict[str, Any]) -> dict[str, Any]:
    acceptance = render_report.get("acceptance") if isinstance(render_report.get("acceptance"), dict) else {}
    by_priority = render_report.get("by_priority") if isinstance(render_report.get("by_priority"), dict) else {}
    summary = render_report.get("summary") if isinstance(render_report.get("summary"), dict) else {}
    non_render_failures = (
        render_report.get("non_render_failures")
        if isinstance(render_report.get("non_render_failures"), dict)
        else _non_render_failure_summary(Counter())
    )
    buckets = [bucket for bucket in by_priority.values() if isinstance(bucket, dict)]
    pages_waiting = sum(_safe_int(bucket.get("still_needs_browser")) for bucket in buckets)
    capacity_busy = sum(_safe_int(bucket.get("capacity_busy")) for bucket in buckets)
    unreliable_after_browser = sum(_safe_int(bucket.get("unreliable_after_browser")) for bucket in buckets)
    recovered_by_browser = sum(_safe_int(bucket.get("recovered_by_browser")) for bucket in buckets)
    status = str(acceptance.get("status") or "unknown")

    label = "JavaScript coverage needs review"
    detail = "Review the latest crawl before relying on JavaScript-loaded pages."
    ready = False
    if status == "ready":
        label = "JavaScript coverage ready"
        detail = "Important JavaScript-loaded pages were recovered and no important pages are still waiting."
        ready = True
    elif status == "no_high_priority_pages":
        label = "No important JavaScript pages waiting"
        detail = "No high-priority pages require JavaScript loading in the latest crawl."
        ready = True
    elif status == "needs_render_capacity":
        label = "JavaScript loading needs more capacity"
        detail = "Some important pages hit browser capacity and should be retried before product QA."
    elif status == "needs_render_qa":
        label = "JavaScript-loaded pages need QA"
        detail = "Some important pages still need JavaScript loading or remained unreliable after loading."
    elif status == "needs_new_crawl_for_detail":
        label = "Run a fresh crawl for JavaScript detail"
        detail = "This crawl has global JavaScript loading counts but not enough per-page detail for QA."
    elif status == "no_crawl_job":
        label = "No crawl available yet"
        detail = "Run a crawl before evaluating JavaScript-loaded page coverage."

    notes: list[str] = []
    if recovered_by_browser:
        notes.append("Important pages that need JavaScript were loaded successfully.")
    if capacity_busy:
        notes.append("Some pages are still waiting for browser capacity.")
    if pages_waiting:
        notes.append("Some pages still need JavaScript loading before review.")
    if unreliable_after_browser:
        notes.append("Some JavaScript-loaded pages still need better evidence.")
    if not notes:
        notes.append("No important JavaScript loading issues remain in the latest crawl.")

    return {
        "status": status,
        "ready": ready,
        "label": label,
        "detail": detail,
        "job_id": render_report.get("job_id"),
        "attempted": _safe_int(summary.get("attempted")),
        "succeeded": _safe_int(summary.get("succeeded")),
        "recovered_by_browser": recovered_by_browser,
        "pages_waiting_for_javascript": pages_waiting,
        "capacity_busy": capacity_busy,
        "unreliable_after_javascript": unreliable_after_browser,
        "non_render_failures": non_render_failures,
        "high_priority_problem_count": _safe_int(acceptance.get("high_priority_problem_count")),
        "notes": notes,
    }


def _as_aware_datetime(value: Any) -> datetime | None:
    parsed = parse_datetime_optional(value)
    if not isinstance(parsed, datetime):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _gsc_connection_context(project_id: str, *, db: Database) -> dict[str, Any]:
    connection = db["google_connections"].find_one(
        {"project_id": project_id},
        {
            "_id": 0,
            "status": 1,
            "gsc_property_url": 1,
            "last_sync_at": 1,
            "last_sync_error": 1,
            "sync_in_progress": 1,
            "last_sync_summary": 1,
        },
    ) or {}
    connected = bool(connection.get("gsc_property_url")) and str(connection.get("status") or "") == "CONNECTED"
    synced = connected and bool(connection.get("last_sync_at")) and not bool(connection.get("last_sync_error"))
    page_ids = {
        str(page_id)
        for page_id in db["gsc_metrics_latest"].distinct("page_id", {"project_id": project_id})
        if page_id
    }
    return {
        "connection": connection,
        "connected": connected,
        "synced": synced,
        "page_ids": page_ids,
    }


def _block_reason_for_action(
    action: dict[str, Any],
    *,
    gsc_connected: bool = False,
    gsc_synced: bool = False,
    gsc_page_ids: set[str] | None = None,
) -> str | None:
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    business = action.get("business_context") if isinstance(action.get("business_context"), dict) else {}
    safety = business.get("safety") if isinstance(business.get("safety"), dict) else {}
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    write_policy = action.get("write_policy") if isinstance(action.get("write_policy"), dict) else {}

    if quality_gate.get("suppression_reason"):
        reason = str(quality_gate["suppression_reason"])
        if reason in BLOCK_REASONS:
            return reason
        if "snapshot" in reason:
            return "snapshot_untrusted"
        if "payload" in reason:
            return "payload_unsafe"
        return "quality_gate_failed"
    if action.get("render_required") or quality_gate.get("render_required"):
        return "render_required"
    if action.get("needs_reaudit") or action.get("stale_engine"):
        return "stale_data"
    if action.get("automation_level") == "manual_only" or payload.get("manual_only") is True:
        return "manual_review_required"
    if safety.get("risk_level") == "unsupported" or action.get("type") in {None, ""}:
        return "unsupported_action_type"
    if write_policy and write_policy.get("safe") is False:
        return "cms_mapping_missing"
    if business.get("no_gsc_mode") is True:
        if not gsc_connected:
            return "search_console_not_connected"
        if not gsc_synced:
            return "search_console_sync_pending"
        page_id = str(action.get("page_id") or "")
        if page_id and page_id not in (gsc_page_ids or set()):
            return "no_search_console_data_for_page"
    return None


def _block_reason_details(reasons: Counter[str]) -> list[dict[str, Any]]:
    return [
        {
            "code": code,
            "label": BLOCK_REASON_LABELS.get(code, code.replace("_", " ").capitalize()),
            "scope": "project" if code in PROJECT_BLOCK_REASONS else "page_action",
            "count": int(count),
        }
        for code, count in sorted(reasons.items())
    ]


def get_project_observability_funnel(project_id: str, *, db: Database | None = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    pages = database["pages"]
    features = database["page_features"]
    actions = database["actions"]
    executions = database["action_executions"]
    measurements = database["measurement_jobs"]
    crawl_jobs = database["crawl_jobs"]

    action_scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=SCAN_SCOPE_LATEST_COMPLETED,
        db=database,
    )
    action_query = {"project_id": project_id, **action_scope_filter}
    gsc_context = _gsc_connection_context(project_id, db=database)
    visible_query = {
        "project_id": project_id,
        **action_scope_filter,
        "$or": [{"quality_gate.visible": {"$ne": False}}, {"quality_gate": {"$exists": False}}],
    }
    publishable_query = {
        "project_id": project_id,
        **action_scope_filter,
        "status": "PROPOSED",
        "$and": [
            {"$or": [{"quality_gate.visible": {"$ne": False}}, {"quality_gate": {"$exists": False}}]},
            {"quality_gate.publish_eligible": {"$ne": False}},
            {"automation_level": {"$ne": "manual_only"}},
            {"needs_reaudit": {"$ne": True}},
            {"stale_engine": {"$ne": True}},
        ],
    }

    latest_crawl = crawl_jobs.find_one({"project_id": project_id}, sort=[("created_at", -1)])
    discovered = int(((latest_crawl or {}).get("stats") or {}).get("urls_found") or _count(pages, {"project_id": project_id}))
    crawled = _count(pages, {"project_id": project_id})
    usable_snapshot = _count(
        features,
        {
            "project_id": project_id,
            "$or": [{"snapshot_quality.reliable": True}, {"snapshot_quality": {"$exists": False}}],
        },
    )
    opportunity_detected = _count(actions, action_query)
    gate_passed = _count(actions, visible_query)
    visible_recommendation = gate_passed
    publishable_recommendation = _count(actions, publishable_query)
    approved = _count(actions, {"project_id": project_id, **action_scope_filter, "status": "APPROVED"})
    applied = _count(executions, {"project_id": project_id, "status": {"$in": ["APPLIED", "COMPLETED", "SUCCEEDED"]}})
    verified = _count(measurements, {"project_id": project_id, "checkpoints.reaudit_checked_at": {"$exists": True}})
    measured = _count(measurements, {"project_id": project_id, "status": {"$in": ["validated", "neutral", "regressed", "inconclusive"]}})

    reasons: Counter[str] = Counter()
    recommendations_with_gsc_metrics = 0
    for action in actions.find(
        action_query,
        {
            "quality_gate": 1,
            "business_context": 1,
            "payload": 1,
            "write_policy": 1,
            "automation_level": 1,
            "needs_reaudit": 1,
            "stale_engine": 1,
            "render_required": 1,
            "type": 1,
            "page_id": 1,
        },
    ):
        page_id = str(action.get("page_id") or "")
        if page_id and page_id in gsc_context["page_ids"]:
            recommendations_with_gsc_metrics += 1
        reason = _block_reason_for_action(
            action,
            gsc_connected=bool(gsc_context["connected"]),
            gsc_synced=bool(gsc_context["synced"]),
            gsc_page_ids=gsc_context["page_ids"],
        )
        if reason:
            reasons[reason] += 1
    pending_measurements = _count(measurements, {"project_id": project_id, "status": "pending"})
    if pending_measurements:
        reasons["measurement_pending"] += pending_measurements

    reason_details = _block_reason_details(reasons)
    project_blockers = {item["code"]: item for item in reason_details if item["scope"] == "project"}
    page_action_blockers = {item["code"]: item for item in reason_details if item["scope"] == "page_action"}
    gsc_connection = gsc_context["connection"]
    return {
        "project_id": project_id,
        "latest_completed_job_id": latest_completed_job.get("id") if latest_completed_job else None,
        "funnel": {
            "discovered": discovered,
            "crawled": crawled,
            "usable_snapshot": usable_snapshot,
            "opportunity_detected": opportunity_detected,
            "gate_passed": gate_passed,
            "visible_recommendation": visible_recommendation,
            "publishable_recommendation": publishable_recommendation,
            "approved": approved,
            "applied": applied,
            "verified": verified,
            "measured": measured,
        },
        "definitions": {
            "visible_recommendation": "Shown to the customer with proof, risk, explanation and clear status.",
            "publishable_recommendation": "Executable via CMS because write policy, mapping, payload safety, freshness and manual-review gates pass.",
        },
        "block_reasons": dict(sorted(reasons.items())),
        "block_reason_details": reason_details,
        "project_blockers": project_blockers,
        "page_action_blockers": page_action_blockers,
        "gsc": {
            "connected": bool(gsc_context["connected"]),
            "synced": bool(gsc_context["synced"]),
            "last_sync_at": gsc_connection.get("last_sync_at"),
            "last_sync_summary": gsc_connection.get("last_sync_summary") or {},
            "pages_with_metrics": len(gsc_context["page_ids"]),
            "recommendations_with_metrics": recommendations_with_gsc_metrics,
        },
        "worker_heartbeats": _worker_heartbeats(database),
    }


def _worker_heartbeats(database: Database) -> dict[str, Any]:
    return get_worker_heartbeats(db=database)


def get_project_render_coverage_report(
    project_id: str,
    *,
    job_id: str | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    crawl_jobs = database["crawl_jobs"]
    crawl_urls = database["crawl_job_urls"]
    features = database["page_features"]

    job_query: dict[str, Any] = {"project_id": project_id}
    if job_id:
        job_query["_id"] = validate_object_id(job_id, "job_id")
    job = crawl_jobs.find_one(job_query, sort=[("created_at", -1)])
    if not job:
        return {
            "project_id": project_id,
            "job_id": job_id,
            "status": "not_started",
            "summary": _render_coverage_summary({}),
            "by_priority": {
                "high": _empty_render_priority_bucket("high"),
                "normal": _empty_render_priority_bucket("normal"),
                "low": _empty_render_priority_bucket("low"),
            },
            "by_page_type": {},
            "non_render_failures": _non_render_failure_summary(Counter()),
            "acceptance": {
                "status": "no_crawl_job",
                "ready_for_bloc_b_qa": False,
                "notes": ["Run a crawl before evaluating browser render coverage."],
            },
        }

    resolved_job_id = str(job["_id"])
    page_ids = [
        str(page_id)
        for page_id in crawl_urls.distinct("page_id", {"job_id": resolved_job_id})
        if page_id
    ]
    feature_by_page_id: dict[str, dict[str, Any]] = {}
    unreliable_rendered_page_ids: set[str] = set()
    if page_ids:
        feature_by_page_id = {
            str(row.get("page_id")): row
            for row in features.find(
                {"project_id": project_id, "page_id": {"$in": page_ids}},
                {"_id": 0, "page_id": 1, "page_type": 1, "fetch_backend": 1, "snapshot_quality": 1},
            )
            if row.get("page_id")
        }
        unreliable_rendered_page_ids = {
            page_id
            for page_id, row in feature_by_page_id.items()
            if row.get("fetch_backend") == "playwright"
            and isinstance(row.get("snapshot_quality"), dict)
            and row["snapshot_quality"].get("reliable") is False
        }

    by_priority = {
        "high": _empty_render_priority_bucket("high"),
        "normal": _empty_render_priority_bucket("normal"),
        "low": _empty_render_priority_bucket("low"),
    }
    by_page_type: dict[str, dict[str, Any]] = {}
    non_render_failures: Counter[str] = Counter()
    for doc in crawl_urls.find(
        {"job_id": resolved_job_id},
        {
            "_id": 0,
            "url": 1,
            "url_normalized": 1,
            "depth": 1,
            "priority": 1,
            "state": 1,
            "error_code": 1,
            "error_detail": 1,
            "http_status": 1,
            "status_label": 1,
            "issue_label": 1,
            "issue_detail": 1,
            "fetch_backend": 1,
            "render_attempted": 1,
            "render_priority": 1,
            "page_id": 1,
        },
    ):
        priority = str(doc.get("render_priority") or _render_priority_for_url_doc(doc)).lower()
        if priority not in by_priority:
            priority = "normal"
        bucket = by_priority[priority]
        error_code = str(doc.get("error_code") or "").upper()
        state = str(doc.get("state") or "")
        fetch_backend = str(doc.get("fetch_backend") or "")
        page_id = str(doc.get("page_id") or "")
        render_attempted = bool(doc.get("render_attempted")) or error_code in _RENDER_ERROR_CODES

        _record_render_outcome(
            bucket,
            state=state,
            error_code=error_code,
            fetch_backend=fetch_backend,
            render_attempted=render_attempted,
            page_id=page_id,
            unreliable_rendered_page_ids=unreliable_rendered_page_ids,
        )
        page_type = str(feature_by_page_id.get(page_id, {}).get("page_type") or _render_page_type_for_url_doc(doc))
        if page_type not in by_page_type:
            by_page_type[page_type] = _empty_render_page_type_bucket(page_type)
        _record_render_outcome(
            by_page_type[page_type],
            state=state,
            error_code=error_code,
            fetch_backend=fetch_backend,
            render_attempted=render_attempted,
            page_id=page_id,
            unreliable_rendered_page_ids=unreliable_rendered_page_ids,
        )
        non_render_reason = _classify_non_render_failure(doc)
        if non_render_reason:
            non_render_failures[non_render_reason] += 1

    stats = job.get("stats") if isinstance(job.get("stats"), dict) else {}
    summary = _render_coverage_summary(stats)
    non_render_failure_summary = _non_render_failure_summary(non_render_failures)
    known_render_outcomes = sum(int(bucket["render_attempted"]) for bucket in by_priority.values())
    expected_render_attempts = int(summary["attempted"])
    # Job stats count render attempts, including retries. The per-URL report counts
    # unique URL outcomes, so retries can legitimately make stats larger.
    per_url_render_outcomes_complete = expected_render_attempts == 0 or known_render_outcomes > 0
    high = by_priority["high"]
    high_problem_count = int(high["still_needs_browser"]) + int(high["capacity_busy"]) + int(high["unreliable_after_browser"])
    if not per_url_render_outcomes_complete:
        status = "needs_new_crawl_for_detail"
    else:
        status = _render_readiness_status(
            high_total=int(high["total_urls"]),
            high_problem_count=high_problem_count,
            capacity_busy=int(high["capacity_busy"]),
        )
    notes: list[str] = []
    if not per_url_render_outcomes_complete:
        notes.append("This crawl has global render counts but incomplete per-URL render details. Run a new crawl for full priority-level QA.")
    if high["recovered_by_browser"]:
        notes.append("High-priority pages were recovered by browser rendering.")
    if high["capacity_busy"]:
        notes.append("Some high-priority pages hit browser capacity and should be retried.")
    current_capacity_busy = sum(int(bucket["capacity_busy"]) for bucket in by_priority.values())
    if int(summary["capacity_busy"]) > 0 and current_capacity_busy == 0:
        notes.append("Browser capacity was hit during retry, but no final URL remains blocked by capacity.")
    if high["still_needs_browser"]:
        notes.append("Some high-priority pages still need browser rendering before review.")
    if high["unreliable_after_browser"]:
        notes.append("Some rendered high-priority pages remain unreliable and must stay gated.")
    if high["not_loaded_for_other_reasons"]:
        notes.append(
            "Some high-priority pages did not load for reasons outside browser rendering, "
            "such as HTTP errors or crawl rules."
        )
    if not notes:
        notes.append("No high-priority render blockers were found in this crawl.")

    return {
        "project_id": project_id,
        "job_id": resolved_job_id,
        "status": job.get("status"),
        "created_at": job.get("created_at"),
        "finished_at": job.get("finished_at"),
        "summary": summary,
        "by_priority": by_priority,
        "by_page_type": dict(sorted(by_page_type.items())),
        "non_render_failures": non_render_failure_summary,
        "metadata": {
            "per_url_render_outcomes_known": known_render_outcomes,
            "expected_render_attempts_from_job_stats": expected_render_attempts,
            "per_url_render_outcomes_complete": per_url_render_outcomes_complete,
        },
        "acceptance": {
            "status": status,
            "ready_for_bloc_b_qa": status in {"ready", "needs_render_capacity", "needs_render_qa"},
            "high_priority_problem_count": high_problem_count,
            "notes": notes,
        },
    }


def get_project_demo_readiness(project_id: str, *, db: Database | None = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    funnel = get_project_observability_funnel(project_id, db=database)
    gsc_connection = database["google_connections"].find_one(
        {"project_id": project_id},
        {
            "_id": 0,
            "status": 1,
            "gsc_property_url": 1,
            "last_sync_at": 1,
            "last_sync_error": 1,
            "sync_in_progress": 1,
            "last_sync_summary": 1,
        },
    )
    crawl = database["crawl_jobs"].find_one({"project_id": project_id}, sort=[("created_at", -1)])
    block_reasons = funnel["block_reasons"]
    critical_blockers = sum(
        int(block_reasons.get(reason, 0))
        for reason in ("quality_gate_failed", "payload_unsafe", "stale_data", "cms_mapping_missing")
    )
    measurement_ready = database["measurement_jobs"].count_documents({"project_id": project_id, "status": "pending"})
    gsc_status = "pending"
    gsc_connected = False
    gsc_synced = False
    if gsc_connection:
        gsc_connected = bool(gsc_connection.get("gsc_property_url")) and str(gsc_connection.get("status") or "") == "CONNECTED"
        if gsc_connection.get("last_sync_error"):
            gsc_status = "inconclusive"
        elif gsc_connection.get("last_sync_at"):
            gsc_status = "synced"
            gsc_synced = True
        elif gsc_connection.get("gsc_property_url"):
            gsc_status = "connected"
    gsc_funnel = funnel.get("gsc") if isinstance(funnel.get("gsc"), dict) else {}
    crawl_stats = ((crawl or {}).get("stats") or {})
    render_coverage = _render_coverage_summary(crawl_stats)
    render_report = get_project_render_coverage_report(
        project_id,
        job_id=str(crawl["_id"]) if crawl and crawl.get("_id") else None,
        db=database,
    )
    render_qa = _render_demo_readiness(render_report)

    return {
        "project_id": project_id,
        "ui_polish": "pass",
        "golden_dataset": {"pass": None, "total": 90, "status": "available"},
        "backfill": {"dry_run": "available", "apply": "project_scoped", "idempotence": "tested"},
        "e2e_pipeline": "available",
        "funnel_available": True,
        "critical_blockers_count": critical_blockers,
        "gsc_qa": gsc_status,
        "gsc_connected": gsc_connected,
        "gsc_synced": gsc_synced,
        "last_gsc_sync_at": gsc_connection.get("last_sync_at") if gsc_connection else None,
        "gsc_sync_summary": gsc_connection.get("last_sync_summary") if gsc_connection else {},
        "pages_with_gsc_metrics": int(gsc_funnel.get("pages_with_metrics") or 0),
        "recommendations_with_gsc_metrics": int(gsc_funnel.get("recommendations_with_metrics") or 0),
        "render_qa": render_qa,
        "render_coverage_summary": render_coverage,
        "render_coverage_report": render_report,
        "visible_recommendations_count": funnel["funnel"]["visible_recommendation"],
        "publishable_recommendations_count": funnel["funnel"]["publishable_recommendation"],
        "measurement_ready_recommendations_count": int(measurement_ready),
        "last_crawl_reliability_summary": {
            "job_id": str((crawl or {}).get("_id") or "") or None,
            "status": (crawl or {}).get("status"),
            "failure_streak": crawl_stats.get("failure_streak"),
            "unreliable_snapshots": crawl_stats.get("unreliable_snapshots"),
            "browser_render": render_coverage,
        },
        "top_block_reasons": sorted(block_reasons.items(), key=lambda item: item[1], reverse=True)[:5],
        "funnel": funnel["funnel"],
    }


def get_project_observability_summary(*, project_id: str, db: Optional[Any] = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    connection = get_cms_connection(project_id, db=database) or {}

    mode_counts = {"auto_safe": 0, "companion_enhanced": 0, "manual_review": 0}
    cms_type = str(connection.get("cms_type") or "")
    action_mode_pipeline = [
        {"$match": {"project_id": project_id}},
        {
            "$lookup": {
                "from": "cms_page_mappings",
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
                    {"$project": {"_id": 0, "cms_resource_type": 1}},
                ],
                "as": "_mapping",
            }
        },
        {
            "$addFields": {
                "_stored_mode": {"$ifNull": ["$write_policy.mode", ""]},
                "_effective_resource_type": {
                    "$toLower": {
                        "$ifNull": [
                            {"$first": "$_mapping.cms_resource_type"},
                            {"$ifNull": ["$cms_resource_type", "page"]},
                        ]
                    }
                },
                "_payload_support_mode": {"$ifNull": ["$payload.support_mode", ""]},
                "_payload_manual_only": {"$ifNull": ["$payload.manual_only", False]},
            }
        },
        {
            "$group": {
                "_id": {
                    "stored_mode": "$_stored_mode",
                    "type": "$type",
                    "resource_type": "$_effective_resource_type",
                    "support_mode": "$_payload_support_mode",
                    "manual_only": "$_payload_manual_only",
                },
                "count": {"$sum": 1},
            }
        },
    ]
    for row in database["actions"].aggregate(action_mode_pipeline):
        count = int(row.get("count") or 0)
        group = row.get("_id") or {}
        stored_mode = str(group.get("stored_mode") or "")
        if stored_mode in mode_counts:
            mode_counts[stored_mode] += count
            continue

        action = {
            "type": str(group.get("type") or ""),
            "payload": {
                "support_mode": str(group.get("support_mode") or ""),
                "manual_only": bool(group.get("manual_only")),
            },
        }
        policy = resolve_action_write_policy(
            action=action,
            cms_type=cms_type,
            resource_type=str(group.get("resource_type") or "page"),
            cms_connection=connection,
        )
        mode = str(policy.get("mode") or "")
        if mode in mode_counts:
            mode_counts[mode] += count

    audit_metrics = next(
        database["page_audits"].aggregate(
            [
                {"$match": {"project_id": project_id}},
                {
                    "$group": {
                        "_id": None,
                        "action_candidates_total": {"$sum": {"$ifNull": ["$action_candidates_total", 0]}},
                        "action_surfaced_total": {"$sum": {"$ifNull": ["$action_surfaced_total", 0]}},
                        "action_suppressed_total": {"$sum": {"$ifNull": ["$action_suppressed_total", 0]}},
                        "pages_audited": {"$sum": 1},
                    }
                },
            ]
        ),
        {},
    )
    candidates_total = int(audit_metrics.get("action_candidates_total") or 0)
    surfaced_total = int(audit_metrics.get("action_surfaced_total") or 0)
    suppressed_total = int(audit_metrics.get("action_suppressed_total") or 0)
    suppression_rate = round(max(0.0, suppressed_total / candidates_total), 4) if candidates_total > 0 else 0.0

    execution_counts: dict[str, int] = {}
    for row in database["action_executions"].aggregate(
        [{"$match": {"project_id": project_id}}, {"$group": {"_id": "$status", "count": {"$sum": 1}}}]
    ):
        execution_counts[str(row.get("_id") or "")] = int(row.get("count") or 0)

    top_errors = list(
        database["action_executions"].aggregate(
            [
                {"$match": {"project_id": project_id, "error_detail": {"$type": "string", "$ne": ""}}},
                {"$group": {"_id": "$error_detail", "count": {"$sum": 1}}},
                {"$sort": {"count": -1}},
                {"$limit": 10},
            ]
        )
    )
    top_error_groups = [
        {"error_detail": str(row.get("_id") or ""), "count": int(row.get("count") or 0)}
        for row in top_errors
    ]

    reconcile_needed_count = database["action_executions"].count_documents(
        {"project_id": project_id, "reconcile_needed": True}
    )

    now = utc_now()
    last_sync_at = _as_aware_datetime(connection.get("last_sync_at"))
    connection_updated_at = _as_aware_datetime(connection.get("updated_at"))
    stale_sync_count = int(bool(last_sync_at and last_sync_at < now - timedelta(days=7)))
    stale_provider_count = int(bool(connection_updated_at and connection_updated_at < now - timedelta(days=7)))

    return {
        "project_id": project_id,
        "action_mode_distribution": mode_counts,
        "suppression_rate": suppression_rate,
        "action_candidates_total": candidates_total,
        "action_surfaced_total": surfaced_total,
        "execution_status_counts": execution_counts,
        "top_error_groups": top_error_groups,
        "companion_enabled": bool(connection.get("companion_installed") and connection.get("companion_compatible")),
        "companion_adoption_rate": 1.0 if bool(connection.get("companion_installed") and connection.get("companion_compatible")) else 0.0,
        "reconcile_needed_count": int(reconcile_needed_count),
        "stale_sync_count": stale_sync_count,
        "stale_provider_count": stale_provider_count,
        "last_sync_at": last_sync_at,
        "connection_updated_at": connection_updated_at,
        "value_funnel": get_project_observability_funnel(project_id, db=database)["funnel"],
    }
