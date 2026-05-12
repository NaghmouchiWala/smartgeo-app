from __future__ import annotations

from app.services.geo_action_generator import (
    MAX_GEO_ACTIONS_PER_PAGE,
    FAQ_MIN_WORDS_BY_INTENT,
    MIN_CONTENT_WORDS,
    generate_geo_actions,
    get_faq_action_candidate,
)


LONG_TEXT = " ".join(["word"] * (MIN_CONTENT_WORDS + 5))
FAQ_LONG_TEXT = " ".join(["word"] * (FAQ_MIN_WORDS_BY_INTENT["guide"] + 20))


def _base_geo_signals() -> dict:
    return {
        "answer_first_score": 0.8,
        "citation_readiness_score": 0.8,
        "entity_coverage_score": 0.8,
        "freshness_score": 0.8,
        "structure_score": 0.8,
        "geo_total_score": 82,
    }


def _base_features() -> dict:
    return {
        "url": "https://example.com/guides/seo-basics",
        "jsonld_types": [],
        "jsonld_items_count": 0,
        "links_external": 0,
        "h1_count": 1,
        "h2_count": 2,
        "h3_count": 2,
    }


def _base_nlp() -> dict:
    return {
        "intent": "guide",
        "entities": [],
        "entity_type_counts": {},
        "topics": [{"topic": "seo", "count": 12}],
        "word_count": FAQ_MIN_WORDS_BY_INTENT["guide"] + 20,
    }


# ── Existing rule tests ──────────────────────────────────────────


def test_low_answer_first_generates_faq_schema_candidate():
    geo = _base_geo_signals()
    geo["answer_first_score"] = 0.2

    faq_action = get_faq_action_candidate(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=_base_nlp(),
        clean_text=FAQ_LONG_TEXT,
    )
    assert faq_action is not None
    assert faq_action["type"] == "ADD_FAQ_SCHEMA"
    assert faq_action["source"] == "geo_analyzer"
    assert faq_action["geo_score_context"]["score_key"] == "answer_first_score"
    assert "payload" not in faq_action


def test_faq_candidate_honors_custom_thresholds_from_project_config():
    geo = _base_geo_signals()
    geo["answer_first_score"] = 0.34

    faq_action = get_faq_action_candidate(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=_base_nlp(),
        clean_text=FAQ_LONG_TEXT,
        project_config={"custom_thresholds": {"answer_first_score": 0.35}},
    )
    assert faq_action is not None

    suppressed = get_faq_action_candidate(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=_base_nlp(),
        clean_text=FAQ_LONG_TEXT,
        project_config={"custom_thresholds": {"answer_first_score": 0.30}},
    )
    assert suppressed is None


def test_faq_candidate_requires_allowed_intent():
    geo = _base_geo_signals()
    geo["answer_first_score"] = 0.2
    nlp = _base_nlp()
    nlp["intent"] = "category"

    faq_action = get_faq_action_candidate(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=nlp,
        clean_text=FAQ_LONG_TEXT,
    )
    assert faq_action is None


def test_faq_candidate_requires_content_threshold():
    geo = _base_geo_signals()
    geo["answer_first_score"] = 0.2
    nlp = _base_nlp()
    nlp["word_count"] = FAQ_MIN_WORDS_BY_INTENT["guide"] - 1

    faq_action = get_faq_action_candidate(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=nlp,
        clean_text=" ".join(["word"] * (FAQ_MIN_WORDS_BY_INTENT["guide"] - 1)),
    )
    assert faq_action is None


def test_faq_candidate_skips_existing_faq_schema():
    geo = _base_geo_signals()
    geo["answer_first_score"] = 0.2
    features = _base_features()
    features["jsonld_types"] = ["FAQPage"]

    faq_action = get_faq_action_candidate(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text=FAQ_LONG_TEXT,
    )
    assert faq_action is None


def test_faq_candidate_skips_utility_page_type_even_with_clean_url():
    geo = _base_geo_signals()
    geo["answer_first_score"] = 0.2
    faq_action = get_faq_action_candidate(
        geo_signals=geo,
        features={
            **_base_features(),
            "url": "https://example.com/orders/update",
            "title": "Re: Votre commande Example est confirmée",
        },
        nlp_signals=_base_nlp(),
        clean_text=FAQ_LONG_TEXT,
    )
    assert faq_action is None


