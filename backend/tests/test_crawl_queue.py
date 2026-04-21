from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from app.services.crawl_queue import (
    URL_STATE_FAILED,
    URL_STATE_PENDING,
    claim_next_url,
    enqueue_url,
    mark_retry_or_fail,
)
from app.services.mongo import get_db


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def test_enqueue_url_dedupes_by_url_key(test_env):
    db = get_db()
    db["crawl_job_urls"].delete_many({})

    job_id = "507f1f77bcf86cd799439011"
    project_id = "507f1f77bcf86cd799439012"
    policy = {"allow_params": ["page", "p", "paged"], "pagination_max": 10}

    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/products?utm_source=x&page=2",
        source="SITEMAP",
        depth=1,
        params_policy=policy,
    )
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/products?page=2&utm_campaign=y",
        source="CRAWL",
        depth=2,
        params_policy=policy,
    )

    docs = list(db["crawl_job_urls"].find({"job_id": job_id}))
    assert len(docs) == 1
    assert docs[0]["url_key"] == "https://example.com/products?page=2"
    assert set(docs[0]["sources"]) == {"SITEMAP", "CRAWL"}


def test_enqueue_url_honors_job_url_cap(test_env):
    db = get_db()
    db["crawl_job_urls"].delete_many({})
    db["crawl_jobs"].delete_many({})

    job_id = "507f1f77bcf86cd799439041"
    project_id = "507f1f77bcf86cd799439042"
    policy = {"allow_params": ["page", "p", "paged"], "pagination_max": 10}

    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "created_by_user_id": "507f1f77bcf86cd799439043",
            "status": "RUNNING",
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {"max_urls_total": 1},
            "stats": {"queued_total": 1, "discovered_total": 1},
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": _utc_now(),
            "updated_at": _utc_now(),
            "started_at": _utc_now(),
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": None,
            "lease_expires_at": None,
            "heartbeat_at": None,
        }
    )

    doc = enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/another-page",
        source="CRAWL",
        depth=1,
        params_policy=policy,
        max_urls_total=1,
    )
    assert doc is None
    assert db["crawl_job_urls"].count_documents({"job_id": job_id}) == 0


def test_mark_retry_then_fail(test_env):
    db = get_db()
    db["crawl_job_urls"].delete_many({})

    job_id = "507f1f77bcf86cd799439021"
    project_id = "507f1f77bcf86cd799439022"
    policy = {"allow_params": ["page", "p", "paged"], "pagination_max": 10}

    doc = enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/retry-me",
        source="CRAWL",
        depth=0,
        params_policy=policy,
    )
    assert doc is not None
    url_key = doc["url_key"]

    claimed = claim_next_url(job_id=job_id, worker_id="test-worker")
    assert claimed is not None
    assert claimed["state"] == "FETCHING"

    state = mark_retry_or_fail(
        job_id=job_id,
        url_key=url_key,
        attempts=1,
        error_code="FETCH_TIMEOUT",
        error_detail="timeout",
        retryable=True,
    )
    assert state == URL_STATE_PENDING

    updated = db["crawl_job_urls"].find_one({"job_id": job_id, "url_key": url_key})
    assert updated is not None
    assert updated["state"] == URL_STATE_PENDING
    assert updated["next_retry_at"] > _utc_now()

    state = mark_retry_or_fail(
        job_id=job_id,
        url_key=url_key,
        attempts=3,
        error_code="FETCH_TIMEOUT",
        error_detail="timeout again",
        retryable=True,
    )
    assert state == URL_STATE_FAILED
    failed = db["crawl_job_urls"].find_one({"job_id": job_id, "url_key": url_key})
    assert failed is not None
    assert failed["state"] == URL_STATE_FAILED


def test_transition_to_pending_collector(test_env):
    """Only SITE_PROTECTED failures should transition, others stay FAILED."""
    from app.services.crawl_queue import (
        URL_STATE_PENDING_COLLECTOR,
        transition_to_pending_collector,
    )

    db = get_db()
    db["crawl_job_urls"].delete_many({})

    job_id = "507f1f77bcf86cd799439031"
    project_id = "507f1f77bcf86cd799439032"
    policy = {"allow_params": ["page"], "pagination_max": 10}

    # Enqueue 3 URLs
    for i, raw in enumerate([
        "https://example.com/page-a",
        "https://example.com/page-b",
        "https://example.com/page-c",
    ]):
        enqueue_url(
            job_id=job_id, project_id=project_id,
            raw_url=raw, source="CRAWL", depth=0, params_policy=policy,
        )

    # Claim all 3
    for _ in range(3):
        claim_next_url(job_id=job_id, worker_id="w")

    # Fail page-a and page-b as SITE_PROTECTED
    mark_retry_or_fail(
        job_id=job_id, url_key="https://example.com/page-a",
        attempts=3, error_code="SITE_PROTECTED",
        error_detail="status=403; circuit_open host=example.com",
        retryable=False,
    )
    mark_retry_or_fail(
        job_id=job_id, url_key="https://example.com/page-b",
        attempts=3, error_code="SITE_PROTECTED",
        error_detail="circuit_open host=example.com",
        retryable=False,
    )
    # Fail page-c as FETCH_TIMEOUT (should NOT transition)
    mark_retry_or_fail(
        job_id=job_id, url_key="https://example.com/page-c",
        attempts=3, error_code="FETCH_TIMEOUT",
        error_detail="timeout",
        retryable=False,
    )

    # Transition
    count = transition_to_pending_collector(job_id=job_id)
    assert count == 2, f"Expected 2, got {count}"

    # Verify page-a and page-b are PENDING_COLLECTOR
    for url_key in ["https://example.com/page-a", "https://example.com/page-b"]:
        doc = db["crawl_job_urls"].find_one({"job_id": job_id, "url_key": url_key})
        assert doc["state"] == URL_STATE_PENDING_COLLECTOR, f"{url_key} should be PENDING_COLLECTOR"
        assert doc["locked_by"] is None
        assert doc["locked_until"] is None

    # Verify page-c stays FAILED
    doc_c = db["crawl_job_urls"].find_one({"job_id": job_id, "url_key": "https://example.com/page-c"})
    assert doc_c["state"] == URL_STATE_FAILED, "FETCH_TIMEOUT should stay FAILED"

