from __future__ import annotations

from math import isnan
from typing import Any, Literal, TypedDict

from app.services.page_type_inference import PageTypeDetails


RecommendationConfidence = Literal["HIGH", "MEDIUM", "LOW"]


class ActionQualityContract(TypedDict, total=False):
    page_type: str
    page_type_source: str
    page_type_confirmed: bool
    problem_summary: str
    value_summary: str
    field_modified: str
    recommendation_confidence: RecommendationConfidence
    title_change_class: str
    title_strategy: str
    title_value_score: float
    entity_coverage_gain: float
    engine_version: str
    needs_reaudit: bool


_VALUE_SUMMARIES = {
    "UPDATE_TITLE": "Improve the page title without weakening the page's core meaning.",
    "UPDATE_META_DESCRIPTION": "Improve the meta description so search snippets are clearer and more compelling.",
    "ADD_H1": "Add a clear primary heading that matches the page topic.",
    "SET_CANONICAL": "Set a cleaner canonical URL to reduce ambiguity for search engines.",
    "SET_HTML_LANG": "Set the page language so browsers, search engines and assistive tools interpret the content correctly.",
    "SET_VIEWPORT": "Add a mobile viewport tag so the page can render predictably on phones and tablets.",
    "ADD_TLDR_SUMMARY": "Add a short answer-first summary so AI systems can extract the page faster.",
    "ADD_CITATION_SOURCES": "Add external sources that strengthen factual trust and citation potential.",
    "ADD_STATISTICS": "Add sourced quantitative proof points that support the page's claims.",
    "IMPROVE_ENTITY_COVERAGE": "Strengthen topical/entity coverage so the page is easier to ground and cite.",
    "ADD_STRUCTURED_DATA": "Add structured data that makes the page easier to interpret programmatically.",
    "ADD_TABLE_OF_CONTENTS": "Add internal structure that improves navigability and extraction.",
    "ADD_DEFINITION_LIST": "Add compact term-to-definition mappings for important concepts.",
    "UPDATE_CONTENT_FRESHNESS": "Refresh stale content and reinforce recency signals.",
    "ADD_AUTHOR_EXPERTISE": "Add visible authorship or expertise signals that strengthen trust.",
    "ADD_FAQ_SCHEMA": "Add FAQ schema for grounded answer extraction.",
    "ADD_ALT_TEXT": "Add alt text so linked images are easier to understand and index.",
}

_FIELD_MODIFIED = {
    "UPDATE_TITLE": "seo_title",
    "UPDATE_META_DESCRIPTION": "meta_description",
    "ADD_H1": "h1",
    "SET_CANONICAL": "canonical_url",
    "SET_HTML_LANG": "html_lang",
    "SET_VIEWPORT": "viewport",
    "ADD_TLDR_SUMMARY": "page_content",
    "ADD_CITATION_SOURCES": "page_content",
    "ADD_STATISTICS": "page_content",
    "IMPROVE_ENTITY_COVERAGE": "page_content",
    "ADD_STRUCTURED_DATA": "structured_data",
    "ADD_TABLE_OF_CONTENTS": "page_content",
    "ADD_DEFINITION_LIST": "page_content",
    "UPDATE_CONTENT_FRESHNESS": "page_content",
    "ADD_AUTHOR_EXPERTISE": "page_content",
    "ADD_FAQ_SCHEMA": "structured_data",
    "ADD_ALT_TEXT": "image_alt_text",
}

_ACTION_LABELS = {
    "UPDATE_TITLE": "title",
    "UPDATE_META_DESCRIPTION": "meta description",
    "ADD_H1": "primary heading",
    "SET_CANONICAL": "canonical URL",
    "SET_HTML_LANG": "page language",
    "SET_VIEWPORT": "mobile viewport",
    "ADD_TLDR_SUMMARY": "answer-first summary",
    "ADD_CITATION_SOURCES": "citation sources",
    "ADD_STATISTICS": "supporting statistics",
    "IMPROVE_ENTITY_COVERAGE": "entity coverage",
    "ADD_STRUCTURED_DATA": "structured data",
    "ADD_TABLE_OF_CONTENTS": "table of contents",
    "ADD_DEFINITION_LIST": "definition list",
    "UPDATE_CONTENT_FRESHNESS": "content freshness",
    "ADD_AUTHOR_EXPERTISE": "author expertise",
    "ADD_FAQ_SCHEMA": "FAQ schema",
    "ADD_ALT_TEXT": "image alt text",
}


