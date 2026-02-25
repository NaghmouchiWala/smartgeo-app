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
import os

from app.services.utils import get_logger

logger = get_logger(__name__)

# ── Configuration ───────────────────────────────────────────────
MAX_CONCURRENT_BROWSERS = int(os.getenv("PW_MAX_CONCURRENT", "3"))
PW_TIMEOUT_MS = int(os.getenv("PW_TIMEOUT_MS", "15000"))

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


def is_available() -> bool:
    """Return *True* when the playwright package is importable and Chromium hasn't failed."""
    return _playwright_available and not _chromium_broken


async def fetch(
    url: str,
    *,
    timeout_ms: int | None = None,
) -> tuple[int, str]:
    """Render *url* in headless Chromium and return ``(status_code, html)``.

    Returns ``(0, "")`` when Playwright is unavailable or the semaphore is
    full (all browser slots occupied), so the caller can fall back gracefully.

    Parameters
    ----------
    url:
        The page URL to navigate to.
    timeout_ms:
        Navigation timeout in milliseconds (default ``PW_TIMEOUT_MS``).
    """
    if not is_available():
        logger.warning("playwright not available — returning empty result")
        return 0, ""

    if _semaphore.locked():
        logger.warning(
            "All %d Playwright slots busy — skipping JS render for %s",
            MAX_CONCURRENT_BROWSERS,
            url,
        )
        return 0, ""

    effective_timeout = timeout_ms if timeout_ms is not None else PW_TIMEOUT_MS

    async with _semaphore:
        pw = None
        browser = None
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
            page = await context.new_page()

            response = await page.goto(url, wait_until="domcontentloaded", timeout=effective_timeout)
            status_code = response.status if response else 0
            html = await page.content()

            await context.close()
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
