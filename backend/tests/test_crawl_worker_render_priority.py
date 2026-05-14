from __future__ import annotations

from app.services.crawl_worker import _render_priority_for_url_doc


def test_render_priority_high_for_homepage():
    assert _render_priority_for_url_doc(
        {"url_normalized": "https://shop.test/", "depth": 0, "priority": 100}
    ) == "high"


def test_render_priority_high_for_product_and_category_pages():
    assert _render_priority_for_url_doc(
        {"url_normalized": "https://shop.test/produit/laptop/", "depth": 2}
    ) == "high"
    assert _render_priority_for_url_doc(
        {"url_normalized": "https://shop.test/categorie-produit/informatique/", "depth": 2}
    ) == "high"


def test_render_priority_low_for_query_urls():
    assert _render_priority_for_url_doc(
        {"url_normalized": "https://shop.test/produit/laptop/?utm_source=x", "depth": 2}
    ) == "low"


def test_render_priority_normal_for_generic_pages():
    assert _render_priority_for_url_doc(
        {"url_normalized": "https://shop.test/about/", "depth": 1}
    ) == "normal"
