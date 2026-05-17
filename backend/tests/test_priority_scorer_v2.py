from __future__ import annotations

from app.services.priority_scorer import calculate_priority_score_v2


def test_priority_v2_returns_score_and_components():
    payload = calculate_priority_score_v2(
        action={"type": "ADD_STRUCTURED_DATA", "source": "geo_analyzer"},
        gsc_metrics={"clicks": 40, "impressions": 3000, "position": 12.4},
        geo_signals={"geo_total_score": 34, "freshness_score": 0.25},
        nlp_signals={"intent": "guide"},
    )
    assert 0 <= payload["score"] <= 100
    assert "components" in payload
    assert "geo_improvement_component" in payload["components"]


def test_priority_v2_boosts_near_top10_when_geo_is_low():
    near_top10 = calculate_priority_score_v2(
        action={"type": "ADD_CITATION_SOURCES", "source": "geo_analyzer"},
        gsc_metrics={"clicks": 20, "impressions": 2400, "position": 11.0},
        geo_signals={"geo_total_score": 28, "freshness_score": 0.5},
        nlp_signals={"intent": "blog"},
    )
    already_top3 = calculate_priority_score_v2(
        action={"type": "ADD_CITATION_SOURCES", "source": "geo_analyzer"},
        gsc_metrics={"clicks": 20, "impressions": 2400, "position": 2.5},
        geo_signals={"geo_total_score": 28, "freshness_score": 0.5},
        nlp_signals={"intent": "blog"},
    )
    assert near_top10["score"] > already_top3["score"]


def test_priority_v2_fallback_without_gsc_data():
    payload = calculate_priority_score_v2(
        action={
            "type": "UPDATE_CONTENT_FRESHNESS",
            "source": "geo_analyzer",
            "geo_score_context": {"score_key": "freshness_score", "score_value": 0.12},
        },
        gsc_metrics=None,
        geo_signals={"geo_total_score": 41, "freshness_score": 0.12},
        nlp_signals={"intent": "support"},
    )
    assert payload["score"] > 0
    assert payload["components"]["gsc_opportunity_component"] >= 0.3


def test_priority_v2_rewards_high_value_title_changes_over_cleanup_only_titles():
    weak_cleanup = calculate_priority_score_v2(
        action={
            "type": "UPDATE_TITLE",
            "page_type": "article",
            "recommendation_confidence": "HIGH",
            "write_policy": {"mode": "auto_safe"},
            "title_value_score": 18,
        },
        gsc_metrics={"clicks": 10, "impressions": 500, "position": 12},
        geo_signals={"geo_total_score": 52, "freshness_score": 0.4},
        nlp_signals={"intent": "blog"},
    )
    meaningful_upgrade = calculate_priority_score_v2(
        action={
            "type": "UPDATE_TITLE",
            "page_type": "article",
            "recommendation_confidence": "HIGH",
            "write_policy": {"mode": "auto_safe"},
            "title_value_score": 78,
        },
        gsc_metrics={"clicks": 10, "impressions": 500, "position": 12},
        geo_signals={"geo_total_score": 52, "freshness_score": 0.4},
        nlp_signals={"intent": "blog"},
    )
    assert meaningful_upgrade["score"] > weak_cleanup["score"]
    assert meaningful_upgrade["components"]["title_value_component"] > weak_cleanup["components"]["title_value_component"]