def _safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if isnan(result):
        return None
    return result


def _heading_total(features: dict[str, Any] | None) -> int | None:
    if not isinstance(features, dict):
        return None
    h1 = _safe_int(features.get("h1_count")) or 0
    h2 = _safe_int(features.get("h2_count")) or 0
    h3 = _safe_int(features.get("h3_count")) or 0
    total = h1 + h2 + h3
    return total or None


def _page_context_bits(*, page_type: str, features: dict[str, Any] | None) -> list[str]:
    bits = [f"{page_type} page"]
    if not isinstance(features, dict):
        return bits
    word_count = _safe_int(features.get("word_count"))
    if word_count:
        bits.append(f"{word_count} words")
    heading_total = _heading_total(features)
    if heading_total:
        bits.append(f"{heading_total} headings")
    links_external = _safe_int(features.get("links_external"))
    if links_external:
        bits.append(f"{links_external} external links")
    return bits


def _format_page_context(*, page_type: str, features: dict[str, Any] | None) -> str:
    bits = _page_context_bits(page_type=page_type, features=features)
    if len(bits) == 1:
        return bits[0]
    return f"{bits[0]} ({', '.join(bits[1:])})"


def _format_score_percent(value: float | None) -> str | None:
    if value is None:
        return None
    return f"{round(value * 100):d}%"


def _build_problem_summary(
    *,
    action: dict[str, Any],
    page_type_details: PageTypeDetails,
    features: dict[str, Any] | None,
) -> str:
    action_type = str(action.get("type") or "")
    rationale = str(action.get("rationale") or "").strip()
    if not isinstance(features, dict) and rationale:
        return rationale
    payload = action.get("payload") or {}
    score_context = action.get("geo_score_context") or {}
    rule = action.get("source_rule") or {}
    page_context = _format_page_context(page_type=page_type_details["page_type"], features=features)

    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"}:
        current = str(payload.get("current") or "").strip()
        if current:
            return f"This {page_context} still uses a weak { _ACTION_LABELS.get(action_type, 'field') } ({len(current)} chars)."
        return f"This {page_context} is missing a strong { _ACTION_LABELS.get(action_type, 'field') }."
    if action_type == "ADD_H1":
        return f"This {page_context} is missing a clean primary heading."
    if action_type == "SET_CANONICAL":
        return f"This {page_context} has no clean self-referencing canonical candidate."
    if action_type == "SET_HTML_LANG":
        current = str(payload.get("current") or "").strip()
        if current:
            return f"This {page_context} has a page language value that should be reviewed."
        return f"This {page_context} is missing a page language value."
    if action_type == "SET_VIEWPORT":
        return f"This {page_context} is missing a mobile viewport tag."

    score_key = str(score_context.get("score_key") or rule.get("score_key") or "").strip().replace("_", " ")
    score_value = _format_score_percent(_safe_float(score_context.get("score_value")))
    threshold = _format_score_percent(_safe_float(score_context.get("threshold")))
    if score_key and score_value and threshold:
        return f"This {page_context} is under target on {score_key} ({score_value} vs {threshold})."
    return rationale or f"{action_type or 'UNKNOWN_ACTION'} detected on this page."


