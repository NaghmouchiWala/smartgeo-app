from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import socket
import time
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
    URL_STATE_GEO_ACTIONED,
    URL_STATE_GEO_SCORED,
    URL_STATE_NLP_ANALYZED,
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
    transition_to_pending_collector,
    transition_url_state,
)
from app.services.embedding_service import compute_embedding, embedding_model_name, fallback_embedding
from app.services.extractors.html_seo import extract_features
from app.services.features import upsert_features
from app.services.geo_analyzer import compute_geo_signals
from app.services.geo_action_generator import generate_geo_actions, get_faq_action_candidate
from app.services.geo_llm_actions import generate_faq_schema_recommendation
from app.services.geo_store import (
    append_geo_signals_history,
    append_nlp_signals_history,
    upsert_geo_signals_latest,
    upsert_nlp_signals_latest,
)
from app.services.nlp_analyzer import extract_nlp_signals
from app.services.pages import upsert_page_latest
from app.services.prompt_tester import MAX_PROMPT_TEST_PAGES, run_prompt_tests
from app.services.projects import get_project
from app.services.url_policy import build_allowed_hosts, is_host_in_scope, normalize_candidate_url, normalize_seed_url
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


def _prompt_test_timeout_seconds() -> float:
    raw = os.getenv("CRAWL_PROMPT_TEST_TIMEOUT_SECONDS", "20").strip()
    try:
        value = float(raw)
    except ValueError:
        logger.warning("Invalid CRAWL_PROMPT_TEST_TIMEOUT_SECONDS=%r, using default 20s", raw)
        return 20.0
    return max(5.0, value)


PROMPT_TEST_TIMEOUT_SECONDS = _prompt_test_timeout_seconds()


def _faq_generation_timeout_seconds() -> float:
    raw = os.getenv("CRAWL_FAQ_GENERATION_TIMEOUT_SECONDS", "30").strip()
    try:
        value = float(raw)
    except ValueError:
        logger.warning("Invalid CRAWL_FAQ_GENERATION_TIMEOUT_SECONDS=%r, using default 30s", raw)
        return 30.0
    return max(5.0, value)


FAQ_GENERATION_TIMEOUT_SECONDS = _faq_generation_timeout_seconds()
MAX_FAQ_LLM_ACTIONS_PER_CRAWL = 10


def _prompt_test_timeout_fail_limit() -> int:
    raw = os.getenv("CRAWL_PROMPT_TEST_TIMEOUT_FAIL_LIMIT", "3").strip()
    try:
        value = int(raw)
    except ValueError:
        logger.warning("Invalid CRAWL_PROMPT_TEST_TIMEOUT_FAIL_LIMIT=%r, using default 3", raw)
        return 3
    return max(1, value)


PROMPT_TEST_TIMEOUT_FAIL_LIMIT = _prompt_test_timeout_fail_limit()


def _nlp_stage_timeout_seconds() -> float:
    raw = os.getenv("CRAWL_NLP_STAGE_TIMEOUT_SECONDS", "45").strip()
    try:
        value = float(raw)
    except ValueError:
        logger.warning("Invalid CRAWL_NLP_STAGE_TIMEOUT_SECONDS=%r, using default 45s", raw)
        return 45.0
    return max(10.0, value)


NLP_STAGE_TIMEOUT_SECONDS = _nlp_stage_timeout_seconds()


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
    forced_reason: str | None = None
    prompt_tested: int = 0  # reserved prompt-test slots for current crawl job
    prompt_test_timeout_count: int = 0
    prompt_test_disabled: bool = False
    faq_generated: int = 0  # reserved FAQ LLM generation slots for current crawl job


def _is_quick_scan(config: dict[str, Any]) -> bool:
    max_urls_total = int(config.get("max_urls_total", 500) or 500)
    max_depth = int(config.get("max_depth", 3) or 3)
    return max_urls_total <= 50 and max_depth <= 2


def _log_stage_duration(*, stage: str, job_id: str, url_key: str, started_at: float) -> None:
    logger.info(
        "Crawl stage complete job_id=%s url_key=%s stage=%s duration=%.2fs",
        job_id,
        url_key,
        stage,
        time.perf_counter() - started_at,
    )