def test_low_citation_generates_sources_action():
    geo = _base_geo_signals()
    geo["citation_readiness_score"] = 0.2
    features = _base_features()
    features["links_external"] = 1

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert "ADD_CITATION_SOURCES" in action_types


def test_low_structure_generates_structured_data_action():
    geo = _base_geo_signals()
    geo["structure_score"] = 0.25
    features = _base_features()
    features["jsonld_items_count"] = 0
    features["url"] = "https://example.com/guides/seo-basics"

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert "ADD_STRUCTURED_DATA" in action_types
    structured_action = next(item for item in actions if item["type"] == "ADD_STRUCTURED_DATA")
    assert structured_action["payload"]["jsonld"]["@context"] == "https://schema.org"
    assert structured_action["payload"]["jsonld"]["url"] == "https://example.com/guides/seo-basics"
    assert structured_action["payload"]["jsonld"].get("description")
    assert structured_action["payload"]["jsonld_type"] in {"Article", "WebPage"}


def test_product_page_geo_actions_are_gated_to_structured_data_only():
    geo = {
        "answer_first_score": 0.1,
        "citation_readiness_score": 0.1,
        "entity_coverage_score": 0.1,
        "freshness_score": 0.1,
        "structure_score": 0.1,
        "geo_total_score": 10,
    }
    features = _base_features()
    features.update(
        {
            "url": "https://example.com/product/widget-pro",
            "primary_image_url": "https://cdn.example.com/widget-pro.jpg",
        }
    )
    nlp = _base_nlp()
    nlp["intent"] = "product"

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert action_types == {"ADD_STRUCTURED_DATA"}
    structured_action = actions[0]
    assert structured_action["payload"]["jsonld"]["@type"] == "Product"
    assert structured_action["payload"]["jsonld"]["name"] == "Widget Pro"
    assert structured_action["payload"]["jsonld"]["url"] == "https://example.com/product/widget-pro"
    assert structured_action["payload"]["jsonld"].get("description")
    assert structured_action["payload"]["jsonld"]["image"] == ["https://cdn.example.com/widget-pro.jpg"]
    assert "ADD_TLDR_SUMMARY" not in action_types
    assert "ADD_CITATION_SOURCES" not in action_types
    assert "ADD_STATISTICS" not in action_types
    assert "IMPROVE_ENTITY_COVERAGE" not in action_types
    assert "ADD_TABLE_OF_CONTENTS" not in action_types
    assert "ADD_DEFINITION_LIST" not in action_types
    assert "UPDATE_CONTENT_FRESHNESS" not in action_types
    assert "ADD_AUTHOR_EXPERTISE" not in action_types


def test_product_page_with_existing_product_jsonld_skips_structured_data_action():
    geo = _base_geo_signals()
    geo["structure_score"] = 0.1
    features = _base_features()
    features.update(
        {
            "url": "https://example.com/product/widget-pro",
            "title": "Widget Pro",
            "h1": "Widget Pro",
            "canonical": "https://example.com/product/widget-pro",
            "html_lang": "en",
            "viewport": "width=device-width, initial-scale=1",
            "jsonld_types": ["WebPage", "Product"],
            "jsonld_items_count": 0,
        }
    )
    nlp = _base_nlp()
    nlp["intent"] = "product"

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
    )

    assert all(action["type"] != "ADD_STRUCTURED_DATA" for action in actions)


def test_structured_data_action_rejects_unreliable_snapshot_gibberish_description():
    geo = _base_geo_signals()
    geo["structure_score"] = 0.1
    features = _base_features()
    features.update(
        {
            "url": "https://example.com/guides/storage",
            "title": None,
            "h1": None,
            "canonical": None,
            "html_lang": None,
            "viewport": None,
            "word_count": 500,
            "snapshot_quality": {
                "reliable": False,
                "score": 5,
                "reasons": ["gibberish_or_binary_like_text"],
                "render_required": False,
                "thin_html": True,
                "gibberish_score": 0.8,
                "core_signal_count": 0,
            },
        }
    )

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text="\x00\x01\x02" * 300,
    )

    assert actions == []


