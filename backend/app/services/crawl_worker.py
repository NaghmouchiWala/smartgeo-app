from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import socket
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from app.services.actions import upsert_action_proposals
from app.services.audit_engine import run_audit
from app.services.audits import upsert_audit
from app.services.crawl_fetcher import CrawlFetcher, parse_sitemap_xml
from app.services.crawl_jobs import (
    JOB_HEARTBEAT_SECONDS,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_FAILED,
    append_error_sample,
    claim_next_job,
    finalize_job,
    heartbeat_job,
    increment_job_stats,
    is_cancel_requested,
    set_job_stats,
)
from app.services.crawl_queue import (
    URL_STATE_ACTIONED,
    URL_STATE_AUDITED,
    URL_STATE_EXTRACTED,
    URL_STATE_FAILED,
    URL_STATE_FETCHED,
    URL_STATE_PENDING,
    URL_STATE_SKIPPED,
    count_job_urls,
    compute_coverage_stats,
    claim_next_url,
    enqueue_url,
    list_job_urls,
    mark_retry_or_fail,
    mark_skipped,
    pending_or_fetching_count,
    renew_url_lock,
    transition_url_state,
)
from app.services.extractors.html_seo import extract_features
from app.services.features import upsert_features
from app.services.pages import upsert_page_latest
from app.services.projects import get_project
from app.services.url_policy import build_allowed_hosts, is_host_in_scope, normalize_candidate_url
from app.services.utils import get_logger


logger = get_logger(__name__)

FAIL_RATIO_WARN_THRESHOLD = 0.30
FAIL_RATIO_FAIL_THRESHOLD = 0.60
FAIL_RATIO_MIN_FETCHES = 50

WORKER_IDLE_SLEEP_SECONDS = 1.0
URL_IDLE_SLEEP_SECONDS = 0.5
SITEMAP_REFERENCE_LIMIT = 20

RETRYABLE_ERROR_CODES = {
    "FETCH_TIMEOUT",
    "FETCH_ERROR",
    "HTTP_429",
    "HTTP_500",
    "HTTP_502",
    "HTTP_503",
    "HTTP_504",
}

_worker_task: asyncio.Task | None = None
_worker_stop_event: asyncio.Event | None = None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _worker_enabled() -> bool:
    return os.getenv("CRAWL_WORKER_ENABLED", "1").lower() not in {"0", "false", "no", "off"}


def _consecutive_fail_limit(concurrency: int) -> int:
    return max(15, concurrency * 5)


@dataclass
class JobRuntime:
    fetched_total: int = 0
    fail_total: int = 0
    consecutive_fail: int = 0
    warned_on_fail_ratio: bool = False
    forced_status: str | None = None


async def start_crawl_worker() -> None:
    global _worker_task, _worker_stop_event
    if not _worker_enabled():
        logger.info("Crawl worker disabled by CRAWL_WORKER_ENABLED")
        return
    if _worker_task and not _worker_task.done():
        return
    _worker_stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(_worker_loop(_worker_stop_event))
    logger.info("Crawl worker started")


async def stop_crawl_worker() -> None:
    global _worker_task, _worker_stop_event
    if _worker_stop_event is not None:
        _worker_stop_event.set()
    if _worker_task is not None:
        await _worker_task
    _worker_task = None
    _worker_stop_event = None
    logger.info("Crawl worker stopped")


async def _worker_loop(stop_event: asyncio.Event) -> None:
    worker_id = f"crawl-worker-{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
    while not stop_event.is_set():
        job = claim_next_job(worker_id=worker_id)
        if not job:
            await asyncio.sleep(WORKER_IDLE_SLEEP_SECONDS)
            continue
        job_id = job["id"]
        project_id = job["project_id"]
        logger.info("Crawl job claimed job_id=%s project_id=%s", job_id, project_id)
        try:
            await _process_job(worker_id=worker_id, job=job, stop_event=stop_event)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Crawl job crashed job_id=%s error=%s", job_id, exc)
            finalize_job(job_id=job_id, status=STATUS_FAILED)


