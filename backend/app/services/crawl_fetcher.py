from __future__ import annotations

import asyncio
import gzip
import io
import os
import time
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urljoin, urlparse, urlunparse

import httpx

from app.services.browser_profiles import (
    BrowserProfile,
    get_navigation_headers,
    get_random_profile,
)
from app.services.crawl_circuit_breaker import get_crawl_circuit_breaker
from app.services.ssrf import assert_safe_public_http_url
from app.services.url_policy import is_host_in_scope
from app.services.utils import get_logger


logger = get_logger(__name__)

# Legacy env-var override — if set, locks the UA to a single static string.
# When empty (default), the fetcher rotates realistic browser profiles.
_STATIC_USER_AGENT = (os.getenv("CRAWL_USER_AGENT") or "").strip() or None

# Try to load HTTP/2 support (requires `pip install httpx[http2]`).
try:
    import h2  # noqa: F401
    _HTTP2_AVAILABLE = True
except ImportError:
    _HTTP2_AVAILABLE = False
MAX_FETCH_TIMEOUT_SECONDS = float(os.getenv("CRAWL_FETCH_TIMEOUT_SECONDS", "15"))
MAX_REDIRECTS = 10
MAX_HTML_BYTES = int(os.getenv("CRAWL_MAX_HTML_BYTES", "2000000"))
MAX_SITEMAP_BYTES = int(os.getenv("CRAWL_MAX_SITEMAP_BYTES", "10000000"))
ROBOTS_TIMEOUT_SECONDS = float(os.getenv("CRAWL_ROBOTS_TIMEOUT_SECONDS", "3"))
ROBOTS_CACHE_TTL_SECONDS = 1200
POLITENESS_DELAY_MS = int(os.getenv("CRAWL_POLITENESS_DELAY_MS", "200"))
HTTP_MAX_CONNECTIONS = int(os.getenv("CRAWL_HTTP_MAX_CONNECTIONS", "50"))
HTTP_MAX_KEEPALIVE_CONNECTIONS = int(os.getenv("CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS", "20"))
HTTP_RETRY_STATUSES = {
    int(code.strip())
    for code in os.getenv("CRAWL_HTTP_RETRY_STATUSES", "403,429").split(",")
    if code.strip().isdigit()
}
STATUS_RETRY_MAX_ATTEMPTS = max(0, int(os.getenv("CRAWL_STATUS_RETRY_MAX_ATTEMPTS", "3")))
STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS = max(0, int(os.getenv("CRAWL_STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS", "1")))
STATUS_RETRY_BACKOFF_FACTOR = max(1.0, float(os.getenv("CRAWL_STATUS_RETRY_BACKOFF_FACTOR", "2.0")))
STATUS_RETRY_BACKOFF_MAX_SECONDS = max(0.0, float(os.getenv("CRAWL_STATUS_RETRY_BACKOFF_MAX_SECONDS", "8")))


@dataclass
class FetchResult:
    state: str
    url_fetched: str
    status_code: int | None = None
    content_type: str | None = None
    content_length: int | None = None
    html: str | None = None
    error_code: str | None = None
    error_detail: str | None = None


def _queryless_url(url: str) -> str | None:
    parsed = urlparse(url)
    if not parsed.query:
        return None
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", "", ""))


def _alternate_www_url(url: str) -> str | None:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if not host:
        return None

    alt_host = host.removeprefix("www.") if host.startswith("www.") else f"www.{host}"
    netloc = alt_host
    if parsed.port is not None:
        netloc = f"{alt_host}:{parsed.port}"
    return urlunparse((parsed.scheme, netloc, parsed.path or "/", "", parsed.query, ""))


def _http_error_detail(response: httpx.Response) -> str:
    keys = ("server", "retry-after", "cf-ray", "location", "x-cache", "x-cache-status")
    parts = [f"status={response.status_code}"]
    for key in keys:
        value = response.headers.get(key)
        if value:
            parts.append(f"{key}={value[:160]}")
    return "; ".join(parts)


def _header_content_length(response: httpx.Response) -> int | None:
    value = response.headers.get("content-length")
    if not value:
        return None
    try:
        size = int(value)
    except ValueError:
        return None
    return size if size >= 0 else None


def _parse_robots_rules(content: str) -> list[str]:
    disallow_rules: list[str] = []
    current_user_agent: str | None = None
    apply_block = False

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            current_user_agent = value.lower()
            apply_block = current_user_agent in {"*", "1clickseo", "1clickseo/1.0"}
        elif key == "disallow" and apply_block and value:
            disallow_rules.append(value)
    return disallow_rules


