from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from pymongo import ASCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database

from app.services.mongo import get_db
from app.services.utils import validate_object_id
from app.services.url_policy import compute_url_priority, make_url_key, normalize_candidate_url


COLLECTION = "crawl_job_urls"

URL_STATE_PENDING = "PENDING"
URL_STATE_FETCHING = "FETCHING"
URL_STATE_FETCHED = "FETCHED"
URL_STATE_EXTRACTED = "EXTRACTED"
URL_STATE_NLP_ANALYZED = "NLP_ANALYZED"
URL_STATE_GEO_SCORED = "GEO_SCORED"
URL_STATE_GEO_ACTIONED = "GEO_ACTIONED"
URL_STATE_AUDITED = "AUDITED"
URL_STATE_ACTIONED = "ACTIONED"
URL_STATE_FAILED = "FAILED"
URL_STATE_SKIPPED = "SKIPPED"
URL_STATE_PENDING_COLLECTOR = "PENDING_COLLECTOR"
URL_STATE_FETCHING_COLLECTOR = "FETCHING_COLLECTOR"
URL_STATE_LOST_CLAIM = "LOST_CLAIM"

FETCH_ACTIVE_STATES = {URL_STATE_PENDING, URL_STATE_FETCHING}
COLLECTOR_ACTIVE_STATES = {URL_STATE_PENDING_COLLECTOR, URL_STATE_FETCHING_COLLECTOR}

URL_LOCK_SECONDS = 120
URL_MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = (10, 30, 120)

STATE_LABELS = {
    URL_STATE_PENDING: "Waiting",
    URL_STATE_FETCHING: "Loading",
    URL_STATE_FETCHED: "Loaded",
    URL_STATE_EXTRACTED: "Content read",
    URL_STATE_NLP_ANALYZED: "Text analyzed",
    URL_STATE_GEO_SCORED: "Scored",
    URL_STATE_GEO_ACTIONED: "AI fixes checked",
    URL_STATE_AUDITED: "Audited",
    URL_STATE_ACTIONED: "Review complete",
    URL_STATE_FAILED: "Failed",
    URL_STATE_SKIPPED: "Skipped",
    URL_STATE_PENDING_COLLECTOR: "Waiting for protected-page access",
    URL_STATE_FETCHING_COLLECTOR: "Loading protected page",
    URL_STATE_LOST_CLAIM: "Retrying",
}

ERROR_LABELS = {
    "RENDER_BUDGET_EXHAUSTED": (
        "Waiting for browser render capacity",
        "This page needs browser loading, but render capacity was busy. It will be retried when capacity is available.",
    ),
    "JS_RENDER_BUDGET_EXHAUSTED": (
        "Waiting for browser render capacity",
        "This page needs browser loading, but render capacity was busy. It will be retried when capacity is available.",
    ),
    "RENDER_REQUIRED": (
        "Needs browser rendering",
        "This page did not expose enough content in the first HTML response. It needs a browser render before review.",
    ),
    "JS_RENDER_REQUIRED": (
        "Needs browser rendering",
        "This page did not expose enough content in the first HTML response. It needs a browser render before review.",
    ),
    "ROBOTS_DISALLOW": ("Blocked by robots.txt", "The site rules do not allow this page to be crawled."),
    "SITE_PROTECTED": ("Protected by the site", "The site blocked automated loading for this page."),
    "BLOCKED_BY_WAF": ("Protected by the site", "The site security layer blocked automated loading for this page."),
    "FETCH_TIMEOUT": ("Page took too long to load", "The page did not respond before the crawl timeout."),
    "FETCH_ERROR": ("Page could not be loaded", "The crawler could not load this page because of a network error."),
    "NON_HTML_CONTENT": ("Not a web page", "This URL points to a file or asset instead of an HTML page."),
    "BODY_TOO_LARGE": ("Page response was too large", "The page response was larger than the crawler can safely process."),
    "SSRF_BLOCKED": ("URL blocked for safety", "The URL is not safe to fetch from the crawler environment."),
    "OUT_OF_SCOPE_DOMAIN": ("Outside this website", "The URL points outside the website scope selected for this crawl."),
    "REDIRECT_WITHOUT_LOCATION": ("Broken redirect", "The page redirected without giving the next destination."),
    "TOO_MANY_REDIRECTS": ("Too many redirects", "The page redirected too many times before content could be loaded."),
    "NLP_TIMEOUT": ("Text analysis took too long", "The page loaded, but text analysis did not finish in time."),
    "NLP_ERROR": ("Text analysis failed", "The page loaded, but text analysis failed and needs another attempt."),
    "GEO_ERROR": ("AI visibility analysis failed", "The page loaded, but AI visibility analysis failed and needs another attempt."),
    "PROMPT_TEST_TIMEOUT": ("Prompt test took too long", "The prompt test did not finish in time."),
    "PROMPT_TEST_ERROR": ("Prompt test failed", "The prompt test failed before producing a reliable result."),
}


