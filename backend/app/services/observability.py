from __future__ import annotations

import hashlib
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import unquote, urlparse, urlunparse

from pymongo.database import Database

from app.services.actions import SCAN_SCOPE_LATEST_COMPLETED, STATUS_APPROVED, _build_scan_scope_filter
from app.services.apply_v0 import (
    APPLY_V0_SUPPORTED_ACTION_TYPES,
    APPLY_V0_TAXONOMY_META_BLOCK_REASON,
    apply_v0_text_suggestion_block_reason,
    approved_apply_v0_action_ids,
    strong_apply_v0_alt_suggestion,
)
from app.services.cms_connections import get_cms_connection
from app.services.cms_companion import is_wordpress_companion_taxonomy_seo_compatible
from app.services.cms_write_policy import resolve_action_write_policy
from app.services.meta_description_quality_policy import META_DESCRIPTION_MIN_CANDIDATE_SCORE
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
    "media_target_not_resolved",
    "alt_text_suggestion_missing",
    "alt_text_decorative_review",
    "alt_text_media_matched_review",
    "quality_gate_needs_refresh",
    "schema_preview_only",
    "schema_write_path_disabled",
    "product_schema_partial_preview",
    "product_schema_needs_verified_offer_data",
    "product_schema_review_required",
    "publishable_but_not_visible",
    "publishable_but_not_reviewable",
    "measured_without_applied_execution",
    "measurement_pending_without_applied_execution",
    "product_schema_publishable",
    "product_schema_write_ready",
    "low_confidence_schema_preview_fact",
    "not_in_review_queue",
    "not_apply_v0_candidate",
    "cms_connection_missing",
    "write_policy_not_safe",
    "alt_text_targets_missing",
    "weak_proposed_text",
    "meta_description_generic",
    "meta_description_unverified_claim",
    "meta_description_entity_mismatch",
    "meta_description_too_short",
    "meta_description_title_like",
    "meta_description_quality_score_missing",
    "meta_description_quality_score_low",
    "category_meta_public_verification_pending",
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
    "media_target_not_resolved": "Image is not matched to a site media item yet",
    "alt_text_suggestion_missing": "Needs a specific alt-text suggestion",
    "alt_text_decorative_review": "Likely logo or decorative image",
    "alt_text_media_matched_review": "Image matched to WordPress media and needs review",
    "quality_gate_needs_refresh": "Needs a fresh audit before it can be published",
    "schema_preview_only": "Product Schema is preview only",
    "schema_write_path_disabled": "Product Schema publishing is disabled for now",
    "product_schema_partial_preview": "Product Schema preview is missing verified fields",
    "product_schema_needs_verified_offer_data": "Needs verified price and currency for Product Schema review",
    "product_schema_review_required": "Product Schema needs manual review before it can be published",
    "publishable_but_not_visible": "Publishable recommendation is not visible",
    "publishable_but_not_reviewable": "Publishable recommendation is not in review",
    "measured_without_applied_execution": "Measurement exists without an applied execution",
    "measurement_pending_without_applied_execution": "Pending measurement exists without an applied execution",
    "product_schema_publishable": "Product Schema is unexpectedly publishable",
    "product_schema_write_ready": "Product Schema write path is unexpectedly enabled",
    "low_confidence_schema_preview_fact": "Product Schema preview used a low-confidence fact",
    "not_publishable_policy": "Not ready to publish yet",
    "not_in_review_queue": "Not waiting for review",
    "not_apply_v0_candidate": "Not part of the first controlled publish test",
    "cms_connection_missing": "CMS is not connected",
    "write_policy_not_safe": "Write target is not safe for this test",
    "alt_text_targets_missing": "Image target is not ready",
    "weak_proposed_text": "Suggested text needs review",
    "meta_description_generic": "Meta description is too generic",
    "meta_description_unverified_claim": "Meta description uses a claim SmartGEO cannot verify",
    "meta_description_entity_mismatch": "Meta description does not match the page",
    "meta_description_too_short": "Meta description needs more useful detail",
    "meta_description_title_like": "Meta description looks like a title",
    "meta_description_quality_score_missing": "Meta description needs a quality score before review",
    "meta_description_quality_score_low": "Meta description is not specific enough for review yet",
    "category_meta_public_verification_pending": "Category meta needs live result verification",
}

