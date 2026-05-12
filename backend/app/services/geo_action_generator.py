from __future__ import annotations

import re
from typing import Any

from app.services.action_payloads import brand_from_url, title_from_url_slug
from app.services.action_policy import should_suppress_action_recommendations
from app.services.action_quality import build_action_quality_contract
from app.services.audit_engine import ENGINE_VERSION
from app.services.page_type_inference import infer_page_type_details
from app.services.recommendation_gate import apply_recommendation_gate
from app.services.snapshot_quality import is_snapshot_reliable, text_gibberish_score
from app.services.utils import get_logger


logger = get_logger(__name__)

INFORMATIONAL_INTENTS = {"faq", "guide", "blog", "support"}
FAQ_ACTION_INTENTS = {"faq", "guide", "support", "blog"}
FAQ_MIN_WORDS_BY_INTENT = {
    "faq": 200,
    "guide": 400,
    "support": 400,
    "blog": 400,
}

MIN_CONTENT_WORDS = 20
MAX_GEO_ACTIONS_PER_PAGE = 5
_JSONLD_CONTEXT = "https://schema.org"

_SEVERITY_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
_STRICTNESS_WORD_MULTIPLIER = {
    "conservative": 1.15,
    "balanced": 1.0,
    "aggressive": 0.85,
}
_STRICTNESS_THRESHOLD_MULTIPLIER = {
    "conservative": 0.9,
    "balanced": 1.0,
    "aggressive": 1.1,
}
_STRICTNESS_ACTION_CAP = {
    "conservative": 4,
    "balanced": MAX_GEO_ACTIONS_PER_PAGE,
    "aggressive": 6,
}


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _has_faq_schema(features: dict[str, Any]) -> bool:
    jsonld_types = [str(item).lower() for item in (features.get("jsonld_types") or [])]
    return any("faq" in item for item in jsonld_types)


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


def _has_relevant_structured_data(features: dict[str, Any], page_type: str) -> bool:
    types = _normalized_jsonld_types(features)
    if not types:
        return False
    if page_type == "product":
        return bool(types & {"product", "offer"})
    if page_type in {"article", "guide"}:
        return bool(types & {"article", "blogposting", "newsarticle", "technicalarticle", "howto"})
    if page_type == "support":
        return bool(types & {"faqpage", "qapage", "contactpage", "aboutpage"})
    return False


def _has_tldr(clean_text: str) -> bool:
    head = clean_text[:400].lower()
    markers = ("tl;dr", "in summary", "key takeaway", "en resume", "en bref")
    return any(marker in head for marker in markers)


def _has_stats(clean_text: str) -> bool:
    return bool(re.search(r"\b\d+[.,]?\d*\s*%\b", clean_text))


def _heading_total(features: dict[str, Any]) -> int:
    return (
        _as_int(features.get("h1_count"))
        + _as_int(features.get("h2_count"))
        + _as_int(features.get("h3_count"))
    )


def _word_count(nlp_signals: dict[str, Any], clean_text: str) -> int:
    return _as_int(nlp_signals.get("word_count"), len(clean_text.split()))


def _normalized_strictness(project_config: dict[str, Any] | None) -> str:
    value = str((project_config or {}).get("suppression_strictness") or "balanced").strip().lower()
    return value if value in _STRICTNESS_WORD_MULTIPLIER else "balanced"


def _threshold(project_config: dict[str, Any] | None, key: str, default: float) -> float:
    custom = (project_config or {}).get("custom_thresholds") or {}
    if key in custom:
        return _as_float(custom.get(key), default)
    strictness = _normalized_strictness(project_config)
    return round(default * _STRICTNESS_THRESHOLD_MULTIPLIER[strictness], 4)


def _minimum_words(project_config: dict[str, Any] | None, default: int) -> int:
    strictness = _normalized_strictness(project_config)
    return max(MIN_CONTENT_WORDS, int(round(default * _STRICTNESS_WORD_MULTIPLIER[strictness])))


def _faq_signal_count(*, features: dict[str, Any], nlp_signals: dict[str, Any]) -> int:
    signals = 0
    if _as_int(features.get("h2_count")) + _as_int(features.get("h3_count")) >= 2:
        signals += 1
    if nlp_signals.get("topics"):
        signals += 1
    if len(nlp_signals.get("entities") or []) >= 3:
        signals += 1
    return signals