def _col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[COLLECTION]


def _jobs_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database["crawl_jobs"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _public_error_fields(error_code: Any, error_detail: Any = None) -> dict[str, str | None]:
    code = str(error_code or "").strip().upper()
    label, detail = ERROR_LABELS.get(
        code,
        ("Crawl could not finish this page", "The crawler could not complete this page. It may need a retry or manual review."),
    )
    if not code:
        return {"issue_label": None, "issue_detail": None}
    raw_detail = str(error_detail or "").strip()
    if code.startswith("HTTP_"):
        label = "Page returned an HTTP error"
        detail = "The server returned an error status instead of a usable page."
    elif raw_detail.startswith("status="):
        detail = f"{detail} Server detail: {raw_detail.split(';', 1)[0]}."
    return {"issue_label": label, "issue_detail": detail}


def _with_public_status(doc: dict[str, Any]) -> dict[str, Any]:
    state = str(doc.get("state") or "")
    doc["status_label"] = STATE_LABELS.get(state, state.replace("_", " ").title() if state else None)
    doc.update(_public_error_fields(doc.get("error_code"), doc.get("error_detail")))
    return doc


def enqueue_url(
    *,
    job_id: str,
    project_id: str,
    raw_url: str,
    source: str,
    depth: int,
    params_policy: dict[str, Any],
    max_urls_total: int | None = None,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    validate_object_id(job_id, "job_id")
    validate_object_id(project_id, "project_id")
    normalized = normalize_candidate_url(raw_url)
    if not normalized:
        return None

    url_key = make_url_key(
        normalized,
        allow_params=params_policy.get("allow_params", []),
        pagination_max=params_policy.get("pagination_max", 10),
    )
    now = _utc_now()
    priority = compute_url_priority(
        url=normalized,
        depth=depth,
        source=source,
        has_query=("?" in normalized),
    )

    existing = _col(db).find_one({"job_id": job_id, "url_key": url_key}, {"sources": 1})
    had_source = source in (existing.get("sources") or []) if existing else False

    update_result = _col(db).update_one(
        {"job_id": job_id, "url_key": url_key},
        {
            "$setOnInsert": {
                "job_id": job_id,
                "project_id": project_id,
                "url": raw_url,
                "url_normalized": normalized,
                "url_key": url_key,
                "state": URL_STATE_PENDING,
                "depth": depth,
                "priority": priority,
                "attempts": 0,
                "next_retry_at": now,
                "http_status": None,
                "content_type": None,
                "content_length": None,
                "url_fetched": None,
                "error_code": None,
                "error_detail": None,
                "page_id": None,
                "discovered_at": now,
                "locked_by": None,
                "locked_until": None,
            },
            "$set": {"updated_at": now},
            "$addToSet": {"sources": source},
        },
        upsert=True,
    )
    if update_result.upserted_id is not None:
        job_update_filter: dict[str, Any] = {"_id": validate_object_id(job_id, "job_id")}
        if isinstance(max_urls_total, int) and max_urls_total > 0:
            job_update_filter["$expr"] = {"$lt": [{"$ifNull": ["$stats.discovered_total", 0]}, max_urls_total]}

        job_exists = _jobs_col(db).find_one({"_id": validate_object_id(job_id, "job_id")}, {"_id": 1}) is not None
        if job_exists:
            source_counter = "stats.crawl_queued" if source == "CRAWL" else "stats.sitemap_queued" if source == "SITEMAP" else None
            increments = {
                "stats.queued_total": 1,
                "stats.discovered_total": 1,
            }
            if source_counter:
                increments[source_counter] = 1
            update_job_result = _jobs_col(db).update_one(
                job_update_filter,
                {
                    "$inc": increments,
                    "$set": {"updated_at": now},
                },
            )
            if update_job_result.modified_count == 0:
                _col(db).delete_one({"job_id": job_id, "url_key": url_key})
                return None

    doc = _col(db).find_one({"job_id": job_id, "url_key": url_key})
    if doc is None:
        return None
    doc["_meta_source_added"] = not had_source
    doc["_meta_inserted"] = update_result.upserted_id is not None
    doc["id"] = str(doc.pop("_id"))
    return doc


def claim_next_url(
    *,
    job_id: str,
    worker_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any] | None:
    now = _utc_now()
    lock_until = now + timedelta(seconds=URL_LOCK_SECONDS)
    doc = _col(db).find_one_and_update(
        {
            "job_id": job_id,
            "state": URL_STATE_PENDING,
            "next_retry_at": {"$lte": now},
            "$or": [{"locked_until": None}, {"locked_until": {"$lt": now}}],
        },
        {
            "$set": {
                "state": URL_STATE_FETCHING,
                "locked_by": worker_id,
                "locked_until": lock_until,
                "updated_at": now,
            },
            "$inc": {"attempts": 1},
        },
        sort=[("priority", -1), ("updated_at", ASCENDING)],
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def renew_url_lock(
    *,
    job_id: str,
    url_key: str,
    worker_id: str,
    db: Optional[Database] = None,
) -> None:
    now = _utc_now()
    _col(db).update_one(
        {"job_id": job_id, "url_key": url_key, "locked_by": worker_id},
        {"$set": {"locked_until": now + timedelta(seconds=URL_LOCK_SECONDS), "updated_at": now}},
    )


def transition_url_state(
    *,
    job_id: str,
    url_key: str,
    state: str,
    worker_id: str,
    extra: dict[str, Any] | None = None,
    keep_lock: bool = True,
    db: Optional[Database] = None,
) -> bool:
    now = _utc_now()
    payload = {"state": state, "updated_at": now}
    if extra:
        payload |= extra
    if keep_lock:
        payload["locked_until"] = now + timedelta(seconds=URL_LOCK_SECONDS)
        payload["locked_by"] = worker_id
    else:
        payload["locked_until"] = None
        payload["locked_by"] = None
    result = _col(db).update_one(
        {"job_id": job_id, "url_key": url_key, "locked_by": worker_id},
        {"$set": payload},
    )
    return result.modified_count > 0


def mark_retry_or_fail(
    *,
    job_id: str,
    url_key: str,
    attempts: int,
    error_code: str,
    error_detail: str,
    retryable: bool,
    worker_id: str | None = None,
    db: Optional[Database] = None,
) -> str:
    now = _utc_now()
    claim_filter: dict[str, Any] = {"job_id": job_id, "url_key": url_key}
    if worker_id:
        claim_filter["locked_by"] = worker_id
    if retryable and attempts < URL_MAX_ATTEMPTS:
        backoff = RETRY_BACKOFF_SECONDS[min(attempts - 1, len(RETRY_BACKOFF_SECONDS) - 1)]
        result = _col(db).update_one(
            claim_filter,
            {
                "$set": {
                    "state": URL_STATE_PENDING,
                    "next_retry_at": now + timedelta(seconds=backoff),
                    "error_code": error_code,
                    "error_detail": error_detail[:500],
                    "updated_at": now,
                    "locked_by": None,
                    "locked_until": None,
                }
            },
        )
        if worker_id and result.modified_count == 0:
            return URL_STATE_LOST_CLAIM
        return URL_STATE_PENDING

    result = _col(db).update_one(
        claim_filter,
        {
            "$set": {
                "state": URL_STATE_FAILED,
                "error_code": error_code,
                "error_detail": error_detail[:500],
                "updated_at": now,
                "locked_by": None,
                "locked_until": None,
            }
        },
    )
    if worker_id and result.modified_count == 0:
        return URL_STATE_LOST_CLAIM
    return URL_STATE_FAILED


def mark_skipped(
    *,
    job_id: str,
    url_key: str,
    error_code: str,
    error_detail: str = "",
    extra: dict[str, Any] | None = None,
    worker_id: str | None = None,
    db: Optional[Database] = None,
) -> bool:
    now = _utc_now()
    payload: dict[str, Any] = {
        "state": URL_STATE_SKIPPED,
        "error_code": error_code,
        "error_detail": error_detail[:500] if error_detail else None,
        "updated_at": now,
        "locked_by": None,
        "locked_until": None,
    }
    if extra:
        payload |= extra
    claim_filter: dict[str, Any] = {"job_id": job_id, "url_key": url_key}
    if worker_id:
        claim_filter["locked_by"] = worker_id
    result = _col(db).update_one(claim_filter, {"$set": payload})
    return result.modified_count > 0


def pending_or_fetching_count(*, job_id: str, db: Optional[Database] = None) -> int:
    return _col(db).count_documents({"job_id": job_id, "state": {"$in": list(FETCH_ACTIVE_STATES)}})


def count_job_urls(*, job_id: str, db: Optional[Database] = None) -> int:
    return _col(db).count_documents({"job_id": job_id})


def list_job_errors(
    *,
    job_id: str,
    limit: int,
    offset: int,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    cursor = (
        _col(db)
        .find({"job_id": job_id, "state": {"$in": [URL_STATE_FAILED, URL_STATE_SKIPPED]}})
        .sort("updated_at", -1)
        .skip(offset)
        .limit(limit)
    )
    rows: list[dict[str, Any]] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        rows.append(_with_public_status(doc))
    return rows


def list_job_urls(
    *,
    job_id: str,
    limit: int,
    offset: int,
    state: str | None = None,
    source: str | None = None,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"job_id": job_id}
    if state:
        query["state"] = state
    if source:
        if source == "CRAWL_ONLY":
            query["$and"] = [{"sources": "CRAWL"}, {"sources": {"$ne": "SITEMAP"}}]
        elif source == "SITEMAP_ONLY":
            query["$and"] = [{"sources": "SITEMAP"}, {"sources": {"$ne": "CRAWL"}}]
        elif source == "BOTH":
            query["sources"] = {"$all": ["SITEMAP", "CRAWL"]}
        else:
            query["sources"] = source
    cursor = _col(db).find(query).sort("updated_at", -1).skip(offset).limit(limit)
    rows: list[dict[str, Any]] = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        rows.append(_with_public_status(doc))
    return rows


def compute_coverage_stats(*, job_id: str, db: Optional[Database] = None) -> dict[str, int | float]:
    col = _col(db)
    crawl_discovered = col.count_documents({"job_id": job_id, "sources": "CRAWL"})
    sitemap_queued = col.count_documents({"job_id": job_id, "sources": "SITEMAP"})
    crawl_queued = crawl_discovered
    sitemap_audited = col.count_documents({"job_id": job_id, "sources": "SITEMAP", "state": URL_STATE_ACTIONED})
    crawl_audited = col.count_documents({"job_id": job_id, "sources": "CRAWL", "state": URL_STATE_ACTIONED})
    both_sources_audited = col.count_documents(
        {"job_id": job_id, "sources": {"$all": ["SITEMAP", "CRAWL"]}, "state": URL_STATE_ACTIONED}
    )
    missing_from_sitemap = col.count_documents(
        {
            "job_id": job_id,
            "$and": [{"sources": "CRAWL"}, {"sources": {"$ne": "SITEMAP"}}],
        }
    )
    not_crawlable_from_sitemap = col.count_documents(
        {
            "job_id": job_id,
            "sources": "SITEMAP",
            "state": {"$in": [URL_STATE_FAILED, URL_STATE_SKIPPED]},
        }
    )
    total = col.count_documents({"job_id": job_id})
    skipped = col.count_documents({"job_id": job_id, "state": URL_STATE_SKIPPED})
    pending_collector = col.count_documents({"job_id": job_id, "state": URL_STATE_PENDING_COLLECTOR})
    noise_ratio = float(skipped / total) if total else 0.0
    return {
        "crawl_discovered_count": crawl_discovered,
        "sitemap_queued": sitemap_queued,
        "crawl_queued": crawl_queued,
        "sitemap_audited": sitemap_audited,
        "crawl_audited": crawl_audited,
        "both_sources_audited": both_sources_audited,
        "missing_from_sitemap_count": missing_from_sitemap,
        "not_crawlable_from_sitemap_count": not_crawlable_from_sitemap,
        "noise_ratio": noise_ratio,
        "pending_collector_count": pending_collector,
    }


def transition_to_pending_collector(
    *,
    job_id: str,
    error_code: str = "SITE_PROTECTED",
    db: Optional[Database] = None,
) -> int:
    """Move all SITE_PROTECTED failures for a job to PENDING_COLLECTOR state."""
    now = _utc_now()
    result = _col(db).update_many(
        {
            "job_id": job_id,
            "state": URL_STATE_FAILED,
            "error_code": error_code,
        },
        {
            "$set": {
                "state": URL_STATE_PENDING_COLLECTOR,
                "locked_by": None,
                "locked_until": None,
                "updated_at": now,
            },
        },
    )
    return result.modified_count
