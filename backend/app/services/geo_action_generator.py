from __future__ import annotations

import re
from typing import Any

from app.services.action_policy import should_suppress_action_recommendations

INFORMATIONAL_INTENTS = {"faq", "guide", "blog", "support", "other"}

MIN_CONTENT_WORDS = 20
MAX_GEO_ACTIONS_PER_PAGE = 5

_SEVERITY_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}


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
) -> dict[str, Any]:
    return {
        "type": action_type,
        "target": {"scope": "page"},
        "payload": {"current": current, "proposed": proposed},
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


def generate_geo_actions(
    *,
    geo_signals: dict[str, Any],
    features: dict[str, Any],
    nlp_signals: dict[str, Any],
    clean_text: str = "",
) -> list[dict[str, Any]]:
    """
    Generate GEO-specific actions from low GEO scores.

    The generated actions are deterministic and explainable. They are merged with
    SEO audit actions in the same `actions` collection.
    """
    if should_suppress_action_recommendations(features.get("url")):
        return []

    # Guard: skip pages with too little content — all scores will be low
    # and every rule would fire, flooding the DB with unhelpful actions.
    if len(clean_text.split()) < MIN_CONTENT_WORDS:
        return []

    actions: list[dict[str, Any]] = []
    existing_types: set[str] = set()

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

    has_faq_schema = _has_faq_schema(features)
    has_tldr = _has_tldr(clean_text)
    has_stats = _has_stats(clean_text)
    has_person_entity = _as_int(entity_types.get("PERSON"), 0) > 0

    def push(action: dict[str, Any]) -> None:
        action_type = str(action.get("type") or "")
        if not action_type or action_type in existing_types:
            return
        existing_types.add(action_type)
        actions.append(action)

    if answer_first < 0.30 and not has_faq_schema:
        push(
            _build_action(
                action_type="ADD_FAQ_SCHEMA",
                rule_id="geo_faq_schema",
                rationale=(
                    f"Answer-first score is low ({answer_first:.0%}) and no FAQ schema was detected. "
                    "Structured FAQ blocks improve direct-answer extraction by AI systems."
                ),
                current="No FAQPage JSON-LD detected.",
                proposed="Add FAQPage JSON-LD covering the top 3-5 recurring questions.",
                severity="HIGH",
                ease_of_fix="MEDIUM",
                score_key="answer_first_score",
                score_value=answer_first,
                threshold=0.30,
                geo_total=geo_total,
            )
        )

    if answer_first < 0.40 and not has_tldr:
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
                threshold=0.40,
                geo_total=geo_total,
            )
        )

    if citation_readiness < 0.30 and links_external < 2:
        push(
            _build_action(
                action_type="ADD_CITATION_SOURCES",
                rule_id="geo_citation_sources",
                rationale=(
                    f"Citation-readiness is low ({citation_readiness:.0%}) with only {links_external} external source(s). "
                    "AI systems trust pages that cite credible references."
                ),
                current=f"External reference links: {links_external}",
                proposed="Add 3-5 authoritative external sources supporting key claims.",
                severity="HIGH",
                ease_of_fix="MEDIUM",
                score_key="citation_readiness_score",
                score_value=citation_readiness,
                threshold=0.30,
                geo_total=geo_total,
            )
        )

    if citation_readiness < 0.40 and intent in INFORMATIONAL_INTENTS and not has_stats:
        push(
            _build_action(
                action_type="ADD_STATISTICS",
                rule_id="geo_add_statistics",
                rationale=(
                    f"Citation-readiness is below target ({citation_readiness:.0%}) and no numeric evidence was found. "
                    "Concrete statistics improve factual reuse in AI answers."
                ),
                current="No clear percentages or quantified claims detected.",
                proposed="Add 2-3 quantified metrics with source attribution.",
                severity="MEDIUM",
                ease_of_fix="MEDIUM",
                score_key="citation_readiness_score",
                score_value=citation_readiness,
                threshold=0.40,
                geo_total=geo_total,
            )
        )

    if entity_coverage < 0.30 and len(entities) < 3:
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
                threshold=0.30,
                geo_total=geo_total,
            )
        )

    if structure < 0.30 and jsonld_items_count == 0:
        push(
            _build_action(
                action_type="ADD_STRUCTURED_DATA",
                rule_id="geo_structured_data",
                rationale=(
                    f"Structure score is low ({structure:.0%}) and no JSON-LD is present. "
                    "Structured data improves machine-readability and citation extraction."
                ),
                current="No JSON-LD structured data detected.",
                proposed="Add schema.org JSON-LD matching content type (Article/Product/FAQ/HowTo).",
                severity="HIGH",
                ease_of_fix="MEDIUM",
                score_key="structure_score",
                score_value=structure,
                threshold=0.30,
                geo_total=geo_total,
            )
        )

    if structure < 0.40 and headings_total > 5:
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
                threshold=0.40,
                geo_total=geo_total,
            )
        )

    if entity_coverage < 0.40 and intent in INFORMATIONAL_INTENTS:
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
                threshold=0.40,
                geo_total=geo_total,
            )
        )

    if freshness < 0.30:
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
                threshold=0.30,
                geo_total=geo_total,
            )
        )

    if citation_readiness < 0.40 and intent in INFORMATIONAL_INTENTS and not has_person_entity:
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
                threshold=0.40,
                geo_total=geo_total,
            )
        )

    # Cap: keep only the top actions by severity to avoid flooding.
    if len(actions) > MAX_GEO_ACTIONS_PER_PAGE:
        actions.sort(
            key=lambda a: _SEVERITY_RANK.get(
                (a.get("source_rule") or {}).get("severity", ""), 0
            ),
            reverse=True,
        )
        actions = actions[:MAX_GEO_ACTIONS_PER_PAGE]

    return actions
