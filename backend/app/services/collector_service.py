"""
Collector Service — handles the server-side protocol for external collectors
(Chrome Extension, Docker, CLI) that fetch HTML from the client side.

Collectors authenticate with a scoped JWT token (collector token) that grants
limited access: pull tasks + push HTML.  All analysis (feature extraction,
NLP, GEO, audit, actions) stays server-side.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import jwt
from jwt import InvalidTokenError as JWTError
from pymongo.collection import Collection
from pymongo.database import Database

from app.services.audit_engine import run_audit
from app.services.audits import upsert_audit
from app.services.actions import upsert_action_proposals
from app.services.auth import SECRET_KEY, ALGORITHM
from app.services.crawl_circuit_breaker import get_crawl_circuit_breaker
from app.services.embedding_service import compute_embedding, embedding_model_name
from app.services.extractors.html_seo import extract_features
from app.services.features import upsert_features
from app.services.geo_analyzer import compute_geo_signals
from app.services.geo_store import (
    append_geo_signals_history,
    append_nlp_signals_history,
    upsert_geo_signals_latest,
    upsert_nlp_signals_latest,
)
from app.services.mongo import get_db
from app.services.nlp_analyzer import extract_nlp_signals
from app.services.pages import upsert_page_latest
from app.services.projects import get_project
from app.services.url_policy import build_allowed_hosts
from app.services.utils import get_logger, validate_object_id


logger = get_logger(__name__)


def _run_async_reset(breaker, host: str) -> None:
    """Run the async circuit breaker reset from sync context (thread-safe)."""
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(breaker.reset(host))
    except RuntimeError:
        # No running event loop — spin up a short-lived one in a daemon thread
        def _reset():
            asyncio.run(breaker.reset(host))
        threading.Thread(target=_reset, daemon=True).start()

COLLECTOR_TOKEN_EXPIRE_HOURS = int(os.getenv("COLLECTOR_TOKEN_EXPIRE_HOURS", "72"))
COLLECTOR_SCOPE = "collector"
COLLECTOR_TASK_LIMIT = int(os.getenv("COLLECTOR_TASK_LIMIT", "20"))
# Rate limit: max ingestions per collector per minute
COLLECTOR_RATE_LIMIT_PER_MINUTE = int(os.getenv("COLLECTOR_RATE_LIMIT_PER_MINUTE", "30"))

COLLECTION = "collector_sessions"


# ---------------------------------------------------------------------------
# In-memory rate limiter (per collector_id)
# ---------------------------------------------------------------------------

class _CollectorRateLimiter:
    """Sliding-window rate limiter tracking ingestions per collector.

    Thread-safe via a lock.  Uses a dict of timestamps per collector_id.
    Entries older than the window are pruned automatically.
    """

    def __init__(self, max_per_minute: int = COLLECTOR_RATE_LIMIT_PER_MINUTE) -> None:
        self._max = max_per_minute
        self._window = 60.0  # seconds
        self._lock = threading.Lock()
        # collector_id -> list of timestamps (monotonic)
        self._buckets: dict[str, list[float]] = {}

    def check_and_record(self, collector_id: str) -> bool:
        """Return ``True`` if the request is allowed, ``False`` if rate-limited."""
        import time as _time
        now = _time.monotonic()
        cutoff = now - self._window
        with self._lock:
            bucket = self._buckets.get(collector_id, [])
            # Prune old entries
            bucket = [t for t in bucket if t > cutoff]
            if len(bucket) >= self._max:
                self._buckets[collector_id] = bucket
                return False
            bucket.append(now)
            self._buckets[collector_id] = bucket
            return True


_rate_limiter = _CollectorRateLimiter()


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def _col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[COLLECTION]


def _urls_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database["crawl_job_urls"]


def _jobs_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database["crawl_jobs"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Collector token management
# ---------------------------------------------------------------------------

def create_collector_token(*, project_id: str, user_id: str) -> dict[str, Any]:
    """Generate a scoped JWT for external collectors."""
    validate_object_id(project_id, "project_id")
    validate_object_id(user_id, "user_id")

    now = _utc_now()
    expires = now + timedelta(hours=COLLECTOR_TOKEN_EXPIRE_HOURS)

    payload = {
        "sub": user_id,
        "project_id": project_id,
        "scope": COLLECTOR_SCOPE,
        "exp": int(expires.timestamp()),
        "iat": int(now.timestamp()),
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

    # Persist session for heartbeat tracking
    session = {
        "project_id": project_id,
        "user_id": user_id,
        "token_issued_at": now,
        "token_expires_at": expires,
        "last_heartbeat": now,
        "pages_submitted": 0,
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }
    result = _col().insert_one(session)

    return {
        "token": token,
        "session_id": str(result.inserted_id),
        "expires_at": expires.isoformat(),
        "project_id": project_id,
    }


def verify_collector_token(token: str) -> dict[str, Any] | None:
    """Decode and validate a collector-scoped JWT. Returns payload or None."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None

    if payload.get("scope") != COLLECTOR_SCOPE:
        return None

    return payload


