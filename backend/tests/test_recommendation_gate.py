from __future__ import annotations

from app.services.recommendation_gate import build_quality_gate


def _reliable_features() -> dict:
    return {
        "title": "Product page",
        "h1": "Product page",
        "canonical": "https://example.test/produit/product-page/",
        "html_lang": "fr-FR",
        "viewport": "width=device-width, initial-scale=1",
        "jsonld_types": ["Product"],
        "jsonld_items_count": 1,
        "word_count": 420,
    }


def test_auto_supported_alt_text_is_publish_eligible_when_media_target_is_resolved():
    gate = build_quality_gate(
        action={
            "type": "ADD_ALT_TEXT",
            "payload": {
                "manual_only": False,
                "support_mode": "auto_supported",
                "items": [{"img_src": "https://example.test/wp-content/uploads/product.jpg", "suggested_alt": "Product"}],
                "targets": [
                    {
                        "media_id": "123",
                        "img_src": "https://example.test/wp-content/uploads/product.jpg",
                        "proposed_alt": "Product",
                    }
                ],
            },
        },
        features=_reliable_features(),
        page_type_details={"page_type": "product", "source": "jsonld", "confirmed": True},
    )

    assert gate["visible"] is True
    assert gate["payload_safe"] is True
    assert gate["publish_eligible"] is True


def test_alt_text_without_resolved_media_target_is_not_publish_eligible():
    gate = build_quality_gate(
        action={
            "type": "ADD_ALT_TEXT",
            "payload": {
                "manual_only": False,
                "support_mode": "auto_supported",
                "items": [{"img_src": "https://cdn.example.test/product.jpg", "suggested_alt": "Product"}],
                "targets": [],
            },
        },
        features=_reliable_features(),
        page_type_details={"page_type": "product", "source": "jsonld", "confirmed": True},
    )

    assert gate["visible"] is False
    assert gate["payload_safe"] is False
    assert gate["publish_eligible"] is False
    assert gate["suppression_reason"] == "unsafe_payload"


def test_alt_text_empty_payload_is_hidden_as_unsafe():
    gate = build_quality_gate(
        action={"type": "ADD_ALT_TEXT", "payload": {}},
        features=_reliable_features(),
        page_type_details={"page_type": "product", "source": "jsonld", "confirmed": True},
    )

    assert gate["visible"] is False
    assert gate["payload_safe"] is False
    assert gate["publish_eligible"] is False
    assert gate["suppression_reason"] == "unsafe_payload"


def test_manual_only_alt_text_stays_visible_but_not_publish_eligible():
    gate = build_quality_gate(
        action={
            "type": "ADD_ALT_TEXT",
            "payload": {
                "manual_only": True,
                "support_mode": "manual_only",
                "items": [{"img_src": "https://cdn.example.test/product.jpg", "suggested_alt": "Product"}],
            },
        },
        features=_reliable_features(),
        page_type_details={"page_type": "product", "source": "jsonld", "confirmed": True},
    )

    assert gate["visible"] is True
    assert gate["payload_safe"] is True
    assert gate["publish_eligible"] is False
