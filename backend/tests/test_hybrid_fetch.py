"""Tests for the hybrid crawl-fetcher cascade (httpx → curl_cffi → Playwright).

All tests are **unit tests** — they never open real HTTP connections.
Instead they stub the internal helpers / fallback modules to return
controlled responses and verify the orchestration logic in ``fetch_page``.
"""

from __future__ import annotations

import httpx
import pytest

import app.services.crawl_fetcher as crawl_fetcher
import app.services._curl_fetcher as _curl_fetcher_mod
import app.services._playwright_fetcher as _pw_fetcher_mod
from app.services.crawl_fetcher import (
    CrawlFetcher,
    FetchResult,
    _is_thin_html,
    THIN_HTML_MIN_BYTES,
    BLOCKED_BY_WAF,
    JS_RENDER_BUDGET_EXHAUSTED,
    JS_RENDER_REQUIRED,
)


# ── Helpers ─────────────────────────────────────────────────────


class _StaticResponseContextManager:
    """Async context-manager that yields a pre-built ``httpx.Response``."""

    def __init__(self, response: httpx.Response) -> None:
        self._response = response

    async def __aenter__(self) -> httpx.Response:
        return self._response

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False


class _NoOpBreaker:
    """Circuit breaker stub that is always closed and never mutates."""

    async def is_open(self, domain: str) -> bool:
        return False

    async def record_failure(self, domain: str) -> bool:
        return False

    async def reset(self, domain: str) -> None:
        return None


async def _allow(*, url: str):
    return True, None


async def _no_delay(host: str):
    return None


def _build_fetcher(monkeypatch, stub_client=None) -> CrawlFetcher:
    """Create a ``CrawlFetcher`` wired to stubs so no real I/O occurs."""
    fetcher = CrawlFetcher()
    if stub_client is not None:
        fetcher._client = stub_client
    fetcher._circuit_breaker = _NoOpBreaker()
    monkeypatch.setattr(fetcher, "_is_allowed_by_robots", _allow)
    monkeypatch.setattr(fetcher, "_apply_politeness", _no_delay)
    return fetcher


# ── Tests: _is_thin_html heuristic ─────────────────────────────


class TestIsThinHtml:
    """Test the thin-HTML detection heuristic."""

    def test_short_body_is_thin(self):
        html = "<html><body><div id='root'></div></body></html>"
        assert len(html.encode()) < THIN_HTML_MIN_BYTES
        assert _is_thin_html(html) is True

    def test_spa_shell_is_thin(self):
        """A page that is long (JS bundle) but has no structural tags."""
        html = "<html><head></head><body>" + ("x" * 5000) + "</body></html>"
        assert _is_thin_html(html) is True

    def test_real_page_is_not_thin(self):
        html = (
            "<html><head><title>My Site</title></head>"
            "<body><main><h1>Welcome</h1><article>Content here</article></main></body></html>"
        )
        # Pad it above min bytes threshold
        html += " " * max(0, THIN_HTML_MIN_BYTES - len(html) + 100)
        assert _is_thin_html(html) is False

    def test_page_with_title_only_is_not_thin(self):
        html = "<html><head><title>OK</title></head><body>Some content</body></html>"
        html += " " * max(0, THIN_HTML_MIN_BYTES - len(html) + 100)
        assert _is_thin_html(html) is False


# ── Tests: fetch_page cascade ──────────────────────────────────


