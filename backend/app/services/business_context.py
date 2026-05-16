from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse, urlunparse

from pymongo.database import Database

from app.services.fact_bank import build_fact_bank
from app.services.utils import stable_json
from app.services.product_schema_builder import build_product_jsonld_preview
from app.services.template_detection import build_template_group_key, detect_template_fingerprint


BUSINESS_CONTEXT_VERSION = "1.0"

ACTION_CRAWL_ACCESS_BLOCKER = "CRAWL_ACCESS_BLOCKER"
ACTION_PRODUCT_SCHEMA_QUALITY = "PRODUCT_SCHEMA_QUALITY"
ACTION_INTERNAL_LINKING_OPPORTUNITY = "INTERNAL_LINKING_OPPORTUNITY"
ACTION_CATEGORY_BUSINESS_CONTENT_GAP = "CATEGORY_BUSINESS_CONTENT_GAP"
ACTION_AI_BOT_ACCESS_POLICY = "AI_BOT_ACCESS_POLICY"

_STRUCTURED_DATA_ACTIONS = {"ADD_STRUCTURED_DATA", "ADD_FAQ_SCHEMA"}
_TECHNICAL_FOUNDATION_ACTIONS = {"SET_HTML_LANG", "SET_VIEWPORT", "SET_CANONICAL", "ADD_H1"}
_AI_READINESS_ACTIONS = {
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
_BUSINESS_PAGE_TYPES = {"product", "category", "article", "guide", "support", "landing"}
_INFORMATIONAL_PAGE_TYPES = {"article", "guide", "support", "local"}
_PRODUCT_VISIBLE_KEYS = (
    "title",
    "h1",
    "primary_image_url",
    "og_image",
    "twitter_image",
    "price",
    "price_value",
    "availability",
    "brand",
    "sku",
)
_BOILERPLATE_TITLE_RE = re.compile(
    r"^(?:home|accueil|products?|produits?|shop|store|boutique|catalogue|category|collection|page)$",
    re.IGNORECASE,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _timestamp_to_iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, str) and value.strip():
        return value
    return None


def _baseline_captured_at(action: dict[str, Any]) -> str:
    for key in ("business_context_created_at", "created_at", "updated_at"):
        captured_at = _timestamp_to_iso(action.get(key))
        if captured_at:
            return captured_at
    return _utc_now_iso()


def _normalize_url_for_fingerprint(url: str | None) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url)
    except Exception:
        return str(url or "").strip().lower()
    path = re.sub(r"/+", "/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            "",
            "",
        )
    )


