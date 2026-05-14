"""
Fallback HTML fetcher using Playwright (headless Chromium).

Used **only** to render pages whose HTML is "thin" — typically Single Page
Applications (React, Vue, Angular) where the real content is injected by
JavaScript.  Playwright is **never** used to solve CAPTCHAs or bypass WAFs;
that role belongs to ``curl_cffi``.

Guard-rails
-----------
* **Semaphore** — at most ``MAX_CONCURRENT_BROWSERS`` (default 3) Chromium
  contexts can exist at the same time to cap RAM usage.
* **Timeout** — each page navigation times out after ``PW_TIMEOUT_MS``
  (default 15 000 ms).
* **Fail-safe import** — if ``playwright`` is not installed or
  ``playwright install chromium`` was never run, every call returns
  ``JS_RENDER_FAILED`` instead of crashing the worker.
"""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
import os
from urllib.parse import urlparse

from app.services.ssrf import assert_safe_public_http_url
from app.services.url_policy import is_host_in_scope
from app.services.utils import get_logger

logger = get_logger(__name__)

# ── Configuration ───────────────────────────────────────────────
MAX_CONCURRENT_BROWSERS = int(os.getenv("PW_MAX_CONCURRENT", "3"))
PW_TIMEOUT_MS = int(os.getenv("PW_TIMEOUT_MS", "15000"))
PW_QUEUE_TIMEOUT_MS = int(os.getenv("PW_QUEUE_TIMEOUT_MS", "3000"))
RENDER_SKIP_QUEUE_TIMEOUT = "queue_timeout"
RENDER_SKIP_UNAVAILABLE = "unavailable"

# ── RAM guard: limit concurrent Chromium contexts ───────────────
_semaphore = asyncio.Semaphore(MAX_CONCURRENT_BROWSERS)

# ── Fail-safe import ───────────────────────────────────────────
_playwright_available = False
try:
    from playwright.async_api import async_playwright  # type: ignore[import-untyped]

    _playwright_available = True
except ImportError:
    async_playwright = None  # type: ignore[assignment,misc]
    logger.warning("playwright not installed — JS rendering fallback disabled")

# Once-failed flag: if Chromium launch fails once (binary missing, env issue),
# stop retrying for the lifetime of the process to avoid log noise + overhead.
_chromium_broken = False
_last_render_skip_reason: ContextVar[str | None] = ContextVar("last_render_skip_reason", default=None)


def is_available() -> bool:
    """Return *True* when the playwright package is importable and Chromium hasn't failed."""
    return _playwright_available and not _chromium_broken


def get_last_render_skip_reason() -> str | None:
    return _last_render_skip_reason.get()


async def _acquire_render_slot(timeout_ms: int) -> bool:
    """Wait briefly for a Chromium slot without creating an unbounded queue."""
    timeout_seconds = max(timeout_ms, 0) / 1000
    try:
        await asyncio.wait_for(_semaphore.acquire(), timeout=timeout_seconds)
        return True
    except asyncio.TimeoutError:
        return False


async def fetch(
    url: str,
    *,
    timeout_ms: int | None = None,
    queue_timeout_ms: int | None = None,
    allowed_hosts: set[str] | None = None,
    allow_subdomains: bool = False,
) -> tuple[int, str]:
    """Render *url* in headless Chromium and return ``(status_code, html)``.

    Returns ``(0, "")`` when Playwright is unavailable or no browser slot becomes
    available within ``PW_QUEUE_TIMEOUT_MS``, so the caller can fall back gracefully.

    Parameters
    ----------
    url:
        The page URL to navigate to.
    timeout_ms:
        Navigation timeout in milliseconds (default ``PW_TIMEOUT_MS``).
    """
    if not is_available():
        _last_render_skip_reason.set(RENDER_SKIP_UNAVAILABLE)
        logger.warning("playwright not available — returning empty result")
        return 0, ""

    effective_queue_timeout = queue_timeout_ms if queue_timeout_ms is not None else PW_QUEUE_TIMEOUT_MS
    if not await _acquire_render_slot(effective_queue_timeout):
        _last_render_skip_reason.set(RENDER_SKIP_QUEUE_TIMEOUT)
        logger.warning(
            "All %d Playwright slots busy after %dms wait — skipping JS render for %s",
            MAX_CONCURRENT_BROWSERS,
            effective_queue_timeout,
            url,
        )
        return 0, ""

    effective_timeout = timeout_ms if timeout_ms is not None else PW_TIMEOUT_MS
    _last_render_skip_reason.set(None)

    def _is_request_allowed(request_url: str) -> tuple[bool, str]:
        parsed = urlparse(request_url)
        scheme = (parsed.scheme or "").lower()
        if scheme not in {"http", "https"}:
            return False, f"scheme={scheme or 'empty'}"
        try:
            assert_safe_public_http_url(request_url)
        except ValueError as exc:
            return False, str(exc)
        host = (parsed.hostname or "").lower()
        if allowed_hosts and not is_host_in_scope(host, allowed_hosts, allow_subdomains):
            return False, f"out_of_scope host={host}"
        return True, ""

    try:
        pw = None
        browser = None
        context = None
        try:
            pw = await async_playwright().start()
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context(
                viewport={"width": 1920, "height": 1080},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                java_script_enabled=True,
            )

            async def _guard_request(route):
                request_url = route.request.url
                allowed, reason = _is_request_allowed(request_url)
                if not allowed:
                    logger.warning(
                        "Playwright blocked unsafe request url=%s reason=%s",
                        request_url,
                        reason,
                    )
                    await route.abort()
                    return
                await route.continue_()

            await context.route("**/*", _guard_request)
            page = await context.new_page()

            response = await page.goto(url, wait_until="domcontentloaded", timeout=effective_timeout)
            final_url = page.url
            allowed, reason = _is_request_allowed(final_url)
            if not allowed:
                logger.warning(
                    "Playwright blocked unsafe final URL url=%s reason=%s",
                    final_url,
                    reason,
                )
                return 0, ""
            status_code = response.status if response else 0
            html = await page.content()

            return status_code, html

        except Exception as exc:  # noqa: BLE001
            # Only permanently disable on environment / setup errors
            # (missing binary, permission denied, etc.), NOT on transient
            # network timeouts or page-level JS errors.
            exc_msg = str(exc).lower()
            _ENV_ERROR_MARKERS = (
                "executable doesn't exist",
                "browser was not installed",
                "no such file",
                "permission denied",
                "not found",
                "browsertype.launch",
            )
            if any(marker in exc_msg for marker in _ENV_ERROR_MARKERS):
                global _chromium_broken  # noqa: PLW0603
                _chromium_broken = True
                logger.error(
                    "Playwright environment error for %s: %s — disabling Playwright for this process",
                    url,
                    exc,
                )
            else:
                logger.warning(
                    "Playwright transient error for %s: %s (will retry on next page)",
                    url,
                    exc,
                )
            return 0, ""
        finally:
            if context:
                try:
                    await context.close()
                except Exception:  # noqa: BLE001
                    pass
            if browser:
                try:
                    await browser.close()
                except Exception:  # noqa: BLE001
                    pass
            if pw:
                try:
                    await pw.stop()
                except Exception:  # noqa: BLE001
                    pass
    finally:
        _semaphore.release()
