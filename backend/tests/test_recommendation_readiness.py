from __future__ import annotations

import pytest

from app.services.recommendation_readiness import (
    READINESS_CAN_PUBLISH,
    READINESS_MANUAL_WORK,
    READINESS_NEEDS_APPROVAL,
    READINESS_NEEDS_SETUP,
    READINESS_SAFETY_CHECKS,
    classify_recommendation_readiness,
    normalize_readiness_filter,
)


def _action(**overrides):
    base = {
        "type": "UPDATE_META_DESCRIPTION",
        "status": "PROPOSED",
        "quality_gate": {"visible": True, "payload_safe": True, "publish_eligible": True},
        "write_policy": {"mode": "auto_safe", "safe": True},
        "payload": {
            "proposed": (
                "Compare this Tdiscount product summary with clear specifications, model context, and category details "
                "before reviewing the page."
            ),
            "candidate_score": 0.92,
        },
    }
    base.update(overrides)
    return base


def test_needs_approval_is_separate_from_can_publish():
    readiness = classify_recommendation_readiness(_action())

    assert readiness["bucket"] == READINESS_NEEDS_APPROVAL
    assert readiness["reviewable"] is True
    assert readiness["ready_to_publish"] is False


def test_meta_description_without_v2_score_stays_in_safety_hold():
    readiness = classify_recommendation_readiness(
        _action(
            payload={
                "proposed": (
                    "Compare this Tdiscount product summary with clear specifications, model context, and category details "
                    "before reviewing the page."
                )
            }
        )
    )

    assert readiness["bucket"] == READINESS_SAFETY_CHECKS
    assert readiness["reviewable"] is False
    assert readiness["reason_codes"] == ["meta_description_quality_score_missing"]


def test_meta_description_with_low_v2_score_stays_in_safety_hold():
    readiness = classify_recommendation_readiness(
        _action(
            payload={
                "proposed": (
                    "Compare this Tdiscount product summary with clear specifications, model context, and category details "
                    "before reviewing the page."
                ),
                "candidate_score": 0.5,
            }
        )
    )

    assert readiness["bucket"] == READINESS_SAFETY_CHECKS
    assert readiness["reviewable"] is False
    assert readiness["reason_codes"] == ["meta_description_quality_score_low"]


def test_approved_safe_action_can_publish_but_still_requires_preview():
    readiness = classify_recommendation_readiness(_action(status="APPROVED"))

    assert readiness["bucket"] == READINESS_CAN_PUBLISH
    assert readiness["ready_to_publish"] is True
    assert "preview" in readiness["next_step"].lower()


def test_action_outside_apply_v0_workflow_is_manual_work():
    readiness = classify_recommendation_readiness(
        _action(type="SET_HTML_LANG", status="APPROVED", payload={"proposed": "fr"})
    )

    assert readiness["bucket"] == READINESS_MANUAL_WORK
    assert readiness["ready_to_publish"] is False
    assert readiness["reason_codes"] == ["manual_work_required"]


def test_proposed_content_recommendation_is_manual_work_not_approval_queue():
    readiness = classify_recommendation_readiness(
        _action(type="ADD_TLDR_SUMMARY", payload={"proposed": "Add a short answer-first summary."})
    )

    assert readiness["bucket"] == READINESS_MANUAL_WORK
    assert readiness["reviewable"] is False
    assert readiness["ready_to_publish"] is False


def test_proposed_weak_text_is_safety_hold_not_approval_queue():
    readiness = classify_recommendation_readiness(
        _action(status="PROPOSED", payload={"proposed": "short"})
    )

    assert readiness["bucket"] == READINESS_SAFETY_CHECKS
    assert readiness["reviewable"] is False
    assert readiness["ready_to_publish"] is False
    assert readiness["reason_codes"] == ["meta_description_too_short"]


def test_approved_weak_text_is_not_publishable():
    readiness = classify_recommendation_readiness(
        _action(status="APPROVED", payload={"proposed": "short"})
    )

    assert readiness["bucket"] == READINESS_SAFETY_CHECKS
    assert readiness["safety_blocked"] is True
    assert readiness["ready_to_publish"] is False
    assert readiness["reason_codes"] == ["meta_description_too_short"]


def test_approved_generic_meta_description_is_not_publishable():
    readiness = classify_recommendation_readiness(
        _action(
            status="APPROVED",
            payload={
                "proposed": (
                    "Comparez ce produit chez Tdiscount avec les informations importantes, les details cles et les "
                    "repaires utiles avant votre choix."
                )
            },
        )
    )

    assert readiness["bucket"] == READINESS_SAFETY_CHECKS
    assert readiness["safety_blocked"] is True
    assert readiness["ready_to_publish"] is False
    assert readiness["reason_codes"] == ["meta_description_generic"]


def test_template_meta_description_is_safety_hold_not_reviewable():
    readiness = classify_recommendation_readiness(
        _action(
            status="PROPOSED",
            payload={
                "proposed": (
                    "Retrouvez Appareil Photo Reflex Canon EOS 4000D chez Tdiscount avec les details essentiels "
                    "pour comparer et acheter plus sereinement."
                )
            },
        )
    )

    assert readiness["bucket"] == READINESS_SAFETY_CHECKS
    assert readiness["reviewable"] is False
    assert readiness["ready_to_publish"] is False
    assert readiness["reason_codes"] == ["meta_description_generic"]


def test_generic_category_meta_description_is_safety_hold_not_reviewable():
    readiness = classify_recommendation_readiness(
        _action(
            status="PROPOSED",
            payload={
                "proposed": (
                    "Comparez les offres de Accessoires decoratif chez Tdiscount et identifiez rapidement les produits "
                    "qui correspondent a votre recherche."
                )
            },
        )
    )

    assert readiness["bucket"] == READINESS_SAFETY_CHECKS
    assert readiness["reviewable"] is False
    assert readiness["ready_to_publish"] is False
    assert readiness["reason_codes"] == ["meta_description_generic"]


def test_missing_safe_write_path_is_setup_not_publishable():
    readiness = classify_recommendation_readiness(
        _action(write_policy={"mode": "manual_review", "safe": False})
    )

    assert readiness["bucket"] == READINESS_NEEDS_SETUP
    assert readiness["needs_setup"] is True
    assert readiness["ready_to_publish"] is False


def test_product_schema_stays_manual_work_even_with_preview():
    readiness = classify_recommendation_readiness(
        _action(
            type="PRODUCT_SCHEMA_QUALITY",
            payload={"schema_preview": {"preview_only": True, "publishable": False}},
            write_policy={"mode": "manual_review", "safe": False},
        )
    )

    assert readiness["bucket"] == READINESS_MANUAL_WORK
    assert readiness["manual_work"] is True
    assert readiness["ready_to_publish"] is False
    assert "Product Schema" in readiness["label"]


def test_stale_and_unsafe_actions_are_safety_checks():
    stale = classify_recommendation_readiness(_action(needs_reaudit=True))
    unsafe = classify_recommendation_readiness(
        _action(quality_gate={"visible": True, "payload_safe": False, "publish_eligible": True})
    )

    assert stale["bucket"] == READINESS_SAFETY_CHECKS
    assert unsafe["bucket"] == READINESS_SAFETY_CHECKS
    assert stale["safety_blocked"] is True
    assert unsafe["safety_blocked"] is True


def test_normalize_readiness_filter_rejects_unknown_values():
    assert normalize_readiness_filter("CAN_PUBLISH") == READINESS_CAN_PUBLISH
    assert normalize_readiness_filter("ALL") is None

    with pytest.raises(ValueError):
        normalize_readiness_filter("READY")
