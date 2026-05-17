from __future__ import annotations

import re
from typing import Any

from app.services.snapshot_quality import STRUCTURAL_ACTION_TYPES, snapshot_quality_from_features, text_gibberish_score


UTILITY_BLOCKED_ACTION_TYPES = {
    "UPDATE_TITLE",
    "UPDATE_META_DESCRIPTION",
    "ADD_H1",
    "SET_CANONICAL",
    "SET_HTML_LANG",
    "SET_VIEWPORT",
    "ADD_STRUCTURED_DATA",
    "ADD_TLDR_SUMMARY",
    "ADD_CITATION_SOURCES",
    "ADD_STATISTICS",
    "IMPROVE_ENTITY_COVERAGE",
    "ADD_ENTITY_DEFINITIONS",
    "UPDATE_CONTENT_FRESHNESS",
    "ADD_AUTHOR_EXPERTISE",
    "ADD_TABLE_OF_CONTENTS",
    "ADD_FAQ_SCHEMA",
}

LOW_CONFIDENCE_STRUCTURAL_ACTION_TYPES = STRUCTURAL_ACTION_TYPES | {
    "UPDATE_META_DESCRIPTION",
    "ADD_TLDR_SUMMARY",
    "ADD_FAQ_SCHEMA",
}

GEO_ACTION_TYPES = {
    "ADD_TLDR_SUMMARY",
    "ADD_CITATION_SOURCES",
    "ADD_STATISTICS",
    "IMPROVE_ENTITY_COVERAGE",
    "ADD_ENTITY_DEFINITIONS",
    "UPDATE_CONTENT_FRESHNESS",
    "ADD_AUTHOR_EXPERTISE",
    "ADD_TABLE_OF_CONTENTS",
    "ADD_FAQ_SCHEMA",
}

GENERIC_CONTENT_INSTRUCTION_ACTION_TYPES = {
    "ADD_TLDR_SUMMARY",
    "ADD_CITATION_SOURCES",
    "ADD_STATISTICS",
    "ADD_AUTHOR_EXPERTISE",
}

SPECIFIC_JSONLD_TYPES = {
    "product",
    "article",
    "blogposting",
    "newsarticle",
    "technicalarticle",
    "faqpage",
    "howto",
}

_PROTECTED_TITLE_TOKEN_RE = re.compile(
    r"^(?:[a-z]*\d+[a-z0-9+.-]*|\d+(?:[.,]\d+)?(?:go|gb|tb|mhz|ghz|hz|mm|cm|m|ml|l|w|mah|v|kg|g|pouces?|inch|in)|"
    r"ddr\d?|spf\d+|usb-c|wi-?fi|bluetooth|4k|8k|hd|uhd|n[0o]?)$",
    re.IGNORECASE,
)


def _normalized_jsonld_types(features: dict[str, Any]) -> set[str]:
    result: set[str] = set()
    for raw in features.get("jsonld_types") or []:
        text = str(raw or "").strip().lower()
        if "/" in text:
            text = text.rsplit("/", 1)[-1]
        if ":" in text:
            text = text.rsplit(":", 1)[-1]
        if text:
            result.add(text)
    return result


def _jsonld_already_covers_page(features: dict[str, Any], page_type: str) -> bool:
    types = _normalized_jsonld_types(features)
    if not types:
        return False
    if page_type == "product":
        return "product" in types or "offer" in types
    if page_type in {"article", "guide"}:
        return bool(types & {"article", "blogposting", "newsarticle", "technicalarticle", "howto"})
    if page_type == "support":
        return bool(types & {"faqpage", "qapage", "contactpage", "aboutpage"})
    return bool(types & SPECIFIC_JSONLD_TYPES)


def _walk_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        strings: list[str] = []
        for item in value.values():
            strings.extend(_walk_strings(item))
        return strings
    if isinstance(value, list):
        strings = []
        for item in value:
            strings.extend(_walk_strings(item))
        return strings
    return []


def _payload_is_safe(action: dict[str, Any]) -> bool:
    payload = action.get("payload")
    if not isinstance(payload, dict):
        return False

    action_type = str(action.get("type") or "")
    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION", "ADD_H1", "SET_CANONICAL"} and not payload.get("proposed"):
        return False
    if action_type == "ADD_STRUCTURED_DATA":
        jsonld = payload.get("jsonld")
        if not isinstance(jsonld, dict):
            return False
        if not jsonld.get("@context") or not jsonld.get("@type") or not jsonld.get("url"):
            return False
    if action_type == "ADD_ALT_TEXT":
        support_mode = str(payload.get("support_mode") or "").strip().lower()
        manual_only_payload = bool(payload.get("manual_only"))
        items = payload.get("items")
        targets = payload.get("targets")
        if not isinstance(items, list) or not items:
            return False
        if support_mode not in {"auto_supported", "manual_only"} and not manual_only_payload:
            return False
        if support_mode == "auto_supported":
            if not isinstance(targets, list) or not targets:
                return False
            for target in targets:
                if not isinstance(target, dict):
                    return False
                if not str(target.get("proposed_alt") or "").strip():
                    return False
                if not (target.get("media_id") or target.get("img_src")):
                    return False

    for text in _walk_strings(payload):
        if len(text) > 20 and text_gibberish_score(text) >= 0.25:
            return False
    return True