def test_guide_page_generates_article_schema_payload():
    geo = _base_geo_signals()
    geo["structure_score"] = 0.2
    features = _base_features()
    features.update(
        {
            "url": "https://example.com/guides/technical-seo-audit-checklist",
            "title": "Technical SEO Audit Checklist",
            "primary_image_url": "https://cdn.example.com/checklist.jpg",
        }
    )
    nlp = _base_nlp()
    nlp["intent"] = "guide"

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
    )

    structured_action = next(item for item in actions if item["type"] == "ADD_STRUCTURED_DATA")
    jsonld = structured_action["payload"]["jsonld"]
    assert jsonld["@type"] == "Article"
    assert jsonld["headline"] == "Technical SEO Audit Checklist"
    assert jsonld["mainEntityOfPage"] == "https://example.com/guides/technical-seo-audit-checklist"
    assert jsonld["image"] == ["https://cdn.example.com/checklist.jpg"]


def test_informational_low_entity_generates_definition_list():
    geo = _base_geo_signals()
    geo["entity_coverage_score"] = 0.2
    nlp = _base_nlp()
    nlp["intent"] = "blog"
    nlp["entities"] = [{"text": "SEO", "label": "ORG"}]

    actions = generate_geo_actions(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert "ADD_DEFINITION_LIST" in action_types


def test_high_scores_generate_no_geo_actions():
    actions = generate_geo_actions(
        geo_signals=_base_geo_signals(),
        features=_base_features(),
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,
    )
    assert actions == []


def test_utility_page_generates_no_geo_actions():
    geo = {
        "answer_first_score": 0.1,
        "citation_readiness_score": 0.1,
        "entity_coverage_score": 0.1,
        "freshness_score": 0.1,
        "structure_score": 0.1,
        "geo_total_score": 10,
    }
    features = _base_features()
    features["url"] = "https://spacenet.tn/liste-de-souhait"

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,
    )
    assert actions == []


def test_product_page_does_not_generate_stats_or_author_expertise():
    geo = _base_geo_signals()
    geo["citation_readiness_score"] = 0.2
    features = _base_features()
    features["url"] = "https://spacenet.tn/674-accessoires"
    nlp = _base_nlp()
    nlp["intent"] = "product"

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert "ADD_STATISTICS" not in action_types
    assert "ADD_AUTHOR_EXPERTISE" not in action_types


# ── New guard tests ───────────────────────────────────────────────


def test_empty_content_returns_no_actions():
    """Pages with < MIN_CONTENT_WORDS should produce zero actions."""
    geo = _base_geo_signals()
    # Make every score low to guarantee rules would fire on long text
    geo.update({
        "answer_first_score": 0.1,
        "citation_readiness_score": 0.1,
        "entity_coverage_score": 0.1,
        "freshness_score": 0.1,
        "structure_score": 0.1,
        "geo_total_score": 10,
    })
    short_text = " ".join(["word"] * (MIN_CONTENT_WORDS - 1))

    actions = generate_geo_actions(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=_base_nlp(),
        clean_text=short_text,
    )
    assert actions == [], f"Expected 0 actions on short page, got {len(actions)}"


def test_actions_capped_at_max():
    """Even when many rules fire, the output is capped at MAX_GEO_ACTIONS_PER_PAGE."""
    geo = {
        "answer_first_score": 0.1,
        "citation_readiness_score": 0.1,
        "entity_coverage_score": 0.1,
        "freshness_score": 0.1,
        "structure_score": 0.1,
        "geo_total_score": 10,
    }
    features = {
        "jsonld_types": [],
        "jsonld_items_count": 0,
        "links_external": 0,
        "h1_count": 1,
        "h2_count": 3,
        "h3_count": 4,  # total headings > 5 to trigger ADD_TABLE_OF_CONTENTS
    }
    nlp = {
        "intent": "guide",
        "entities": [{"text": "A", "label": "ORG"}],
        "entity_type_counts": {},
    }

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
    )
    assert len(actions) <= MAX_GEO_ACTIONS_PER_PAGE


def test_conservative_strictness_reduces_action_cap():
    geo = {
        "answer_first_score": 0.1,
        "citation_readiness_score": 0.1,
        "entity_coverage_score": 0.1,
        "freshness_score": 0.1,
        "structure_score": 0.1,
        "geo_total_score": 10,
    }
    features = {
        "jsonld_types": [],
        "jsonld_items_count": 0,
        "links_external": 0,
        "h1_count": 1,
        "h2_count": 4,
        "h3_count": 4,
    }
    nlp = {
        "intent": "guide",
        "entities": [{"text": "A", "label": "ORG"}],
        "entity_type_counts": {},
    }

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
        project_config={"suppression_strictness": "conservative"},
    )
    assert len(actions) <= 4


