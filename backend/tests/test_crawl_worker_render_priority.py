from __future__ import annotations

from types import SimpleNamespace

from app.services.crawl_fetcher import JS_RENDER_BUDGET_EXHAUSTED, JS_RENDER_REQUIRED
from app.services.crawl_worker import _render_priority_for_url_doc, _render_stats_for_result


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


def test_render_stats_count_success_and_priority():
    result = SimpleNamespace(
        render_attempted=True,
        render_priority="high",
        fetch_backend="playwright",
        error_code=None,
    )

    assert _render_stats_for_result(result) == {
        "render_attempted": 1,
        "render_priority_high": 1,
        "render_succeeded": 1,
    }


def test_render_stats_count_budget_exhausted():
    result = SimpleNamespace(
        render_attempted=True,
        render_priority="low",
        fetch_backend="httpx",
        error_code=JS_RENDER_BUDGET_EXHAUSTED,
    )

    assert _render_stats_for_result(result) == {
        "render_attempted": 1,
        "render_priority_low": 1,
        "render_budget_exhausted": 1,
    }


def test_render_stats_count_render_required():
    result = SimpleNamespace(
        render_attempted=True,
        render_priority="normal",
        fetch_backend="httpx",
        error_code=JS_RENDER_REQUIRED,
    )

    assert _render_stats_for_result(result) == {
        "render_attempted": 1,
        "render_priority_normal": 1,
        "render_required": 1,
    }


def test_render_stats_ignore_pages_without_render_attempt():
    result = SimpleNamespace(
        render_attempted=False,
        render_priority="high",
        fetch_backend="httpx",
        error_code=None,
    )

    assert _render_stats_for_result(result) == {}