def business_fingerprint(
    *,
    project_id: str,
    category: str,
    grouping_scope: str,
    target: str | None,
) -> str:
    raw = stable_json(
        {
            "project_id": project_id,
            "category": category,
            "grouping_scope": grouping_scope,
            "target": _normalize_url_for_fingerprint(target),
        }
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _effective_gsc_metrics(
    action: dict[str, Any],
    gsc_metrics: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if isinstance(gsc_metrics, dict) and any(
        gsc_metrics.get(key) is not None for key in ("clicks", "impressions", "ctr", "position")
    ):
        return gsc_metrics

    candidates: list[dict[str, Any]] = []
    action_gsc = action.get("gsc_metrics")
    if isinstance(action_gsc, dict):
        candidates.append(action_gsc)

    business_context = action.get("business_context")
    if isinstance(business_context, dict):
        evidence = business_context.get("evidence")
        if isinstance(evidence, dict) and isinstance(evidence.get("gsc"), dict):
            candidates.append(evidence["gsc"])
        baseline = business_context.get("baseline")
        if isinstance(baseline, dict):
            candidates.append(baseline)

    for candidate in candidates:
        normalized = {
            "clicks": candidate.get("clicks", candidate.get("clicks_28d")),
            "impressions": candidate.get("impressions", candidate.get("impressions_28d")),
            "ctr": candidate.get("ctr", candidate.get("ctr_28d")),
            "position": candidate.get("position", candidate.get("avg_position_28d")),
        }
        if any(value is not None for value in normalized.values()):
            return normalized
    return None


def _commerce_url_cluster(url: str | None) -> str:
    try:
        parts = [part for part in (urlparse(str(url or "")).path or "").lower().split("/") if part]
    except Exception:
        return ""
    if not parts:
        return ""
    if parts[0] == "produit" and len(parts) >= 3:
        return "/".join(parts[:3])
    if parts[0] in {"categorie-produit", "category", "categorie"} and len(parts) >= 2:
        return "/".join(parts[:2])
    if parts[0] == "blog":
        return "blog"
    return parts[0]


def _filter_relevant_internal_link_sources(url: str, candidates: list[Any]) -> list[dict[str, Any]]:
    target_cluster = _commerce_url_cluster(url)
    if not target_cluster:
        return []
    relevant: list[dict[str, Any]] = []
    seen: set[str] = set()
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        candidate_url = str(candidate.get("url") or "")
        if not candidate_url or candidate_url in seen:
            continue
        if _commerce_url_cluster(candidate_url) != target_cluster:
            continue
        seen.add(candidate_url)
        relevant.append(candidate)
    return relevant


def _qualitative_label(score: float) -> str:
    if score >= 75:
        return "high"
    if score >= 45:
        return "medium"
    return "low"


def _expected_ctr_for_position(position: float | None) -> float | None:
    if position is None or position <= 0:
        return None
    if position <= 3:
        return 0.12
    if position <= 5:
        return 0.08
    if position <= 10:
        return 0.045
    if position <= 20:
        return 0.018
    return 0.008


def _ctr_opportunity_metrics(gsc_metrics: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(gsc_metrics, dict):
        return {"eligible": False}
    impressions = _safe_float(gsc_metrics.get("impressions")) or 0.0
    clicks = _safe_float(gsc_metrics.get("clicks")) or 0.0
    position = _safe_float(gsc_metrics.get("position"))
    ctr = _safe_float(gsc_metrics.get("ctr"))
    if ctr is None and impressions > 0:
        ctr = clicks / impressions
    expected_ctr = _expected_ctr_for_position(position)
    eligible = (
        impressions >= 500
        and position is not None
        and 3 <= position <= 20
        and ctr is not None
        and expected_ctr is not None
        and ctr < expected_ctr * 0.75
    )
    uplift = None
    if eligible and expected_ctr is not None and ctr is not None:
        uplift = max(0.0, impressions * (expected_ctr - ctr))
    return {
        "eligible": eligible,
        "expected_ctr": expected_ctr,
        "current_ctr": ctr,
        "estimated_click_uplift_month": round(uplift, 1) if uplift is not None else None,
    }


def _is_weak_title_or_meta(action: dict[str, Any], features: dict[str, Any] | None) -> bool:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    current = str(payload.get("current") or "").strip()
    title = str((features or {}).get("title") or "").strip()
    meta = str((features or {}).get("meta_description") or "").strip()
    h1 = str((features or {}).get("h1") or "").strip()
    candidate = current or title or meta
    if not candidate:
        return True
    if _BOILERPLATE_TITLE_RE.match(candidate):
        return True
    if len(candidate) < 25:
        return True
    if action.get("type") == "UPDATE_META_DESCRIPTION":
        if len(candidate) < 70:
            return True
        if title and candidate.casefold() == title.casefold():
            return True
        if h1 and candidate.casefold() == h1.casefold():
            return True
    return False


def _visible_product_signals(features: dict[str, Any] | None) -> list[str]:
    if not isinstance(features, dict):
        return []
    signals: list[str] = []
    for key in _PRODUCT_VISIBLE_KEYS:
        value = features.get(key)
        if isinstance(value, str) and value.strip():
            signals.append(key)
        elif value:
            signals.append(key)
    return sorted(set(signals))


def _jsonld_product_offer_gap(features: dict[str, Any] | None) -> dict[str, Any]:
    objects = (features or {}).get("jsonld_objects") if isinstance(features, dict) else None
    if not isinstance(objects, list):
        objects = []
    has_product = False
    has_offer = False
    missing: set[str] = set()
    for obj in objects:
        if not isinstance(obj, dict):
            continue
        raw_type = obj.get("@type")
        types = raw_type if isinstance(raw_type, list) else [raw_type]
        normalized = {str(item or "").lower().rsplit("/", 1)[-1] for item in types}
        if "product" in normalized:
            has_product = True
            if not obj.get("name"):
                missing.add("Product.name")
            if not obj.get("image"):
                missing.add("Product.image")
            offers = obj.get("offers")
            offer_items = offers if isinstance(offers, list) else [offers] if isinstance(offers, dict) else []
            if not offer_items:
                missing.add("Product.offers")
            for offer in offer_items:
                if not isinstance(offer, dict):
                    continue
                has_offer = True
                if not offer.get("price"):
                    missing.add("Offer.price")
                if not offer.get("priceCurrency"):
                    missing.add("Offer.priceCurrency")
                if not offer.get("availability"):
                    missing.add("Offer.availability")
                if not offer.get("url"):
                    missing.add("Offer.url")
        if "offer" in normalized:
            has_offer = True
    return {"has_product": has_product, "has_offer": has_offer, "missing_fields": sorted(missing)}


def _confidence_from_evidence(
    *,
    snapshot_reliable: bool,
    page_type_reliable: bool,
    has_gsc: bool,
    payload_safe: bool,
) -> str:
    if snapshot_reliable and page_type_reliable and payload_safe and has_gsc:
        return "high"
    if snapshot_reliable and page_type_reliable and payload_safe:
        return "medium"
    return "low"


def _score_business_value(
    *,
    category: str,
    page_type: str,
    quality_gate: dict[str, Any],
    gsc_metrics: dict[str, Any] | None,
    write_policy: dict[str, Any] | None,
    geo_signals: dict[str, Any] | None,
) -> dict[str, Any]:
    has_gsc = bool(gsc_metrics and (_safe_float(gsc_metrics.get("impressions")) or 0) > 0)
    position = _safe_float((gsc_metrics or {}).get("position"))
    impressions = _safe_float((gsc_metrics or {}).get("impressions")) or 0.0
    ctr_metrics = _ctr_opportunity_metrics(gsc_metrics)
    if category == "ctr_opportunity" and ctr_metrics["eligible"]:
        traffic = min(1.0, impressions / 5000.0)
    elif has_gsc:
        traffic = min(1.0, impressions / 10000.0) * (0.8 if position and position <= 20 else 0.45)
    else:
        traffic = 0.2

    if page_type in {"product", "category"}:
        revenue = 1.0
    elif page_type in {"home", "landing"}:
        revenue = 0.8
    elif page_type in {"guide", "article", "support"}:
        revenue = 0.55
    else:
        revenue = 0.2

    if category in {"ai_citation_readiness", "ai_bot_access_policy"}:
        geo = 0.9
    elif geo_signals and geo_signals.get("geo_total_score") is not None:
        geo_score = _safe_float(geo_signals.get("geo_total_score")) or 0.0
        geo = max(0.0, min(1.0, (100.0 - geo_score) / 100.0))
    else:
        geo = 0.35

    if category == "technical_page_foundation":
        revenue = min(revenue, 0.45)
        geo = min(geo, 0.25)
    elif category == "ai_citation_readiness" and not has_gsc and page_type in {"guide", "support"}:
        revenue = min(revenue, 0.35)

    snapshot_reliable = bool(quality_gate.get("snapshot_reliable", True))
    page_type_reliable = bool(quality_gate.get("page_type_reliable", True))
    payload_safe = bool(quality_gate.get("payload_safe", True))
    confidence = 1.0 if snapshot_reliable and page_type_reliable and payload_safe else 0.35
    if not has_gsc:
        confidence *= 0.75

    mode = str((write_policy or {}).get("mode") or "").lower()
    if mode == "auto_safe":
        feasibility = 1.0
    elif mode == "companion_enhanced":
        feasibility = 0.85
    elif mode == "manual_review":
        feasibility = 0.45
    else:
        feasibility = 0.6
    if category in {
        "crawl_access_blocker",
        "ai_bot_access_policy",
        "internal_linking_opportunity",
        "category_business_content_gap",
    }:
        feasibility = min(feasibility, 0.2)

    safety = 1.0 if quality_gate.get("publish_eligible") else 0.65
    if quality_gate.get("visible") is False:
        safety = 0.0

    raw = (
        traffic * 0.30
        + revenue * 0.25
        + geo * 0.15
        + confidence * 0.15
        + feasibility * 0.10
        + safety * 0.05
    )
    score = round(max(0.0, min(1.0, raw)) * 100.0, 2)
    return {
        "score": score,
        "components": {
            "traffic_opportunity": round(traffic, 4),
            "revenue_relevance": round(revenue, 4),
            "geo_readiness": round(geo, 4),
            "confidence": round(confidence, 4),
            "implementation_feasibility": round(feasibility, 4),
            "safety": round(safety, 4),
        },
    }


def _automation_level(action: dict[str, Any], write_policy: dict[str, Any] | None) -> str:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    action_type = str(action.get("type") or "")
    if payload.get("manual_only") or action_type in {
        ACTION_CRAWL_ACCESS_BLOCKER,
        ACTION_AI_BOT_ACCESS_POLICY,
        ACTION_INTERNAL_LINKING_OPPORTUNITY,
        ACTION_CATEGORY_BUSINESS_CONTENT_GAP,
    }:
        return "manual_only"
    if action_type in _STRUCTURED_DATA_ACTIONS or action_type in _AI_READINESS_ACTIONS:
        return "needs_review"
    if (write_policy or {}).get("safe") is True:
        return "auto_publish_safe"
    return "needs_review"


def _risk_level(action: dict[str, Any], automation_level: str, quality_gate: dict[str, Any]) -> str:
    action_type = str(action.get("type") or "")
    if quality_gate.get("visible") is False or quality_gate.get("payload_safe") is False:
        return "high"
    if automation_level == "manual_only" or action_type in {
        ACTION_CRAWL_ACCESS_BLOCKER,
        ACTION_AI_BOT_ACCESS_POLICY,
        "ADD_STRUCTURED_DATA",
        "ADD_FAQ_SCHEMA",
    }:
        return "medium"
    return "low"


def build_business_context(
    *,
    action: dict[str, Any],
    project_id: str,
    features: dict[str, Any] | None = None,
    gsc_metrics: dict[str, Any] | None = None,
    search_console_status: str | None = None,
    geo_signals: dict[str, Any] | None = None,
    nlp_signals: dict[str, Any] | None = None,
    write_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    action_type = str(action.get("type") or "")
    page_type = str(action.get("page_type") or (features or {}).get("page_type") or "other")
    gsc_metrics = _effective_gsc_metrics(action, gsc_metrics)
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    snapshot = (features or {}).get("snapshot_quality") if isinstance(features, dict) else None
    if isinstance(snapshot, dict):
        quality_gate = {
            "snapshot_reliable": bool(snapshot.get("reliable")),
            **quality_gate,
        }
    payload_safe = bool(quality_gate.get("payload_safe", action.get("payload_safe", True)))
    snapshot_reliable = bool(quality_gate.get("snapshot_reliable", action.get("snapshot_reliable", True)))
    page_type_reliable = bool(quality_gate.get("page_type_reliable", action.get("page_type_reliable", True)))
    has_gsc = bool(gsc_metrics and (_safe_float(gsc_metrics.get("impressions")) or 0) > 0)
    gsc_page_has_no_data = search_console_status == "synced_no_page_data"
    gsc_waiting_for_sync = search_console_status == "connected_not_synced"

    category = "technical_improvement"
    channel = "technical"
    outcome = "template_impact"
    grouping_scope = "url"
    title = action.get("value_summary") or "Review this recommendation"
    user_problem = action.get("problem_summary") or action.get("rationale") or "SmartGEO found a potential improvement."
    business_reason = "This recommendation is backed by crawl evidence and must pass safety gates before publishing."
    validation_method = "Re-crawl the page and monitor the affected field after review."
    kpi = "Issue resolved after re-audit"
    estimated_click_uplift = None

    ctr_metrics = _ctr_opportunity_metrics(gsc_metrics)
    if action_type == ACTION_CRAWL_ACCESS_BLOCKER:
        category = "crawl_access_blocker"
        channel = "technical"
        outcome = "crawl_indexing"
        grouping_scope = "site"
        title = "Crawl access is blocking reliable SEO/GEO analysis"
        user_problem = "A significant share of the latest crawl returned unreliable or error snapshots."
        business_reason = "Content recommendations are unsafe until important pages can be fetched and audited reliably."
        validation_method = "Fix crawl access, rerun the scan, and confirm unreliable/error snapshots drop below threshold."
        kpi = "Unreliable snapshots and error snapshots"
    elif action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"} and ctr_metrics["eligible"] and _is_weak_title_or_meta(action, features):
        category = "ctr_opportunity"
        channel = "seo"
        outcome = "seo_clicks"
        grouping_scope = "url"
        title = "Win more clicks from a page already visible in search"
        user_problem = "This page has impressions and a reachable average position, but CTR is below the expected range."
        business_reason = "A safer title/meta improvement can convert existing search visibility into more visits."
        validation_method = "Compare GSC clicks, CTR and average position 28 days after publication."
        kpi = "GSC CTR and clicks"
        estimated_click_uplift = ctr_metrics.get("estimated_click_uplift_month")
    elif action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"} and page_type in {"product", "category"}:
        category = "commerce_snippet_quality"
        channel = "seo"
        outcome = "product_category_growth"
        grouping_scope = "template"
        title = "Improve commercial search snippets without inventing ROI"
        if gsc_page_has_no_data:
            user_problem = (
                "This commercial page has a weak or missing search snippet, but Search Console has no data "
                "for this page yet."
            )
            validation_method = "Publish after review, then wait for Search Console data before measuring CTR and clicks."
            kpi = "GSC CTR once page data is available"
        elif gsc_waiting_for_sync:
            user_problem = (
                "This commercial page has a weak or missing search snippet, and SmartGEO is waiting for "
                "Search Console data to finish syncing."
            )
            validation_method = "Wait for Search Console sync, then compare CTR and clicks after review."
            kpi = "GSC CTR after Search Console sync"
        elif has_gsc:
            user_problem = (
                "This commercial page has a weak or missing search snippet and already has Search Console "
                "baseline data."
            )
            validation_method = "Compare GSC CTR and clicks 28 days after the reviewed snippet change is published."
            kpi = "GSC CTR and clicks"
        else:
            user_problem = (
                "This commercial page has a weak or missing search snippet, but Search Console is not connected "
                "so SmartGEO cannot estimate click uplift yet."
            )
            validation_method = "Connect GSC, publish after review, then compare CTR and clicks for the affected page type."
            kpi = "GSC CTR after Search Console connection"
        business_reason = (
            "Clear product/category snippets can improve how buyers understand the page in search results; "
            "the change stays review-only until real GSC impact is available."
        )
    elif action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"}:
        category = "snippet_quality_no_gsc"
        channel = "seo"
        outcome = "seo_clicks"
        grouping_scope = "template"
        title = "Improve search snippet clarity"
        if gsc_page_has_no_data:
            user_problem = "This page has a weak or missing search snippet, but Search Console has no data for this page yet."
            validation_method = "Publish after review, then wait for Search Console data before measuring CTR and clicks."
            kpi = "GSC CTR once page data is available"
        elif gsc_waiting_for_sync:
            user_problem = "This page has a weak or missing search snippet, and SmartGEO is waiting for Search Console data to finish syncing."
            validation_method = "Wait for Search Console sync, then compare CTR and clicks after review."
            kpi = "GSC CTR after Search Console sync"
        elif has_gsc:
            user_problem = "This page has a weak or missing search snippet and already has Search Console baseline data."
            validation_method = "Compare GSC CTR and clicks 28 days after the reviewed snippet change is published."
            kpi = "GSC CTR and clicks"
        else:
            user_problem = "This page has a weak or missing search snippet, but GSC is not connected for measured impact."
            validation_method = "Connect GSC and compare CTR/clicks after the snippet change is reviewed."
            kpi = "GSC CTR after Search Console connection"
        business_reason = "A clearer snippet can help users understand the page, but SmartGEO will not invent click uplift without GSC."
    elif action_type == "ADD_ALT_TEXT":
        category = "image_alt_quality"
        channel = "technical"
        outcome = "image_accessibility"
        grouping_scope = "template"
        title = "Add descriptive alt text to important images"
        user_problem = "Important linked or category images are missing useful alt text."
        business_reason = "Descriptive alt text improves accessibility and helps search/image systems understand visual content."
        validation_method = "Re-audit image alt coverage after review."
        kpi = "Images with descriptive alt text"
    elif action_type in {"ADD_STRUCTURED_DATA", ACTION_PRODUCT_SCHEMA_QUALITY} and page_type == "product":
        category = "product_schema_quality"
        channel = "commerce"
        outcome = "structured_data_quality"
        grouping_scope = "url"
        title = "Expose product data more clearly to search engines"
        user_problem = "This product page has visible commerce signals but Product/Offer structured data is missing or incomplete."
        business_reason = "Consistent Product/Offer data helps search engines understand price, availability and product identity."
        validation_method = "Validate JSON-LD against visible page content and re-audit structured data fields."
        kpi = "Product/Offer schema completeness"
    elif action_type == ACTION_INTERNAL_LINKING_OPPORTUNITY:
        category = "internal_linking_opportunity"
        channel = "seo"
        outcome = "internal_linking"
        grouping_scope = "template"
        title = "Strengthen internal links to business pages"
        user_problem = "Important pages appear weakly connected from the crawled internal link graph."
        business_reason = "Better internal linking improves crawl discovery and signals relative page importance."
        validation_method = "Re-crawl and compare internal inlink counts for affected pages."
        kpi = "Internal inlinks"
    elif action_type in _TECHNICAL_FOUNDATION_ACTIONS:
        category = "technical_page_foundation"
        channel = "technical"
        outcome = "technical_foundation"
        grouping_scope = "template"
        title = "Fix technical page basics"
        user_problem = "This page is missing a basic technical signal that helps browsers, search engines or accessibility tools interpret it correctly."
        business_reason = "Small technical fixes reduce avoidable crawl, indexing and accessibility ambiguity without changing the visible offer."
        validation_method = "Re-audit the page and confirm the technical check is resolved."
        kpi = "Technical checks resolved after re-audit"
    elif action_type == ACTION_CATEGORY_BUSINESS_CONTENT_GAP:
        category = "category_business_content_gap"
        channel = "commerce"
        outcome = "product_category_growth"
        grouping_scope = "url"
        title = "Make this category more useful for buyers"
        user_problem = "This category appears indexable and commercial but lacks helpful selection guidance."
        business_reason = "Useful category copy can help visitors choose products without adding generic SEO text."
        validation_method = "Review engagement and re-audit category content structure after changes."
        kpi = "Helpful category guidance present"
    elif action_type in _AI_READINESS_ACTIONS and page_type in _INFORMATIONAL_PAGE_TYPES:
        category = "ai_citation_readiness"
        channel = "geo"
        outcome = "ai_citation_readiness"
        grouping_scope = "url"
        title = "Improve AI readability and citation readiness"
        user_problem = "This informational page can be easier to extract with clearer answer-first structure."
        business_reason = "Structured answers, headings, lists and evidence improve readability for users and AI search systems."
        validation_method = "Re-audit answer-first structure and monitor AI visibility signals where available."
        kpi = "Answer-first and citation-readiness score"
    elif action_type == ACTION_AI_BOT_ACCESS_POLICY:
        category = "ai_bot_access_policy"
        channel = "geo"
        outcome = "crawl_indexing"
        grouping_scope = "site"
        title = "Review AI search crawler access policy"
        user_problem = "Robots or edge protection may limit selected AI search crawlers."
        business_reason = "AI search visibility requires a deliberate access policy; this should stay a business/legal decision."
        validation_method = "Review robots/WAF policy and retest allowed crawler access."
        kpi = "AI search crawler access status"
    elif action_type in _STRUCTURED_DATA_ACTIONS:
        category = "structured_data_quality"
        channel = "seo"
        outcome = "structured_data_quality"
        title = "Improve structured data quality"
        business_reason = "Structured data should match visible content and remain manually reviewed before publication."
        validation_method = "Validate structured data and re-audit the page."
        kpi = "Structured data completeness"

    automation = _automation_level(action, write_policy)
    risk = _risk_level(action, automation, quality_gate)
    score = _score_business_value(
        category=category,
        page_type=page_type,
        quality_gate=quality_gate,
        gsc_metrics=gsc_metrics,
        write_policy=write_policy,
        geo_signals=geo_signals,
    )
    confidence = _confidence_from_evidence(
        snapshot_reliable=snapshot_reliable,
        page_type_reliable=page_type_reliable,
        has_gsc=has_gsc,
        payload_safe=payload_safe,
    )
    impact = {
        "score_0_100": score["score"],
        "confidence": confidence,
        "qualitative_label": _qualitative_label(score["score"]),
        "kpi": kpi,
    }
    if estimated_click_uplift is not None:
        impact["estimated_click_uplift_month"] = estimated_click_uplift

    url = str(action.get("url") or (features or {}).get("url") or "")
    page_type_source = action.get("page_type_source")
    if not page_type_source and isinstance(features, dict):
        page_type_source = features.get("page_type_source")

    template_fingerprint = detect_template_fingerprint(url, page_type)
    if grouping_scope == "url":
        fingerprint_target = url
    elif grouping_scope == "site":
        parsed = urlparse(url)
        fingerprint_target = parsed.netloc.lower() if parsed.netloc else project_id
    elif grouping_scope == "template":
        fingerprint_target = template_fingerprint
    else:
        fingerprint_target = action.get("target", {}).get("url") or url
    template_group_key = build_template_group_key(
        action=action,
        business_context={
            "template_fingerprint": template_fingerprint,
            "outcome": outcome,
            "category": category,
        },
        features=features,
    )

    context = {
        "version": BUSINESS_CONTEXT_VERSION,
        "channel": channel,
        "outcome": outcome,
        "category": category,
        "grouping_scope": grouping_scope,
        "template_fingerprint": template_fingerprint,
        "template_group_key": template_group_key,
        "business_fingerprint": business_fingerprint(
            project_id=project_id,
            category=category,
            grouping_scope=grouping_scope,
            target=fingerprint_target,
        ),
        "title": title,
        "user_problem": user_problem,
        "business_reason": business_reason,
        "evidence": {
            "fact_bank": (
                features.get("fact_bank")
                if isinstance(features, dict) and isinstance(features.get("fact_bank"), dict)
                else build_fact_bank(features)
            ),
            "crawl": {
                "title": (features or {}).get("title") if isinstance(features, dict) else None,
                "h1": (features or {}).get("h1") if isinstance(features, dict) else None,
                "meta_description": (features or {}).get("meta_description") if isinstance(features, dict) else None,
                "word_count": (features or {}).get("word_count") if isinstance(features, dict) else None,
                "indexable": "noindex" not in str((features or {}).get("robots_meta") or "").lower() if isinstance(features, dict) else None,
                "schema_types": (features or {}).get("jsonld_types") if isinstance(features, dict) else None,
                "visible_product_signals": _visible_product_signals(features),
                "product_schema_gap": _jsonld_product_offer_gap(features) if page_type == "product" else None,
                "product_schema_preview": (
                    build_product_jsonld_preview(features=features)
                    if page_type == "product" and category == "product_schema_quality" and isinstance(features, dict)
                    else None
                ),
            },
            "gsc": {
                "clicks_28d": (gsc_metrics or {}).get("clicks"),
                "impressions_28d": (gsc_metrics or {}).get("impressions"),
                "ctr_28d": ctr_metrics.get("current_ctr"),
                "avg_position_28d": (gsc_metrics or {}).get("position"),
                "expected_ctr": ctr_metrics.get("expected_ctr"),
            },
            "quality": {
                "snapshot_reliable": snapshot_reliable,
                "page_type_reliable": page_type_reliable,
                "payload_safe": payload_safe,
                "page_type": page_type,
                "page_type_source": page_type_source,
            },
        },
        "impact": impact,
        "action_plan": {
            "action_type": action_type,
            "proposed_change_summary": action.get("value_summary") or action.get("rationale") or title,
            "automation_level": automation,
        },
        "safety": {
            "snapshot_reliable": snapshot_reliable,
            "page_type_reliable": page_type_reliable,
            "content_visible_match": category != "product_schema_quality" or bool(_visible_product_signals(features)),
            "cms_publish_eligible": bool(quality_gate.get("publish_eligible")),
            "risk_level": risk,
            "blockers": [
                reason
                for reason in [
                    None if snapshot_reliable else "snapshot_unreliable",
                    None if page_type_reliable else "page_type_unreliable",
                    None if payload_safe else "payload_unsafe",
                    quality_gate.get("suppression_reason"),
                ]
                if reason
            ],
        },
        "baseline": {
            "captured_at": _baseline_captured_at(action),
            "clicks_28d": (gsc_metrics or {}).get("clicks"),
            "impressions_28d": (gsc_metrics or {}).get("impressions"),
            "ctr_28d": ctr_metrics.get("current_ctr"),
            "avg_position_28d": (gsc_metrics or {}).get("position"),
            "schema_missing_fields": _jsonld_product_offer_gap(features).get("missing_fields") if page_type == "product" else None,
            "internal_links_out": (features or {}).get("links_internal") if isinstance(features, dict) else None,
        },
        "follow_up": {
            "validation_method": validation_method,
            "metric_to_monitor": kpi,
            "expected_delay_days": 28 if has_gsc else None,
        },
        "score_components": score["components"],
        "no_gsc_mode": not has_gsc,
    }
    return context


def enrich_action_with_business_context(
    *,
    action: dict[str, Any],
    project_id: str,
    features: dict[str, Any] | None = None,
    gsc_metrics: dict[str, Any] | None = None,
    search_console_status: str | None = None,
    geo_signals: dict[str, Any] | None = None,
    nlp_signals: dict[str, Any] | None = None,
    write_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = build_business_context(
        action=action,
        project_id=project_id,
        features=features,
        gsc_metrics=gsc_metrics,
        search_console_status=search_console_status,
        geo_signals=geo_signals,
        nlp_signals=nlp_signals,
        write_policy=write_policy,
    )
    enriched = dict(action)
    enriched["business_context"] = context
    enriched["business_value_score"] = context["impact"]["score_0_100"]
    enriched["business_fingerprint"] = context["business_fingerprint"]
    enriched["template_fingerprint"] = context.get("template_fingerprint")
    enriched["template_group_key"] = context.get("template_group_key")
    enriched["automation_level"] = context["action_plan"]["automation_level"]
    enriched["risk_level"] = context["safety"]["risk_level"]
    return enriched


def _manual_business_quality_gate() -> dict[str, Any]:
    return {
        "visible": True,
        "suppression_reason": None,
        "snapshot_reliable": True,
        "page_type_reliable": True,
        "payload_safe": True,
        "publish_eligible": False,
        "llm_validated": False,
    }


def _base_manual_business_action(
    *,
    action_type: str,
    features: dict[str, Any],
    rationale: str,
    payload: dict[str, Any],
    page_type: str,
) -> dict[str, Any]:
    return {
        "type": action_type,
        "target": {"page_id": features.get("page_id"), "url": features.get("url")},
        "payload": {"manual_only": True, **payload},
        "rationale": rationale,
        "source": "business_opportunity",
        "page_type": page_type,
        "page_type_source": features.get("page_type_source"),
        "page_type_confirmed": bool(features.get("page_type_confirmed")),
        "problem_summary": rationale,
        "value_summary": payload.get("summary") or rationale,
        "field_modified": "manual_recommendation",
        "recommendation_confidence": "MEDIUM",
        "quality_gate": _manual_business_quality_gate(),
        "snapshot_reliable": True,
        "page_type_reliable": True,
        "payload_safe": True,
        "publish_eligible": False,
    }


def generate_business_opportunity_actions(*, features: dict[str, Any], project_id: str) -> list[dict[str, Any]]:
    page_type = str(features.get("page_type") or "other")
    snapshot = features.get("snapshot_quality") if isinstance(features.get("snapshot_quality"), dict) else {}
    snapshot_reliable = bool(snapshot.get("reliable", True))
    page_type_reliable = bool(features.get("page_type_confirmed")) or float(features.get("page_type_confidence") or 0) >= 0.75
    robots_meta = str(features.get("robots_meta") or "").lower()
    word_count = _safe_int(features.get("word_count")) or 0
    if not snapshot_reliable or not page_type_reliable or "noindex" in robots_meta:
        return []

    actions: list[dict[str, Any]] = []
    url = str(features.get("url") or "")

    if page_type == "product":
        visible_signals = _visible_product_signals(features)
        schema_gap = _jsonld_product_offer_gap(features)
        has_commerce_signal = any(key in visible_signals for key in {"title", "h1", "primary_image_url", "og_image", "twitter_image", "price", "price_value", "availability", "brand", "sku"})
        missing_fields = schema_gap.get("missing_fields") or []
        jsonld_types = {str(item or "").lower().rsplit("/", 1)[-1] for item in features.get("jsonld_types") or []}
        if has_commerce_signal and (not schema_gap.get("has_product") or missing_fields):
            schema_preview = build_product_jsonld_preview(features=features)
            action = _base_manual_business_action(
                action_type=ACTION_PRODUCT_SCHEMA_QUALITY,
                features=features,
                page_type=page_type,
                rationale="This product page has visible commerce signals but Product/Offer structured data is missing or incomplete.",
                payload={
                    "summary": "Review Product/Offer JSON-LD against visible product data before publishing.",
                    "visible_product_signals": visible_signals,
                    "missing_schema_fields": missing_fields or ["Product"],
                    "jsonld_types": sorted(jsonld_types),
                    "schema_preview": schema_preview,
                },
            )
            actions.append(enrich_action_with_business_context(action=action, project_id=project_id, features=features))

    if page_type == "category":
        product_count = _safe_int(features.get("product_count")) or _safe_int(features.get("listing_items_count")) or 0
        navigation_importance = bool(features.get("navigation_importance") or features.get("in_main_navigation"))
        is_business_category = product_count >= 8 or navigation_importance or (_safe_int(features.get("links_internal")) or 0) >= 20
        has_weak_content = word_count < 120 or int(features.get("h2_count") or 0) == 0
        if is_business_category and has_weak_content:
            action = _base_manual_business_action(
                action_type=ACTION_CATEGORY_BUSINESS_CONTENT_GAP,
                features=features,
                page_type=page_type,
                rationale="This category appears commercial but lacks helpful buyer guidance.",
                payload={
                    "summary": "Add concise buying guidance, useful subcategory links, criteria, or top product links.",
                    "word_count": word_count,
                    "product_count": product_count,
                    "url": url,
                },
            )
            actions.append(enrich_action_with_business_context(action=action, project_id=project_id, features=features))

    if page_type in _BUSINESS_PAGE_TYPES:
        internal_inlinks = _safe_int(features.get("internal_inlinks") or features.get("inlinks_count"))
        suggested_sources = features.get("internal_link_source_candidates")
        relevant_sources = _filter_relevant_internal_link_sources(
            url,
            suggested_sources if isinstance(suggested_sources, list) else [],
        )
        if internal_inlinks is not None and internal_inlinks <= 1 and relevant_sources:
            action = _base_manual_business_action(
                action_type=ACTION_INTERNAL_LINKING_OPPORTUNITY,
                features=features,
                page_type=page_type,
                rationale="This business page has low internal inlinks and has relevant source pages available.",
                payload={
                    "summary": "Add contextual internal links from relevant source pages instead of creating duplicate per-page fixes.",
                    "internal_inlinks": internal_inlinks,
                    "source_candidates": relevant_sources[:5],
                },
            )
            actions.append(enrich_action_with_business_context(action=action, project_id=project_id, features=features))

    ai_bot_access = features.get("ai_bot_access") if isinstance(features.get("ai_bot_access"), dict) else {}
    blocked_search_bots = [
        bot
        for bot in ("oai_searchbot", "claude_searchbot", "perplexitybot")
        if str(ai_bot_access.get(bot) or "").lower() == "blocked"
    ]
    if blocked_search_bots:
        action = _base_manual_business_action(
            action_type=ACTION_AI_BOT_ACCESS_POLICY,
            features=features,
            page_type=page_type,
            rationale="AI search crawler access appears blocked for one or more visibility-focused bots.",
            payload={
                "summary": "Review robots.txt and WAF policy manually; do not auto-publish crawler access changes.",
                "blocked_search_bots": blocked_search_bots,
                "training_bot_note": "Search crawler access should be decided separately from training crawler access.",
            },
        )
        actions.append(enrich_action_with_business_context(action=action, project_id=project_id, features=features))

    return actions


def build_crawl_access_blocker_action(*, project_id: str, job: dict[str, Any], page: dict[str, Any]) -> dict[str, Any] | None:
    stats = job.get("stats") if isinstance(job.get("stats"), dict) else {}
    audited = int(stats.get("audits_done") or stats.get("sitemap_audited") or stats.get("crawl_audited") or 0)
    queued = int(stats.get("queued_total") or 0)
    unreliable = int(stats.get("unreliable_snapshots") or 0)
    errors = int(stats.get("error_snapshots") or 0)
    denominator = max(audited, queued, 1)
    media_noise = int(stats.get("sitemap_noise_rejected") or stats.get("noise_rejected_count") or 0)
    threshold_unreliable = max(10, int(denominator * 0.30))
    threshold_errors = max(5, int(denominator * 0.15))
    eligible = unreliable >= threshold_unreliable or errors >= threshold_errors
    if not eligible:
        return None

    url = str(page.get("url") or job.get("seed_url") or "")
    sample_reasons = stats.get("snapshot_unreliable_reasons") if isinstance(stats.get("snapshot_unreliable_reasons"), dict) else {}
    action = {
        "type": ACTION_CRAWL_ACCESS_BLOCKER,
        "target": {"page_id": str(page.get("id") or page.get("_id") or ""), "url": url, "scope": "site"},
        "payload": {
            "manual_only": True,
            "summary": "Review crawl access, WAF/CDN responses, robots policy, and sitemap quality before content recommendations.",
            "stats": {
                "audited": audited,
                "queued_total": queued,
                "unreliable_snapshots": unreliable,
                "error_snapshots": errors,
                "sitemap_noise_rejected": media_noise,
                "sample_reasons": sample_reasons,
            },
        },
        "rationale": "The latest crawl produced too many unreliable or error snapshots for safe SEO/GEO content recommendations.",
        "source": "crawl_quality",
        "page_type": "utility",
        "page_type_source": "site_diagnostic",
        "page_type_confirmed": True,
        "problem_summary": "A large share of the latest crawl could not be audited reliably.",
        "value_summary": "Fixing crawl access unlocks reliable SEO/GEO recommendations and prevents false positives.",
        "field_modified": "manual_diagnostic",
        "recommendation_confidence": "HIGH",
        "quality_gate": {
            "visible": True,
            "suppression_reason": None,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": False,
            "llm_validated": False,
        },
        "snapshot_reliable": True,
        "page_type_reliable": True,
        "payload_safe": True,
        "publish_eligible": False,
    }
    return enrich_action_with_business_context(action=action, project_id=project_id, features=None, write_policy={"mode": "manual_review", "safe": False})


def get_anchor_page_for_site_recommendation(*, project_id: str, db: Database) -> dict[str, Any] | None:
    doc = db["pages"].find_one({"project_id": project_id}, sort=[("updated_at", -1), ("created_at", -1)])
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc
