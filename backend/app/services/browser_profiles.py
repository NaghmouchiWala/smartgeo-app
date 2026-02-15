"""Realistic browser fingerprint profiles for anti-detection crawling.

Each profile bundles a consistent set of headers that a real browser would
send together.  Mixing User-Agent from Chrome with ``Sec-CH-UA`` from
Firefox would be detected immediately, so every field is kept in sync.

Usage::

    from app.services.browser_profiles import get_random_profile, get_navigation_headers

    profile = get_random_profile()
    headers = get_navigation_headers(profile, url, referer=None)
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse


@dataclass(frozen=True, slots=True)
class BrowserProfile:
    """Immutable snapshot of a browser identity."""

    name: str
    user_agent: str
    sec_ch_ua: str
    sec_ch_ua_mobile: str
    sec_ch_ua_platform: str
    accept: str = (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8,"
        "application/signed-exchange;v=b3;q=0.7"
    )
    accept_language: str = "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7"
    accept_encoding: str = "gzip, deflate, br, zstd"


# ---------------------------------------------------------------------------
# Profile pool — keep User-Agent + Sec-CH-UA + platform perfectly consistent.
# Updated to recent stable versions as of early 2025.
# ---------------------------------------------------------------------------

PROFILES: list[BrowserProfile] = [
    # --- Chrome 131 / Windows ---
    BrowserProfile(
        name="chrome_131_win",
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        sec_ch_ua='"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
        sec_ch_ua_mobile="?0",
        sec_ch_ua_platform='"Windows"',
    ),
    # --- Chrome 132 / Windows ---
    BrowserProfile(
        name="chrome_132_win",
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/132.0.0.0 Safari/537.36"
        ),
        sec_ch_ua='"Google Chrome";v="132", "Chromium";v="132", "Not_A Brand";v="24"',
        sec_ch_ua_mobile="?0",
        sec_ch_ua_platform='"Windows"',
    ),
    # --- Chrome 131 / macOS ---
    BrowserProfile(
        name="chrome_131_mac",
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        sec_ch_ua='"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
        sec_ch_ua_mobile="?0",
        sec_ch_ua_platform='"macOS"',
    ),
    # --- Edge 131 / Windows ---
    BrowserProfile(
        name="edge_131_win",
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
        ),
        sec_ch_ua='"Microsoft Edge";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
        sec_ch_ua_mobile="?0",
        sec_ch_ua_platform='"Windows"',
    ),
    # --- Chrome 130 / Linux ---
    BrowserProfile(
        name="chrome_130_linux",
        user_agent=(
            "Mozilla/5.0 (X11; Linux x86_64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/130.0.0.0 Safari/537.36"
        ),
        sec_ch_ua='"Google Chrome";v="130", "Chromium";v="130", "Not_A Brand";v="99"',
        sec_ch_ua_mobile="?0",
        sec_ch_ua_platform='"Linux"',
    ),
    # --- Chrome 132 / macOS ---
    BrowserProfile(
        name="chrome_132_mac",
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/132.0.0.0 Safari/537.36"
        ),
        sec_ch_ua='"Google Chrome";v="132", "Chromium";v="132", "Not_A Brand";v="24"',
        sec_ch_ua_mobile="?0",
        sec_ch_ua_platform='"macOS"',
    ),
    # --- Edge 132 / Windows ---
    BrowserProfile(
        name="edge_132_win",
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/132.0.0.0 Safari/537.36 Edg/132.0.0.0"
        ),
        sec_ch_ua='"Microsoft Edge";v="132", "Chromium";v="132", "Not_A Brand";v="24"',
        sec_ch_ua_mobile="?0",
        sec_ch_ua_platform='"Windows"',
    ),
]


def get_random_profile() -> BrowserProfile:
    """Return a random browser profile from the pool."""
    return random.choice(PROFILES)


def _classify_fetch_site(target_url: str, referer: str | None) -> str:
    """Determine ``Sec-Fetch-Site`` value based on relationship between
    the target URL and the referer.

    Returns one of: ``"none"``, ``"same-origin"``, ``"same-site"``,
    ``"cross-site"``.
    """
    if not referer:
        return "none"

    target_parsed = urlparse(target_url)
    ref_parsed = urlparse(referer)

    if target_parsed.scheme == ref_parsed.scheme and target_parsed.netloc == ref_parsed.netloc:
        return "same-origin"

    # Same registrable domain (e.g. www.example.com → api.example.com)
    target_host = target_parsed.hostname or ""
    ref_host = ref_parsed.hostname or ""
    target_parts = target_host.rsplit(".", 2)
    ref_parts = ref_host.rsplit(".", 2)
    target_domain = ".".join(target_parts[-2:]) if len(target_parts) >= 2 else target_host
    ref_domain = ".".join(ref_parts[-2:]) if len(ref_parts) >= 2 else ref_host

    if target_domain == ref_domain:
        return "same-site"

    return "cross-site"


def get_navigation_headers(
    profile: BrowserProfile,
    url: str,
    *,
    referer: str | None = None,
) -> dict[str, str]:
    """Build the full header dict for a page navigation request.

    These headers mimic what a real Chromium-based browser sends for a
    top-level document navigation (clicking a link or entering a URL).

    Parameters
    ----------
    profile:
        The browser identity to use.
    url:
        The URL being fetched.
    referer:
        The URL of the page that linked to *url* (``None`` for the first
        page visit on a domain).
    """
    headers: dict[str, str] = {
        # --- Identity ---
        "User-Agent": profile.user_agent,
        "Sec-CH-UA": profile.sec_ch_ua,
        "Sec-CH-UA-Mobile": profile.sec_ch_ua_mobile,
        "Sec-CH-UA-Platform": profile.sec_ch_ua_platform,
        # --- Content negotiation ---
        "Accept": profile.accept,
        "Accept-Language": profile.accept_language,
        "Accept-Encoding": profile.accept_encoding,
        # --- Fetch metadata (Sec-Fetch-*) ---
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": _classify_fetch_site(url, referer),
        "Sec-Fetch-User": "?1",
        # --- Misc browser headers ---
        "DNT": "1",
        "Upgrade-Insecure-Requests": "1",
        "Connection": "keep-alive",
        "Cache-Control": "max-age=0",
    }

    if referer:
        headers["Referer"] = referer

    return headers