async def _process_job(*, worker_id: str, job: dict[str, Any], stop_event: asyncio.Event) -> None:
    job_id = job["id"]
    project_id = job["project_id"]
    config = job.get("config", {})

    project = get_project(project_id)
    if not project:
        finalize_job(job_id=job_id, status=STATUS_FAILED)
        return

    base_url = project["base_url"]
    allowed_hosts = build_allowed_hosts(base_url)
    max_urls_total = int(config.get("max_urls_total", 500))
    concurrency = int(config.get("concurrency", 3))
    max_depth = int(config.get("max_depth", 3))
    allow_subdomains = bool(config.get("allow_subdomains", False))
    respect_robots = bool(config.get("respect_robots", True))
    sitemap_only = bool(config.get("sitemap_only", False))
    discovery_ratio = float(config.get("crawl_discovery_budget_ratio", 0.2))
    params_policy = config.get("params_policy") or {
        "mode": "allowlist",
        "allow_params": ["page", "p", "paged"],
        "pagination_max": 10,
    }
    crawl_discovery_budget = max(1, int(max_urls_total * discovery_ratio))

    runtime = JobRuntime()
    runtime_lock = asyncio.Lock()

    fetcher = CrawlFetcher()
    heartbeat_task = asyncio.create_task(_heartbeat_job_loop(job_id=job_id, worker_id=worker_id, stop_event=stop_event))

    try:
        enqueue_url(
            job_id=job_id,
            project_id=project_id,
            raw_url=base_url,
            source="CRAWL",
            depth=0,
            params_policy=params_policy,
        )

        discovered_sitemap = await _discover_from_sitemaps(
            fetcher=fetcher,
            job_id=job_id,
            project_id=project_id,
            base_url=base_url,
            params_policy=params_policy,
            allowed_hosts=allowed_hosts,
            allow_subdomains=allow_subdomains,
            max_urls_total=max_urls_total,
        )
        if discovered_sitemap > 0:
            increment_job_stats(job_id=job_id, increments={"sitemap_discovered": discovered_sitemap})

        workers = [
            asyncio.create_task(
                _url_worker_loop(
                    worker_id=f"{worker_id}-c{i}",
                    job_id=job_id,
                    project_id=project_id,
                    fetcher=fetcher,
                    allowed_hosts=allowed_hosts,
                    allow_subdomains=allow_subdomains,
                    respect_robots=respect_robots,
                    params_policy=params_policy,
                    max_depth=max_depth,
                    max_urls_total=max_urls_total,
                    sitemap_only=sitemap_only,
                    crawl_discovery_budget=crawl_discovery_budget,
                    concurrency=concurrency,
                    runtime=runtime,
                    runtime_lock=runtime_lock,
                    stop_event=stop_event,
                )
            )
            for i in range(concurrency)
        ]
        await asyncio.gather(*workers)

        if runtime.forced_status:
            finalize_job(job_id=job_id, status=runtime.forced_status)
            return

        if is_cancel_requested(job_id=job_id):
            finalize_job(job_id=job_id, status=STATUS_CANCELLED)
            return

        coverage = compute_coverage_stats(job_id=job_id)
        set_job_stats(
            job_id=job_id,
            values={
                "queued_total": count_job_urls(job_id=job_id),
                "missing_from_sitemap_count": coverage["missing_from_sitemap_count"],
                "not_crawlable_from_sitemap_count": coverage["not_crawlable_from_sitemap_count"],
                "noise_ratio": coverage["noise_ratio"],
                "consecutive_fail": runtime.consecutive_fail,
            },
        )
        finalize_job(job_id=job_id, status=STATUS_DONE)
    finally:
        heartbeat_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat_task
        await fetcher.close()


