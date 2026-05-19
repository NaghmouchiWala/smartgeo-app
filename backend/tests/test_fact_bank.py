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
            "price_value": "1299.900",
            "price_currency": "TND",
            "availability": "InStock",
            "brand": "Lenovo",
            "sku": "X1-CARBON-11",
            "gtin": "1234567890123",
        }
    )

    facts = bank["facts"]
    assert bank["version"] == "fact_bank_v1"
    assert facts["page_type"] == {"value": "product", "source": "url_schema", "confidence": "high"}
    assert facts["product_name"]["value"] == "Lenovo ThinkPad X1 Carbon"
    assert facts["product_name"]["source"] == "h1"
    assert facts["schema_types"]["value"] == ["Product", "Offer"]
    assert facts["price"] == {"value": "1299.900", "source": "cms_or_visible_offer", "confidence": "high"}
    assert facts["price_currency"] == {"value": "TND", "source": "cms_or_visible_offer", "confidence": "high"}
    assert facts["availability"]["value"] == "InStock"
    assert facts["brand"] == {"value": "Lenovo", "source": "structured_or_cms_field", "confidence": "high"}
    assert facts["sku"] == {"value": "X1-CARBON-11", "source": "structured_or_cms_field", "confidence": "high"}
    assert facts["gtin"] == {"value": "1234567890123", "source": "structured_or_cms_field", "confidence": "high"}
    assert {"field": "price", "reason": "not_visible_or_conflicting"} not in bank["blocked_facts"]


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


def test_fact_bank_blocks_price_without_currency():
    bank = build_fact_bank(
        {
            "page_type": "product",
            "page_type_confidence": 0.9,
            "title": "Product",
            "price_value": "199.000",
        }
    )

    assert bank["facts"]["price"]["value"] == "199.000"
    assert "price_currency" not in bank["facts"]
    assert {"field": "price_currency", "reason": "not_visible_or_conflicting"} in bank["blocked_facts"]