def _build_value_summary(
    *,
    action: dict[str, Any],
    page_type_details: PageTypeDetails,
    features: dict[str, Any] | None,
) -> str:
    action_type = str(action.get("type") or "")
    base = _VALUE_SUMMARIES.get(action_type, "Improve the page with a targeted recommendation.")
    payload = action.get("payload") or {}
    score_context = action.get("geo_score_context") or {}

    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"}:
        proposed = str(payload.get("proposed") or "").strip()
        current = str(payload.get("current") or "").strip()
        if proposed:
            delta = len(proposed) - len(current)
            if current:
                title_value_score = _safe_float(payload.get("title_value_score"))
                score_suffix = f" Title value score: {title_value_score:.0f}/100." if title_value_score is not None else ""
                return f"{base} Proposed length: {len(proposed)} chars ({delta:+d} vs current).{score_suffix}"
            return f"{base} Proposed length: {len(proposed)} chars."
    if action_type == "ADD_H1":
        proposed = str(payload.get("proposed") or "").strip()
        if proposed:
            return f"{base} Proposed heading length: {len(proposed)} chars."
    if action_type == "SET_HTML_LANG":
        proposed = str(payload.get("proposed") or "").strip()
        if proposed:
            return f"{base} Proposed language: {proposed}."
    if action_type == "SET_VIEWPORT":
        proposed = str(payload.get("proposed") or "").strip()
        if proposed:
            return f"{base} Proposed viewport value is ready for review."

    score_key = str(score_context.get("score_key") or "").strip().replace("_", " ")
    score_value = _format_score_percent(_safe_float(score_context.get("score_value")))
    threshold = _format_score_percent(_safe_float(score_context.get("threshold")))
    if score_key and score_value and threshold:
        return f"{base} This recommendation targets {score_key} on this {page_type_details['page_type']} page ({score_value} vs {threshold})."

    if isinstance(features, dict):
        word_count = _safe_int(features.get("word_count"))
        if word_count:
            return f"{base} Page length: {word_count} words."
    return base


def _has_measurable_diff(action: dict[str, Any]) -> bool:
    payload = action.get("payload")
    if not isinstance(payload, dict):
        return False

    current = payload.get("current")
    proposed = payload.get("proposed")
    if isinstance(current, str) and isinstance(proposed, str):
        return current.strip() != proposed.strip() and bool(proposed.strip())
    if current is None and isinstance(proposed, str):
        return bool(proposed.strip())
    return False


def infer_recommendation_confidence(
    *,
    action: dict[str, Any],
    page_type_details: PageTypeDetails,
) -> RecommendationConfidence:
    if _has_measurable_diff(action):
        return "HIGH" if page_type_details["confirmed"] else "MEDIUM"

    payload = action.get("payload")
    if isinstance(payload, dict):
        proposed = payload.get("proposed")
        if isinstance(proposed, str) and proposed.strip():
            return "MEDIUM" if page_type_details["confirmed"] else "LOW"
        if payload.get("targets") or payload.get("items"):
            return "MEDIUM"

    return "LOW"


def build_action_quality_contract(
    *,
    action: dict[str, Any],
    page_type_details: PageTypeDetails,
    engine_version: str,
    features: dict[str, Any] | None = None,
) -> ActionQualityContract:
    contract: ActionQualityContract = {
        "page_type": page_type_details["page_type"],
        "page_type_source": page_type_details["source"],
        "page_type_confirmed": page_type_details["confirmed"],
        "problem_summary": _build_problem_summary(action=action, page_type_details=page_type_details, features=features),
        "value_summary": _build_value_summary(action=action, page_type_details=page_type_details, features=features),
        "field_modified": _FIELD_MODIFIED.get(str(action.get("type") or ""), "page_content"),
        "recommendation_confidence": infer_recommendation_confidence(action=action, page_type_details=page_type_details),
        "engine_version": engine_version,
    }
    payload = action.get("payload") or {}
    if isinstance(payload, dict) and str(action.get("type") or "") == "UPDATE_TITLE":
        for key in ("title_change_class", "title_strategy", "title_value_score", "entity_coverage_gain"):
            if payload.get(key) is not None:
                contract[key] = payload[key]
    return contract


def mark_action_needs_reaudit(action: dict[str, Any], *, current_engine_version: str) -> bool:
    action_engine_version = str(action.get("engine_version") or "").strip()
    if not action_engine_version:
        return True
    return action_engine_version != current_engine_version