def _first_non_empty(*values: Any) -> str | None:
    for value in values:
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        if text:
            return text
    return None


def _truncate_to_words(text: str, max_words: int) -> str:
    words = re.sub(r"\s+", " ", str(text or "")).strip().split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]).rstrip(" -|,:;")


def _structured_data_name_from_slug(page_url: str) -> str | None:
    slug_title = title_from_url_slug(page_url, brand=None, max_len=80)
    if slug_title:
        return slug_title

    path = str(page_url or "").strip().rstrip("/")
    if not path:
        return None
    slug = path.rsplit("/", 1)[-1]
    if not slug or slug in {"index", "index.html", "index.php"}:
        return None

    words = [part for part in re.split(r"[-_]+", slug) if part]
    if not words or not any(re.search(r"[A-Za-z]", word) for word in words):
        return None
    return " ".join(word.capitalize() for word in words)


def _structured_data_schema_type(page_type: str) -> str:
    if page_type == "product":
        return "Product"
    if page_type in {"article", "guide"}:
        return "Article"
    return "WebPage"


def _structured_data_name(*, features: dict[str, Any], page_url: str) -> str | None:
    return _first_non_empty(
        features.get("title"),
        features.get("h1"),
        _structured_data_name_from_slug(page_url),
    )


def _structured_data_description(*, clean_text: str, features: dict[str, Any]) -> str | None:
    meta_description = _first_non_empty(features.get("meta_description"))
    if meta_description and text_gibberish_score(meta_description) < 0.25:
        return meta_description

    fallback = _truncate_to_words(clean_text, 28)
    if len(fallback) < 50 or text_gibberish_score(fallback) >= 0.12:
        return None
    return fallback


def _build_structured_data_jsonld(
    *,
    page_type: str,
    features: dict[str, Any],
    clean_text: str,
    page_url: str,
) -> dict[str, Any]:
    schema_type = _structured_data_schema_type(page_type)
    resolved_url = str(page_url or features.get("url") or "").strip()
    name = _structured_data_name(features=features, page_url=resolved_url) or "Page"
    description = _structured_data_description(clean_text=clean_text, features=features)
    image_url = _first_non_empty(features.get("primary_image_url"))
    brand = brand_from_url(resolved_url)

    jsonld: dict[str, Any] = {
        "@context": _JSONLD_CONTEXT,
        "@type": schema_type,
        "url": resolved_url,
    }

    if schema_type == "Product":
        jsonld["name"] = name
        if description:
            jsonld["description"] = description
        if image_url:
            jsonld["image"] = [image_url]
        if brand:
            jsonld["brand"] = {"@type": "Brand", "name": brand}
        return jsonld

    if schema_type == "Article":
        jsonld["headline"] = name
        if description:
            jsonld["description"] = description
        jsonld["mainEntityOfPage"] = resolved_url
        if image_url:
            jsonld["image"] = [image_url]
        if brand:
            jsonld["author"] = {"@type": "Organization", "name": brand}
        return jsonld

    jsonld["name"] = name
    if description:
        jsonld["description"] = description
    jsonld["mainEntityOfPage"] = resolved_url
    if image_url:
        jsonld["primaryImageOfPage"] = {"@type": "ImageObject", "url": image_url}
    return jsonld


