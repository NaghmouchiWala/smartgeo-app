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

from app.services.ssrf import assert_safe_public_http_url
from app.services.url_policy import is_host_in_scope
from app.services.utils import get_logger


logger = get_logger(__name__)

HTTP_USER_AGENT = os.getenv(
    "CRAWL_USER_AGENT",
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
    ),
)
MAX_FETCH_TIMEOUT_SECONDS = float(os.getenv("CRAWL_FETCH_TIMEOUT_SECONDS", "15"))
MAX_REDIRECTS = 10
MAX_HTML_BYTES = 2_000_000
MAX_SITEMAP_BYTES = 10_000_000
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
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(MAX_FETCH_TIMEOUT_SECONDS),
            follow_redirects=False,
            limits=httpx.Limits(
                max_connections=max(1, HTTP_MAX_CONNECTIONS),
                max_keepalive_connections=max(1, HTTP_MAX_KEEPALIVE_CONNECTIONS),
            ),
            headers={
                "User-Agent": HTTP_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
            },
        )
        self._robots_cache: dict[str, tuple[float, list[str], str | None]] = {}
        self._host_last_request_at: dict[str, float] = {}
        self._host_locks: dict[str, asyncio.Lock] = {}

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
        attempted_status_retries: set[str] = set()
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
            try:
                response = await self._client.get(current_url)
            except httpx.TimeoutException:
                return FetchResult(state="FAILED", url_fetched=current_url, error_code="FETCH_TIMEOUT")
            except httpx.RequestError as exc:
                return FetchResult(
                    state="FAILED",
                    url_fetched=current_url,
                    error_code="FETCH_ERROR",
                    error_detail=str(exc),
                )

            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("location")
                if not location:
                    return FetchResult(
                        state="FAILED",
                        url_fetched=str(response.url),
                        error_code="REDIRECT_WITHOUT_LOCATION",
                    )
                current_url = urljoin(str(response.url), location)
                continue

            content_type = (response.headers.get("content-type") or "").lower()
            size = len(response.content)
            status = response.status_code

            if status >= 400:
                if status in HTTP_RETRY_STATUSES:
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
                        if candidate_url in attempted_status_retries:
                            continue
                        attempted_status_retries.add(candidate_url)
                        logger.info(
                            "status retry reason=%s status=%s from=%s to=%s",
                            reason,
                            status,
                            current_url,
                            candidate_url,
                        )
                        current_url = candidate_url
                        redirected = True
                        break

                    if redirected:
                        continue

                return FetchResult(
                    state="FAILED",
                    url_fetched=str(response.url),
                    status_code=status,
                    content_type=content_type,
                    content_length=size,
                    error_code=f"HTTP_{status}",
                    error_detail=_http_error_detail(response),
                )

            if "text/html" not in content_type:
                return FetchResult(
                    state="SKIPPED",
                    url_fetched=str(response.url),
                    status_code=status,
                    content_type=content_type,
                    content_length=size,
                    error_code="NON_HTML_CONTENT",
                )

            if size > MAX_HTML_BYTES:
                return FetchResult(
                    state="SKIPPED",
                    url_fetched=str(response.url),
                    status_code=status,
                    content_type=content_type,
                    content_length=size,
                    error_code="BODY_TOO_LARGE",
                )

            return FetchResult(
                state="FETCHED",
                url_fetched=str(response.url),
                status_code=status,
                content_type=content_type,
                content_length=size,
                html=response.text,
            )

        return FetchResult(state="FAILED", url_fetched=current_url, error_code="TOO_MANY_REDIRECTS")

    async def fetch_text_bytes(self, *, url: str) -> bytes:
        response = await self._client.get(url)
        response.raise_for_status()
        body = response.content
        if url.lower().endswith(".xml.gz"):
            body = gzip.decompress(body)
        if len(body) > MAX_SITEMAP_BYTES:
            raise ValueError(f"Sitemap body too large (>{MAX_SITEMAP_BYTES} bytes)")
        return body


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
