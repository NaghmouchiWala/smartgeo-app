from __future__ import annotations

import pytest

from app.services.ssrf import assert_safe_public_http_url


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com",
        "javascript:alert(1)",
    ],
)
def test_ssrf_rejects_non_http_schemes_even_in_dev(monkeypatch, url: str):
    monkeypatch.setenv("ENV", "development")
    with pytest.raises(ValueError):
        assert_safe_public_http_url(url)


def test_ssrf_allows_localhost_in_dev(monkeypatch):
    monkeypatch.setenv("ENV", "development")
    # Should not raise in non-prod (local testing convenience).
    assert_safe_public_http_url("http://localhost:8000")


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000",
        "http://127.0.0.1",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1",
        "http://192.168.1.1",
        "http://172.16.0.1",
    ],
)
def test_ssrf_blocks_private_destinations_in_prod(monkeypatch, url: str):
    monkeypatch.setenv("ENV", "production")
    with pytest.raises(ValueError):
        assert_safe_public_http_url(url)


@pytest.mark.parametrize("url", ["https://1.1.1.1", "http://8.8.8.8"])
def test_ssrf_allows_public_ip_in_prod(monkeypatch, url: str):
    monkeypatch.setenv("ENV", "production")
    assert_safe_public_http_url(url)