# ---------------------------------------------------------------------------
# Task management — provide URLs to collector
# ---------------------------------------------------------------------------

def get_pending_tasks(
    *,
    project_id: str,
    limit: int = COLLECTOR_TASK_LIMIT,
    db: Optional[Database] = None,
) -> list[dict[str, Any]]:
    """
    Return URLs waiting for collector fetch.

    Sources:
    1. URLs in PENDING_COLLECTOR state (WAF-blocked during server crawl)
    2. URLs with SITE_PROTECTED error that haven't been retried by collector
    """
    validate_object_id(project_id, "project_id")
    col = _urls_col(db)

    # Find URLs that need collector
    cursor = col.find(
        {
            "project_id": project_id,
            "state": "PENDING_COLLECTOR",
        },
    ).sort("priority", -1).limit(limit)

    tasks: list[dict[str, Any]] = []
    for doc in cursor:
        tasks.append({
            "id": str(doc["_id"]),
            "url": doc["url_normalized"],
            "url_key": doc["url_key"],
            "job_id": doc["job_id"],
            "depth": doc.get("depth", 0),
            "priority": doc.get("priority", 0),
            "error_detail": doc.get("error_detail"),
            "original_status": doc.get("http_status"),
        })

    return tasks


def claim_collector_task(
    *,
    url_id: str,
    collector_id: str,
    db: Optional[Database] = None,
) -> bool:
    """Atomically claim a PENDING_COLLECTOR URL to avoid duplicate work."""
    from pymongo import ReturnDocument

    col = _urls_col(db)
    now = _utc_now()

    result = col.find_one_and_update(
        {
            "_id": validate_object_id(url_id, "url_id"),
            "state": "PENDING_COLLECTOR",
        },
        {
            "$set": {
                "state": "FETCHING_COLLECTOR",
                "locked_by": collector_id,
                "locked_until": now + timedelta(seconds=300),
                "updated_at": now,
            },
        },
        return_document=ReturnDocument.AFTER,
    )
    return result is not None


# ---------------------------------------------------------------------------
# HTML ingestion — receive HTML from collector and run full pipeline
# ---------------------------------------------------------------------------