def get_faq_action_candidate(
    *,
    geo_signals: dict[str, Any],
    features: dict[str, Any],
    nlp_signals: dict[str, Any],
    clean_text: str = "",
    page_url: str = "",
    project_config: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    normalized_page_url = str(page_url or features.get("url") or "").strip()
    page_type_details = infer_page_type_details(features=features, nlp_signals=nlp_signals)
    if page_type_details["page_type"] == "utility":
        logger.debug("FAQ schema skipped for utility page_type url=%s", normalized_page_url)
        return None
    if not is_snapshot_reliable(features):
        logger.debug("FAQ schema skipped for unreliable snapshot url=%s", normalized_page_url)
        return None
    if normalized_page_url and should_suppress_action_recommendations(normalized_page_url):
        logger.debug("FAQ schema skipped for utility page url=%s", normalized_page_url)
        return None

    answer_first = _as_float(geo_signals.get("answer_first_score"), 1.0)
    answer_first_threshold = _threshold(project_config, "answer_first_score", 0.30)
    if answer_first >= answer_first_threshold:
        return None

    intent = str(nlp_signals.get("intent") or "other").lower()
    if intent not in FAQ_ACTION_INTENTS:
        logger.debug("FAQ schema skipped for non-eligible intent=%s url=%s", intent, normalized_page_url)
        return None

    if _has_faq_schema(features):
        return None

    word_count = _word_count(nlp_signals, clean_text)
    min_words = _minimum_words(project_config, FAQ_MIN_WORDS_BY_INTENT.get(intent, 999_999))
    if word_count < min_words:
        logger.debug(
            "FAQ schema skipped for short content intent=%s words=%s min_words=%s url=%s",
            intent,
            word_count,
            min_words,
            normalized_page_url,
        )
        return None

    if _faq_signal_count(features=features, nlp_signals=nlp_signals) <= 0:
        logger.debug("FAQ schema skipped for weak content signals intent=%s url=%s", intent, normalized_page_url)
        return None

    geo_total = _as_int(geo_signals.get("geo_total_score"), 0)
    action = {
        "type": "ADD_FAQ_SCHEMA",
        "target": {"scope": "page"},
        "rationale": (
            f"Answer-first score is low ({answer_first:.0%}) and the page looks suitable for a structured FAQ block. "
            "A concise FAQ can improve direct-answer extraction by AI systems when grounded in the page content."
        ),
        "source": "geo_analyzer",
        "source_rule": {
            "id": "geo_faq_schema",
            "severity": "HIGH",
            "ease_of_fix": "MEDIUM",
            "score_key": "answer_first_score",
            "threshold": answer_first_threshold,
        },
        "geo_score_context": {
            "score_key": "answer_first_score",
            "score_value": round(answer_first, 4),
            "threshold": answer_first_threshold,
            "geo_total": geo_total,
        },
        "debug_context": {
            "intent": intent,
            "word_count": word_count,
            "faq_signal_count": _faq_signal_count(features=features, nlp_signals=nlp_signals),
        },
    }
    action.update(
        build_action_quality_contract(
            action=action,
            page_type_details=page_type_details,
            engine_version=ENGINE_VERSION,
            features=features,
        )
    )
    return action


def _build_structured_data_action(
    *,
    structure: float,
    structured_data_threshold: float,
    jsonld_items_count: int,
    geo_total: int,
    page_type_details: dict[str, Any],
    features: dict[str, Any],
    clean_text: str,
    normalized_page_url: str,
) -> dict[str, Any] | None:
    page_type = str(page_type_details.get("page_type") or "other")
    if page_type not in {"article", "guide", "support", "product", "category", "landing", "other"}:
        return None
    if not is_snapshot_reliable(features):
        return None
    if _has_relevant_structured_data(features, page_type):
        return None
    if structure >= structured_data_threshold or jsonld_items_count != 0:
        return None

    jsonld = _build_structured_data_jsonld(
        page_type=page_type,
        features=features,
        clean_text=clean_text,
        page_url=normalized_page_url,
    )
    schema_type = str(jsonld.get("@type") or "WebPage")
    action = _build_action(
        action_type="ADD_STRUCTURED_DATA",
        rule_id="geo_structured_data",
        rationale=(
            f"Structure score is low ({structure:.0%}) and no JSON-LD is present. "
            f"A concrete {schema_type} schema improves machine-readability and citation extraction."
        ),
        current="No JSON-LD structured data detected.",
        proposed=f"Add concrete schema.org JSON-LD ({schema_type}) matching the page content.",
        severity="HIGH",
        ease_of_fix="MEDIUM",
        score_key="structure_score",
        score_value=structure,
        threshold=structured_data_threshold,
        geo_total=geo_total,
        page_type_details=page_type_details,
        features=features,
        payload={
            "jsonld": jsonld,
            "jsonld_type": schema_type,
            "jsonld_context": _JSONLD_CONTEXT,
            "jsonld_strategy": "deterministic_page_type_payload",
        },
    )
    return apply_recommendation_gate(action=action, features=features, page_type_details=page_type_details)


def _build_action(
    *,
    action_type: str,
    rule_id: str,
    rationale: str,
    proposed: str,
    current: str,
    severity: str,
    ease_of_fix: str,
    score_key: str,
    score_value: float,
    threshold: float,
    geo_total: int,
    page_type_details: dict[str, Any],
    features: dict[str, Any],
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    action_payload = {"current": current, "proposed": proposed}
    if payload:
        action_payload.update(payload)
    action = {
        "type": action_type,
        "target": {"scope": "page"},
        "payload": action_payload,
        "rationale": rationale,
        "source": "geo_analyzer",
        "source_rule": {
            "id": rule_id,
            "severity": severity,
            "ease_of_fix": ease_of_fix,
            "score_key": score_key,
            "threshold": threshold,
        },
        "geo_score_context": {
            "score_key": score_key,
            "score_value": round(score_value, 4),
            "threshold": threshold,
            "geo_total": geo_total,
        },
    }
    action.update(
        build_action_quality_contract(
            action=action,
            page_type_details=page_type_details,
            engine_version=ENGINE_VERSION,
            features=features,
        )
    )
    return action


def generate_geo_actions(
    *,
    geo_signals: dict[str, Any],
    features: dict[str, Any],
    nlp_signals: dict[str, Any],
    clean_text: str = "",
    page_url: str = "",
    project_config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Generate deterministic GEO-specific actions from low GEO scores.

    FAQ schema is gated separately via ``get_faq_action_candidate`` because it
    now requires LLM enrichment before becoming a user-facing action.
    """
    normalized_page_url = str(page_url or features.get("url") or "").strip()
    if normalized_page_url and should_suppress_action_recommendations(normalized_page_url):
        return []

    if len(clean_text.split()) < MIN_CONTENT_WORDS:
        return []

    actions: list[dict[str, Any]] = []
    existing_types: set[str] = set()
    page_type_details = infer_page_type_details(features=features, nlp_signals=nlp_signals)
    page_type = page_type_details["page_type"]
    if page_type == "utility":
        return []
    if not is_snapshot_reliable(features):
        return []
    strictness = _normalized_strictness(project_config)
    enabled_action_types = {str(value).strip() for value in (project_config or {}).get("enabled_action_types") or [] if str(value).strip()}
    disabled_action_types = {str(value).strip() for value in (project_config or {}).get("disabled_action_types") or [] if str(value).strip()}
    answer_first_threshold = _threshold(project_config, "answer_first_score", 0.40)
    citation_sources_threshold = _threshold(project_config, "citation_sources_score", 0.30)
    statistics_threshold = _threshold(project_config, "statistics_score", 0.40)
    entity_coverage_low_threshold = _threshold(project_config, "entity_coverage_score", 0.30)
    entity_definition_threshold = _threshold(project_config, "definition_list_score", 0.40)
    freshness_threshold = _threshold(project_config, "freshness_score", 0.30)
    structured_data_threshold = _threshold(project_config, "structured_data_score", 0.30)
    table_of_contents_threshold = _threshold(project_config, "table_of_contents_score", 0.40)
    author_expertise_threshold = _threshold(project_config, "author_expertise_score", 0.40)
    minimum_informational_words = _minimum_words(project_config, 150)
    minimum_tldr_words = _minimum_words(project_config, 120)

    geo_total = _as_int(geo_signals.get("geo_total_score"), 0)
    answer_first = _as_float(geo_signals.get("answer_first_score"), 1.0)
    citation_readiness = _as_float(geo_signals.get("citation_readiness_score"), 1.0)
    entity_coverage = _as_float(geo_signals.get("entity_coverage_score"), 1.0)
    freshness = _as_float(geo_signals.get("freshness_score"), 1.0)
    structure = _as_float(geo_signals.get("structure_score"), 1.0)

    intent = str(nlp_signals.get("intent") or "other").lower()
    entities = nlp_signals.get("entities") or []
    entity_types = nlp_signals.get("entity_type_counts") or {}

    links_external = _as_int(features.get("links_external"), 0)
    jsonld_items_count = _as_int(features.get("jsonld_items_count"), 0)
    headings_total = _heading_total(features)
    word_count = _word_count(nlp_signals, clean_text)

    has_tldr = _has_tldr(clean_text)
    has_stats = _has_stats(clean_text)
    has_person_entity = _as_int(entity_types.get("PERSON"), 0) > 0

    def push(action: dict[str, Any]) -> None:
        action_type = str(action.get("type") or "")
        if not action_type or action_type in existing_types:
            return
        if enabled_action_types and action_type not in enabled_action_types:
            return
        if action_type in disabled_action_types:
            return
        existing_types.add(action_type)
        actions.append(action)

    if page_type == "product":
        if enabled_action_types and "ADD_STRUCTURED_DATA" not in enabled_action_types:
            return []
        if "ADD_STRUCTURED_DATA" in disabled_action_types:
            return []
        structured_data_action = _build_structured_data_action(
            structure=structure,
            structured_data_threshold=structured_data_threshold,
            jsonld_items_count=jsonld_items_count,
            geo_total=geo_total,
            page_type_details=page_type_details,
            features=features,
            clean_text=clean_text,
            normalized_page_url=normalized_page_url,
        )
        return [structured_data_action] if structured_data_action else []

    if page_type in {"article", "guide", "support"} and answer_first < answer_first_threshold and not has_tldr and word_count >= minimum_tldr_words:
        push(
            _build_action(
                action_type="ADD_TLDR_SUMMARY",
                rule_id="geo_tldr_summary",
                rationale=(
                    f"Answer-first score is weak ({answer_first:.0%}) and no short summary appears near the top. "
                    "A compact summary improves response quality in AI overviews."
                ),
                current="No concise summary block near top-of-page.",
                proposed="Add a 2-4 sentence TL;DR summary under the main heading.",
                severity="MEDIUM",
                ease_of_fix="EASY",
                score_key="answer_first_score",
                score_value=answer_first,
                threshold=answer_first_threshold,
                geo_total=geo_total,
                page_type_details=page_type_details,
                features=features,
            )
        )

    if page_type in {"article", "guide", "support"} and citation_readiness < citation_sources_threshold and intent in INFORMATIONAL_INTENTS and word_count >= minimum_informational_words and links_external < 2:
        push(
            _build_action(
                action_type="ADD_CITATION_SOURCES",
                rule_id="geo_citation_sources",
                rationale=(
                    f"Citation-readiness is low ({citation_readiness:.0%}) with only {links_external} external source(s). "
                    "AI systems trust pages that cite credible references."
                ),
                current=f"External reference links: {links_external}",
                proposed="Add 3-5 authoritative external sources that support the page's key claims.",
                severity="HIGH",
                ease_of_fix="MEDIUM",
                score_key="citation_readiness_score",
                score_value=citation_readiness,
                threshold=citation_sources_threshold,
                geo_total=geo_total,
                page_type_details=page_type_details,
                features=features,
            )
        )

    if page_type in {"article", "guide", "support"} and citation_readiness < statistics_threshold and intent in INFORMATIONAL_INTENTS and word_count >= minimum_informational_words and links_external >= 2 and not has_stats:
        push(
            _build_action(
                action_type="ADD_STATISTICS",
                rule_id="geo_add_statistics",
                rationale=(
                    f"Citation-readiness is below target ({citation_readiness:.0%}) and no numeric evidence was found. "
                    "Concrete statistics improve factual reuse in AI answers."
                ),
                current="No clear percentages or quantified claims detected.",
                proposed="Add 2-3 sourced quantitative metrics with clear attribution.",
                severity="MEDIUM",
                ease_of_fix="MEDIUM",
                score_key="citation_readiness_score",
                score_value=citation_readiness,
                threshold=statistics_threshold,
                geo_total=geo_total,
                page_type_details=page_type_details,
                features=features,
            )
        )

    if page_type in {"article", "guide", "support"} and entity_coverage < entity_coverage_low_threshold and intent in INFORMATIONAL_INTENTS and len(entities) < 3:
        push(
            _build_action(
                action_type="IMPROVE_ENTITY_COVERAGE",
                rule_id="geo_entity_coverage",
                rationale=(
                    f"Entity coverage is low ({entity_coverage:.0%}) with sparse named entities. "
                    "AI ranking models rely on strong topical/entity grounding."
                ),
                current=f"Detected entities: {len(entities)}",
                proposed="Expand content with key entities, brands, products, and concepts relevant to intent.",
                severity="MEDIUM",
                ease_of_fix="MEDIUM",
                score_key="entity_coverage_score",
                score_value=entity_coverage,
                threshold=entity_coverage_low_threshold,
                geo_total=geo_total,
                page_type_details=page_type_details,
                features=features,
            )
        )

    structured_data_action = _build_structured_data_action(
        structure=structure,
        structured_data_threshold=structured_data_threshold,
        jsonld_items_count=jsonld_items_count,
        geo_total=geo_total,
        page_type_details=page_type_details,
        features=features,
        clean_text=clean_text,
        normalized_page_url=normalized_page_url,
    )
    if structured_data_action is not None:
        push(structured_data_action)

    if page_type in {"article", "guide", "support"} and structure < table_of_contents_threshold and headings_total >= 7:
        push(
            _build_action(
                action_type="ADD_TABLE_OF_CONTENTS",
                rule_id="geo_table_of_contents",
                rationale=(
                    f"Structure score is moderate-low ({structure:.0%}) with {headings_total} headings. "
                    "A table of contents improves navigability for users and AI crawlers."
                ),
                current=f"Headings detected: {headings_total}; no explicit table of contents.",
                proposed="Add a table of contents with anchor links to major sections.",
                severity="LOW",
                ease_of_fix="EASY",
                score_key="structure_score",
                score_value=structure,
                threshold=table_of_contents_threshold,
                geo_total=geo_total,
                page_type_details=page_type_details,
                features=features,
            )
        )

    if page_type in {"article", "guide", "support"} and entity_coverage < entity_definition_threshold and intent in INFORMATIONAL_INTENTS:
        push(
            _build_action(
                action_type="ADD_DEFINITION_LIST",
                rule_id="geo_definition_list",
                rationale=(
                    f"Entity coverage is below target ({entity_coverage:.0%}) on an informational page ({intent}). "
                    "Definition blocks help AI systems extract concise factual mappings."
                ),
                current="No clear glossary/definition structure detected.",
                proposed="Add a short definition list (term -> definition) for key concepts.",
                severity="LOW",
                ease_of_fix="EASY",
                score_key="entity_coverage_score",
                score_value=entity_coverage,
                threshold=entity_definition_threshold,
                geo_total=geo_total,
                page_type_details=page_type_details,
                features=features,
            )
        )

    if page_type in {"article", "guide", "support"} and intent in INFORMATIONAL_INTENTS and freshness < freshness_threshold:
        push(
            _build_action(
                action_type="UPDATE_CONTENT_FRESHNESS",
                rule_id="geo_freshness",
                rationale=(
                    f"Freshness score is low ({freshness:.0%}). "
                    "Updating dates, references, and time-sensitive claims improves AI trust."
                ),
                current="Weak freshness/update signals in content.",
                proposed="Refresh outdated sections and add an explicit 'updated at' timestamp.",
                severity="MEDIUM",
                ease_of_fix="MEDIUM",
                score_key="freshness_score",
                score_value=freshness,
                threshold=freshness_threshold,
                geo_total=geo_total,
                page_type_details=page_type_details,
                features=features,
            )
        )

    if page_type in {"article", "guide", "support"} and citation_readiness < author_expertise_threshold and intent in {"guide", "blog", "support"} and word_count >= minimum_informational_words and not has_person_entity:
        push(
            _build_action(
                action_type="ADD_AUTHOR_EXPERTISE",
                rule_id="geo_author_expertise",
                rationale=(
                    f"Citation-readiness is moderate-low ({citation_readiness:.0%}) and no clear author expertise signal was found. "
                    "Author attribution increases trust and citation probability."
                ),
                current="No strong author/expertise signal detected.",
                proposed="Add author name, role/credentials, and author metadata where possible.",
                severity="MEDIUM",
                ease_of_fix="EASY",
                score_key="citation_readiness_score",
                score_value=citation_readiness,
                threshold=author_expertise_threshold,
                geo_total=geo_total,
                page_type_details=page_type_details,
                features=features,
            )
        )

    max_actions = _STRICTNESS_ACTION_CAP[strictness]
    if len(actions) > max_actions:
        actions.sort(
            key=lambda a: (
                _SEVERITY_RANK.get((a.get("source_rule") or {}).get("severity", ""), 0),
                -float(((a.get("geo_score_context") or {}).get("score_value") or 1.0)),
                1.0 if a.get("page_type_confirmed") else 0.0,
            ),
            reverse=True,
        )
        actions = actions[:max_actions]

    return actions