def _empty_nlp_signals() -> dict[str, Any]:
    return {
        "entities": [],
        "entity_type_counts": {},
        "topics": [],
        "intent": "other",
        "word_count": 0,
        "sentence_count": 0,
        "avg_sentence_length": 0.0,
        "language": "unknown",
        "clean_text_excerpt": "",
    }


def _empty_geo_signals() -> dict[str, Any]:
    return {
        "answer_first_score": 0.0,
        "citation_readiness_score": 0.0,
        "entity_coverage_score": 0.0,
        "freshness_score": 0.0,
        "structure_score": 0.0,
        "geo_total_score": 0,
    }


def _skipped_prompt_test(*, reason: str) -> dict[str, Any]:
    return {
        "prompts_tested": 0,
        "presence_score": 0.0,
        "facts_reused_score": 0.0,
        "attribution_score": 0.0,
        "geo_visibility_score": 0.0,
        "results": [],
        "mock": True,
        "skipped": True,
        "skip_reason": reason,
    }


def _format_failure_reason(reason: str | None, *, fallback: str) -> str:
    cleaned = (reason or "").strip()
    return (cleaned or fallback)[:500]


async def _claim_prompt_test_slot(*, runtime: JobRuntime, runtime_lock: asyncio.Lock) -> bool:
    async with runtime_lock:
        if runtime.prompt_test_disabled:
            return False
        if MAX_PROMPT_TEST_PAGES > 0 and runtime.prompt_tested >= MAX_PROMPT_TEST_PAGES:
            return False
        runtime.prompt_tested += 1
        return True


async def _record_prompt_test_success(*, runtime: JobRuntime, runtime_lock: asyncio.Lock) -> None:
    async with runtime_lock:
        runtime.prompt_test_timeout_count = 0


async def _record_prompt_test_timeout(*, runtime: JobRuntime, runtime_lock: asyncio.Lock) -> bool:
    async with runtime_lock:
        runtime.prompt_test_timeout_count += 1
        if runtime.prompt_test_timeout_count >= PROMPT_TEST_TIMEOUT_FAIL_LIMIT:
            runtime.prompt_test_disabled = True
            return True
        return False


async def _claim_faq_generation_slot(*, runtime: JobRuntime, runtime_lock: asyncio.Lock) -> bool:
    async with runtime_lock:
        if MAX_FAQ_LLM_ACTIONS_PER_CRAWL > 0 and runtime.faq_generated >= MAX_FAQ_LLM_ACTIONS_PER_CRAWL:
            return False
        runtime.faq_generated += 1
        return True


def _topic_names(topics: Any) -> list[str]:
    names: list[str] = []
    for item in topics or []:
        if isinstance(item, dict):
            topic = str(item.get("topic") or "").strip()
        else:
            topic = str(item or "").strip()
        if topic:
            names.append(topic)
    return names


def _entity_names(entities: Any) -> list[str]:
    names: list[str] = []
    for item in entities or []:
        if isinstance(item, dict):
            entity = str(item.get("text") or "").strip()
        else:
            entity = str(item or "").strip()
        if entity:
            names.append(entity)
    return names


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
            finalize_job(
                job_id=job_id,
                status=STATUS_FAILED,
                failure_reason=_format_failure_reason(str(exc), fallback="Unhandled crawl worker exception"),
            )


