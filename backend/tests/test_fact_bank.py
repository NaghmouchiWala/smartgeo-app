from __future__ import annotations

from app.services.fact_bank import build_fact_bank, strong_fact_values


def test_fact_bank_extracts_traceable_product_facts():
    bank = build_fact_bank(
        {
            "url": "https://example.test/produit/informatique/pc-portable-lenovo-x1/",
            "page_type": "product",
            "page_type_source": "url_schema",
            "page_type_confidence": 0.92,
            "title": "Lenovo ThinkPad X1 Carbon - Boutique",
            "meta_description": "PC portable professionnel Lenovo.",
            "h1": "Lenovo ThinkPad X1 Carbon",
            "jsonld_types": ["Product", "Offer"],
            "snapshot_quality": {"reliable": True},
        }
    )

    facts = bank["facts"]
    assert facts["page_type"] == {"value": "product", "source": "url_schema", "confidence": "high"}
    assert facts["product_name"]["value"] == "Lenovo ThinkPad X1 Carbon"
    assert facts["product_name"]["source"] == "h1"
    assert facts["schema_types"]["value"] == ["Product", "Offer"]
    assert {"field": "price", "reason": "not_visible_or_conflicting"} in bank["blocked_facts"]


def test_low_confidence_facts_are_not_strong_values():
    bank = build_fact_bank(
        {
            "url": "https://example.test/categorie-produit/informatique/accessoires/",
            "page_type": "category",
            "page_type_source": "url",
            "page_type_confidence": 0.3,
            "title": "Accessoires informatique",
        }
    )

    values = strong_fact_values(bank)
    assert "page_type" not in values
    assert values["title"] == "Accessoires informatique"
