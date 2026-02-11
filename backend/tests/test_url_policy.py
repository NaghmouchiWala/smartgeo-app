from __future__ import annotations

from app.services.url_policy import (
    build_allowed_hosts,
    is_host_in_scope,
    make_url_key,
    normalize_candidate_url,
    normalize_seed_url,
    strip_tracking_params,
)


def test_make_url_key_allowlist_and_pagination_cap():
    normalized = normalize_candidate_url("https://example.com/listing?utm=abc&page=2&sort=price")
    key = make_url_key(
        normalized,
        allow_params=["page", "p", "paged"],
        pagination_max=10,
    )
    assert key == "https://example.com/listing?page=2"

    normalized_bad_page = normalize_candidate_url("https://example.com/listing?page=99")
    key_bad_page = make_url_key(
        normalized_bad_page,
        allow_params=["page", "p", "paged"],
        pagination_max=10,
    )
    assert key_bad_page == "https://example.com/listing"


def test_host_scope_with_subdomains():
    allowed = build_allowed_hosts("https://example.com")
    assert is_host_in_scope("example.com", allowed, allow_subdomains=False)
    assert not is_host_in_scope("shop.example.com", allowed, allow_subdomains=False)
    assert is_host_in_scope("shop.example.com", allowed, allow_subdomains=True)


def test_normalize_candidate_url_strips_tracking_params():
    normalized = normalize_candidate_url(
        "https://example.com/listing?utm_source=ad&gclid=abc123&page=2&sort=price"
    )
    assert normalized == "https://example.com/listing?page=2&sort=price"


def test_strip_tracking_params_preserves_non_tracking_params():
    stripped = strip_tracking_params("https://example.com/?mc_cid=1&lang=fr&_ga=foo")
    assert stripped == "https://example.com/?lang=fr"


def test_normalize_seed_url_drops_query_and_fragment():
    seed = normalize_seed_url("https://example.com/shop/?utm_source=newsletter#top")
    assert seed == "https://example.com/shop"
