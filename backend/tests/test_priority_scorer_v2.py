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