PROJECT_BLOCK_REASONS = {"cms_mapping_missing", "search_console_not_connected", "search_console_sync_pending"}
_COMMERCE_SNIPPET_ACTIONS = {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"}
_APPLY_V0_ACTION_TYPES = set(APPLY_V0_SUPPORTED_ACTION_TYPES)
_APPLY_V0_ACTION_LABELS = {
    "UPDATE_META_DESCRIPTION": "Meta description",
    "UPDATE_TITLE": "Meta title",
    "ADD_ALT_TEXT": "Image alt text",
}
_APPLY_V0_ACTION_ORDER = {
    "UPDATE_META_DESCRIPTION": 0,
    "UPDATE_TITLE": 1,
    "ADD_ALT_TEXT": 2,
}
_APPLY_V0_REASON_GROUP_LABELS = {
    "ready": "Ready for dry-run approval",
    "wordpress_setup": "WordPress setup",
    "draft_or_target_quality": "Draft or target quality",
    "safety_or_freshness": "Safety or fresh scan",
    "already_reviewed_or_not_waiting": "Already reviewed or not waiting",
    "outside_v0_scope": "Outside Apply V0 scope",
    "measurement_only": "Measurement only",
    "public_verification": "Live result check needed",
}
_APPLY_V0_REASON_GROUP_NEXT_STEPS = {
    "wordpress_setup": "Improve WordPress matching or safe write targets before publishing.",
    "draft_or_target_quality": "Improve the proposed text or image target before preview.",
    "safety_or_freshness": "Refresh the audit evidence or fix the safety gate first.",
    "already_reviewed_or_not_waiting": "Use the regular publish preview only for approved ready items.",
    "outside_v0_scope": "Keep these recommendations in review or manual workflows for now.",
    "measurement_only": "Keep publishability separate from Search Console measurement.",
    "public_verification": "Verify category meta descriptions on the public page before enabling this publish path.",
}
_COMMERCE_ACTION_TYPES = {
    "UPDATE_TITLE",
    "UPDATE_META_DESCRIPTION",
    "PRODUCT_SCHEMA_QUALITY",
    "INTERNAL_LINKING_OPPORTUNITY",
    "CATEGORY_BUSINESS_CONTENT_GAP",
}
_GENERIC_CLEANUP_ACTION_TYPES = {
    "SET_HTML_LANG",
    "SET_VIEWPORT",
    "ADD_TLDR_SUMMARY",
    "ADD_TABLE_OF_CONTENTS",
    "ADD_DEFINITION_LIST",
}
_GEO_CONTENT_ACTION_TYPES = {
    "ADD_TLDR_SUMMARY",
    "ADD_CITATION_SOURCES",
    "ADD_STATISTICS",
    "IMPROVE_ENTITY_COVERAGE",
    "ADD_ENTITY_DEFINITIONS",
    "ADD_TABLE_OF_CONTENTS",
    "ADD_DEFINITION_LIST",
    "UPDATE_CONTENT_FRESHNESS",
    "ADD_AUTHOR_EXPERTISE",
}
_COMMERCE_PAGE_TYPES = {"product", "category"}
_MEDIA_VARIANT_RE = re.compile(r"-\d+x\d+(?=\.[a-z0-9]+$)", re.IGNORECASE)
_PLACEHOLDER_MEDIA_MARKERS = {
    "avatar",
    "badge",
    "blank",
    "default",
    "favicon",
    "icon",
    "loader",
    "loading",
    "logo",
    "payment",
    "placeholder",
    "sprite",
    "spinner",
}
_WEAK_ALT_TEXT_VALUES = {
    "image",
    "img",
    "photo",
    "picture",
    "product",
    "thumbnail",
    "logo",
}


def _slug_like_alt_text(value: Any) -> bool:
    text = str(value or "").strip()
    normalized = text.lower()
    if not normalized:
        return True
    if normalized.startswith("-") or normalized.endswith("-"):
        return True
    if "/" in normalized or "\\" in normalized or "_" in normalized:
        return True
    if re.search(r"\.(jpe?g|png|webp|gif|svg)$", normalized):
        return True
    if re.search(r"\(\d+\)$", normalized):
        return True
    hyphen_count = normalized.count("-")
    space_count = normalized.count(" ")
    return (space_count == 0 and hyphen_count >= 2) or (space_count <= 1 and hyphen_count >= 4)
_MEDIA_CLASSIFICATION_LABELS = {
    "publishable_candidate": "Image matched to WordPress media",
    "review_ready": "Needs manual review",
    "needs_media_mapping": "Needs media match",
    "diagnostic_only": "Diagnostic only",
}
_MEDIA_REASON_LABELS = {
    "likely_brand_or_decorative_asset": "Likely logo or decorative image",
    "external_or_cdn_image": "External image source",
    "missing_image_reference": "Image reference is missing",
    "missing_suggested_alt": "Needs a specific alt-text suggestion",
    "weak_suggested_alt": "Alt-text suggestion is too generic",
    "current_alt_already_present": "Image already has alt text",
    "no_confirmed_wordpress_media": "Image is not matched to WordPress media yet",
    "suggestion_from_existing_payload": "Suggestion comes from the audit",
    "suggestion_from_wordpress_media_alt": "Suggestion comes from WordPress media alt text",
    "suggestion_from_wordpress_media_name": "Suggestion comes from WordPress media name",
}
_PRODUCT_SCHEMA_STATE_LABELS = {
    "ready_for_schema_review": "Ready for Product Schema review",
    "needs_verified_product_data": "Needs verified product data",
    "existing_schema_incomplete": "Existing Product Schema is incomplete",
    "preview_only_until_schema_publishing": "Preview only until Product Schema publishing is enabled",
}
_PRODUCT_SCHEMA_REASON_LABELS = {
    "missing_visible_product_name": "Product name is not verified",
    "missing_visible_price": "Price is not verified",
    "missing_visible_currency": "Currency is not verified",
    "missing_offer": "Offer data is missing",
    "missing_product": "Product Schema is missing",
    "manual_review_before_publish": "Manual review required before publishing",
    "Offer.price": "Price needs verification",
    "Offer.priceCurrency": "Currency needs verification",
    "price": "Price needs verification",
    "priceCurrency": "Currency needs verification",
}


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
    schema_reason = _product_schema_block_reason(action)
    if schema_reason:
        return schema_reason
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


def _passes_publish_rules_without_visibility(action: dict[str, Any]) -> bool:
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    return (
        str(action.get("status") or "PROPOSED") == "PROPOSED"
        and quality_gate.get("publish_eligible") is not False
        and action.get("automation_level") != "manual_only"
        and payload.get("manual_only") is not True
        and action.get("needs_reaudit") is not True
        and action.get("stale_engine") is not True
    )


def _counter_items(counter: Counter[str], *, limit: int | None = None) -> list[dict[str, Any]]:
    items = [{"key": key, "count": int(count)} for key, count in counter.most_common(limit)]
    return items


def _labeled_counter_items(
    counter: Counter[str],
    *,
    labels: dict[str, str],
    limit: int | None = None,
) -> list[dict[str, Any]]:
    return [
        {"key": key, "label": labels.get(key, key.replace("_", " ").capitalize()), "count": int(count)}
        for key, count in counter.most_common(limit)
    ]


def _nested_counter_items(counter: Counter[tuple[str, str]], *, limit: int | None = None) -> list[dict[str, Any]]:
    return [
        {"key": key, "reason": reason, "count": int(count)}
        for (key, reason), count in counter.most_common(limit)
    ]


def _apply_v0_reason_group(reason: str | None) -> str:
    code = str(reason or "")
    if not code:
        return "ready"
    if code in {"cms_connection_missing", "cms_mapping_missing", "write_policy_not_safe"}:
        return "wordpress_setup"
    if code in {
        "alt_text_targets_missing",
        "alt_text_suggestion_missing",
        "media_target_not_resolved",
        "weak_proposed_text",
        "meta_description_generic",
        "meta_description_unverified_claim",
        "meta_description_entity_mismatch",
        "meta_description_too_short",
        "meta_description_title_like",
        "meta_description_quality_score_missing",
        "meta_description_quality_score_low",
    }:
        return "draft_or_target_quality"
    if code in {
        "quality_gate_failed",
        "payload_unsafe",
        "snapshot_untrusted",
        "render_required",
        "render_budget_exhausted",
        "stale_data",
        "quality_gate_needs_refresh",
    }:
        return "safety_or_freshness"
    if code in {"not_in_review_queue", "not_waiting_for_review"}:
        return "already_reviewed_or_not_waiting"
    if code in {
        "search_console_not_connected",
        "search_console_sync_pending",
        "no_search_console_data_for_page",
        "low_impressions",
        "measurement_pending",
    }:
        return "measurement_only"
    if code == APPLY_V0_TAXONOMY_META_BLOCK_REASON:
        return "public_verification"
    return "outside_v0_scope"


def _category_meta_public_result_supported(cms_connection: dict[str, Any] | None) -> bool:
    provider = str((cms_connection or {}).get("seo_provider") or "").strip().lower()
    if provider != "yoast":
        return False
    ready, _ = is_wordpress_companion_taxonomy_seo_compatible(
        version=str((cms_connection or {}).get("companion_version") or "").strip() or None,
        capabilities=list((cms_connection or {}).get("companion_capabilities") or []),
    )
    return ready


def _normalized_block_reason(reason: Any) -> str:
    code = str(reason or "").strip()
    if code == "unsafe_payload":
        return "payload_unsafe"
    if code == "unreliable_snapshot":
        return "snapshot_untrusted"
    if code in BLOCK_REASONS:
        return code
    return ""


def _media_url_normalized(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if not parsed.netloc:
        return raw.split("?", 1)[0].split("#", 1)[0].rstrip("/")
    path = unquote(parsed.path or "").rstrip("/")
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", "", ""))


def _media_file_key(value: Any) -> str:
    normalized = _media_url_normalized(value)
    if not normalized:
        return ""
    filename = unquote(urlparse(normalized).path.rsplit("/", 1)[-1]).lower()
    return _MEDIA_VARIANT_RE.sub("", filename)


def _media_url_hash(value: Any) -> str:
    normalized = _media_url_normalized(value)
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def _is_likely_placeholder_media(value: Any) -> bool:
    filename = _media_file_key(value)
    if not filename:
        return False
    return any(marker in filename for marker in _PLACEHOLDER_MEDIA_MARKERS)


def _is_external_or_cdn_image(*, img_src: Any, page_url: Any) -> bool:
    img_host = urlparse(str(img_src or "")).netloc.lower()
    page_host = urlparse(str(page_url or "")).netloc.lower()
    return bool(img_host and page_host and img_host != page_host)


def _strong_alt_suggestion(value: Any) -> bool:
    return strong_apply_v0_alt_suggestion(value)


def _effective_alt_suggestion(
    item: dict[str, Any],
    *,
    matched_media: dict[str, Any] | None,
) -> tuple[str, str]:
    existing = str(item.get("suggested_alt") or "").strip()
    if _strong_alt_suggestion(existing):
        return existing, "suggestion_from_existing_payload"
    if not isinstance(matched_media, dict):
        return "", ""
    media_alt = str(matched_media.get("alt_text") or matched_media.get("alt") or "").strip()
    if _strong_alt_suggestion(media_alt):
        return media_alt, "suggestion_from_wordpress_media_alt"
    media_name = str(matched_media.get("name") or matched_media.get("title") or "").strip()
    if _strong_alt_suggestion(media_name) and not _is_likely_placeholder_media(media_name):
        return media_name, "suggestion_from_wordpress_media_name"
    return "", ""


def _alt_text_items(action: dict[str, Any]) -> list[dict[str, Any]]:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    raw_targets = payload.get("targets")
    if isinstance(raw_targets, list) and raw_targets:
        items: list[dict[str, Any]] = []
        for item in raw_targets:
            if not isinstance(item, dict):
                continue
            items.append(
                {
                    "media_id": item.get("media_id"),
                    "img_src": item.get("img_src"),
                    "current_alt": item.get("current_alt"),
                    "suggested_alt": item.get("proposed_alt"),
                    "suggested_alt_source": item.get("suggested_alt_source"),
                    "resolved_by": item.get("resolved_by"),
                }
            )
        return items

    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        return []
    items = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        items.append(
            {
                "media_id": item.get("media_id") or item.get("wp_media_id"),
                "img_src": item.get("img_src"),
                "current_alt": item.get("img_alt"),
                "suggested_alt": item.get("suggested_alt"),
                "suggested_alt_source": item.get("suggested_alt_source"),
                "resolved_by": item.get("resolved_by"),
            }
        )
    return items


def _cms_media_index(mappings: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_id: dict[str, dict[str, Any]] = {}
    by_url_key: dict[str, dict[str, Any]] = {}
    for mapping in mappings:
        for item in mapping.get("cms_media") or []:
            if not isinstance(item, dict):
                continue
            media_id = str(item.get("media_id") or item.get("id") or "").strip()
            source_url = str(item.get("source_url") or item.get("src") or "").strip()
            if media_id:
                by_id[media_id] = item
            for key in {_media_url_normalized(source_url), _media_file_key(source_url)}:
                if key:
                    by_url_key[key] = item
    return by_id, by_url_key


def _match_cms_media(
    item: dict[str, Any],
    *,
    media_by_id: dict[str, dict[str, Any]],
    media_by_url_key: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    media_id = str(item.get("media_id") or "").strip()
    if media_id and media_id in media_by_id:
        return media_by_id[media_id]
    img_src = item.get("img_src")
    for key in (_media_url_normalized(img_src), _media_file_key(img_src)):
        if key and key in media_by_url_key:
            return media_by_url_key[key]
    return None


def _classify_alt_text_media_item(
    *,
    item: dict[str, Any],
    matched_media: dict[str, Any] | None,
    page_url: str,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    img_src = item.get("img_src")
    current_alt = str(item.get("current_alt") or "").strip()
    has_media_id = bool(str(item.get("media_id") or "").strip())
    has_image_url = bool(str(img_src or "").strip())
    placeholder = _is_likely_placeholder_media(img_src)
    external_or_cdn = _is_external_or_cdn_image(img_src=img_src, page_url=page_url)
    effective_suggestion, suggestion_reason = _effective_alt_suggestion(item, matched_media=matched_media)
    strong_suggestion = bool(effective_suggestion)

    if placeholder:
        reasons.append("likely_brand_or_decorative_asset")
    if external_or_cdn:
        reasons.append("external_or_cdn_image")
    if not has_image_url and not has_media_id:
        reasons.append("missing_image_reference")
    if not effective_suggestion:
        reasons.append("missing_suggested_alt")
    elif suggestion_reason:
        reasons.append(suggestion_reason)
    if current_alt:
        reasons.append("current_alt_already_present")
    if matched_media is None:
        reasons.append("no_confirmed_wordpress_media")

    if placeholder or external_or_cdn or current_alt or not strong_suggestion:
        return "diagnostic_only", reasons
    if matched_media is not None:
        return "publishable_candidate", reasons
    if has_media_id:
        return "review_ready", reasons
    if has_image_url:
        return "needs_media_mapping", reasons
    return "diagnostic_only", reasons


def _is_visible_action(action: dict[str, Any]) -> bool:
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    return quality_gate.get("visible") is not False


def _is_publishable_action(action: dict[str, Any]) -> bool:
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    return (
        str(action.get("status") or "PROPOSED") == "PROPOSED"
        and _is_visible_action(action)
        and quality_gate.get("publish_eligible") is not False
        and action.get("automation_level") != "manual_only"
        and payload.get("manual_only") is not True
        and action.get("needs_reaudit") is not True
        and action.get("stale_engine") is not True
    )


def _action_has_search_metrics(action: dict[str, Any], gsc_page_ids: set[str]) -> bool:
    page_id = str(action.get("page_id") or "")
    return bool(page_id and page_id in gsc_page_ids)


def _measurement_state_for_action(
    action: dict[str, Any],
    *,
    gsc_connected: bool,
    gsc_synced: bool,
    gsc_page_ids: set[str],
) -> str:
    if not gsc_connected:
        return "search_console_not_connected"
    if not gsc_synced:
        return "search_console_sync_pending"
    if _action_has_search_metrics(action, gsc_page_ids):
        return "measurable"
    return "no_search_console_data_for_page"


def _action_business_outcome(action: dict[str, Any]) -> str:
    context = action.get("business_context") if isinstance(action.get("business_context"), dict) else {}
    stored_outcome = str(context.get("outcome") or "").strip()
    if stored_outcome and stored_outcome not in {"unknown", "template_impact"}:
        return stored_outcome

    action_type = str(action.get("type") or "unknown")
    page_type = _action_page_type(action)
    if action_type in _COMMERCE_SNIPPET_ACTIONS and page_type in _COMMERCE_PAGE_TYPES:
        return "product_category_growth"
    if action_type == "ADD_ALT_TEXT":
        return "image_accessibility"
    if action_type == "INTERNAL_LINKING_OPPORTUNITY":
        return "internal_linking"
    if action_type in {"PRODUCT_SCHEMA_QUALITY", "ADD_STRUCTURED_DATA", "ADD_FAQ_SCHEMA"}:
        return "structured_data_quality"
    if action_type in _GEO_CONTENT_ACTION_TYPES:
        return "ai_citation_readiness"
    if action_type in {"CRAWL_ACCESS_BLOCKER", "AI_BOT_ACCESS_POLICY"}:
        return "crawl_indexing"
    if action_type in {"SET_HTML_LANG", "SET_VIEWPORT", "SET_CANONICAL", "ADD_H1"}:
        return "technical_foundation"
    return stored_outcome or "unknown"


def _action_page_type(action: dict[str, Any]) -> str:
    return str(action.get("page_type") or "unknown").lower()


def _recommendation_family(action: dict[str, Any]) -> str:
    action_type = str(action.get("type") or "unknown")
    page_type = _action_page_type(action)
    outcome = _action_business_outcome(action)
    if (
        outcome == "product_category_growth"
        or action_type in {"PRODUCT_SCHEMA_QUALITY", "CATEGORY_BUSINESS_CONTENT_GAP"}
        or (action_type in _COMMERCE_SNIPPET_ACTIONS and page_type in _COMMERCE_PAGE_TYPES)
        or (action_type == "INTERNAL_LINKING_OPPORTUNITY" and page_type in _COMMERCE_PAGE_TYPES)
    ):
        return "commerce"
    if outcome == "ai_citation_readiness" or action_type in _GEO_CONTENT_ACTION_TYPES:
        return "geo_content"
    if outcome == "image_accessibility" or action_type == "ADD_ALT_TEXT":
        return "image_accessibility"
    if outcome == "structured_data_quality" or action_type == "ADD_STRUCTURED_DATA":
        return "structured_data"
    if action_type in _COMMERCE_SNIPPET_ACTIONS:
        return "search_snippets"
    if outcome in {"technical_foundation", "crawl_indexing"} or action_type in {"SET_HTML_LANG", "SET_VIEWPORT", "SET_CANONICAL", "ADD_H1"}:
        return "technical"
    if outcome == "internal_linking":
        return "internal_linking"
    return "other"


def _is_generic_cleanup_action(action: dict[str, Any]) -> bool:
    action_type = str(action.get("type") or "")
    if action_type in _GENERIC_CLEANUP_ACTION_TYPES:
        return True
    return _recommendation_family(action) == "technical" and _action_business_outcome(action) == "technical_foundation"


def _non_publishable_reason_for_report(
    action: dict[str, Any],
    *,
    verified_offer_page_ids: set[str] | None = None,
) -> str:
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    write_policy = action.get("write_policy") if isinstance(action.get("write_policy"), dict) else {}
    action_type = str(action.get("type") or "")
    if quality_gate.get("suppression_reason"):
        reason = str(quality_gate.get("suppression_reason") or "")
        if reason in BLOCK_REASONS:
            return reason
        if "snapshot" in reason:
            return "snapshot_untrusted"
        if "payload" in reason:
            return "payload_unsafe"
        return "quality_gate_failed"
    if quality_gate.get("visible") is False:
        return "quality_gate_failed"
    if action.get("needs_reaudit") or action.get("stale_engine"):
        return "stale_data"
    schema_reason = _product_schema_block_reason(action, verified_offer_page_ids=verified_offer_page_ids)
    if schema_reason:
        return schema_reason
    if action_type == "ADD_ALT_TEXT":
        return _alt_text_block_reason_for_action(action)
    if action.get("automation_level") == "manual_only" or payload.get("manual_only") is True:
        return "manual_review_required"
    if write_policy and write_policy.get("safe") is False:
        return "cms_mapping_missing"
    if action_type in {""}:
        return "unsupported_action_type"
    if quality_gate.get("publish_eligible") is False:
        return "not_publishable_policy"
    return "not_publishable_policy"


def _product_schema_block_reason(
    action: dict[str, Any],
    *,
    verified_offer_page_ids: set[str] | None = None,
) -> str | None:
    if str(action.get("type") or "") != "PRODUCT_SCHEMA_QUALITY":
        return None
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    preview = payload.get("schema_preview") if isinstance(payload.get("schema_preview"), dict) else {}
    page_id = str(action.get("page_id") or "")
    if page_id and page_id in (verified_offer_page_ids or set()):
        return "schema_write_path_disabled"
    blockers = {str(item or "").strip() for item in preview.get("blockers") or [] if str(item or "").strip()}
    missing_fields = {str(item or "").strip() for item in payload.get("missing_schema_fields") or [] if str(item or "").strip()}
    if blockers.intersection({"missing_visible_price", "missing_visible_currency"}) or (
        not preview and missing_fields.intersection({"Offer.price", "Offer.priceCurrency", "price", "priceCurrency"})
    ):
        return "product_schema_needs_verified_offer_data"
    jsonld = preview.get("jsonld") if isinstance(preview.get("jsonld"), dict) else {}
    offer = jsonld.get("offers") if isinstance(jsonld.get("offers"), dict) else {}
    has_price = bool(offer.get("price"))
    has_currency = bool(offer.get("priceCurrency"))
    has_availability = bool(offer.get("availability"))
    has_offer_preview = bool(preview.get("offer_preview_available")) or (has_price and has_currency)
    has_partial_offer_preview = bool(preview.get("offer_fields_partial")) or (
        (has_price or has_currency or has_availability) and not has_offer_preview
    )
    if preview:
        if has_partial_offer_preview:
            return "product_schema_partial_preview"
        if has_offer_preview:
            return "schema_write_path_disabled"
        if preview.get("preview_only") is True:
            return "schema_preview_only"
    return "schema_preview_only"


def _product_schema_preview(action: dict[str, Any]) -> dict[str, Any]:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    preview = payload.get("schema_preview") if isinstance(payload.get("schema_preview"), dict) else {}
    return preview


def _product_schema_state(action: dict[str, Any]) -> tuple[str, list[str]]:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    preview = _product_schema_preview(action)
    blockers = [str(item or "").strip() for item in preview.get("blockers") or [] if str(item or "").strip()]
    missing_fields = [str(item or "").strip() for item in payload.get("missing_schema_fields") or [] if str(item or "").strip()]
    jsonld_types = {str(item or "").strip().lower().rsplit("/", 1)[-1] for item in payload.get("jsonld_types") or []}
    jsonld = preview.get("jsonld") if isinstance(preview.get("jsonld"), dict) else {}
    offer = jsonld.get("offers") if isinstance(jsonld.get("offers"), dict) else {}
    has_verified_offer_preview = bool(preview.get("offer_preview_available")) or bool(offer.get("price") and offer.get("priceCurrency"))
    reasons = blockers or missing_fields or ["manual_review_before_publish"]
    if blockers:
        return "needs_verified_product_data", reasons
    if has_verified_offer_preview or preview.get("preview_only") is True:
        return "ready_for_schema_review", ["manual_review_before_publish"]
    if "product" in jsonld_types and missing_fields:
        return "existing_schema_incomplete", reasons
    return "preview_only_until_schema_publishing", ["manual_review_before_publish"]


def _alt_text_payload_items_for_reason(action: dict[str, Any]) -> list[dict[str, Any]]:
    items = _alt_text_items(action)
    if items:
        return items
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    raw_items = payload.get("targets")
    if isinstance(raw_items, list):
        return [item for item in raw_items if isinstance(item, dict)]
    return []


def _alt_text_block_reason_for_action(action: dict[str, Any]) -> str:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    support_mode = str(payload.get("support_mode") or "").strip().lower()
    has_targets = bool(isinstance(payload.get("targets"), list) and payload.get("targets"))
    if support_mode == "auto_supported" and has_targets and quality_gate.get("publish_eligible") is False:
        return "quality_gate_needs_refresh"

    items = _alt_text_payload_items_for_reason(action)
    if not items:
        return "media_target_not_resolved"
    if any(_is_likely_placeholder_media(item.get("img_src")) for item in items):
        return "alt_text_decorative_review"
    if not any(_strong_alt_suggestion(item.get("suggested_alt") or item.get("proposed_alt")) for item in items):
        return "alt_text_suggestion_missing"
    if any(str(item.get("media_id") or "").strip() for item in items):
        return "alt_text_media_matched_review"
    return "media_target_not_resolved"


def _fact_bank_value(features_doc: dict[str, Any], field: str) -> str:
    fact_bank = features_doc.get("fact_bank") if isinstance(features_doc.get("fact_bank"), dict) else {}
    facts = fact_bank.get("facts") if isinstance(fact_bank.get("facts"), dict) else {}
    item = facts.get(field) if isinstance(facts.get(field), dict) else {}
    return str(item.get("value") or "").strip()


def _verified_product_offer_page_ids(
    *,
    project_id: str,
    actions: list[dict[str, Any]],
    db: Database,
) -> set[str]:
    page_ids = {
        str(action.get("page_id") or "")
        for action in actions
        if str(action.get("type") or "") == "PRODUCT_SCHEMA_QUALITY" and str(action.get("page_id") or "")
    }
    if not page_ids:
        return set()
    verified: set[str] = set()
    for features_doc in db["page_features"].find(
        {"project_id": project_id, "page_id": {"$in": sorted(page_ids)}},
        {"_id": 0, "page_id": 1, "fact_bank": 1, "cms_offer": 1},
    ):
        price = _fact_bank_value(features_doc, "price")
        currency = _fact_bank_value(features_doc, "price_currency")
        if not currency:
            offer = features_doc.get("cms_offer") if isinstance(features_doc.get("cms_offer"), dict) else {}
            currency = str(offer.get("currency") or "").strip()
        if price and currency:
            verified.add(str(features_doc.get("page_id") or ""))
    return verified


def _has_commerce_recommendation(action: dict[str, Any]) -> bool:
    action_type = str(action.get("type") or "")
    page_type = _action_page_type(action)
    return _recommendation_family(action) == "commerce" and (
        action_type in _COMMERCE_ACTION_TYPES or page_type in _COMMERCE_PAGE_TYPES
    )


def _feature_page_type_confidence(features_doc: dict[str, Any]) -> float:
    try:
        return float(features_doc.get("page_type_confidence") or 0)
    except (TypeError, ValueError):
        return 0.0


def _commerce_page_gap_reason(
    features_doc: dict[str, Any],
    visible_page_actions: list[dict[str, Any]],
    all_page_actions: list[dict[str, Any]],
) -> str:
    snapshot = features_doc.get("snapshot_quality") if isinstance(features_doc.get("snapshot_quality"), dict) else {}
    if snapshot.get("reliable") is False:
        return "snapshot_untrusted"
    page_type = str(features_doc.get("page_type") or "").lower()
    page_type_source = str(features_doc.get("page_type_source") or "")
    page_type_confidence = _feature_page_type_confidence(features_doc)
    page_type_reliable = (
        bool(features_doc.get("page_type_confirmed"))
        or page_type_confidence >= 0.75
    )
    if not page_type_reliable:
        if page_type_source == "url" and page_type in _COMMERCE_PAGE_TYPES:
            return "commerce_url_confidence_needs_refresh"
        return "page_type_unconfirmed"
    if not str(features_doc.get("title") or features_doc.get("h1") or "").strip():
        return "missing_primary_page_facts"
    has_hidden_commerce = any(_has_commerce_recommendation(action) and not _is_visible_action(action) for action in all_page_actions)
    if has_hidden_commerce:
        return "commerce_recommendation_hidden_by_safety"
    if not visible_page_actions:
        return "no_recommendation_generated"
    return "only_non_commerce_recommendations"


def get_project_recommendation_mix_report(project_id: str, *, db: Database | None = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    actions = database["actions"]
    features = database["page_features"]
    crawl_urls = database["crawl_job_urls"]

    action_scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=SCAN_SCOPE_LATEST_COMPLETED,
        db=database,
    )
    action_query = {"project_id": project_id, **action_scope_filter}
    latest_job_id = latest_completed_job.get("id") if latest_completed_job else None
    gsc_context = _gsc_connection_context(project_id, db=database)

    action_projection = {
        "_id": 0,
        "type": 1,
        "page_id": 1,
        "page_type": 1,
        "status": 1,
        "quality_gate": 1,
        "business_context": 1,
        "payload": 1,
        "write_policy": 1,
        "automation_level": 1,
        "needs_reaudit": 1,
        "stale_engine": 1,
        "render_required": 1,
    }
    action_docs = list(actions.find(action_query, action_projection))
    visible_actions = [action for action in action_docs if _is_visible_action(action)]
    publishable_actions = [action for action in visible_actions if _is_publishable_action(action)]
    verified_offer_page_ids = _verified_product_offer_page_ids(
        project_id=project_id,
        actions=visible_actions,
        db=database,
    )

    action_type_counts: Counter[str] = Counter()
    page_type_counts: Counter[str] = Counter()
    outcome_counts: Counter[str] = Counter()
    family_counts: Counter[str] = Counter()
    publishable_family_counts: Counter[str] = Counter()
    non_publishable_reasons: Counter[str] = Counter()
    generic_counts: Counter[str] = Counter()
    actions_by_page_id: dict[str, list[dict[str, Any]]] = {}
    all_actions_by_page_id: dict[str, list[dict[str, Any]]] = {}
    gsc_backed_visible = 0
    gsc_backed_publishable = 0

    for action in action_docs:
        page_id = str(action.get("page_id") or "")
        if page_id:
            all_actions_by_page_id.setdefault(page_id, []).append(action)

    for action in visible_actions:
        action_type = str(action.get("type") or "unknown")
        page_type = _action_page_type(action)
        outcome = _action_business_outcome(action)
        family = _recommendation_family(action)
        page_id = str(action.get("page_id") or "")
        if page_id:
            actions_by_page_id.setdefault(page_id, []).append(action)
        action_type_counts[action_type] += 1
        page_type_counts[page_type] += 1
        outcome_counts[outcome] += 1
        family_counts[family] += 1
        if page_id and page_id in gsc_context["page_ids"]:
            gsc_backed_visible += 1
        if _is_generic_cleanup_action(action):
            generic_counts[action_type] += 1
        if action in publishable_actions:
            publishable_family_counts[family] += 1
            if page_id and page_id in gsc_context["page_ids"]:
                gsc_backed_publishable += 1
            continue
        non_publishable_reasons[_non_publishable_reason_for_report(action, verified_offer_page_ids=verified_offer_page_ids)] += 1

    latest_page_ids: set[str] = set()
    if latest_job_id:
        latest_page_ids = {
            str(page_id)
            for page_id in crawl_urls.distinct("page_id", {"job_id": latest_job_id})
            if page_id
        }
    commerce_feature_query: dict[str, Any] = {"project_id": project_id, "page_type": {"$in": sorted(_COMMERCE_PAGE_TYPES)}}
    if latest_page_ids:
        commerce_feature_query["page_id"] = {"$in": sorted(latest_page_ids)}
    commerce_page_count = 0
    commerce_pages_with_any_action = 0
    commerce_pages_with_commerce_action = 0
    commerce_gap_reasons: Counter[str] = Counter()
    for feature in features.find(
        commerce_feature_query,
        {
            "_id": 0,
            "page_id": 1,
            "page_type": 1,
            "page_type_confirmed": 1,
            "page_type_confidence": 1,
            "page_type_source": 1,
            "title": 1,
            "h1": 1,
            "snapshot_quality": 1,
        },
    ):
        page_id = str(feature.get("page_id") or "")
        if not page_id:
            continue
        commerce_page_count += 1
        visible_page_actions = actions_by_page_id.get(page_id, [])
        if visible_page_actions:
            commerce_pages_with_any_action += 1
        if any(_has_commerce_recommendation(action) for action in visible_page_actions):
            commerce_pages_with_commerce_action += 1
            continue
        gap_reason = _commerce_page_gap_reason(
            feature,
            visible_page_actions,
            all_actions_by_page_id.get(page_id, []),
        )
        commerce_gap_reasons[gap_reason] += 1

    total_visible = len(visible_actions)
    generic_total = int(sum(generic_counts.values()))
    generic_share = round(generic_total / total_visible, 4) if total_visible else 0.0
    dominant_generic_types = [
        {
            "action_type": action_type,
            "count": int(count),
            "share": round(count / total_visible, 4) if total_visible else 0.0,
            "recommendation": "Group this as a batch before showing page-by-page items.",
        }
        for action_type, count in generic_counts.most_common()
        if total_visible and (count / total_visible) >= 0.20
    ]

    reason_details = _block_reason_details(non_publishable_reasons)
    return {
        "project_id": project_id,
        "scan_scope": SCAN_SCOPE_LATEST_COMPLETED,
        "latest_completed_job_id": latest_job_id,
        "totals": {
            "recommendations": len(action_docs),
            "visible": total_visible,
            "publishable": len(publishable_actions),
            "not_publishable": max(0, total_visible - len(publishable_actions)),
            "gsc_backed_visible": gsc_backed_visible,
            "gsc_backed_publishable": gsc_backed_publishable,
            "generic_cleanup_visible": generic_total,
            "generic_cleanup_share": generic_share,
        },
        "distributions": {
            "by_action_type": _counter_items(action_type_counts, limit=20),
            "by_page_type": _counter_items(page_type_counts, limit=20),
            "by_business_outcome": _counter_items(outcome_counts, limit=20),
            "by_family": _counter_items(family_counts, limit=20),
            "publishable_by_family": _counter_items(publishable_family_counts, limit=20),
        },
        "publishability_gap": {
            "top_reasons": [
                {
                    "code": item["code"],
                    "label": item["label"],
                    "scope": item["scope"],
                    "count": item["count"],
                }
                for item in sorted(reason_details, key=lambda item: item["count"], reverse=True)[:10]
            ],
        },
        "generic_dominance": {
            "visible_count": generic_total,
            "share": generic_share,
            "dominant_types": dominant_generic_types,
        },
        "commerce_opportunity_audit": {
            "commerce_pages": commerce_page_count,
            "commerce_pages_with_any_recommendation": commerce_pages_with_any_action,
            "commerce_pages_with_commerce_recommendation": commerce_pages_with_commerce_action,
            "commerce_pages_without_commerce_recommendation": max(0, commerce_page_count - commerce_pages_with_commerce_action),
            "gap_reasons": _counter_items(commerce_gap_reasons, limit=10),
        },
        "gsc": {
            "connected": bool(gsc_context["connected"]),
            "synced": bool(gsc_context["synced"]),
            "pages_with_metrics": len(gsc_context["page_ids"]),
        },
        "recommendations": [
            "Use this report before tuning scoring again.",
            "Investigate commerce gap reasons before adding generation volume.",
            "If generic cleanup dominates, group it as a batch cleanup instead of letting it lead the review queue.",
        ],
    }


def get_project_publishability_diagnostic(project_id: str, *, db: Database | None = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    actions = database["actions"]

    action_scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=SCAN_SCOPE_LATEST_COMPLETED,
        db=database,
    )
    latest_job_id = latest_completed_job.get("id") if latest_completed_job else None
    gsc_context = _gsc_connection_context(project_id, db=database)
    action_docs = list(
        actions.find(
            {"project_id": project_id, **action_scope_filter},
            {
                "_id": 0,
                "type": 1,
                "page_id": 1,
                "page_type": 1,
                "url": 1,
                "status": 1,
                "quality_gate": 1,
                "business_context": 1,
                "payload": 1,
                "write_policy": 1,
                "automation_level": 1,
                "needs_reaudit": 1,
                "stale_engine": 1,
                "render_required": 1,
            },
        )
    )
    visible_actions = [action for action in action_docs if _is_visible_action(action)]
    media_mapping_diagnostic = _build_media_mapping_diagnostic(
        project_id=project_id,
        visible_actions=visible_actions,
        latest_job_id=latest_job_id,
        db=database,
    )
    product_schema_diagnostic = _build_product_schema_diagnostic(
        project_id=project_id,
        visible_actions=visible_actions,
        latest_job_id=latest_job_id,
    )
    verified_offer_page_ids = _verified_product_offer_page_ids(
        project_id=project_id,
        actions=visible_actions,
        db=database,
    )
    applied_execution_ids = {
        str(row.get("_id") or row.get("id") or "")
        for row in database["action_executions"].find(
            {"project_id": project_id, "status": {"$in": ["APPLIED", "COMPLETED", "SUCCEEDED"]}},
            {"_id": 1, "id": 1},
        )
    }
    measured_jobs = list(
        database["measurement_jobs"].find(
            {"project_id": project_id, "status": {"$in": ["validated", "neutral", "regressed", "inconclusive"]}},
            {"_id": 0, "execution_id": 1, "status": 1},
        )
    )
    pending_measurement_jobs = list(
        database["measurement_jobs"].find(
            {"project_id": project_id, "status": "pending"},
            {"_id": 0, "execution_id": 1},
        )
    )

    totals = {
        "recommendations": len(action_docs),
        "visible": len(visible_actions),
        "reviewable": 0,
        "publishable": 0,
        "not_publishable": 0,
        "measurable": 0,
        "not_measurable": 0,
        "measurement_ready": 0,
        "measurement_pending": 0,
        "measured": 0,
        "measurement_inconclusive": 0,
        "not_measurement_ready": 0,
        "publishable_and_measurable": 0,
        "publishable_not_measurable": 0,
        "not_publishable_but_measurable": 0,
        "not_publishable_not_measurable": 0,
    }
    totals["measurement_pending"] = len(pending_measurement_jobs)
    totals["measured"] = len(measured_jobs)
    totals["measurement_inconclusive"] = sum(1 for job in measured_jobs if str(job.get("status") or "") == "inconclusive")
    non_publishable_reasons: Counter[str] = Counter()
    measurement_states: Counter[str] = Counter()
    non_publishable_by_type: Counter[tuple[str, str]] = Counter()
    non_publishable_by_family: Counter[tuple[str, str]] = Counter()
    non_publishable_by_outcome: Counter[tuple[str, str]] = Counter()
    publishable_by_family: Counter[str] = Counter()
    not_publishable_by_family: Counter[str] = Counter()

    gsc_page_ids = gsc_context["page_ids"]
    for action in visible_actions:
        publishable = _is_publishable_action(action)
        reviewable = str(action.get("status") or "PROPOSED") == "PROPOSED"
        measurement_state = _measurement_state_for_action(
            action,
            gsc_connected=bool(gsc_context["connected"]),
            gsc_synced=bool(gsc_context["synced"]),
            gsc_page_ids=gsc_page_ids,
        )
        measurable = measurement_state == "measurable"
        measurement_capability = "measurement_ready" if measurable else "not_measurement_ready"
        family = _recommendation_family(action)
        action_type = str(action.get("type") or "unknown")
        outcome = _action_business_outcome(action)
        measurement_states[measurement_state] += 1
        if reviewable:
            totals["reviewable"] += 1

        if measurable:
            totals["measurable"] += 1
            totals["measurement_ready"] += 1
        else:
            totals["not_measurable"] += 1
            totals[measurement_capability] += 1

        if publishable:
            totals["publishable"] += 1
            publishable_by_family[family] += 1
            if measurable:
                totals["publishable_and_measurable"] += 1
            else:
                totals["publishable_not_measurable"] += 1
            continue

        totals["not_publishable"] += 1
        if measurable:
            totals["not_publishable_but_measurable"] += 1
        else:
            totals["not_publishable_not_measurable"] += 1
        reason = _non_publishable_reason_for_report(action, verified_offer_page_ids=verified_offer_page_ids)
        non_publishable_reasons[reason] += 1
        non_publishable_by_type[(action_type, reason)] += 1
        non_publishable_by_family[(family, reason)] += 1
        non_publishable_by_outcome[(outcome, reason)] += 1
        not_publishable_by_family[family] += 1

    sanity_checks = _publishability_sanity_checks(
        action_docs=action_docs,
        measured_jobs=measured_jobs,
        pending_measurement_jobs=pending_measurement_jobs,
        applied_execution_ids=applied_execution_ids,
        product_schema_diagnostic=product_schema_diagnostic,
    )
    reason_details = _block_reason_details(non_publishable_reasons)
    return {
        "project_id": project_id,
        "scan_scope": SCAN_SCOPE_LATEST_COMPLETED,
        "latest_completed_job_id": latest_job_id,
        "totals": totals,
        "capabilities": {
            "visible": totals["visible"],
            "reviewable": totals["reviewable"],
            "publishable": totals["publishable"],
            "measurement_ready": totals["measurement_ready"],
            "measurement_pending": totals["measurement_pending"],
            "measured": totals["measured"],
            "measurement_inconclusive": totals["measurement_inconclusive"],
            "not_measurement_ready": totals["not_measurement_ready"],
        },
        "gsc": {
            "connected": bool(gsc_context["connected"]),
            "synced": bool(gsc_context["synced"]),
            "pages_with_metrics": len(gsc_page_ids),
            "measurement_state_counts": _counter_items(measurement_states),
        },
        "publishability_gap": {
            "top_reasons": [
                {
                    "code": item["code"],
                    "label": item["label"],
                    "scope": item["scope"],
                    "count": item["count"],
                }
                for item in sorted(reason_details, key=lambda item: item["count"], reverse=True)
            ],
            "by_action_type": _nested_counter_items(non_publishable_by_type, limit=30),
            "by_family": _nested_counter_items(non_publishable_by_family, limit=20),
            "by_business_outcome": _nested_counter_items(non_publishable_by_outcome, limit=20),
        },
        "distribution": {
            "publishable_by_family": _counter_items(publishable_by_family),
            "not_publishable_by_family": _counter_items(not_publishable_by_family),
        },
        "sanity_checks": sanity_checks,
        "media_mapping": media_mapping_diagnostic,
        "product_schema": product_schema_diagnostic,
        "interpretation": [
            "Publishable means SmartGEO can safely prepare or execute the change through the current write policy.",
            "Measurable means Search Console has page-level data; missing data should not be treated as a publish blocker.",
            "Measurement ready, pending, measured and inconclusive are tracked separately from publishability.",
            "Do not relax safety gates from this report alone; fix the dominant reason codes one by one.",
        ],
    }


def _action_identity_hash(action_id: Any) -> str:
    return hashlib.sha256(str(action_id or "").encode("utf-8")).hexdigest()[:12]


def _measurement_state_label(state: str) -> str:
    return BLOCK_REASON_LABELS.get(state, state.replace("_", " ").capitalize())


def _write_policy_summary(policy: dict[str, Any] | None) -> dict[str, Any]:
    item = policy if isinstance(policy, dict) else {}
    return {
        "mode": str(item.get("mode") or ""),
        "write_target": str(item.get("write_target") or ""),
        "provider": str(item.get("provider") or ""),
        "applies_to_visible_content": bool(item.get("applies_to_visible_content")),
        "safe": bool(item.get("safe")),
    }


def _apply_v0_meta_description_path_summary(
    *,
    action_docs: list[dict[str, Any]],
    mapping_by_page_id: dict[str, dict[str, Any]],
    cms_type: str,
    cms_connection: dict[str, Any],
) -> dict[str, Any]:
    totals: Counter[str] = Counter()
    resource_types: Counter[str] = Counter()
    providers: Counter[str] = Counter()
    modes: Counter[str] = Counter()
    write_targets: Counter[str] = Counter()
    draft_quality: Counter[str] = Counter()

    for action in action_docs:
        if str(action.get("type") or "") != "UPDATE_META_DESCRIPTION":
            continue
        totals["checked"] += 1
        if not _is_visible_action(action):
            totals["hidden_by_safety"] += 1
            continue
        if str(action.get("status") or "PROPOSED") != "PROPOSED":
            totals["not_waiting_for_review"] += 1
            continue

        page_id = str(action.get("page_id") or "")
        mapping = mapping_by_page_id.get(page_id)
        if mapping is None:
            totals["needs_wordpress_match"] += 1
            continue

        resource_type = str(mapping.get("cms_resource_type") or action.get("cms_resource_type") or "page")
        resource_types[resource_type or "unknown"] += 1
        policy = _resolve_apply_v0_policy(
            action=action,
            mapping=mapping,
            cms_type=cms_type,
            cms_connection=cms_connection,
        ) or {}
        provider = str(policy.get("provider") or cms_connection.get("seo_provider") or "unknown")
        providers[provider] += 1
        modes[str(policy.get("mode") or "unknown")] += 1
        write_targets[str(policy.get("write_target") or "unknown")] += 1

        payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
        proposed = payload.get("proposed")
        if proposed is None:
            proposed = payload.get("value")
        if apply_v0_text_suggestion_block_reason(proposed, action_type="UPDATE_META_DESCRIPTION") is None:
            draft_quality["ready_length"] += 1
        else:
            draft_quality["needs_better_draft"] += 1

        if resource_type == "product_cat" and not _category_meta_public_result_supported(cms_connection):
            totals["needs_public_verification"] += 1
        elif bool(policy.get("safe")):
            totals["safe_write_target"] += 1
        elif bool(policy.get("companion_recommended")):
            totals["needs_companion_seo_target"] += 1
        else:
            totals["unsafe_write_target"] += 1

    return {
        "label": "Meta descriptions",
        "scope": "UPDATE_META_DESCRIPTION only",
        "checked": int(totals.get("checked", 0)),
        "safe_write_target": int(totals.get("safe_write_target", 0)),
        "needs_companion_seo_target": int(totals.get("needs_companion_seo_target", 0)),
        "needs_wordpress_match": int(totals.get("needs_wordpress_match", 0)),
        "needs_public_verification": int(totals.get("needs_public_verification", 0)),
        "hidden_by_safety": int(totals.get("hidden_by_safety", 0)),
        "not_waiting_for_review": int(totals.get("not_waiting_for_review", 0)),
        "unsafe_write_target": int(totals.get("unsafe_write_target", 0)),
        "draft_quality": _counter_items(draft_quality),
        "resource_types": _counter_items(resource_types),
        "seo_providers": _counter_items(providers),
        "write_modes": _counter_items(modes),
        "write_targets": _counter_items(write_targets),
        "companion": {
            "installed": bool(cms_connection.get("companion_installed")),
            "compatible": bool(cms_connection.get("companion_compatible")),
            "version": cms_connection.get("companion_version"),
            "seo_write_available": bool(
                cms_connection.get("companion_installed")
                and cms_connection.get("companion_compatible")
                and "companion_meta_description_write" in list(cms_connection.get("companion_capabilities") or [])
            ),
        },
        "next_step": (
            "Install or re-check SmartGEO Companion to unlock SEO-only meta description publishing."
            if int(totals.get("needs_companion_seo_target", 0)) > 0
            else "Use the publish preview for meta descriptions with a safe write target."
        ),
    }


def _resolve_apply_v0_policy(
    *,
    action: dict[str, Any],
    mapping: dict[str, Any] | None,
    cms_type: str,
    cms_connection: dict[str, Any],
) -> dict[str, Any] | None:
    action_type = str(action.get("type") or "")
    if action_type not in _APPLY_V0_ACTION_TYPES:
        return None
    resource_type = str((mapping or {}).get("cms_resource_type") or action.get("cms_resource_type") or "page")
    return resolve_action_write_policy(
        action=action,
        cms_type=cms_type,
        resource_type=resource_type,
        cms_connection=cms_connection,
    )


def _apply_v0_block_reason(
    action: dict[str, Any],
    *,
    mapping: dict[str, Any] | None,
    policy: dict[str, Any] | None,
    cms_connected: bool,
    cms_connection: dict[str, Any],
) -> str | None:
    action_type = str(action.get("type") or "")
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}

    if action_type not in _APPLY_V0_ACTION_TYPES:
        return "not_apply_v0_candidate"
    if not _is_visible_action(action):
        reason = _normalized_block_reason(quality_gate.get("suppression_reason"))
        if reason:
            return reason
        return "quality_gate_failed"
    if str(action.get("status") or "PROPOSED") != "PROPOSED":
        return "not_in_review_queue"
    if action.get("needs_reaudit") or action.get("stale_engine"):
        return "stale_data"
    if quality_gate.get("payload_safe") is False:
        return "payload_unsafe"
    if action.get("automation_level") == "manual_only" or payload.get("manual_only") is True:
        return "manual_review_required"
    if quality_gate.get("publish_eligible") is False:
        return _alt_text_block_reason_for_action(action) if action_type == "ADD_ALT_TEXT" else "not_publishable_policy"
    if not cms_connected:
        return "cms_connection_missing"
    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"} and mapping is None:
        return "cms_mapping_missing"
    if (
        action_type == "UPDATE_META_DESCRIPTION"
        and str((mapping or {}).get("cms_resource_type") or action.get("cms_resource_type") or "") == "product_cat"
        and not _category_meta_public_result_supported(cms_connection)
    ):
        return APPLY_V0_TAXONOMY_META_BLOCK_REASON
    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"}:
        proposed = payload.get("proposed")
        if proposed is None:
            proposed = payload.get("value")
        text_block_reason = apply_v0_text_suggestion_block_reason(proposed, action_type=action_type)
        if text_block_reason:
            return text_block_reason
        if action_type == "UPDATE_META_DESCRIPTION":
            try:
                candidate_score = float(payload.get("candidate_score"))
            except (TypeError, ValueError):
                return "meta_description_quality_score_missing"
            if candidate_score < META_DESCRIPTION_MIN_CANDIDATE_SCORE:
                return "meta_description_quality_score_low"
    if action_type == "ADD_ALT_TEXT":
        targets = payload.get("targets")
        if str(payload.get("support_mode") or "").strip().lower() != "auto_supported":
            return "alt_text_targets_missing"
        if not isinstance(targets, list) or not targets:
            return "alt_text_targets_missing"
        if not any(
            isinstance(target, dict)
            and str(target.get("media_id") or target.get("img_src") or "").strip()
            and _strong_alt_suggestion(target.get("proposed_alt"))
            for target in targets
        ):
            return "alt_text_targets_missing"
    if not policy or not bool(policy.get("safe")):
        return "write_policy_not_safe"
    return None


def get_project_apply_v0_candidates(
    project_id: str,
    *,
    limit: int = 10,
    db: Database | None = None,
) -> dict[str, Any]:
    """Return read-only candidates for the first controlled Apply/Publish V0 dry-run.

    This deliberately does not call the execution engine. It only identifies
    low-risk recommendations that should be safe to preview with /executions/dry-run.
    """
    validate_object_id(project_id, "project_id")
    database = _db(db)
    bounded_limit = max(1, min(int(limit or 10), 50))
    action_scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=SCAN_SCOPE_LATEST_COMPLETED,
        db=database,
    )
    latest_job_id = latest_completed_job.get("id") if latest_completed_job else None
    gsc_context = _gsc_connection_context(project_id, db=database)
    cms_connection = get_cms_connection(project_id, db=database) or {}
    cms_connected = str(cms_connection.get("status") or "").upper() == "CONNECTED"
    cms_type = str(cms_connection.get("cms_type") or "")

    action_docs = list(
        database["actions"].find(
            {"project_id": project_id, **action_scope_filter},
            {
                "_id": 1,
                "type": 1,
                "page_id": 1,
                "page_type": 1,
                "status": 1,
                "quality_gate": 1,
                "business_context": 1,
                "payload": 1,
                "write_policy": 1,
                "automation_level": 1,
                "needs_reaudit": 1,
                "stale_engine": 1,
                "priority_score": 1,
                "business_value_score": 1,
                "engine_version": 1,
            },
        )
    )
    page_ids = sorted({str(action.get("page_id") or "") for action in action_docs if str(action.get("page_id") or "")})
    mapping_by_page_id: dict[str, dict[str, Any]] = {}
    if page_ids:
        for mapping in database["cms_page_mappings"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"_id": 0, "page_id": 1, "cms_resource_type": 1, "cms_resource_id": 1},
        ):
            page_id = str(mapping.get("page_id") or "")
            if page_id:
                mapping_by_page_id[page_id] = mapping

    candidates: list[dict[str, Any]] = []
    excluded_reasons: Counter[str] = Counter()
    excluded_by_type: Counter[tuple[str, str]] = Counter()
    excluded_by_group: Counter[str] = Counter()
    supported_excluded_by_group: Counter[str] = Counter()
    checked_by_type: Counter[str] = Counter()
    candidate_types: Counter[str] = Counter()
    measurement_states: Counter[str] = Counter()
    approval_states: Counter[str] = Counter()
    dry_run_approved_ids = approved_apply_v0_action_ids(project_id, db=database)

    for action in action_docs:
        action_type = str(action.get("type") or "")
        checked_by_type[action_type or "unknown"] += 1
        page_id = str(action.get("page_id") or "")
        mapping = mapping_by_page_id.get(page_id)
        policy = _resolve_apply_v0_policy(
            action=action,
            mapping=mapping,
            cms_type=cms_type,
            cms_connection=cms_connection,
        )
        block_reason = _apply_v0_block_reason(
            action,
            mapping=mapping,
            policy=policy,
            cms_connected=cms_connected,
            cms_connection=cms_connection,
        )
        if block_reason:
            excluded_reasons[block_reason] += 1
            excluded_by_type[(action_type or "unknown", block_reason)] += 1
            reason_group = _apply_v0_reason_group(block_reason)
            excluded_by_group[reason_group] += 1
            if action_type in _APPLY_V0_ACTION_TYPES:
                supported_excluded_by_group[reason_group] += 1
            continue

        measurement_state = _measurement_state_for_action(
            action,
            gsc_connected=bool(gsc_context["connected"]),
            gsc_synced=bool(gsc_context["synced"]),
            gsc_page_ids=gsc_context["page_ids"],
        )
        measurement_states[measurement_state] += 1
        candidate_types[action_type] += 1
        is_approved = str(action.get("_id") or "") in dry_run_approved_ids
        approval_state = "approved_for_dry_run" if is_approved else "needs_approval"
        approval_states[approval_state] += 1
        candidates.append(
            {
                "action_id": str(action.get("_id") or ""),
                "action_hash": _action_identity_hash(action.get("_id")),
                "action_type": action_type,
                "action_label": _APPLY_V0_ACTION_LABELS.get(action_type, action_type.replace("_", " ").title()),
                "page_type": _action_page_type(action),
                "page_hash": _action_identity_hash(page_id),
                "business_outcome": _action_business_outcome(action),
                "family": _recommendation_family(action),
                "measurement_state": measurement_state,
                "measurement_label": _measurement_state_label(measurement_state),
                "write_policy": _write_policy_summary(policy),
                "cms_mapping": {
                    "present": mapping is not None,
                    "resource_type": str((mapping or {}).get("cms_resource_type") or ""),
                },
                "priority_score": float(action.get("priority_score") or 0),
                "business_value_score": float(action.get("business_value_score") or 0),
                "dry_run_required": True,
                "dry_run_available_now": is_approved,
                "manual_approval_required": True,
                "approval_required_before_dry_run": not is_approved,
                "approval_state": approval_state,
                "next_step": "run_dry_run" if is_approved else "approve_then_dry_run",
                "batch_limit_recommended": min(bounded_limit, 10),
            }
        )

    candidates.sort(
        key=lambda item: (
            0 if item["measurement_state"] == "measurable" else 1,
            _APPLY_V0_ACTION_ORDER.get(str(item["action_type"]), 99),
            -float(item.get("priority_score") or 0),
            -float(item.get("business_value_score") or 0),
        )
    )
    first_batch = candidates[:bounded_limit]
    approved_for_dry_run = int(approval_states.get("approved_for_dry_run", 0))
    top_excluded_group = excluded_by_group.most_common(1)[0][0] if excluded_by_group else ""
    top_supported_excluded_group = (
        supported_excluded_by_group.most_common(1)[0][0] if supported_excluded_by_group else ""
    )
    meta_description_path = _apply_v0_meta_description_path_summary(
        action_docs=action_docs,
        mapping_by_page_id=mapping_by_page_id,
        cms_type=cms_type,
        cms_connection=cms_connection,
    )
    recommended_next_step = "Approve a tiny selected batch and run the dry-run preview."
    if not candidates and (top_supported_excluded_group or top_excluded_group):
        recommended_next_step = _APPLY_V0_REASON_GROUP_NEXT_STEPS.get(
            top_supported_excluded_group or top_excluded_group,
            recommended_next_step,
        )
    return {
        "project_id": project_id,
        "scan_scope": SCAN_SCOPE_LATEST_COMPLETED,
        "latest_completed_job_id": latest_job_id,
        "read_only": True,
        "cms": {
            "connected": cms_connected,
            "type": cms_type or None,
        },
        "gsc": {
            "connected": bool(gsc_context["connected"]),
            "synced": bool(gsc_context["synced"]),
        },
        "totals": {
            "recommendations_checked": len(action_docs),
            "supported_action_types_checked": sum(
                count for action_type, count in checked_by_type.items() if action_type in _APPLY_V0_ACTION_TYPES
            ),
            "outside_apply_v0_scope": sum(
                count for action_type, count in checked_by_type.items() if action_type not in _APPLY_V0_ACTION_TYPES
            ),
            "ready_for_review": len(candidates),
            "approved_for_dry_run": approved_for_dry_run,
            "ready_for_dry_run": approved_for_dry_run,
            "first_batch_count": len(first_batch),
            "excluded": max(0, len(action_docs) - len(candidates)),
        },
        "distribution": {
            "checked_by_action_type": [
                {
                    "key": item["key"],
                    "label": _APPLY_V0_ACTION_LABELS.get(item["key"], item["key"].replace("_", " ").title()),
                    "count": item["count"],
                    "in_apply_v0_scope": item["key"] in _APPLY_V0_ACTION_TYPES,
                }
                for item in _counter_items(checked_by_type, limit=20)
            ],
            "ready_by_action_type": [
                {
                    "key": item["key"],
                    "label": _APPLY_V0_ACTION_LABELS.get(item["key"], item["key"].replace("_", " ").title()),
                    "count": item["count"],
                }
                for item in _counter_items(candidate_types)
            ],
            "measurement_states": [
                {"key": item["key"], "label": _measurement_state_label(item["key"]), "count": item["count"]}
                for item in _counter_items(measurement_states)
            ],
            "approval_states": [
                {
                    "key": item["key"],
                    "label": (
                        "Approved for preview"
                        if item["key"] == "approved_for_dry_run"
                        else "Needs approval before preview"
                    ),
                    "count": item["count"],
                }
                for item in _counter_items(approval_states)
            ],
            "excluded_reasons": [
                {
                    "key": item["key"],
                    "label": BLOCK_REASON_LABELS.get(item["key"], item["key"].replace("_", " ").capitalize()),
                    "count": item["count"],
                }
                for item in _counter_items(excluded_reasons, limit=12)
            ],
            "excluded_reason_groups": [
                {
                    "key": item["key"],
                    "label": _APPLY_V0_REASON_GROUP_LABELS.get(item["key"], item["key"].replace("_", " ").capitalize()),
                    "count": item["count"],
                    "next_step": _APPLY_V0_REASON_GROUP_NEXT_STEPS.get(item["key"], ""),
                }
                for item in _counter_items(excluded_by_group, limit=8)
            ],
            "supported_excluded_reason_groups": [
                {
                    "key": item["key"],
                    "label": _APPLY_V0_REASON_GROUP_LABELS.get(item["key"], item["key"].replace("_", " ").capitalize()),
                    "count": item["count"],
                    "next_step": _APPLY_V0_REASON_GROUP_NEXT_STEPS.get(item["key"], ""),
                }
                for item in _counter_items(supported_excluded_by_group, limit=8)
            ],
            "excluded_by_action_type": _nested_counter_items(excluded_by_type, limit=20),
        },
        "diagnostic": {
            "candidate_count": len(candidates),
            "has_previewable_candidates": bool(candidates),
            "primary_blocker_group": top_excluded_group or None,
            "primary_blocker_label": _APPLY_V0_REASON_GROUP_LABELS.get(top_excluded_group, "") if top_excluded_group else None,
            "primary_supported_blocker_group": top_supported_excluded_group or None,
            "primary_supported_blocker_label": (
                _APPLY_V0_REASON_GROUP_LABELS.get(top_supported_excluded_group, "")
                if top_supported_excluded_group
                else None
            ),
            "recommended_next_step": recommended_next_step,
            "publishability_separation": {
                "search_console_blocks_publish": False,
                "product_schema_in_apply_v0": False,
                "dry_run_approval_changes_cms": False,
            },
        },
        "meta_description_path": meta_description_path,
        "first_batch": first_batch,
        "guardrails": [
            "This report does not publish changes.",
            "Approve a tiny selected batch before preview.",
            "Preview changes before any real apply.",
            "Product Schema is intentionally excluded from Apply/Publish V0.",
            "Apply should remain manual, explicit, and limited to a very small batch.",
        ],
    }


def _publishability_sanity_checks(
    *,
    action_docs: list[dict[str, Any]],
    measured_jobs: list[dict[str, Any]],
    pending_measurement_jobs: list[dict[str, Any]],
    applied_execution_ids: set[str],
    product_schema_diagnostic: dict[str, Any],
) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    for action in action_docs:
        action_type = str(action.get("type") or "")
        if _passes_publish_rules_without_visibility(action) and not _is_visible_action(action):
            counts["publishable_but_not_visible"] += 1
        if _is_publishable_action(action) and str(action.get("status") or "PROPOSED") != "PROPOSED":
            counts["publishable_but_not_reviewable"] += 1
        if action_type == "PRODUCT_SCHEMA_QUALITY":
            if _is_publishable_action(action):
                counts["product_schema_publishable"] += 1
            preview = _product_schema_preview(action)
            if preview.get("schema_write_ready") is True:
                counts["product_schema_write_ready"] += 1
            field_sources = preview.get("field_sources") if isinstance(preview.get("field_sources"), dict) else {}
            for source in field_sources.values():
                if isinstance(source, dict) and str(source.get("confidence") or "").lower() == "low":
                    counts["low_confidence_schema_preview_fact"] += 1
                    break

    for job in measured_jobs:
        execution_id = str(job.get("execution_id") or "")
        if execution_id not in applied_execution_ids:
            counts["measured_without_applied_execution"] += 1
    for job in pending_measurement_jobs:
        execution_id = str(job.get("execution_id") or "")
        if execution_id not in applied_execution_ids:
            counts["measurement_pending_without_applied_execution"] += 1

    check_codes = [
        "publishable_but_not_visible",
        "publishable_but_not_reviewable",
        "measured_without_applied_execution",
        "measurement_pending_without_applied_execution",
        "product_schema_publishable",
        "product_schema_write_ready",
        "low_confidence_schema_preview_fact",
    ]
    details = [
        {
            "code": code,
            "label": BLOCK_REASON_LABELS.get(code, code.replace("_", " ").capitalize()),
            "count": int(counts.get(code, 0)),
            "passed": int(counts.get(code, 0)) == 0,
        }
        for code in check_codes
    ]
    return {
        "passed": all(item["passed"] for item in details),
        "details": details,
    }


def _build_product_schema_diagnostic(
    *,
    project_id: str,
    visible_actions: list[dict[str, Any]],
    latest_job_id: str | None,
) -> dict[str, Any]:
    product_schema_actions = [action for action in visible_actions if str(action.get("type") or "") == "PRODUCT_SCHEMA_QUALITY"]
    state_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    included_field_counts: Counter[str] = Counter()
    excluded_field_counts: Counter[str] = Counter()
    schema_type_counts: Counter[str] = Counter()
    offer_preview_available = 0
    offer_preview_partial = 0
    offer_preview_full = 0
    schema_write_ready = 0
    previews_with_jsonld = 0
    field_coverage_counts: Counter[str] = Counter()

    for action in product_schema_actions:
        state, reasons = _product_schema_state(action)
        state_counts[state] += 1
        for reason in reasons:
            reason_counts[reason] += 1
        payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
        preview = _product_schema_preview(action)
        jsonld = preview.get("jsonld") if isinstance(preview.get("jsonld"), dict) else {}
        if jsonld:
            previews_with_jsonld += 1
        offer = jsonld.get("offers") if isinstance(jsonld.get("offers"), dict) else {}
        has_price = bool(offer.get("price"))
        has_currency = bool(offer.get("priceCurrency"))
        has_availability = bool(offer.get("availability"))
        if preview.get("offer_preview_available") is True or (has_price and has_currency):
            offer_preview_available += 1
        if preview.get("offer_fields_partial") is True or ((has_price or has_currency or has_availability) and not (has_price and has_currency)):
            offer_preview_partial += 1
        if preview.get("offer_preview_full") is True or (has_price and has_currency and has_availability):
            offer_preview_full += 1
        if preview.get("schema_write_ready") is True:
            schema_write_ready += 1
        if has_price:
            field_coverage_counts["price"] += 1
        if has_currency:
            field_coverage_counts["price_currency"] += 1
        if has_availability:
            field_coverage_counts["availability"] += 1
        if isinstance(jsonld.get("brand"), dict) and jsonld["brand"].get("name"):
            field_coverage_counts["brand"] += 1
        if jsonld.get("sku"):
            field_coverage_counts["sku"] += 1
        if jsonld.get("gtin"):
            field_coverage_counts["gtin"] += 1
        for item in preview.get("included_fields") or []:
            field = str(item or "").strip()
            if field:
                included_field_counts[field] += 1
        for item in preview.get("excluded_fields") or []:
            if isinstance(item, dict):
                field = str(item.get("field") or "").strip()
            else:
                field = str(item or "").strip()
            if field:
                excluded_field_counts[field] += 1
                if field in {"AggregateRating", "Review"}:
                    field_coverage_counts["rating_review_excluded"] += 1
        for item in payload.get("jsonld_types") or []:
            schema_type = str(item or "").strip().lower().rsplit("/", 1)[-1]
            if schema_type:
                schema_type_counts[schema_type] += 1

    return {
        "project_id": project_id,
        "scan_scope": SCAN_SCOPE_LATEST_COMPLETED,
        "latest_completed_job_id": latest_job_id,
        "read_only": True,
        "totals": {
            "actions": len(product_schema_actions),
            "previews_with_jsonld": previews_with_jsonld,
            "offer_preview_available": offer_preview_available,
            "offer_preview_partial": offer_preview_partial,
            "offer_preview_full": offer_preview_full,
            "preview_only": len(product_schema_actions),
            "schema_write_ready": schema_write_ready,
            "publishable": 0,
        },
        "states": _labeled_counter_items(state_counts, labels=_PRODUCT_SCHEMA_STATE_LABELS),
        "top_reasons": _labeled_counter_items(reason_counts, labels=_PRODUCT_SCHEMA_REASON_LABELS, limit=10),
        "included_fields": _counter_items(included_field_counts, limit=12),
        "excluded_fields": _counter_items(excluded_field_counts, limit=12),
        "field_coverage": dict(sorted(field_coverage_counts.items())),
        "current_schema_types": _counter_items(schema_type_counts, limit=12),
        "interpretation": [
            "This report groups Product schema recommendations by review state without publishing schema changes.",
            "Offer preview available means price and currency are present in the preview; publishing is still disabled.",
            "Full Offer preview means verified price, currency and availability are present; it still does not mean ready to publish.",
            "Excluded fields are intentionally left out unless trusted product facts exist.",
        ],
    }


def get_project_media_mapping_diagnostic(project_id: str, *, db: Database | None = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    action_scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=SCAN_SCOPE_LATEST_COMPLETED,
        db=database,
    )
    action_docs = list(
        database["actions"].find(
            {"project_id": project_id, **action_scope_filter, "type": "ADD_ALT_TEXT"},
            {
                "_id": 0,
                "type": 1,
                "page_id": 1,
                "page_type": 1,
                "url": 1,
                "status": 1,
                "quality_gate": 1,
                "business_context": 1,
                "payload": 1,
                "write_policy": 1,
                "automation_level": 1,
                "needs_reaudit": 1,
                "stale_engine": 1,
            },
        )
    )
    visible_actions = [action for action in action_docs if _is_visible_action(action)]
    return _build_media_mapping_diagnostic(
        project_id=project_id,
        visible_actions=visible_actions,
        latest_job_id=latest_completed_job.get("id") if latest_completed_job else None,
        db=database,
    )


def get_project_product_schema_diagnostic(project_id: str, *, db: Database | None = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    action_scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=SCAN_SCOPE_LATEST_COMPLETED,
        db=database,
    )
    action_docs = list(
        database["actions"].find(
            {"project_id": project_id, **action_scope_filter, "type": "PRODUCT_SCHEMA_QUALITY"},
            {
                "_id": 0,
                "type": 1,
                "page_id": 1,
                "page_type": 1,
                "status": 1,
                "quality_gate": 1,
                "business_context": 1,
                "payload": 1,
                "write_policy": 1,
                "automation_level": 1,
                "needs_reaudit": 1,
                "stale_engine": 1,
            },
        )
    )
    visible_actions = [action for action in action_docs if _is_visible_action(action)]
    return _build_product_schema_diagnostic(
        project_id=project_id,
        visible_actions=visible_actions,
        latest_job_id=latest_completed_job.get("id") if latest_completed_job else None,
    )


def _build_media_mapping_diagnostic(
    *,
    project_id: str,
    visible_actions: list[dict[str, Any]],
    latest_job_id: str | None,
    db: Database,
) -> dict[str, Any]:
    alt_actions = [action for action in visible_actions if str(action.get("type") or "") == "ADD_ALT_TEXT"]
    page_ids = sorted({str(action.get("page_id") or "") for action in alt_actions if str(action.get("page_id") or "")})
    mappings = list(
        db["cms_page_mappings"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"_id": 0, "page_id": 1, "url": 1, "cms_resource_type": 1, "cms_media": 1},
        )
    ) if page_ids else []
    mappings_by_page = {str(item.get("page_id") or ""): item for item in mappings}

    totals = {
        "actions": len(alt_actions),
        "items": 0,
        "items_with_image_url": 0,
        "items_with_media_id": 0,
        "confirmed_wordpress_media": 0,
        "unmatched_images": 0,
        "external_or_cdn_images": 0,
        "likely_brand_or_decorative_assets": 0,
        "product_image_candidates": 0,
        "current_alt_empty": 0,
        "current_alt_present": 0,
        "suggested_alt_present": 0,
        "suggested_alt_missing": 0,
        "effective_suggestion_present": 0,
        "effective_suggestion_missing": 0,
        "cms_mapped_pages": len(mappings),
        "cms_media_items_seen": 0,
    }
    classification_counts: Counter[str] = Counter()
    blocker_counts: Counter[str] = Counter()
    suggestion_source_counts: Counter[str] = Counter()
    page_type_counts: Counter[str] = Counter()
    example_hashes: dict[str, list[str]] = {}

    for action in alt_actions:
        page_id = str(action.get("page_id") or "")
        page_type = _action_page_type(action)
        page_type_counts[page_type] += 1
        mapping = mappings_by_page.get(page_id) or {}
        media_by_id, media_by_url_key = _cms_media_index([mapping])
        totals["cms_media_items_seen"] += len([item for item in mapping.get("cms_media") or [] if isinstance(item, dict)])
        page_url = str(action.get("url") or mapping.get("url") or "")
        for item in _alt_text_items(action):
            totals["items"] += 1
            img_src = item.get("img_src")
            media_id = str(item.get("media_id") or "").strip()
            suggested_alt = item.get("suggested_alt")
            current_alt = str(item.get("current_alt") or "").strip()
            if img_src:
                totals["items_with_image_url"] += 1
            if media_id:
                totals["items_with_media_id"] += 1
            if suggested_alt:
                totals["suggested_alt_present"] += 1
            else:
                totals["suggested_alt_missing"] += 1
            if current_alt:
                totals["current_alt_present"] += 1
            else:
                totals["current_alt_empty"] += 1
            if _is_external_or_cdn_image(img_src=img_src, page_url=page_url):
                totals["external_or_cdn_images"] += 1
            if _is_likely_placeholder_media(img_src):
                totals["likely_brand_or_decorative_assets"] += 1

            matched_media = _match_cms_media(item, media_by_id=media_by_id, media_by_url_key=media_by_url_key)
            if matched_media is not None:
                totals["confirmed_wordpress_media"] += 1
            elif img_src or media_id:
                totals["unmatched_images"] += 1

            effective_suggestion, suggestion_source = _effective_alt_suggestion(item, matched_media=matched_media)
            if effective_suggestion:
                totals["effective_suggestion_present"] += 1
            else:
                totals["effective_suggestion_missing"] += 1
            if suggestion_source:
                suggestion_source_counts[suggestion_source] += 1

            if page_type in _COMMERCE_PAGE_TYPES and not _is_likely_placeholder_media(img_src) and (img_src or media_id):
                totals["product_image_candidates"] += 1

            classification, reasons = _classify_alt_text_media_item(
                item=item,
                matched_media=matched_media,
                page_url=page_url,
            )
            classification_counts[classification] += 1
            for reason in reasons:
                blocker_counts[reason] += 1
            if img_src:
                bucket = example_hashes.setdefault(classification, [])
                if len(bucket) < 3:
                    bucket.append(_media_url_hash(img_src))

    return {
        "project_id": project_id,
        "scan_scope": SCAN_SCOPE_LATEST_COMPLETED,
        "latest_completed_job_id": latest_job_id,
        "read_only": True,
        "totals": totals,
        "classification": _labeled_counter_items(classification_counts, labels=_MEDIA_CLASSIFICATION_LABELS),
        "top_reasons": _labeled_counter_items(blocker_counts, labels=_MEDIA_REASON_LABELS, limit=10),
        "suggestion_sources": _labeled_counter_items(suggestion_source_counts, labels=_MEDIA_REASON_LABELS),
        "by_page_type": _counter_items(page_type_counts),
        "sample_image_hashes": example_hashes,
        "interpretation": [
            "This diagnostic only checks whether alt-text recommendations can be matched to WordPress media evidence.",
            "It does not publish media changes and does not make unresolved images publishable.",
            "Only recommendations with confirmed media, a strong suggestion, and safe payloads should later become publish candidates.",
        ],
    }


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
    media_mapping = get_project_media_mapping_diagnostic(project_id, db=database)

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
        "media_mapping_summary": {
            "read_only": True,
            "alt_text_actions": media_mapping["totals"]["actions"],
            "items": media_mapping["totals"]["items"],
            "confirmed_wordpress_media": media_mapping["totals"]["confirmed_wordpress_media"],
            "unmatched_images": media_mapping["totals"]["unmatched_images"],
            "classification": media_mapping["classification"],
        },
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