def _is_generic_content_instruction(action: dict[str, Any]) -> bool:
    action_type = str(action.get("type") or "")
    if action_type not in GENERIC_CONTENT_INSTRUCTION_ACTION_TYPES:
        return False
    if bool(action.get("llm_validated")):
        return False
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    proposed = str(payload.get("proposed") or "").strip().lower()
    if not proposed:
        return True
    return proposed.startswith("add ")


def _semantic_tokens(value: str | None) -> set[str]:
    return {token for token in re.split(r"[^a-z0-9+.-]+", str(value or "").lower()) if len(token) >= 2}


def lost_protected_title_tokens(current: str | None, proposed: str | None) -> set[str]:
    current_tokens = _semantic_tokens(current)
    proposed_tokens = _semantic_tokens(proposed)
    lost = current_tokens - proposed_tokens
    suffix_tokens = {
        "boutique",
        "marketplace",
        "official",
        "officiel",
        "shop",
        "store",
        "prix",
        "best",
        "price",
    }
    important_lost = {token for token in lost if len(token) >= 4 and token not in suffix_tokens}
    protected_lost = {token for token in lost if _PROTECTED_TITLE_TOKEN_RE.search(token)}
    return important_lost | protected_lost


def build_quality_gate(
    *,
    action: dict[str, Any],
    features: dict[str, Any],
    page_type_details: dict[str, Any],
) -> dict[str, Any]:
    action_type = str(action.get("type") or "")
    page_type = str(page_type_details.get("page_type") or action.get("page_type") or "")
    snapshot_quality = snapshot_quality_from_features(features)
    snapshot_reliable = bool(snapshot_quality.get("reliable"))
    page_type_source = str(page_type_details.get("source") or "")
    page_type_reliable = (
        bool(page_type_details.get("confirmed"))
        or page_type_source in {"jsonld", "cms_mapping"}
        or (page_type_source == "url" and page_type not in {"", "other"})
    )
    payload_safe = _payload_is_safe(action)

    visible = True
    suppression_reason: str | None = None

    if not snapshot_reliable:
        visible = False
        suppression_reason = "unreliable_snapshot"
    elif not page_type_reliable and action_type in (LOW_CONFIDENCE_STRUCTURAL_ACTION_TYPES | GEO_ACTION_TYPES):
        visible = False
        suppression_reason = "unreliable_page_type"
    elif page_type == "utility" and action_type in UTILITY_BLOCKED_ACTION_TYPES:
        visible = False
        suppression_reason = "utility_page"
    elif action_type == "ADD_STRUCTURED_DATA" and _jsonld_already_covers_page(features, page_type):
        visible = False
        suppression_reason = "structured_data_already_present"
    elif action_type == "UPDATE_TITLE":
        payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
        lost = lost_protected_title_tokens(payload.get("current"), payload.get("proposed"))
        if lost:
            visible = False
            suppression_reason = "title_would_drop_protected_tokens"
    elif _is_generic_content_instruction(action):
        visible = False
        suppression_reason = "generic_content_instruction"
    elif not payload_safe:
        visible = False
        suppression_reason = "unsafe_payload"

    page_type_required = action_type in LOW_CONFIDENCE_STRUCTURAL_ACTION_TYPES
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    manual_only_payload = bool(payload.get("manual_only")) or str(payload.get("support_mode") or "") == "manual_only"
    publish_eligible = (
        visible
        and payload_safe
        and snapshot_reliable
        and (not page_type_required or page_type_reliable)
        and not manual_only_payload
        and action_type not in {"ADD_STRUCTURED_DATA", "ADD_FAQ_SCHEMA"}
    )

    return {
        "visible": visible,
        "suppression_reason": suppression_reason,
        "snapshot_reliable": snapshot_reliable,
        "snapshot_score": snapshot_quality.get("score"),
        "snapshot_reasons": snapshot_quality.get("reasons") or [],
        "page_type_reliable": page_type_reliable,
        "payload_safe": payload_safe,
        "publish_eligible": publish_eligible,
        "llm_validated": bool(action.get("llm_validated")),
    }


def apply_recommendation_gate(
    *,
    action: dict[str, Any],
    features: dict[str, Any],
    page_type_details: dict[str, Any],
) -> dict[str, Any]:
    gated = dict(action)
    quality_gate = build_quality_gate(action=gated, features=features, page_type_details=page_type_details)
    gated["quality_gate"] = quality_gate
    gated["snapshot_reliable"] = quality_gate["snapshot_reliable"]
    gated["page_type_reliable"] = quality_gate["page_type_reliable"]
    gated["payload_safe"] = quality_gate["payload_safe"]
    gated["publish_eligible"] = quality_gate["publish_eligible"]
    gated["suppression_reason"] = quality_gate["suppression_reason"]
    gated["llm_validated"] = quality_gate["llm_validated"]
    return gated
