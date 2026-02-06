from __future__ import annotations

from app.services.url_policy import build_allowed_hosts, is_host_in_scope, make_url_key, normalize_candidate_url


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
