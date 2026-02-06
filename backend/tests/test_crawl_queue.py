from __future__ import annotations

from datetime import datetime, timezone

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