async def _heartbeat_job_loop(*, job_id: str, worker_id: str, stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        await asyncio.sleep(JOB_HEARTBEAT_SECONDS)
        ok = heartbeat_job(job_id=job_id, worker_id=worker_id)
        if not ok:
            return


async def _discover_from_sitemaps(
    *,
    fetcher: CrawlFetcher,
    job_id: str,
    project_id: str,
    base_url: str,
    params_policy: dict[str, Any],
    allowed_hosts: set[str],
    allow_subdomains: bool,
    max_urls_total: int,
) -> int:
    parsed = urlparse(base_url)
    base_prefix = f"{parsed.scheme}://{parsed.netloc}"
    sitemap_candidates = [
        f"{base_prefix}/sitemap.xml",
        f"{base_prefix}/sitemap_index.xml",
        f"{base_prefix}/sitemap.xml.gz",
    ]
    seen_sitemaps: set[str] = set()
    queue = list(sitemap_candidates)
    discovered = 0

    while queue and len(seen_sitemaps) <= SITEMAP_REFERENCE_LIMIT:
        sitemap_url = queue.pop(0)
        if sitemap_url in seen_sitemaps:
            continue
        seen_sitemaps.add(sitemap_url)
        try:
            body = await fetcher.fetch_text_bytes(url=sitemap_url)
        except Exception:
            continue
        urls, nested = parse_sitemap_xml(body)
        for nested_url in nested:
            if nested_url not in seen_sitemaps and len(seen_sitemaps) < SITEMAP_REFERENCE_LIMIT:
                queue.append(nested_url)

        for raw in urls:
            normalized = normalize_candidate_url(raw)
            host = urlparse(normalized).hostname or ""
            if not normalized or not is_host_in_scope(host, allowed_hosts, allow_subdomains):
                continue
            enqueue_url(
                job_id=job_id,
                project_id=project_id,
                raw_url=normalized,
                source="SITEMAP",
                depth=1,
                params_policy=params_policy,
            )
            discovered += 1
            if count_job_urls(job_id=job_id) >= max_urls_total:
                return discovered
    return discovered


def _extract_links(html: str, base_url: str) -> Iterable[str]:
    soup = BeautifulSoup(html, "lxml")
    for anchor in soup.find_all("a", href=True):
        href = (anchor.get("href") or "").strip()
        if not href:
            continue
        lowered = href.lower()
        if lowered.startswith(("mailto:", "tel:", "javascript:")):
            continue
        yield normalize_candidate_url(href, parent_url=base_url)


def _is_retryable(error_code: str | None) -> bool:
    if not error_code:
        return False
    return error_code in RETRYABLE_ERROR_CODES


def _truncate_html(html: str, max_bytes: int) -> tuple[str, bool]:
    payload = html.encode("utf-8", errors="ignore")
    if len(payload) <= max_bytes:
        return html, False
    truncated = payload[:max_bytes].decode("utf-8", errors="ignore")
    return truncated, True


async def _url_worker_loop(
    *,
    worker_id: str,
    job_id: str,
    project_id: str,
    fetcher: CrawlFetcher,
    allowed_hosts: set[str],
    allow_subdomains: bool,
    respect_robots: bool,
    params_policy: dict[str, Any],
    max_depth: int,
    max_urls_total: int,
    sitemap_only: bool,
    crawl_discovery_budget: int,
    concurrency: int,
    runtime: JobRuntime,
    runtime_lock: asyncio.Lock,
    stop_event: asyncio.Event,
) -> None:
    crawl_discovered_local = 0

    while not stop_event.is_set():
        if is_cancel_requested(job_id=job_id):
            return
        if runtime.forced_status:
            return

        doc = claim_next_url(job_id=job_id, worker_id=worker_id)
        if not doc:
            if pending_or_fetching_count(job_id=job_id) == 0:
                return
            await asyncio.sleep(URL_IDLE_SLEEP_SECONDS)
            continue

        url_key = doc["url_key"]
        depth = int(doc.get("depth") or 0)
        host = urlparse(doc["url_normalized"]).hostname or "-"
        logger.debug(
            "Crawl fetch job_id=%s url_key=%s host=%s attempt=%s depth=%s",
            job_id,
            url_key,
            host,
            doc.get("attempts"),
            depth,
        )

        result = await fetcher.fetch_page(
            url=doc["url_normalized"],
            allowed_hosts=allowed_hosts,
            allow_subdomains=allow_subdomains,
            respect_robots=respect_robots,
        )

        if result.state == "SKIPPED":
            mark_skipped(
                job_id=job_id,
                url_key=url_key,
                error_code=result.error_code or "SKIPPED",
                error_detail=result.error_detail or "",
                extra={
                    "http_status": result.status_code,
                    "content_type": result.content_type,
                    "content_length": result.content_length,
                    "url_fetched": result.url_fetched,
                },
            )
            increment_job_stats(job_id=job_id, increments={"skipped": 1, "fetched_ok": 1})
            async with runtime_lock:
                runtime.fetched_total += 1
                runtime.consecutive_fail = 0
            if result.error_code:
                append_error_sample(
                    job_id=job_id,
                    error_item={
                        "url": doc["url"],
                        "url_normalized": doc["url_normalized"],
                        "url_key": doc["url_key"],
                        "state": URL_STATE_SKIPPED,
                        "error_code": result.error_code,
                        "error_detail": result.error_detail,
                        "updated_at": _utc_now(),
                    },
                )
            continue

        if result.state != "FETCHED" or not result.html:
            final_state = mark_retry_or_fail(
                job_id=job_id,
                url_key=url_key,
                attempts=int(doc.get("attempts", 1)),
                error_code=result.error_code or "FETCH_ERROR",
                error_detail=result.error_detail or "",
                retryable=_is_retryable(result.error_code),
            )
            if final_state == URL_STATE_FAILED:
                increment_job_stats(job_id=job_id, increments={"failed": 1})
                append_error_sample(
                    job_id=job_id,
                    error_item={
                        "url": doc["url"],
                        "url_normalized": doc["url_normalized"],
                        "url_key": doc["url_key"],
                        "state": URL_STATE_FAILED,
                        "error_code": result.error_code,
                        "error_detail": result.error_detail,
                        "updated_at": _utc_now(),
                    },
                )

                async with runtime_lock:
                    runtime.fail_total += 1
                    runtime.consecutive_fail += 1
                    if runtime.consecutive_fail >= _consecutive_fail_limit(concurrency):
                        runtime.forced_status = STATUS_FAILED
                        return
            continue

        html_sha = hashlib.sha256(result.html.encode("utf-8", errors="ignore")).hexdigest()
        html_stored, is_truncated = _truncate_html(result.html, max_bytes=300_000)

        page_id = upsert_page_latest(
            project_id=project_id,
            url=doc["url_normalized"],
            html=html_stored,
            source="crawl_job",
            status_code=result.status_code,
            url_requested=doc["url"],
            url_fetched=result.url_fetched,
            content_type=result.content_type,
            content_length=result.content_length,
            html_truncated=is_truncated,
            html_sha256=html_sha,
        )
        transition_url_state(
            job_id=job_id,
            url_key=url_key,
            state=URL_STATE_FETCHED,
            worker_id=worker_id,
            extra={
                "page_id": page_id,
                "http_status": result.status_code,
                "content_type": result.content_type,
                "content_length": result.content_length,
                "url_fetched": result.url_fetched,
            },
            keep_lock=True,
        )
        increment_job_stats(job_id=job_id, increments={"fetched_ok": 1})
        renew_url_lock(job_id=job_id, url_key=url_key, worker_id=worker_id)

        extracted = extract_features(result.html, doc["url_normalized"])
        upsert_features(page_id=page_id, url=doc["url_normalized"], project_id=project_id, extracted=extracted)
        transition_url_state(
            job_id=job_id,
            url_key=url_key,
            state=URL_STATE_EXTRACTED,
            worker_id=worker_id,
            keep_lock=True,
        )
        increment_job_stats(job_id=job_id, increments={"extracted_done": 1})
        renew_url_lock(job_id=job_id, url_key=url_key, worker_id=worker_id)

        audit = run_audit({"page_id": page_id, "url": doc["url_normalized"], **extracted})
        audit_history_id = upsert_audit(audit=audit, project_id=project_id)
        transition_url_state(
            job_id=job_id,
            url_key=url_key,
            state=URL_STATE_AUDITED,
            worker_id=worker_id,
            keep_lock=True,
        )
        increment_job_stats(job_id=job_id, increments={"audits_done": 1})

        action_ids = upsert_action_proposals(
            page_id=page_id,
            url=doc["url_normalized"],
            actions=audit.get("actions", []),
            project_id=project_id,
            source_audit_history_id=audit_history_id,
        )
        transition_url_state(
            job_id=job_id,
            url_key=url_key,
            state=URL_STATE_ACTIONED,
            worker_id=worker_id,
            extra={"locked_by": None, "locked_until": None},
            keep_lock=False,
        )
        increment_job_stats(job_id=job_id, increments={"actions_created": len(action_ids)})

        async with runtime_lock:
            runtime.fetched_total += 1
            runtime.consecutive_fail = 0
            if runtime.fetched_total >= FAIL_RATIO_MIN_FETCHES:
                ratio = runtime.fail_total / runtime.fetched_total
                if ratio >= FAIL_RATIO_FAIL_THRESHOLD:
                    runtime.forced_status = STATUS_FAILED
                    return
                if ratio >= FAIL_RATIO_WARN_THRESHOLD and not runtime.warned_on_fail_ratio:
                    runtime.warned_on_fail_ratio = True
                    logger.warning("Crawl fail ratio high job_id=%s ratio=%.2f", job_id, ratio)

        if sitemap_only:
            continue
        if depth >= max_depth:
            continue
        if count_job_urls(job_id=job_id) >= max_urls_total:
            continue
        if crawl_discovered_local >= crawl_discovery_budget:
            continue

        for discovered in _extract_links(result.html, result.url_fetched):
            if not discovered:
                continue
            host = urlparse(discovered).hostname or ""
            if not is_host_in_scope(host, allowed_hosts, allow_subdomains):
                continue
            enqueue_url(
                job_id=job_id,
                project_id=project_id,
                raw_url=discovered,
                source="CRAWL",
                depth=depth + 1,
                params_policy=params_policy,
            )
            crawl_discovered_local += 1
            if crawl_discovered_local >= crawl_discovery_budget:
                break
            if count_job_urls(job_id=job_id) >= max_urls_total:
                break

    return