async def _process_job(*, worker_id: str, job: dict[str, Any], stop_event: asyncio.Event) -> None:
    job_id = job["id"]
    project_id = job["project_id"]
    config = job.get("config", {})

    project = get_project(project_id)
    if not project:
        finalize_job(
            job_id=job_id,
            status=STATUS_FAILED,
            failure_reason="Project not found or inaccessible for this crawl job",
        )
        return

    base_url = project["base_url"]
    seed_url = normalize_seed_url(str(config.get("seed_url") or base_url)) or normalize_seed_url(base_url) or base_url
    base_host = (urlparse(base_url).hostname or "").lower().strip(".")
    allowed_hosts = build_allowed_hosts(seed_url)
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
    quick_scan = _is_quick_scan(config)
    source_scan_kind = "quick" if quick_scan else "deep"
    crawl_discovery_budget = max(1, int(max_urls_total * discovery_ratio))
    mobile = bool(config.get("mobile", False))

    runtime = JobRuntime()
    runtime_lock = asyncio.Lock()

    fetcher = CrawlFetcher(mobile=mobile)
    heartbeat_task = asyncio.create_task(_heartbeat_job_loop(job_id=job_id, worker_id=worker_id, stop_event=stop_event))

    try:
        enqueue_url(
            job_id=job_id,
            project_id=project_id,
            raw_url=seed_url,
            source="CRAWL",
            depth=0,
            params_policy=params_policy,
            max_urls_total=max_urls_total,
        )

        discovered_sitemap = await _discover_from_sitemaps(
            fetcher=fetcher,
            job_id=job_id,
            project_id=project_id,
            base_url=seed_url,
            params_policy=params_policy,
            allowed_hosts=allowed_hosts,
            allow_subdomains=allow_subdomains,
            max_urls_total=max_urls_total,
        )
        if discovered_sitemap > 0:
            increment_job_stats(job_id=job_id, increments={"sitemap_discovered": discovered_sitemap})
        elif not sitemap_only:
            crawl_discovery_budget = max_urls_total

        if is_cancel_requested(job_id=job_id):
            finalize_job(job_id=job_id, status=STATUS_CANCELLED)
            return

        workers = [
            asyncio.create_task(
                _url_worker_loop(
                    worker_id=f"{worker_id}-c{i}",
                    job_id=job_id,
                    project_id=project_id,
                    project_config=project.get("recommendation_config"),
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
                    base_host=base_host,
                    quick_scan=quick_scan,
                    source_scan_kind=source_scan_kind,
                )
            )
            for i in range(concurrency)
        ]
        await asyncio.gather(*workers)

        if runtime.forced_status:
            failure_reason = runtime.forced_reason if runtime.forced_status == STATUS_FAILED else None
            finalize_job(job_id=job_id, status=runtime.forced_status, failure_reason=failure_reason)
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

        # ── Collector fallback: move SITE_PROTECTED failures → PENDING_COLLECTOR ──
        collector_count = transition_to_pending_collector(job_id=job_id)
        if collector_count > 0:
            logger.info(
                "job=%s transitioned %d SITE_PROTECTED URLs to PENDING_COLLECTOR",
                job_id, collector_count,
            )
            set_job_stats(
                job_id=job_id,
                values={
                    "needs_collector": True,
                    "pending_collector_count": collector_count,
                },
            )

        finalize_job(job_id=job_id, status=STATUS_DONE)
        _backfill_action_job_completion(
            job_id=job_id,
            project_id=project_id,
            finished_at=_utc_now(),
        )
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
                max_urls_total=max_urls_total,
            )
            if count_job_urls(job_id=job_id) >= max_urls_total:
                return discovered
            discovered += 1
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
    project_config: dict[str, Any] | None = None,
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
    base_host: str,
    quick_scan: bool = False,
    source_scan_kind: str = "deep",
) -> None:
    crawl_discovered_local = 0
    recommendation_config = project_config or {}
    enabled_action_types = {
        str(value).strip()
        for value in recommendation_config.get("enabled_action_types") or []
        if str(value).strip()
    }
    disabled_action_types = {
        str(value).strip()
        for value in recommendation_config.get("disabled_action_types") or []
        if str(value).strip()
    }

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

        if is_cancel_requested(job_id=job_id):
            return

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
                        runtime.forced_reason = (
                            f"Too many consecutive URL failures ({runtime.consecutive_fail})"
                        )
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
        increment_job_stats(job_id=job_id, increments={"fetched_ok": 1, "pages_loaded": 1})
        renew_url_lock(job_id=job_id, url_key=url_key, worker_id=worker_id)

        if is_cancel_requested(job_id=job_id):
            return

        extracted = await asyncio.to_thread(extract_features, result.html, doc["url_normalized"])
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

        if is_cancel_requested(job_id=job_id):
            return

        if quick_scan:
            logger.info("Quick scan skipping NLP/GEO pipeline job_id=%s url_key=%s", job_id, url_key)
            nlp_signals = _empty_nlp_signals()
            clean_text = ""
            nlp_latest = upsert_nlp_signals_latest(
                project_id=project_id,
                page_id=page_id,
                url=doc["url_normalized"],
                nlp_signals=nlp_signals,
                embedding=[],
                embedding_model="skipped_quick_scan",
                content_hash=html_sha,
            )
            append_nlp_signals_history(latest_doc=nlp_latest)
        else:
            try:
                nlp_started_at = time.perf_counter()
                nlp_signals = await asyncio.wait_for(
                    asyncio.to_thread(
                        extract_nlp_signals,
                        result.html,
                        doc["url_normalized"],
                        features=extracted,
                    ),
                    timeout=NLP_STAGE_TIMEOUT_SECONDS,
                )
                _log_stage_duration(stage="nlp_extract", job_id=job_id, url_key=url_key, started_at=nlp_started_at)

                clean_text = str(nlp_signals.pop("clean_text", "") or "")
                embedding_started_at = time.perf_counter()
                embedding_model = embedding_model_name()
                try:
                    embedding = await asyncio.wait_for(
                        asyncio.to_thread(compute_embedding, clean_text),
                        timeout=NLP_STAGE_TIMEOUT_SECONDS,
                    )
                    _log_stage_duration(
                        stage="embedding",
                        job_id=job_id,
                        url_key=url_key,
                        started_at=embedding_started_at,
                    )
                except asyncio.TimeoutError:
                    logger.warning(
                        "Embedding timeout fail-open job_id=%s url_key=%s timeout=%.1fs",
                        job_id,
                        url_key,
                        NLP_STAGE_TIMEOUT_SECONDS,
                    )
                    embedding = fallback_embedding(clean_text)
                    embedding_model = "fallback-hash-timeout"
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "Embedding fail-open job_id=%s url_key=%s error=%r",
                        job_id,
                        url_key,
                        exc,
                    )
                    embedding = fallback_embedding(clean_text)
                    embedding_model = "fallback-hash-error"

                nlp_latest = upsert_nlp_signals_latest(
                    project_id=project_id,
                    page_id=page_id,
                    url=doc["url_normalized"],
                    nlp_signals=nlp_signals,
                    embedding=embedding,
                    embedding_model=embedding_model,
                    content_hash=html_sha,
                )
                append_nlp_signals_history(latest_doc=nlp_latest)
            except asyncio.TimeoutError:
                final_state = mark_retry_or_fail(
                    job_id=job_id,
                    url_key=url_key,
                    attempts=int(doc.get("attempts", 1)),
                    error_code="NLP_TIMEOUT",
                    error_detail=f"NLP stage timed out after {NLP_STAGE_TIMEOUT_SECONDS:.1f}s",
                    retryable=False,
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
                            "error_code": "NLP_TIMEOUT",
                            "error_detail": f"NLP stage timed out after {NLP_STAGE_TIMEOUT_SECONDS:.1f}s",
                            "updated_at": _utc_now(),
                        },
                    )
                    async with runtime_lock:
                        runtime.fail_total += 1
                        runtime.consecutive_fail += 1
                        if runtime.consecutive_fail >= _consecutive_fail_limit(concurrency):
                            runtime.forced_status = STATUS_FAILED
                            runtime.forced_reason = (
                                f"Too many consecutive URL failures ({runtime.consecutive_fail})"
                            )
                            return
                continue
            except Exception as exc:  # noqa: BLE001
                final_state = mark_retry_or_fail(
                    job_id=job_id,
                    url_key=url_key,
                    attempts=int(doc.get("attempts", 1)),
                    error_code="NLP_ERROR",
                    error_detail=str(exc),
                    retryable=True,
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
                            "error_code": "NLP_ERROR",
                            "error_detail": str(exc)[:500],
                            "updated_at": _utc_now(),
                        },
                    )
                    async with runtime_lock:
                        runtime.fail_total += 1
                        runtime.consecutive_fail += 1
                        if runtime.consecutive_fail >= _consecutive_fail_limit(concurrency):
                            runtime.forced_status = STATUS_FAILED
                            runtime.forced_reason = (
                                f"Too many consecutive URL failures ({runtime.consecutive_fail})"
                            )
                            return
                continue

        transition_url_state(
            job_id=job_id,
            url_key=url_key,
            state=URL_STATE_NLP_ANALYZED,
            worker_id=worker_id,
            keep_lock=True,
        )
        renew_url_lock(job_id=job_id, url_key=url_key, worker_id=worker_id)

        if is_cancel_requested(job_id=job_id):
            return

        prompt_test: dict[str, Any]
        should_run_prompt_test = False if quick_scan else await _claim_prompt_test_slot(runtime=runtime, runtime_lock=runtime_lock)
        if is_cancel_requested(job_id=job_id):
            return
        if quick_scan:
            prompt_test = _skipped_prompt_test(reason="QUICK_SCAN")
        elif not should_run_prompt_test:
            prompt_test = _skipped_prompt_test(
                reason="PROMPT_TEST_DISABLED"
                if runtime.prompt_test_disabled
                else "PROMPT_TEST_LIMIT"
            )
        else:
            try:
                prompt_test_started_at = time.perf_counter()
                prompt_test = await asyncio.wait_for(
                    run_prompt_tests(
                        page_text=clean_text,
                        page_url=doc["url_normalized"],
                        intent=str(nlp_signals.get("intent", "other")),
                        topics=list(nlp_signals.get("topics", [])),
                    ),
                    timeout=PROMPT_TEST_TIMEOUT_SECONDS,
                )
                _log_stage_duration(
                    stage="prompt_test",
                    job_id=job_id,
                    url_key=url_key,
                    started_at=prompt_test_started_at,
                )
                await _record_prompt_test_success(runtime=runtime, runtime_lock=runtime_lock)
            except asyncio.TimeoutError:
                disabled_after_timeout = await _record_prompt_test_timeout(runtime=runtime, runtime_lock=runtime_lock)
                logger.warning(
                    "Prompt test timeout job_id=%s url_key=%s timeout=%.1fs",
                    job_id,
                    url_key,
                    PROMPT_TEST_TIMEOUT_SECONDS,
                )
                if disabled_after_timeout:
                    logger.warning(
                        "Prompt tests disabled for remaining crawl job after repeated timeouts job_id=%s timeout_fail_limit=%s",
                        job_id,
                        PROMPT_TEST_TIMEOUT_FAIL_LIMIT,
                    )
                prompt_test = {
                    "prompts_tested": 0,
                    "presence_score": 0.0,
                    "facts_reused_score": 0.0,
                    "attribution_score": 0.0,
                    "geo_visibility_score": 0.0,
                    "results": [],
                    "mock": True,
                    "skipped": True,
                    "skip_reason": "PROMPT_TEST_TIMEOUT",
                    "error_code": "PROMPT_TEST_TIMEOUT",
                    "error_detail": f"Prompt test timed out after {PROMPT_TEST_TIMEOUT_SECONDS:.1f}s",
                }
            except Exception as exc:  # noqa: BLE001
                logger.warning("Prompt test fail-open job_id=%s url_key=%s error=%r", job_id, url_key, exc)
                prompt_test = {
                    "prompts_tested": 0,
                    "presence_score": 0.0,
                    "facts_reused_score": 0.0,
                    "attribution_score": 0.0,
                    "geo_visibility_score": 0.0,
                    "results": [],
                    "mock": True,
                    "error_code": "PROMPT_TEST_ERROR",
                    "error_detail": str(exc)[:300],
                }

        if is_cancel_requested(job_id=job_id):
            return

        try:
            if quick_scan:
                geo_signals = _empty_geo_signals()
            else:
                geo_started_at = time.perf_counter()
                geo_signals = await asyncio.to_thread(
                    compute_geo_signals,
                    result.html,
                    nlp_signals,
                    extracted,
                    base_host=base_host,
                    allow_subdomains=allow_subdomains,
                )
                _log_stage_duration(stage="geo_score", job_id=job_id, url_key=url_key, started_at=geo_started_at)

            geo_latest = upsert_geo_signals_latest(
                project_id=project_id,
                page_id=page_id,
                url=doc["url_normalized"],
                geo_signals=geo_signals,
                prompt_test=prompt_test,
                content_hash=html_sha,
            )
            append_geo_signals_history(latest_doc=geo_latest)
        except Exception as exc:  # noqa: BLE001
            if quick_scan:
                logger.warning("Quick scan GEO fail-open job_id=%s url_key=%s error=%r", job_id, url_key, exc)
                geo_signals = _empty_geo_signals()
                geo_latest = upsert_geo_signals_latest(
                    project_id=project_id,
                    page_id=page_id,
                    url=doc["url_normalized"],
                    geo_signals=geo_signals,
                    prompt_test=prompt_test,
                    content_hash=html_sha,
                )
                append_geo_signals_history(latest_doc=geo_latest)
            else:
                final_state = mark_retry_or_fail(
                    job_id=job_id,
                    url_key=url_key,
                    attempts=int(doc.get("attempts", 1)),
                    error_code="GEO_ERROR",
                    error_detail=str(exc),
                    retryable=True,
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
                            "error_code": "GEO_ERROR",
                            "error_detail": str(exc)[:500],
                            "updated_at": _utc_now(),
                        },
                    )
                    async with runtime_lock:
                        runtime.fail_total += 1
                        runtime.consecutive_fail += 1
                        if runtime.consecutive_fail >= _consecutive_fail_limit(concurrency):
                            runtime.forced_status = STATUS_FAILED
                            runtime.forced_reason = (
                                f"Too many consecutive URL failures ({runtime.consecutive_fail})"
                            )
                            return
                continue

        if is_cancel_requested(job_id=job_id):
            return

        transition_url_state(
            job_id=job_id,
            url_key=url_key,
            state=URL_STATE_GEO_SCORED,
            worker_id=worker_id,
            keep_lock=True,
        )
        renew_url_lock(job_id=job_id, url_key=url_key, worker_id=worker_id)

        if is_cancel_requested(job_id=job_id):
            return

        geo_action_ids: list[str] = []
        if not quick_scan:
            try:
                faq_candidate = get_faq_action_candidate(
                    geo_signals=geo_signals,
                    features=extracted,
                    nlp_signals=nlp_signals,
                    clean_text=clean_text,
                    page_url=doc["url_normalized"],
                    project_config=recommendation_config,
                )
                if faq_candidate:
                    if enabled_action_types and "ADD_FAQ_SCHEMA" not in enabled_action_types:
                        faq_candidate = None
                    if "ADD_FAQ_SCHEMA" in disabled_action_types:
                        faq_candidate = None
                geo_actions_started_at = time.perf_counter()
                geo_actions = await asyncio.to_thread(
                    generate_geo_actions,
                    geo_signals=geo_signals,
                    features=extracted,
                    nlp_signals=nlp_signals,
                    clean_text=clean_text,
                    page_url=doc["url_normalized"],
                    project_config=recommendation_config,
                )
                _log_stage_duration(
                    stage="geo_actions",
                    job_id=job_id,
                    url_key=url_key,
                    started_at=geo_actions_started_at,
                )
                if faq_candidate and await _claim_faq_generation_slot(runtime=runtime, runtime_lock=runtime_lock):
                    try:
                        faq_recommendation = await asyncio.wait_for(
                            generate_faq_schema_recommendation(
                                title=str(extracted.get("title") or ""),
                                h1=str(extracted.get("h1") or ""),
                                html_lang=str(extracted.get("html_lang") or nlp_signals.get("language") or ""),
                                intent=str(nlp_signals.get("intent") or "other"),
                                topics=_topic_names(nlp_signals.get("topics")),
                                entities=_entity_names(nlp_signals.get("entities")),
                                clean_text_excerpt=str(nlp_signals.get("clean_text_excerpt") or ""),
                                page_url=doc["url_normalized"],
                            ),
                            timeout=FAQ_GENERATION_TIMEOUT_SECONDS,
                        )
                        if faq_recommendation:
                            geo_actions.append(
                                {
                                    **faq_candidate,
                                    "payload": faq_recommendation["payload"],
                                    "debug_context": {
                                        **(faq_candidate.get("debug_context") or {}),
                                        **(faq_recommendation.get("debug_context") or {}),
                                        "answer_first_score": float(geo_signals.get("answer_first_score") or 0.0),
                                    },
                                }
                            )
                    except asyncio.TimeoutError:
                        logger.warning(
                            "FAQ schema generation timed out job_id=%s url_key=%s timeout=%.1fs",
                            job_id,
                            url_key,
                            FAQ_GENERATION_TIMEOUT_SECONDS,
                        )
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "FAQ schema generation fail-open job_id=%s url_key=%s error=%r",
                            job_id,
                            url_key,
                            exc,
                        )
                if geo_actions:
                    geo_action_ids = upsert_action_proposals(
                        page_id=page_id,
                        url=doc["url_normalized"],
                        actions=geo_actions,
                        project_id=project_id,
                        source_audit_history_id=None,
                        source_job_id=job_id,
                        source_scan_kind=source_scan_kind,
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "GEO action generation fail-open job_id=%s url_key=%s error=%r",
                    job_id,
                    url_key,
                    exc,
                )
                geo_action_ids = []

        transition_url_state(
            job_id=job_id,
            url_key=url_key,
            state=URL_STATE_GEO_ACTIONED,
            worker_id=worker_id,
            keep_lock=True,
        )
        renew_url_lock(job_id=job_id, url_key=url_key, worker_id=worker_id)

        if is_cancel_requested(job_id=job_id):
            return

        audit_started_at = time.perf_counter()
        audit = await asyncio.to_thread(
            run_audit,
            {"page_id": page_id, "url": doc["url_normalized"], **extracted},
            nlp_signals=nlp_signals,
            project_config=recommendation_config,
        )
        _log_stage_duration(stage="audit", job_id=job_id, url_key=url_key, started_at=audit_started_at)
        audit_history_id = upsert_audit(audit=audit, project_id=project_id)
        transition_url_state(
            job_id=job_id,
            url_key=url_key,
            state=URL_STATE_AUDITED,
            worker_id=worker_id,
            keep_lock=True,
        )
        increment_job_stats(job_id=job_id, increments={"audits_done": 1})

        audit_action_ids = upsert_action_proposals(
            page_id=page_id,
            url=doc["url_normalized"],
            actions=audit.get("actions", []),
            project_id=project_id,
            source_audit_history_id=audit_history_id,
            source_job_id=job_id,
            source_scan_kind=source_scan_kind,
        )
        action_ids = list({*geo_action_ids, *audit_action_ids})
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
                    runtime.forced_reason = (
                        f"Failure ratio too high ({ratio:.0%}) after {runtime.fetched_total} fetched pages"
                    )
                    return
                if ratio >= FAIL_RATIO_WARN_THRESHOLD and not runtime.warned_on_fail_ratio:
                    runtime.warned_on_fail_ratio = True
                    logger.warning("Crawl fail ratio high job_id=%s ratio=%.2f", job_id, ratio)

        if sitemap_only:
            continue
        if depth >= max_depth:
            continue
        if crawl_discovered_local >= crawl_discovery_budget:
            continue

        for discovered in _extract_links(result.html, result.url_fetched):
            if is_cancel_requested(job_id=job_id):
                return
            if not discovered:
                continue
            host = urlparse(discovered).hostname or ""
            if not is_host_in_scope(host, allowed_hosts, allow_subdomains):
                continue
            queued = enqueue_url(
                job_id=job_id,
                project_id=project_id,
                raw_url=discovered,
                source="CRAWL",
                depth=depth + 1,
                params_policy=params_policy,
                max_urls_total=max_urls_total,
            )
            if queued is None:
                break
            crawl_discovered_local += 1
            if crawl_discovered_local >= crawl_discovery_budget:
                break

    return


def _backfill_action_job_completion(*, job_id: str, project_id: str, finished_at: datetime) -> None:
    try:
        from app.services.mongo import get_db

        get_db()["actions"].update_many(
            {
                "project_id": project_id,
                "source_job_id": job_id,
            },
            {"$set": {"source_job_completed_at": finished_at}},
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Failed to backfill action job completion job_id=%s project_id=%s error=%r",
            job_id,
            project_id,
            exc,
        )