def test_conservative_strictness_raises_minimum_words_for_tldr():
    geo = _base_geo_signals()
    geo["answer_first_score"] = 0.2
    text = " ".join(["word"] * 125)
    nlp = _base_nlp()
    nlp["word_count"] = 125

    default_actions = generate_geo_actions(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=nlp,
        clean_text=text,
    )
    assert "ADD_TLDR_SUMMARY" in {item["type"] for item in default_actions}

    conservative_actions = generate_geo_actions(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=nlp,
        clean_text=text,
        project_config={"suppression_strictness": "conservative"},
    )
    assert "ADD_TLDR_SUMMARY" not in {item["type"] for item in conservative_actions}


def test_custom_thresholds_can_disable_default_citation_rule():
    geo = _base_geo_signals()
    geo["citation_readiness_score"] = 0.28
    features = _base_features()
    features["links_external"] = 1

    default_actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,
    )
    assert "ADD_CITATION_SOURCES" in {item["type"] for item in default_actions}

    tuned_actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,
        project_config={"custom_thresholds": {"citation_sources_score": 0.20}},
    )
    assert "ADD_CITATION_SOURCES" not in {item["type"] for item in tuned_actions}


# ── New rule-specific tests (previously untested rules) ──────────


def test_low_answer_first_generates_tldr_summary():
    """ADD_TLDR_SUMMARY fires when answer_first < 0.40 and no TL;DR exists."""
    geo = _base_geo_signals()
    geo["answer_first_score"] = 0.35  # below 0.40 but above 0.30 (no FAQ overlap)

    actions = generate_geo_actions(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,  # no "tl;dr" or "summary" near top
    )
    action_types = {item["type"] for item in actions}
    assert "ADD_TLDR_SUMMARY" in action_types


def test_low_citation_generates_statistics():
    """ADD_STATISTICS fires when citation_readiness < 0.40 and no stats found."""
    geo = _base_geo_signals()
    geo["citation_readiness_score"] = 0.35  # below 0.40
    features = _base_features()
    features["links_external"] = 5  # enough external links, won't trigger citation_sources

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,  # no percentages or numbers
    )
    action_types = {item["type"] for item in actions}
    assert "ADD_STATISTICS" in action_types


def test_low_entity_coverage_generates_improve_entity():
    """IMPROVE_ENTITY_COVERAGE fires when entity_coverage < 0.30 and entities < 3."""
    geo = _base_geo_signals()
    geo["entity_coverage_score"] = 0.2
    nlp = _base_nlp()
    nlp["entities"] = [{"text": "X", "label": "ORG"}]  # < 3

    actions = generate_geo_actions(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert "IMPROVE_ENTITY_COVERAGE" in action_types


def test_low_structure_generates_table_of_contents():
    """ADD_TABLE_OF_CONTENTS fires when structure < 0.40 and headings_total > 5."""
    geo = _base_geo_signals()
    geo["structure_score"] = 0.35  # below 0.40 but above 0.30
    features = _base_features()
    features["h1_count"] = 1
    features["h2_count"] = 4
    features["h3_count"] = 3  # total = 8 > 5
    features["jsonld_items_count"] = 1  # avoid ADD_STRUCTURED_DATA

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert "ADD_TABLE_OF_CONTENTS" in action_types


def test_low_freshness_generates_update_freshness():
    """UPDATE_CONTENT_FRESHNESS fires when freshness < 0.30."""
    geo = _base_geo_signals()
    geo["freshness_score"] = 0.2

    actions = generate_geo_actions(
        geo_signals=geo,
        features=_base_features(),
        nlp_signals=_base_nlp(),
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert "UPDATE_CONTENT_FRESHNESS" in action_types


def test_low_citation_generates_author_expertise():
    """ADD_AUTHOR_EXPERTISE fires when citation_readiness < 0.40 and no PERSON entity."""
    geo = _base_geo_signals()
    geo["citation_readiness_score"] = 0.35
    features = _base_features()
    features["links_external"] = 5  # avoid ADD_CITATION_SOURCES
    nlp = _base_nlp()
    nlp["entity_type_counts"] = {}  # no PERSON

    actions = generate_geo_actions(
        geo_signals=geo,
        features=features,
        nlp_signals=nlp,
        clean_text=LONG_TEXT,
    )
    action_types = {item["type"] for item in actions}
    assert "ADD_AUTHOR_EXPERTISE" in action_types