class CrawlFetcher:
    def __init__(self, *, mobile: bool = False) -> None:
        # --- Anti-detection: pick a random browser profile ---
        self._profile: BrowserProfile = get_random_profile(mobile=mobile)
        if _STATIC_USER_AGENT:
            logger.info("Using static CRAWL_USER_AGENT override")
        else:
            logger.info("Anti-detection profile: %s", self._profile.name)

        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(MAX_FETCH_TIMEOUT_SECONDS),
            follow_redirects=False,
            http2=_HTTP2_AVAILABLE,
            limits=httpx.Limits(
                max_connections=max(1, HTTP_MAX_CONNECTIONS),
                max_keepalive_connections=max(1, HTTP_MAX_KEEPALIVE_CONNECTIONS),
            ),
            # Persistent cookie jar — keeps session cookies across requests
            # (critical for passing Cloudflare "Under Attack" challenges).
            cookies=httpx.Cookies(),
        )
        self._circuit_breaker = get_crawl_circuit_breaker()
        self._robots_cache: dict[str, tuple[float, list[str], str | None]] = {}
        self._host_last_request_at: dict[str, float] = {}
        self._host_locks: dict[str, asyncio.Lock] = {}
        # Track the last URL fetched per host to build realistic Referer headers.
        self._host_last_url: dict[str, str] = {}

    @staticmethod
    def _retry_delay_seconds(attempt: int) -> float:
        if STATUS_RETRY_BACKOFF_MAX_SECONDS <= 0:
            return 0.0
        power = max(0, attempt - 1)
        delay = STATUS_RETRY_BACKOFF_FACTOR**power
        return min(STATUS_RETRY_BACKOFF_MAX_SECONDS, delay)

    async def close(self) -> None:
        await self._client.aclose()

    async def _apply_politeness(self, host: str) -> None:
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            now = time.monotonic()
            last = self._host_last_request_at.get(host)
            min_interval = POLITENESS_DELAY_MS / 1000.0
            if last is not None and now - last < min_interval:
                await asyncio.sleep(min_interval - (now - last))
            self._host_last_request_at[host] = time.monotonic()

    async def _get_robots_rules(self, *, url: str) -> tuple[list[str], str | None]:
        parsed = urlparse(url)
        host = parsed.hostname
        if not host:
            return [], "ROBOTS_INVALID_HOST"

        now = time.monotonic()
        cached = self._robots_cache.get(host)
        if cached is not None and now - cached[0] < ROBOTS_CACHE_TTL_SECONDS:
            return cached[1], cached[2]

        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        try:
            await self._apply_politeness(host)
            response = await self._client.get(robots_url, timeout=ROBOTS_TIMEOUT_SECONDS)
            if response.status_code >= 400:
                self._robots_cache[host] = (now, [], f"ROBOTS_HTTP_{response.status_code}")
                return [], f"ROBOTS_HTTP_{response.status_code}"
            rules = _parse_robots_rules(response.text)
            self._robots_cache[host] = (now, rules, None)
            return rules, None
        except Exception as exc:  # noqa: BLE001
            logger.warning("robots fetch failed for host=%s: %s", host, exc)
            self._robots_cache[host] = (now, [], "ROBOTS_FETCH_FAILED")
            return [], "ROBOTS_FETCH_FAILED"

    async def _is_allowed_by_robots(self, *, url: str) -> tuple[bool, str | None]:
        rules, err = await self._get_robots_rules(url=url)
        parsed = urlparse(url)
        path = parsed.path or "/"
        for disallow in rules:
            if disallow == "/":
                return False, "ROBOTS_DISALLOW"
            if path.startswith(disallow):
                return False, "ROBOTS_DISALLOW"
        return True, err

    async def fetch_page(
        self,
        *,
        url: str,
        allowed_hosts: set[str],
        allow_subdomains: bool,
        respect_robots: bool,
    ) -> FetchResult:
        requested_urls: set[str] = set()
        status_retry_attempts = 0
        alt_host_retry_attempts = 0
        try:
            assert_safe_public_http_url(url)
        except ValueError as exc:
            return FetchResult(state="FAILED", url_fetched=url, error_code="SSRF_BLOCKED", error_detail=str(exc))

        current_url = url
        for _ in range(MAX_REDIRECTS + 1):
            parsed = urlparse(current_url)
            host = parsed.hostname
            if not host or not is_host_in_scope(host, allowed_hosts, allow_subdomains):
                return FetchResult(
                    state="SKIPPED",
                    url_fetched=current_url,
                    error_code="OUT_OF_SCOPE_DOMAIN",
                    error_detail=f"host={host}",
                )

            if await self._circuit_breaker.is_open(host):
                return FetchResult(
                    state="FAILED",
                    url_fetched=current_url,
                    error_code="SITE_PROTECTED",
                    error_detail=f"circuit_open host={host}",
                )

            if respect_robots:
                allowed, robots_err = await self._is_allowed_by_robots(url=current_url)
                if not allowed:
                    return FetchResult(state="SKIPPED", url_fetched=current_url, error_code="ROBOTS_DISALLOW")
                if robots_err:
                    logger.info("robots fail-open for %s: %s", current_url, robots_err)

            try:
                assert_safe_public_http_url(current_url)
            except ValueError as exc:
                return FetchResult(
                    state="FAILED",
                    url_fetched=current_url,
                    error_code="SSRF_BLOCKED",
                    error_detail=str(exc),
                )

            await self._apply_politeness(host)
            requested_urls.add(current_url)

            # --- Anti-detection: build per-request realistic headers ---
            referer = self._host_last_url.get(host)
            if _STATIC_USER_AGENT:
                req_headers = {
                    "User-Agent": _STATIC_USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.6",
                    "Accept-Encoding": "gzip, deflate, br",
                    "DNT": "1",
                    "Connection": "keep-alive",
                    "Upgrade-Insecure-Requests": "1",
                }
            else:
                req_headers = get_navigation_headers(
                    self._profile, current_url, referer=referer,
                )

            try:
                async with self._client.stream("GET", current_url, headers=req_headers) as response:
                    content_type = (response.headers.get("content-type") or "").lower()
                    status = response.status_code
                    content_length = _header_content_length(response)

                    if status in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            return FetchResult(
                                state="FAILED",
                                url_fetched=str(response.url),
                                error_code="REDIRECT_WITHOUT_LOCATION",
                            )
                        current_url = urljoin(str(response.url), location)
                        continue

                    if status >= 400:
                        if status in HTTP_RETRY_STATUSES:
                            opened = await self._circuit_breaker.record_failure(host)
                            if opened:
                                return FetchResult(
                                    state="FAILED",
                                    url_fetched=str(response.url),
                                    status_code=status,
                                    content_type=content_type,
                                    content_length=content_length,
                                    error_code="SITE_PROTECTED",
                                    error_detail=f"status={status}; circuit_open host={host}",
                                )

                            fallback_candidates: list[tuple[str, str]] = []
                            queryless_url = _queryless_url(str(response.url))
                            if queryless_url and queryless_url != current_url:
                                fallback_candidates.append((queryless_url, "queryless"))

                            alt_host_url = _alternate_www_url(str(response.url))
                            if alt_host_url and alt_host_url != current_url:
                                fallback_candidates.append((alt_host_url, "alt_host"))

                            if queryless_url:
                                alt_host_queryless = _alternate_www_url(queryless_url)
                                if alt_host_queryless and alt_host_queryless != current_url:
                                    fallback_candidates.append((alt_host_queryless, "queryless_alt_host"))

                            redirected = False
                            for candidate_url, reason in fallback_candidates:
                                if candidate_url in requested_urls:
                                    continue
                                if "alt_host" in reason and alt_host_retry_attempts >= STATUS_RETRY_ALT_HOST_MAX_ATTEMPTS:
                                    continue
                                if status_retry_attempts >= STATUS_RETRY_MAX_ATTEMPTS:
                                    break
                                status_retry_attempts += 1
                                if "alt_host" in reason:
                                    alt_host_retry_attempts += 1
                                delay = self._retry_delay_seconds(status_retry_attempts)
                                logger.info(
                                    "status retry reason=%s status=%s attempt=%s from=%s to=%s delay=%.2fs",
                                    reason,
                                    status,
                                    status_retry_attempts,
                                    current_url,
                                    candidate_url,
                                    delay,
                                )
                                if delay > 0:
                                    await asyncio.sleep(delay)
                                current_url = candidate_url
                                redirected = True
                                break

                            if redirected:
                                continue

                            if status in {429, 503, 504} and status_retry_attempts < STATUS_RETRY_MAX_ATTEMPTS:
                                status_retry_attempts += 1
                                delay = self._retry_delay_seconds(status_retry_attempts)
                                logger.info(
                                    "status retry reason=same_url status=%s attempt=%s url=%s delay=%.2fs",
                                    status,
                                    status_retry_attempts,
                                    current_url,
                                    delay,
                                )
                                if delay > 0:
                                    await asyncio.sleep(delay)
                                continue

                        return FetchResult(
                            state="FAILED",
                            url_fetched=str(response.url),
                            status_code=status,
                            content_type=content_type,
                            content_length=content_length,
                            error_code=f"HTTP_{status}",
                            error_detail=_http_error_detail(response),
                        )

                    await self._circuit_breaker.reset(host)
                    if "text/html" not in content_type:
                        return FetchResult(
                            state="SKIPPED",
                            url_fetched=str(response.url),
                            status_code=status,
                            content_type=content_type,
                            content_length=content_length,
                            error_code="NON_HTML_CONTENT",
                        )

                    if content_length is not None and content_length > MAX_HTML_BYTES:
                        return FetchResult(
                            state="SKIPPED",
                            url_fetched=str(response.url),
                            status_code=status,
                            content_type=content_type,
                            content_length=content_length,
                            error_code="BODY_TOO_LARGE",
                        )

                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_HTML_BYTES:
                            return FetchResult(
                                state="SKIPPED",
                                url_fetched=str(response.url),
                                status_code=status,
                                content_type=content_type,
                                content_length=len(body),
                                error_code="BODY_TOO_LARGE",
                            )

                    charset = response.charset_encoding or "utf-8"
                    html = bytes(body).decode(charset, errors="ignore")
                    # Track successful fetch for Referer on next request.
                    self._host_last_url[host] = str(response.url)
                    return FetchResult(
                        state="FETCHED",
                        url_fetched=str(response.url),
                        status_code=status,
                        content_type=content_type,
                        content_length=len(body),
                        html=html,
                    )
            except httpx.TimeoutException:
                opened = await self._circuit_breaker.record_failure(host)
                if opened:
                    return FetchResult(
                        state="FAILED",
                        url_fetched=current_url,
                        error_code="SITE_PROTECTED",
                        error_detail=f"timeout/circuit_open host={host}",
                    )
                if status_retry_attempts < STATUS_RETRY_MAX_ATTEMPTS:
                    status_retry_attempts += 1
                    delay = self._retry_delay_seconds(status_retry_attempts)
                    logger.info(
                        "status retry reason=timeout attempt=%s host=%s delay=%.2fs",
                        status_retry_attempts,
                        host,
                        delay,
                    )
                    if delay > 0:
                        await asyncio.sleep(delay)
                    continue
                return FetchResult(state="FAILED", url_fetched=current_url, error_code="FETCH_TIMEOUT")
            except httpx.RequestError as exc:
                opened = await self._circuit_breaker.record_failure(host)
                if opened:
                    return FetchResult(
                        state="FAILED",
                        url_fetched=current_url,
                        error_code="SITE_PROTECTED",
                        error_detail=f"network/circuit_open host={host}",
                    )
                if status_retry_attempts < STATUS_RETRY_MAX_ATTEMPTS:
                    status_retry_attempts += 1
                    delay = self._retry_delay_seconds(status_retry_attempts)
                    logger.info(
                        "status retry reason=network attempt=%s host=%s delay=%.2fs",
                        status_retry_attempts,
                        host,
                        delay,
                    )
                    if delay > 0:
                        await asyncio.sleep(delay)
                    continue
                return FetchResult(
                    state="FAILED",
                    url_fetched=current_url,
                    error_code="FETCH_ERROR",
                    error_detail=str(exc),
                )

        return FetchResult(state="FAILED", url_fetched=current_url, error_code="TOO_MANY_REDIRECTS")

    async def fetch_text_bytes(self, *, url: str) -> bytes:
        async with self._client.stream("GET", url) as response:
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_SITEMAP_BYTES:
                    raise ValueError(f"Sitemap body too large (>{MAX_SITEMAP_BYTES} bytes)")
            body_bytes = bytes(body)
        if url.lower().endswith(".xml.gz"):
            body_bytes = gzip.decompress(body_bytes)
        if len(body_bytes) > MAX_SITEMAP_BYTES:
            raise ValueError(f"Sitemap body too large (>{MAX_SITEMAP_BYTES} bytes)")
        return body_bytes


def parse_sitemap_xml(content: bytes) -> tuple[list[str], list[str]]:
    from xml.etree import ElementTree

    urls: list[str] = []
    sitemap_refs: list[str] = []

    def localname(tag: str) -> str:
        if "}" in tag:
            return tag.split("}", 1)[1]
        return tag

    root_name = ""
    try:
        for event, elem in ElementTree.iterparse(io.BytesIO(content), events=("start", "end")):
            if event == "start" and not root_name:
                root_name = localname(elem.tag)
                continue

            if event != "end":
                continue

            if localname(elem.tag) != "loc" or not elem.text:
                elem.clear()
                continue

            value = elem.text.strip()
            if not value:
                elem.clear()
                continue

            if root_name == "urlset":
                urls.append(value)
            elif root_name == "sitemapindex":
                sitemap_refs.append(value)

            elem.clear()
    except ElementTree.ParseError:
        return urls, sitemap_refs

    return urls, sitemap_refs