@pytest.mark.anyio
async def test_httpx_success_no_fallback(monkeypatch):
    """When httpx returns 200 + real HTML, no fallback is attempted."""
    real_html = (
        "<html><head><title>Shop</title></head>"
        "<body><main><h1>Products</h1></main></body></html>"
    )
    real_html += " " * max(0, THIN_HTML_MIN_BYTES - len(real_html) + 100)

    class StubClient:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    200,
                    request=httpx.Request(method, url),
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=real_html.encode(),
                )
            )

        async def aclose(self):
            pass

    fetcher = _build_fetcher(monkeypatch, StubClient())

    result = await fetcher.fetch_page(
        url="https://example.com/",
        allowed_hosts={"example.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FETCHED"
    assert result.fetch_backend == "httpx"
    assert result.error_code is None


@pytest.mark.anyio
async def test_fallback_curl_cffi_on_403(monkeypatch):
    """When httpx gets a 403, curl_cffi is tried and succeeds."""
    curl_html = (
        "<html><head><title>Shop</title></head>"
        "<body><main><h1>Products</h1></main></body></html>"
    )
    curl_html += " " * max(0, THIN_HTML_MIN_BYTES - len(curl_html) + 100)

    # httpx always returns 403
    class Stub403Client:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    403,
                    request=httpx.Request(method, url),
                    headers={"server": "cloudflare", "content-type": "text/html"},
                )
            )

        async def aclose(self):
            pass

    # Disable httpx retries to speed up the test
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)

    # Stub curl_cffi to succeed
    async def fake_curl_fetch(url, *, headers=None, timeout=15.0):
        return (200, curl_html, {"content-type": "text/html; charset=utf-8"})

    monkeypatch.setattr(_curl_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_curl_fetcher_mod, "fetch", fake_curl_fetch)

    fetcher = _build_fetcher(monkeypatch, Stub403Client())

    result = await fetcher.fetch_page(
        url="https://protected-site.com/",
        allowed_hosts={"protected-site.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FETCHED"
    assert result.fetch_backend == "curl_cffi"
    assert result.status_code == 200


@pytest.mark.anyio
async def test_curl_cffi_redirect_to_out_of_scope_is_blocked_before_follow(monkeypatch):
    """curl_cffi redirects must be validated before another request is made."""

    class Stub403Client:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    403,
                    request=httpx.Request(method, url),
                    headers={"server": "cloudflare", "content-type": "text/html"},
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)

    calls: list[str] = []

    async def curl_redirects(url, *, headers=None, timeout=15.0):
        calls.append(url)
        if url == "https://protected-site.com/":
            return (302, "", {"location": "http://169.254.169.254/latest/meta-data"})
        raise AssertionError(f"unsafe redirect target should not be fetched: {url}")

    monkeypatch.setattr(_curl_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_curl_fetcher_mod, "fetch", curl_redirects)

    fetcher = _build_fetcher(monkeypatch, Stub403Client())

    result = await fetcher.fetch_page(
        url="https://protected-site.com/",
        allowed_hosts={"protected-site.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert calls == ["https://protected-site.com/"]
    assert result.state == "FAILED"
    assert result.error_code == "OUT_OF_SCOPE_DOMAIN"


@pytest.mark.anyio
async def test_blocked_by_waf_when_all_fail(monkeypatch):
    """When httpx AND curl_cffi both get 403, error_code is BLOCKED_BY_WAF."""

    class Stub403Client:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    403,
                    request=httpx.Request(method, url),
                    headers={"server": "cloudflare", "content-type": "text/html"},
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)

    # curl_cffi also returns 403
    async def fake_curl_403(url, *, headers=None, timeout=15.0):
        return (403, "blocked", {"content-type": "text/html"})

    monkeypatch.setattr(_curl_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_curl_fetcher_mod, "fetch", fake_curl_403)

    fetcher = _build_fetcher(monkeypatch, Stub403Client())

    result = await fetcher.fetch_page(
        url="https://fortress.com/",
        allowed_hosts={"fortress.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FAILED"
    assert result.error_code == BLOCKED_BY_WAF


@pytest.mark.anyio
async def test_fallback_playwright_on_thin_html(monkeypatch):
    """When httpx returns thin HTML (SPA shell), Playwright renders it."""
    thin_html = "<html><body><div id='root'></div></body></html>"
    rendered_html = (
        "<html><head><title>SPA App</title></head>"
        "<body><main><h1>Rendered Content</h1></main></body></html>"
    )
    rendered_html += " " * max(0, THIN_HTML_MIN_BYTES - len(rendered_html) + 100)

    class StubClient:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    200,
                    request=httpx.Request(method, url),
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=thin_html.encode(),
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)

    # Stub Playwright to return rendered content
    async def fake_pw_fetch(url, *, timeout_ms=None, queue_timeout_ms=None, allowed_hosts=None, allow_subdomains=False):
        return (200, rendered_html)

    monkeypatch.setattr(_pw_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_pw_fetcher_mod, "fetch", fake_pw_fetch)

    fetcher = _build_fetcher(monkeypatch, StubClient())

    result = await fetcher.fetch_page(
        url="https://spa-app.com/",
        allowed_hosts={"spa-app.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FETCHED"
    assert result.fetch_backend == "playwright"
    assert "<h1>Rendered Content</h1>" in (result.html or "")
    assert result.render_attempted is True


@pytest.mark.anyio
async def test_render_priority_controls_playwright_queue_budget(monkeypatch):
    thin_html = "<html><body><div id='root'></div></body></html>"
    rendered_html = (
        "<html><head><title>Product</title></head>"
        "<body><main><h1>Rendered Product</h1></main></body></html>"
    )
    rendered_html += " " * max(0, THIN_HTML_MIN_BYTES - len(rendered_html) + 100)

    class StubClient:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    200,
                    request=httpx.Request(method, url),
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=thin_html.encode(),
                )
            )

        async def aclose(self):
            pass

    captured: dict[str, int | None] = {}

    async def fake_pw_fetch(url, *, timeout_ms=None, queue_timeout_ms=None, allowed_hosts=None, allow_subdomains=False):
        captured["queue_timeout_ms"] = queue_timeout_ms
        return (200, rendered_html)

    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)
    monkeypatch.setattr(crawl_fetcher, "RENDER_HIGH_QUEUE_TIMEOUT_MS", 1234)
    monkeypatch.setattr(crawl_fetcher, "RENDER_QUEUE_TIMEOUT_MS_BY_PRIORITY", {"high": 1234, "normal": 3000, "low": 750})
    monkeypatch.setattr(_pw_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_pw_fetcher_mod, "fetch", fake_pw_fetch)

    fetcher = _build_fetcher(monkeypatch, StubClient())

    result = await fetcher.fetch_page(
        url="https://shop.test/produit/laptop/",
        allowed_hosts={"shop.test"},
        allow_subdomains=False,
        respect_robots=False,
        render_priority="high",
    )

    assert result.fetch_backend == "playwright"
    assert captured["queue_timeout_ms"] == 1234
    assert result.render_priority == "high"
    assert result.render_queue_timeout_ms == 1234


@pytest.mark.anyio
async def test_kill_switch_disables_all_fallbacks(monkeypatch):
    """When ENABLE_HYBRID_FETCH is False, only httpx is used."""

    class Stub403Client:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    403,
                    request=httpx.Request(method, url),
                    headers={"server": "cloudflare", "content-type": "text/html"},
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", False)

    # These should NEVER be called
    call_log: list[str] = []

    async def should_not_call_curl(*a, **kw):
        call_log.append("curl_cffi")
        return (200, "<html></html>", {})

    async def should_not_call_pw(*a, **kw):
        call_log.append("playwright")
        return (200, "<html></html>")

    monkeypatch.setattr(_curl_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_curl_fetcher_mod, "fetch", should_not_call_curl)
    monkeypatch.setattr(_pw_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_pw_fetcher_mod, "fetch", should_not_call_pw)

    fetcher = _build_fetcher(monkeypatch, Stub403Client())

    result = await fetcher.fetch_page(
        url="https://blocked.com/",
        allowed_hosts={"blocked.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FAILED"
    assert result.error_code == "HTTP_403"
    assert result.fetch_backend == "httpx"
    assert call_log == [], "No fallback should be called when kill-switch is off"


@pytest.mark.anyio
async def test_curl_cffi_exception_returns_blocked_by_waf(monkeypatch):
    """When curl_cffi throws an exception, error_code becomes BLOCKED_BY_WAF."""

    class Stub403Client:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    403,
                    request=httpx.Request(method, url),
                    headers={"server": "cloudflare", "content-type": "text/html"},
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)

    async def curl_that_crashes(url, *, headers=None, timeout=15.0):
        raise ConnectionError("TLS handshake failed")

    monkeypatch.setattr(_curl_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_curl_fetcher_mod, "fetch", curl_that_crashes)

    fetcher = _build_fetcher(monkeypatch, Stub403Client())

    result = await fetcher.fetch_page(
        url="https://broken.com/",
        allowed_hosts={"broken.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FAILED"
    assert result.error_code == BLOCKED_BY_WAF


@pytest.mark.anyio
async def test_playwright_unavailable_keeps_thin_html(monkeypatch):
    """When Playwright is not installed, we keep the thin HTML as-is."""
    thin_html = "<html><body><div id='app'></div></body></html>"

    class StubClient:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    200,
                    request=httpx.Request(method, url),
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=thin_html.encode(),
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)
    monkeypatch.setattr(_pw_fetcher_mod, "is_available", lambda: False)

    fetcher = _build_fetcher(monkeypatch, StubClient())

    result = await fetcher.fetch_page(
        url="https://vue-app.com/",
        allowed_hosts={"vue-app.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FETCHED"
    assert result.fetch_backend == "httpx"
    assert result.html == thin_html
    assert result.error_code == JS_RENDER_REQUIRED


@pytest.mark.anyio
async def test_playwright_queue_timeout_uses_render_budget_error(monkeypatch):
    """When render slots stay busy, the crawler exposes a distinct retry reason."""
    thin_html = "<html><body><div id='app'></div></body></html>"

    class StubClient:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    200,
                    request=httpx.Request(method, url),
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=thin_html.encode(),
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)
    monkeypatch.setattr(_pw_fetcher_mod, "is_available", lambda: True)

    async def pw_queue_timeout(url, *, timeout_ms=None, queue_timeout_ms=None, allowed_hosts=None, allow_subdomains=False):
        _pw_fetcher_mod._last_render_skip_reason.set(_pw_fetcher_mod.RENDER_SKIP_QUEUE_TIMEOUT)
        return (0, "")

    monkeypatch.setattr(_pw_fetcher_mod, "fetch", pw_queue_timeout)

    fetcher = _build_fetcher(monkeypatch, StubClient())

    result = await fetcher.fetch_page(
        url="https://busy-spa.com/",
        allowed_hosts={"busy-spa.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FETCHED"
    assert result.fetch_backend == "httpx"
    assert result.html == thin_html
    assert result.error_code == JS_RENDER_BUDGET_EXHAUSTED
    assert result.render_attempted is True
    assert result.render_skip_reason == _pw_fetcher_mod.RENDER_SKIP_QUEUE_TIMEOUT


@pytest.mark.anyio
async def test_full_cascade_403_then_thin_then_playwright(monkeypatch):
    """Full cascade: httpx 403 → curl_cffi returns thin HTML → Playwright renders."""
    thin_html = "<html><body><div id='root'></div></body></html>"
    rendered_html = (
        "<html><head><title>Full SPA</title></head>"
        "<body><main><h1>Rendered</h1></main></body></html>"
    )
    rendered_html += " " * max(0, THIN_HTML_MIN_BYTES - len(rendered_html) + 100)

    class Stub403Client:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    403,
                    request=httpx.Request(method, url),
                    headers={"server": "cloudflare", "content-type": "text/html"},
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)

    # curl_cffi succeeds but returns thin HTML (SPA behind Cloudflare)
    async def curl_returns_thin(url, *, headers=None, timeout=15.0):
        return (200, thin_html, {"content-type": "text/html"})

    monkeypatch.setattr(_curl_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_curl_fetcher_mod, "fetch", curl_returns_thin)

    # Playwright renders the full page
    async def pw_renders(url, *, timeout_ms=None, queue_timeout_ms=None, allowed_hosts=None, allow_subdomains=False):
        return (200, rendered_html)

    monkeypatch.setattr(_pw_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_pw_fetcher_mod, "fetch", pw_renders)

    fetcher = _build_fetcher(monkeypatch, Stub403Client())

    result = await fetcher.fetch_page(
        url="https://spa-behind-cf.com/",
        allowed_hosts={"spa-behind-cf.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FETCHED"
    assert result.fetch_backend == "playwright"
    assert "<h1>Rendered</h1>" in (result.html or "")


@pytest.mark.anyio
async def test_fetch_backend_field_populated_on_httpx_failure(monkeypatch):
    """Even on a non-retryable httpx failure, fetch_backend is set."""

    class Stub404Client:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    404,
                    request=httpx.Request(method, url),
                    headers={"content-type": "text/html"},
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)
    fetcher = _build_fetcher(monkeypatch, Stub404Client())

    result = await fetcher.fetch_page(
        url="https://example.com/missing",
        allowed_hosts={"example.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FAILED"
    assert result.error_code == "HTTP_404"
    assert result.fetch_backend == "httpx"


# ── Tests: new review fixes ────────────────────────────────────


@pytest.mark.anyio
async def test_curl_cffi_triggers_on_site_protected(monkeypatch):
    """curl_cffi should be attempted when httpx circuit breaker trips (SITE_PROTECTED)."""
    curl_html = (
        "<html><head><title>Shop</title></head>"
        "<body><main><h1>Products</h1></main></body></html>"
    )
    curl_html += " " * max(0, THIN_HTML_MIN_BYTES - len(curl_html) + 100)

    class OpenBreaker:
        async def is_open(self, domain: str) -> bool:
            return True

        async def record_failure(self, domain: str) -> bool:
            return True

        async def reset(self, domain: str) -> None:
            return None

    class ShouldNotCallClient:
        def stream(self, method, url, **kw):
            raise AssertionError("httpx must not be called when circuit is open")

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)

    async def fake_curl_fetch(url, *, headers=None, timeout=15.0):
        return (200, curl_html, {"content-type": "text/html; charset=utf-8"})

    monkeypatch.setattr(_curl_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_curl_fetcher_mod, "fetch", fake_curl_fetch)

    fetcher = CrawlFetcher()
    original_client = fetcher._client
    fetcher._client = ShouldNotCallClient()
    fetcher._circuit_breaker = OpenBreaker()
    monkeypatch.setattr(fetcher, "_is_allowed_by_robots", _allow)
    monkeypatch.setattr(fetcher, "_apply_politeness", _no_delay)

    result = await fetcher.fetch_page(
        url="https://protected-site.com/",
        allowed_hosts={"protected-site.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    await original_client.aclose()

    assert result.state == "FETCHED"
    assert result.fetch_backend == "curl_cffi"
    assert result.status_code == 200


@pytest.mark.anyio
async def test_curl_cffi_accepts_html_without_content_type(monkeypatch):
    """curl_cffi should accept HTML even when content-type header is missing."""
    curl_html = (
        "<!DOCTYPE html><html><head><title>Shop</title></head>"
        "<body><main><h1>Products</h1></main></body></html>"
    )
    curl_html += " " * max(0, THIN_HTML_MIN_BYTES - len(curl_html) + 100)

    class Stub403Client:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    403,
                    request=httpx.Request(method, url),
                    headers={"server": "cloudflare", "content-type": "text/html"},
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", 0)
    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)

    # curl_cffi returns 200 but with empty content-type
    async def curl_no_ct(url, *, headers=None, timeout=15.0):
        return (200, curl_html, {})

    monkeypatch.setattr(_curl_fetcher_mod, "is_available", lambda: True)
    monkeypatch.setattr(_curl_fetcher_mod, "fetch", curl_no_ct)

    fetcher = _build_fetcher(monkeypatch, Stub403Client())

    result = await fetcher.fetch_page(
        url="https://weird-server.com/",
        allowed_hosts={"weird-server.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    assert result.state == "FETCHED"
    assert result.fetch_backend == "curl_cffi"


@pytest.mark.anyio
async def test_playwright_transient_error_does_not_disable(monkeypatch):
    """A network timeout in Playwright should NOT permanently disable it."""
    import app.services._playwright_fetcher as pw_mod

    # Reset the broken flag
    pw_mod._chromium_broken = False

    thin_html = "<html><body><div id='root'></div></body></html>"

    class StubClient:
        def stream(self, method, url, **kw):
            return _StaticResponseContextManager(
                httpx.Response(
                    200,
                    request=httpx.Request(method, url),
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=thin_html.encode(),
                )
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(crawl_fetcher, "ENABLE_HYBRID_FETCH", True)
    monkeypatch.setattr(pw_mod, "_playwright_available", True)
    monkeypatch.setattr(pw_mod, "_chromium_broken", False)

    # First call: Playwright raises a transient timeout error
    async def pw_timeout(url, *, timeout_ms=None, queue_timeout_ms=None):
        raise TimeoutError("Navigation timeout exceeded")

    monkeypatch.setattr(pw_mod, "fetch", pw_timeout)

    fetcher = _build_fetcher(monkeypatch, StubClient())

    result = await fetcher.fetch_page(
        url="https://slow-spa.com/",
        allowed_hosts={"slow-spa.com"},
        allow_subdomains=False,
        respect_robots=False,
    )

    # Should get JS_RENDER_REQUIRED but Playwright should still be available
    assert result.error_code == JS_RENDER_REQUIRED
    assert pw_mod._chromium_broken is False, "Transient error should NOT disable Playwright"


@pytest.mark.anyio
async def test_playwright_env_error_disables_permanently(monkeypatch):
    """A missing Chromium binary should permanently disable Playwright."""
    import app.services._playwright_fetcher as pw_mod

    # Reset the broken flag
    pw_mod._chromium_broken = False
    monkeypatch.setattr(pw_mod, "_playwright_available", True)
    monkeypatch.setattr(pw_mod, "_chromium_broken", False)

    # Monkeypatch async_playwright so the real fetch() goes through its
    # try/except and hits an environment-class error.
    class FakePW:
        async def start(self):
            return self

        @property
        def chromium(self):
            return self

        async def launch(self, **kw):
            raise RuntimeError("Executable doesn't exist at /path/to/chromium")

        async def stop(self):
            pass

    monkeypatch.setattr(pw_mod, "async_playwright", lambda: FakePW())

    status, html = await pw_mod.fetch("https://test.com/")

    assert status == 0
    assert html == ""
    assert pw_mod._chromium_broken is True, "Environment error SHOULD disable Playwright"
