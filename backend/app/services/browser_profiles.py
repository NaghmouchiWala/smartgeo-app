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
from dataclasses import dataclass
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# Known multi-part TLDs for accurate eTLD+1 classification
# ---------------------------------------------------------------------------
_MULTI_PART_TLDS: frozenset[str] = frozenset({
    "co.uk", "co.jp", "co.kr", "co.nz", "co.za", "co.in", "co.id",
    "com.au", "com.br", "com.cn", "com.mx", "com.tr", "com.tw",
    "com.sg", "com.ar", "com.co", "com.eg", "com.hk", "com.my",
    "com.ph", "com.pk", "com.sa", "com.ua", "com.vn",
    "org.uk", "org.au", "net.au", "net.br",
    "ac.uk", "gov.uk", "gov.au", "edu.au",
})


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
    # NOTE: zstd removed — httpx cannot decode it, would cause garbled responses
    accept_encoding: str = "gzip, deflate, br"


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
    # --- Chrome 131 / Android (mobile) ---
    BrowserProfile(
        name="chrome_131_android",
        user_agent=(
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36"
        ),
        sec_ch_ua='"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
        sec_ch_ua_mobile="?1",
        sec_ch_ua_platform='"Android"',
    ),
    # --- Edge 132 / Android (mobile) ---
    BrowserProfile(
        name="edge_132_android",
        user_agent=(
            "Mozilla/5.0 (Linux; Android 14; SM-S928B) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/132.0.0.0 Mobile Safari/537.36 EdgA/132.0.0.0"
        ),
        sec_ch_ua='"Microsoft Edge";v="132", "Chromium";v="132", "Not_A Brand";v="24"',
        sec_ch_ua_mobile="?1",
        sec_ch_ua_platform='"Android"',
    ),
]

# Separate desktop and mobile profiles for targeted selection
DESKTOP_PROFILES = [p for p in PROFILES if p.sec_ch_ua_mobile == "?0"]
MOBILE_PROFILES = [p for p in PROFILES if p.sec_ch_ua_mobile == "?1"]


def get_random_profile(*, mobile: bool = False) -> BrowserProfile:
    """Return a random browser profile from the pool.

    Parameters
    ----------
    mobile:
        If ``True``, pick only from mobile profiles.  Defaults to desktop.
    """
    pool = MOBILE_PROFILES if mobile else DESKTOP_PROFILES
    return random.choice(pool)


def _extract_etld_plus_one(hostname: str) -> str:
    """Extract the effective TLD+1 (registrable domain) from a hostname.

    Handles multi-part TLDs like ``co.uk``, ``com.br``, etc.
    Falls back to the last two labels for unknown TLDs.
    """
    parts = hostname.lower().rstrip(".").split(".")
    if len(parts) <= 2:
        return hostname.lower()

    # Check if last two parts form a known multi-part TLD
    candidate = ".".join(parts[-2:])
    if candidate in _MULTI_PART_TLDS and len(parts) >= 3:
        return ".".join(parts[-3:])

    return ".".join(parts[-2:])


def _classify_fetch_site(target_url: str, referer: str | None) -> str:
    """Determine ``Sec-Fetch-Site`` value based on relationship between
    the target URL and the referer.

    Returns one of: ``"none"``, ``"same-origin"``, ``"same-site"``,
    ``"cross-site"``.

    Uses eTLD+1 comparison to correctly handle subdomains and multi-part
    TLDs (e.g. ``co.uk``, ``com.br``).
    """
    if not referer:
        return "none"

    target_parsed = urlparse(target_url)
    ref_parsed = urlparse(referer)

    # Same origin = same scheme + same host + same port
    if target_parsed.scheme == ref_parsed.scheme and target_parsed.netloc == ref_parsed.netloc:
        return "same-origin"

    # Same site = same eTLD+1 (registrable domain)
    target_host = target_parsed.hostname or ""
    ref_host = ref_parsed.hostname or ""
    if _extract_etld_plus_one(target_host) == _extract_etld_plus_one(ref_host):
        return "same-site"

    return "cross-site"


def get_navigation_headers(
    profile: BrowserProfile,
    url: str,
    *,
    referer: str | None = None,
    user_activated: bool = True,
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
    user_activated:
        Whether this navigation was triggered by a user action (click,
        address bar).  Set to ``False`` for redirects — Chrome does NOT
        send ``Sec-Fetch-User`` on redirect-initiated navigations.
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
        # --- Misc browser headers ---
        "DNT": "1",
        "Upgrade-Insecure-Requests": "1",
        "Connection": "keep-alive",
        "Cache-Control": "max-age=0",
    }

    # Sec-Fetch-User is ONLY sent on user-activated navigations (top-level
    # clicks, address bar entry), NOT on redirects or prefetch.
    if user_activated:
        headers["Sec-Fetch-User"] = "?1"

    if referer:
        headers["Referer"] = referer

    return headers
