"""
Fallback HTTP fetcher using curl_cffi for TLS impersonation.

curl_cffi wraps libcurl and can impersonate a real browser's TLS fingerprint
(JA3/JA4), which lets us bypass basic WAF/Cloudflare challenges that block
Python's native ``ssl`` module (used by httpx/aiohttp).

This module is intentionally isolated so it can be:
- feature-flagged via ``ENABLE_HYBRID_FETCH``
- mocked/stubbed easily in tests
- swapped out without touching core crawl logic
"""

from __future__ import annotations

import os
from typing import Any

from app.services.utils import get_logger

logger = get_logger(__name__)

# ── Feature flag ────────────────────────────────────────────────
ENABLE_CURL_CFFI = os.getenv("ENABLE_HYBRID_FETCH", "true").lower() in ("1", "true", "yes")

# ── Fail-safe import ────────────────────────────────────────────
_curl_cffi_available = False
try:
    from curl_cffi.requests import AsyncSession as _AsyncSession  # type: ignore[import-untyped]

    _curl_cffi_available = True
except ImportError:
    _AsyncSession = None  # type: ignore[assignment,misc]
    logger.warning("curl_cffi not installed — TLS impersonation fallback disabled")

# Default browser to impersonate.  curl_cffi ships a list of presets;
# "chrome120" covers the vast majority of Cloudflare setups as of Feb 2026.
_IMPERSONATE_BROWSER = os.getenv("CURL_CFFI_IMPERSONATE", "chrome120")


def is_available() -> bool:
    """Return *True* if the feature flag is on AND the library is importable."""
    return ENABLE_CURL_CFFI and _curl_cffi_available


async def fetch(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
) -> tuple[int, str, dict[str, Any]]:
    """Fetch *url* using curl_cffi with TLS impersonation.

    Returns ``(status_code, html_body, response_headers)``.

    Raises
    ------
    RuntimeError
        If curl_cffi is not installed or the feature flag is off.
    Exception
        Any network / curl error is propagated to the caller.
    """
    if not is_available():
        raise RuntimeError("curl_cffi is not available (missing library or feature flag off)")

    async with _AsyncSession(impersonate=_IMPERSONATE_BROWSER) as session:  # type: ignore[arg-type]
        response = await session.get(
            url,
            headers=headers or {},
            timeout=timeout,
            # Redirects are handled by crawl_fetcher so every hop can pass
            # domain scope and SSRF validation before the next request.
            allow_redirects=False,
        )
        # curl_cffi Response exposes .text, .status_code, .headers
        return (
            response.status_code,
            response.text,
            dict(response.headers),
        )
