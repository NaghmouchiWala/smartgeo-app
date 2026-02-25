from __future__ import annotations

import httpx
import pytest

import app.services.crawl_fetcher as crawl_fetcher
from app.services.crawl_fetcher import parse_sitemap_xml
from app.services.crawl_fetcher import _alternate_www_url, _http_error_detail, _queryless_url, CrawlFetcher


def test_parse_sitemap_urlset():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/a</loc></url>
      <url><loc>https://example.com/b</loc></url>
    </urlset>
    """
    urls, nested = parse_sitemap_xml(xml)
    assert urls == ["https://example.com/a", "https://example.com/b"]
    assert nested == []


def test_parse_sitemap_index():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.com/sitemap-products.xml</loc></sitemap>
    </sitemapindex>
    """
    urls, nested = parse_sitemap_xml(xml)
    assert urls == []
    assert nested == ["https://example.com/sitemap-products.xml"]


def test_queryless_url():
    assert _queryless_url("https://example.com/a?b=1") == "https://example.com/a"
    assert _queryless_url("https://example.com/a") is None


def test_alternate_www_url():
    assert _alternate_www_url("https://example.com/a") == "https://www.example.com/a"
    assert _alternate_www_url("https://www.example.com/a") == "https://example.com/a"


def test_http_error_detail_includes_relevant_headers():
    request = httpx.Request("GET", "https://example.com")
    response = httpx.Response(
        403,
        request=request,
        headers={
            "server": "cloudflare",
            "cf-ray": "abc123",
            "retry-after": "120",
        },
    )
    detail = _http_error_detail(response)
    assert "status=403" in detail
    assert "server=cloudflare" in detail
    assert "cf-ray=abc123" in detail
    assert "retry-after=120" in detail


@pytest.mark.anyio
async def test_fetch_page_retries_queryless_after_403(monkeypatch):
    fetcher = CrawlFetcher()
    original_client = fetcher._client
    call_urls: list[str] = []

    class StubClient:
        def stream(self, method: str, url: str, **kwargs):
            call_urls.append(url)
            request = httpx.Request(method, url)
            if "utm_source" in url:
                return _StaticResponseContextManager(
                    httpx.Response(
                        403,
                        request=request,
                        headers={"server": "cloudflare", "content-type": "text/html"},
                    )
                )
            return _StaticResponseContextManager(
                httpx.Response(
                    200,
                    request=request,
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=b"<html>ok</html>",
                )
            )

        async def aclose(self):
            return None

    async def _allow(*, url: str):
        return True, None

    async def _no_delay(host: str):
        return None

    fetcher._client = StubClient()
    monkeypatch.setattr(fetcher, "_is_allowed_by_robots", _allow)
    monkeypatch.setattr(fetcher, "_apply_politeness", _no_delay)

    result = await fetcher.fetch_page(
        url="https://example.com/fr/?utm_source=ads",
        allowed_hosts={"example.com", "www.example.com"},
        allow_subdomains=False,
        respect_robots=True,
    )

    await original_client.aclose()

    assert result.state == "FETCHED"
    assert result.url_fetched == "https://example.com/fr/"
    assert result.status_code == 200
    assert len(call_urls) == 2


@pytest.mark.anyio
async def test_fetch_page_caps_alt_host_retry_to_avoid_ping_pong(monkeypatch):
    fetcher = CrawlFetcher()
    original_client = fetcher._client
    call_urls: list[str] = []

    class StubClient:
        def stream(self, method: str, url: str, **kwargs):
            call_urls.append(url)
            request = httpx.Request(method, url)
            return _StaticResponseContextManager(
                httpx.Response(
                    403,
                    request=request,
                    headers={"server": "cloudflare", "content-type": "text/html"},
                )
            )

        async def aclose(self):
            return None

    async def _allow(*, url: str):
        return True, None

    async def _no_delay(host: str):
        return None

    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_MAX_ATTEMPTS", 5)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", 1)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_BACKOFF_MAX_SECONDS", 0.0)
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", False)
    fetcher._client = StubClient()
    monkeypatch.setattr(fetcher, "_is_allowed_by_robots", _allow)
    monkeypatch.setattr(fetcher, "_apply_politeness", _no_delay)

    result = await fetcher.fetch_page(
        url="https://example.com/fr/?utm_source=ads",
        allowed_hosts={"example.com", "www.example.com"},
        allow_subdomains=False,
        respect_robots=True,
    )

    await original_client.aclose()

    assert result.state == "FAILED"
    assert result.error_code == "HTTP_403"
    assert len(call_urls) == 3
    assert call_urls == [
        "https://example.com/fr/?utm_source=ads",
        "https://example.com/fr/",
        "https://www.example.com/fr/",
    ]


@pytest.mark.anyio
async def test_fetch_page_short_circuits_when_circuit_is_open(monkeypatch):
    fetcher = CrawlFetcher()
    original_client = fetcher._client

    class OpenBreaker:
        async def is_open(self, domain: str) -> bool:
            return True

        async def record_failure(self, domain: str) -> bool:
            return True

        async def reset(self, domain: str) -> None:
            return None

    class ShouldNotCallClient:
        def stream(self, method: str, url: str, **kwargs):
            raise AssertionError("HTTP client must not be called when circuit is open")

        async def aclose(self):
            return None

    fetcher._circuit_breaker = OpenBreaker()
    fetcher._client = ShouldNotCallClient()
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", False)

    result = await fetcher.fetch_page(
        url="https://example.com/fr/",
        allowed_hosts={"example.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    await original_client.aclose()

    assert result.state == "FAILED"
    assert result.error_code == "SITE_PROTECTED"
    assert "circuit_open" in (result.error_detail or "")


class _StaticResponseContextManager:
    def __init__(self, response: httpx.Response) -> None:
        self._response = response

    async def __aenter__(self) -> httpx.Response:
        return self._response

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False
