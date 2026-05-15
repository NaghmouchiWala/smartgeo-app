from __future__ import annotations

from app.services.action_quality import (
    build_action_quality_contract,
    infer_recommendation_confidence,
    mark_action_needs_reaudit,
)


def test_recommendation_confidence_is_high_for_measurable_confirmed_diff():
    confidence = infer_recommendation_confidence(
        action={"payload": {"current": "Old", "proposed": "New"}},
        page_type_details={"page_type": "article", "source": "cms_mapping", "confirmed": True},
    )
    assert confidence == "HIGH"


def test_recommendation_confidence_is_medium_when_page_type_is_inferred():
    confidence = infer_recommendation_confidence(
        action={"payload": {"current": "Old", "proposed": "New"}},
        page_type_details={"page_type": "article", "source": "url", "confirmed": False},
    )
    assert confidence == "MEDIUM"


def test_recommendation_confidence_is_low_for_advisory_action_without_diff():
    confidence = infer_recommendation_confidence(
        action={"payload": {"summary": "Add 2-3 sourced metrics."}},
        page_type_details={"page_type": "guide", "source": "nlp_intent", "confirmed": False},
    )
    assert confidence == "LOW"


def test_build_action_quality_contract_populates_expected_fields():
    contract = build_action_quality_contract(
        action={
            "type": "UPDATE_TITLE",
            "rationale": "Current title is too vague for the target query.",
            "payload": {
                "current": "Old",
                "proposed": "New",
                "title_change_class": "semantic_enrichment",
                "title_strategy": "entity_completion",
                "title_value_score": 67.0,
                "entity_coverage_gain": 0.25,
            },
        },
        page_type_details={"page_type": "category", "source": "jsonld", "confirmed": True},
        engine_version="2.4",
    )
    assert contract["page_type"] == "category"
    assert contract["page_type_source"] == "jsonld"
    assert contract["page_type_confirmed"] is True
    assert contract["problem_summary"] == "Current title is too vague for the target query."
    assert contract["field_modified"] == "seo_title"
    assert contract["recommendation_confidence"] == "HIGH"
    assert contract["title_change_class"] == "semantic_enrichment"
    assert contract["title_strategy"] == "entity_completion"
    assert contract["title_value_score"] == 67.0
    assert contract["entity_coverage_gain"] == 0.25
    assert contract["engine_version"] == "2.4"


def test_build_action_quality_contract_humanizes_page_language_fix():
    contract = build_action_quality_contract(
        action={
            "type": "SET_HTML_LANG",
            "payload": {"current": "", "proposed": "fr"},
        },
        page_type_details={"page_type": "product", "source": "url", "confirmed": False},
        engine_version="2.4",
        features={"word_count": 710},
    )

    assert contract["problem_summary"] == "This product page (710 words) is missing a page language value."
    assert contract["value_summary"] == (
        "Set the page language so browsers, search engines and assistive tools interpret the content correctly. "
        "Proposed language: fr."
    )
    assert contract["field_modified"] == "html_lang"


def test_mark_action_needs_reaudit_for_missing_or_old_version():
    assert mark_action_needs_reaudit({}, current_engine_version="2.4") is True
    assert mark_action_needs_reaudit({"engine_version": "2.3"}, current_engine_version="2.4") is True
    assert mark_action_needs_reaudit({"engine_version": "2.4"}, current_engine_version="2.4") is False