def ingest_html(
    *,
    project_id: str,
    user_id: str,
    url: str,
    html: str,
    job_id: str | None = None,
    url_key: str | None = None,
    status_code: int = 200,
    content_type: str = "text/html",
    collector_id: str = "unknown",
    db: Optional[Database] = None,
) -> dict[str, Any]:
    """
    Receive HTML from a collector and run the full analysis pipeline.

    This is the core function — it does the same work as _url_worker_loop
    but receives HTML externally instead of fetching it.

    Security checks performed:
    1. URL must belong to the project's allowed hosts.
    2. If job_id/url_key provided, the URL must be in FETCHING_COLLECTOR state
       and locked by this collector_id.
    3. Rate limited per collector_id.
    """
    validate_object_id(project_id, "project_id")

    # --- Security: rate limit per collector ---
    if not _rate_limiter.check_and_record(collector_id):
        raise ValueError(
            f"Rate limit exceeded for collector '{collector_id}': "
            f"max {COLLECTOR_RATE_LIMIT_PER_MINUTE} ingestions per minute"
        )

    project = get_project(project_id)
    if not project:
        raise ValueError(f"Project {project_id} not found")
    source_scan_kind: str | None = None

    base_url = project["base_url"]
    base_host = (urlparse(base_url).hostname or "").lower().strip(".")
    allowed_hosts = build_allowed_hosts(base_url)
    allow_subdomains = False

    # --- Security: URL scope validation ---
    url_host = (urlparse(url).hostname or "").lower().strip(".")
    if not url_host:
        raise ValueError(f"Invalid URL: {url}")
    if url_host not in allowed_hosts and not any(
        url_host.endswith(f".{h}") for h in allowed_hosts
    ):
        raise ValueError(
            f"URL host '{url_host}' is not in scope for project "
            f"(allowed: {', '.join(sorted(allowed_hosts))})"
        )

    # --- Security: task claim verification ---
    if job_id and url_key:
        url_doc = _urls_col(db).find_one(
            {"job_id": job_id, "url_key": url_key}
        )
        if url_doc:
            doc_state = url_doc.get("state", "")
            doc_locked_by = url_doc.get("locked_by")
            if doc_state != "FETCHING_COLLECTOR":
                logger.warning(
                    "Collector ingest rejected: url_key=%s state=%s expected=FETCHING_COLLECTOR",
                    url_key, doc_state,
                )
                raise ValueError(
                    f"URL is in state '{doc_state}', expected FETCHING_COLLECTOR. "
                    f"Task may have expired or already been processed."
                )
            if doc_locked_by and doc_locked_by != collector_id:
                logger.warning(
                    "Collector ingest rejected: url_key=%s locked_by=%s collector=%s",
                    url_key, doc_locked_by, collector_id,
                )
                raise ValueError(
                    f"URL is locked by another collector ('{doc_locked_by}'). "
                    f"Anti-replay: each task can only be submitted by its claimer."
                )
        try:
            job_doc = _jobs_col(db).find_one(
                {"_id": validate_object_id(job_id, "job_id")},
                {"config": 1},
            )
            config = job_doc.get("config") if isinstance(job_doc, dict) else {}
            max_urls_total = int(config.get("max_urls_total", 500) or 500) if isinstance(config, dict) else 500
            max_depth = int(config.get("max_depth", 3) or 3) if isinstance(config, dict) else 3
            source_scan_kind = "quick" if max_urls_total <= 50 and max_depth <= 2 else "deep"
        except Exception:
            source_scan_kind = None

    now = _utc_now()
    html_sha = hashlib.sha256(html.encode("utf-8", errors="ignore")).hexdigest()

    # Truncate HTML for storage (keep full HTML for analysis)
    html_stored = html
    is_truncated = False
    payload = html.encode("utf-8", errors="ignore")
    if len(payload) > 300_000:
        html_stored = payload[:300_000].decode("utf-8", errors="ignore")
        is_truncated = True

    # 1. Store page
    page_id = upsert_page_latest(
        project_id=project_id,
        url=url,
        html=html_stored,
        source="collector",
        status_code=status_code,
        url_requested=url,
        url_fetched=url,
        content_type=content_type,
        content_length=len(payload),
        html_truncated=is_truncated,
        html_sha256=html_sha,
    )

    # 2. Feature extraction
    extracted = extract_features(html, url)
    upsert_features(page_id=page_id, url=url, project_id=project_id, extracted=extracted)

    # 3. NLP analysis
    nlp_signals = extract_nlp_signals(html, url, features=extracted)
    clean_text = str(nlp_signals.pop("clean_text", "") or "")
    embedding = compute_embedding(clean_text)
    nlp_latest = upsert_nlp_signals_latest(
        project_id=project_id,
        page_id=page_id,
        url=url,
        nlp_signals=nlp_signals,
        embedding=embedding,
        embedding_model=embedding_model_name(),
        content_hash=html_sha,
    )
    append_nlp_signals_history(latest_doc=nlp_latest)

    # 4. GEO analysis
    geo_signals = compute_geo_signals(
        html,
        nlp_signals,
        extracted,
        base_host=base_host,
        allow_subdomains=allow_subdomains,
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
        "source": "collector",
    }
    geo_latest = upsert_geo_signals_latest(
        project_id=project_id,
        page_id=page_id,
        url=url,
        geo_signals=geo_signals,
        prompt_test=prompt_test,
        content_hash=html_sha,
    )
    append_geo_signals_history(latest_doc=geo_latest)

    # 5. Audit
    audit = run_audit(
        {"page_id": page_id, "url": url, **extracted},
        nlp_signals=nlp_signals,
        project_config=project.get("recommendation_config"),
    )
    audit_history_id = upsert_audit(audit=audit, project_id=project_id)

    # 6. Actions
    action_ids = upsert_action_proposals(
        page_id=page_id,
        url=url,
        actions=audit.get("actions", []),
        project_id=project_id,
        source_audit_history_id=audit_history_id,
        source_job_id=job_id,
        source_scan_kind=source_scan_kind,
    )

    # 7. Update URL state if linked to a crawl job
    if job_id and url_key:
        _urls_col(db).update_one(
            {"job_id": job_id, "url_key": url_key},
            {
                "$set": {
                    "state": "ACTIONED",
                    "page_id": page_id,
                    "http_status": status_code,
                    "content_type": content_type,
                    "content_length": len(payload),
                    "url_fetched": url,
                    "error_code": None,
                    "error_detail": None,
                    "locked_by": None,
                    "locked_until": None,
                    "updated_at": now,
                },
            },
        )
        # Update job stats
        _jobs_col(db).update_one(
            {"_id": validate_object_id(job_id, "job_id")},
            {
                "$inc": {
                    "stats.fetched_ok": 1,
                    "stats.pages_loaded": 1,
                    "stats.extracted_done": 1,
                    "stats.audits_done": 1,
                    "stats.actions_created": len(action_ids),
                    "stats.collector_fetched": 1,
                },
                "$set": {"updated_at": now},
            },
        )

    # 8. Update collector session stats
    _col(db).update_one(
        {"project_id": project_id, "status": "active"},
        {
            "$inc": {"pages_submitted": 1},
            "$set": {"updated_at": now, "last_heartbeat": now},
        },
    )

    logger.info(
        "Collector ingest project_id=%s url=%s page_id=%s actions=%d",
        project_id, url, page_id, len(action_ids),
    )

    # 9. Reset circuit breaker — collector proved domain is reachable
    host = (urlparse(url).hostname or "").lower().strip(".")
    if host:
        breaker = get_crawl_circuit_breaker()
        _run_async_reset(breaker, host)
        logger.info("Circuit breaker reset for host=%s after collector success", host)

    return {
        "page_id": page_id,
        "url": url,
        "audit_score": audit.get("score"),
        "actions_created": len(action_ids),
        "pipeline": "complete",
    }


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------