def test_priority_v2_prefers_measurable_commerce_snippet_over_generic_cleanup():
    commerce_meta = calculate_priority_score_v2(
        action={
            "type": "UPDATE_META_DESCRIPTION",
            "page_type": "category",
            "recommendation_confidence": "HIGH",
            "write_policy": {"mode": "manual_review"},
        },
        gsc_metrics={"clicks": 11, "impressions": 494, "position": 18.5},
        geo_signals=None,
        nlp_signals={"intent": "category"},
    )
    html_lang = calculate_priority_score_v2(
        action={
            "type": "SET_HTML_LANG",
            "page_type": "support",
            "recommendation_confidence": "HIGH",
            "write_policy": {"mode": "auto_safe"},
        },
        gsc_metrics=None,
        geo_signals={"geo_total_score": 50},
        nlp_signals={"intent": "support"},
    )
    tldr = calculate_priority_score_v2(
        action={
            "type": "ADD_TLDR_SUMMARY",
            "page_type": "guide",
            "recommendation_confidence": "HIGH",
            "write_policy": {"mode": "auto_safe"},
        },
        gsc_metrics=None,
        geo_signals={"geo_total_score": 30},
        nlp_signals={"intent": "guide"},
    )

    assert commerce_meta["score"] > html_lang["score"]
    assert commerce_meta["score"] > tldr["score"]
    assert commerce_meta["components"]["action_value_component"] > html_lang["components"]["action_value_component"]


def test_priority_v2_prefers_commerce_schema_over_unmeasured_generic_content():
    product_schema = calculate_priority_score_v2(
        action={
            "type": "PRODUCT_SCHEMA_QUALITY",
            "page_type": "product",
            "recommendation_confidence": "MEDIUM",
            "write_policy": {"mode": "manual_review"},
        },
        gsc_metrics=None,
        geo_signals={"geo_total_score": 55},
        nlp_signals={"intent": "product"},
    )
    generic_summary = calculate_priority_score_v2(
        action={
            "type": "ADD_TLDR_SUMMARY",
            "page_type": "guide",
            "recommendation_confidence": "HIGH",
            "write_policy": {"mode": "auto_safe"},
        },
        gsc_metrics=None,
        geo_signals={"geo_total_score": 25},
        nlp_signals={"intent": "guide"},
    )

    assert product_schema["score"] > generic_summary["score"]
    assert generic_summary["components"]["generic_unmeasured_multiplier"] < 1.0
    assert product_schema["components"]["generic_unmeasured_multiplier"] == 1.0


def test_priority_v2_does_not_dampen_gsc_backed_content_recommendations():
    gsc_backed_summary = calculate_priority_score_v2(
        action={
            "type": "ADD_TLDR_SUMMARY",
            "page_type": "guide",
            "recommendation_confidence": "HIGH",
            "write_policy": {"mode": "auto_safe"},
        },
        gsc_metrics={"clicks": 7, "impressions": 900, "position": 14},
        geo_signals={"geo_total_score": 25},
        nlp_signals={"intent": "guide"},
    )

    assert gsc_backed_summary["score"] > 0
    assert gsc_backed_summary["components"]["generic_unmeasured_multiplier"] == 1.0


def test_priority_v2_dampens_decorative_alt_text_actions():
    product_image = calculate_priority_score_v2(
        action={
            "type": "ADD_ALT_TEXT",
            "page_type": "product",
            "recommendation_confidence": "MEDIUM",
            "write_policy": {"mode": "manual_review"},
            "payload": {
                "items": [
                    {
                        "img_src": "https://shop.test/wp-content/uploads/laptop.jpg",
                        "suggested_alt": "Lenovo laptop product image",
                    }
                ]
            },
        },
        gsc_metrics=None,
        geo_signals={"geo_total_score": 50},
        nlp_signals={"intent": "product"},
    )
    logo_image = calculate_priority_score_v2(
        action={
            "type": "ADD_ALT_TEXT",
            "page_type": "product",
            "recommendation_confidence": "MEDIUM",
            "write_policy": {"mode": "manual_review"},
            "payload": {
                "items": [
                    {
                        "img_src": "https://shop.test/wp-content/uploads/logo.png",
                        "suggested_alt": "Logo",
                    }
                ]
            },
        },
        gsc_metrics=None,
        geo_signals={"geo_total_score": 50},
        nlp_signals={"intent": "product"},
    )

    assert product_image["score"] > logo_image["score"]
    assert product_image["components"]["alt_text_actionability_multiplier"] == 1.0
    assert logo_image["components"]["alt_text_actionability_multiplier"] < 1.0
