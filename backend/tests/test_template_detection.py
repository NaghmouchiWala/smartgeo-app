from __future__ import annotations

from app.services.template_detection import build_template_group_key, detect_template_fingerprint


def test_detect_template_fingerprint_groups_slugged_product_urls():
    first = detect_template_fingerprint("https://example.com/products/nike-air-max", "product")
    second = detect_template_fingerprint("https://example.com/products/adidas-ultra", "product")

    assert first == "product__/products/{slug}"
    assert second == first


def test_detect_template_fingerprint_keeps_static_url_structure():
    assert detect_template_fingerprint("https://example.com/shop/sale", "category") == "category__/shop/sale"


def test_detect_template_fingerprint_treats_known_collection_children_as_dynamic():
    assert detect_template_fingerprint("https://example.com/category/business", "category") == "category__/category/{slug}"


def test_detect_template_fingerprint_includes_dynamic_query_keys_only():
    fingerprint = detect_template_fingerprint("https://example.com/?page_id=123&utm_source=x", "page")

    assert fingerprint == "page__/?page_id"


def test_build_template_group_key_includes_template_outcome_category_and_action_type():
    key = build_template_group_key(
        action={"type": "UPDATE_TITLE", "url": "https://example.com/product/sku-123", "page_type": "product"},
        business_context={"outcome": "product_growth", "category": "ctr_opportunity"},
    )

    assert key == "product__/product/{slug}::product_growth::ctr_opportunity::UPDATE_TITLE"