def collector_heartbeat(
    *,
    project_id: str,
    collector_id: str,
    pages_count: int = 0,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    """Record a heartbeat from the collector."""
    now = _utc_now()
    _col(db).update_one(
        {"project_id": project_id, "status": "active"},
        {
            "$set": {"last_heartbeat": now, "updated_at": now},
            "$inc": {"pages_submitted": pages_count},
        },
    )
    return {"status": "ok", "server_time": now.isoformat()}


# ---------------------------------------------------------------------------
# Status helpers
# ---------------------------------------------------------------------------

def get_collector_status(
    *,
    project_id: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    """Get the current collector status for a project."""
    validate_object_id(project_id, "project_id")

    urls_collection = _urls_col(db)

    # Count pending collector URLs
    pending_count = urls_collection.count_documents({
        "project_id": project_id,
        "state": "PENDING_COLLECTOR",
    })

    # Count collector-fetched URLs
    collector_fetched = urls_collection.count_documents({
        "project_id": project_id,
        "state": {"$nin": ["PENDING_COLLECTOR", "FETCHING_COLLECTOR"]},
        "url_fetched": {"$ne": None},
    })

    # WAF protection level detection
    total_urls = urls_collection.count_documents({"project_id": project_id})
    site_protected = urls_collection.count_documents({
        "project_id": project_id,
        "$or": [
            {"error_code": "SITE_PROTECTED"},
            {"state": {"$in": ["PENDING_COLLECTOR", "FETCHING_COLLECTOR"]}},
        ],
    })
    ratio = site_protected / max(1, total_urls)
    if ratio >= 0.5:
        protection_level = "FULL"
    elif site_protected > 0:
        protection_level = "PARTIAL"
    else:
        protection_level = "NONE"

    # Active collector session
    session = _col(db).find_one(
        {"project_id": project_id, "status": "active"},
        sort=[("created_at", -1)],
    )

    return {
        "protection_level": protection_level,
        "site_protected_count": site_protected,
        "needs_collector": pending_count > 0,
        "pending_urls": pending_count,
        "collector_fetched": collector_fetched,
        "collector_active": session is not None,
        "last_heartbeat": session.get("last_heartbeat").isoformat() if session and session.get("last_heartbeat") else None,
        "pages_submitted": session.get("pages_submitted", 0) if session else 0,
    }
