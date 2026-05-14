from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from bson import ObjectId

from app.services.crawl_queue import (
    URL_STATE_FAILED,
    URL_STATE_FETCHED,
    URL_STATE_LOST_CLAIM,
    URL_STATE_PENDING,
    claim_next_url,
    compute_coverage_stats,
    enqueue_url,
    list_job_errors,
    list_job_urls,
    mark_skipped,
    mark_retry_or_fail,
    transition_url_state,
)
from app.services.mongo import get_db


class _FakeSitemapFetcher:
    def __init__(self) -> None:
        self.calls = 0

    async def fetch_text_bytes(self, *, url: str) -> bytes:
        self.calls += 1
        if self.calls > 1:
            raise RuntimeError("not found")
        return b"""<?xml version="1.0" encoding="UTF-8"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://example.com/products/widget</loc></url>
          <url><loc>https://example.com/wp-content/uploads/widget.png</loc></url>
          <url><loc>https://example.com/catalog.pdf</loc></url>
        </urlset>
        """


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


def test_list_job_errors_adds_user_friendly_render_labels(test_env):
    db = get_db()
    db["crawl_job_urls"].delete_many({})

    job_id = "507f1f77bcf86cd799439023"
    project_id = "507f1f77bcf86cd799439024"
    policy = {"allow_params": ["page"], "pagination_max": 10}
    doc = enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/render-me",
        source="CRAWL",
        depth=0,
        params_policy=policy,
    )
    assert doc is not None

    mark_retry_or_fail(
        job_id=job_id,
        url_key=doc["url_key"],
        attempts=3,
        error_code="RENDER_BUDGET_EXHAUSTED",
        error_detail="Browser render capacity was busy; this page needs another render attempt",
        retryable=True,
    )

    [row] = list_job_errors(job_id=job_id, limit=20, offset=0)

    assert row["status_label"] == "Failed"
    assert row["issue_label"] == "Waiting for browser render capacity"
    assert "RENDER_BUDGET_EXHAUSTED" not in row["issue_label"]
    assert "render capacity was busy" in row["issue_detail"]


def test_url_state_updates_require_current_worker_claim(test_env):
    db = get_db()
    db["crawl_job_urls"].delete_many({})

    job_id = "507f1f77bcf86cd799439027"
    project_id = "507f1f77bcf86cd799439028"
    policy = {"allow_params": ["page"], "pagination_max": 10}
    doc = enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/claimed",
        source="CRAWL",
        depth=0,
        params_policy=policy,
    )
    assert doc is not None
    url_key = doc["url_key"]

    claimed = claim_next_url(job_id=job_id, worker_id="worker-a")
    assert claimed is not None

    assert transition_url_state(
        job_id=job_id,
        url_key=url_key,
        state=URL_STATE_FETCHED,
        worker_id="worker-b",
    ) is False
    current = db["crawl_job_urls"].find_one({"job_id": job_id, "url_key": url_key})
    assert current is not None
    assert current["state"] != URL_STATE_FETCHED

    assert mark_retry_or_fail(
        job_id=job_id,
        url_key=url_key,
        attempts=1,
        error_code="FETCH_TIMEOUT",
        error_detail="timeout",
        retryable=True,
        worker_id="worker-b",
    ) == URL_STATE_LOST_CLAIM
    current = db["crawl_job_urls"].find_one({"job_id": job_id, "url_key": url_key})
    assert current is not None
    assert current["locked_by"] == "worker-a"

    assert mark_skipped(
        job_id=job_id,
        url_key=url_key,
        error_code="ROBOTS_DISALLOW",
        worker_id="worker-b",
    ) is False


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


def test_list_job_urls_supports_source_modes_and_coverage_counts(test_env):
    db = get_db()
    db["crawl_job_urls"].delete_many({})

    job_id = "507f1f77bcf86cd799439051"
    project_id = "507f1f77bcf86cd799439052"
    policy = {"allow_params": ["page", "p", "paged"], "pagination_max": 10}

    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/sitemap-only",
        source="SITEMAP",
        depth=1,
        params_policy=policy,
    )
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/crawl-only",
        source="CRAWL",
        depth=1,
        params_policy=policy,
    )
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/both",
        source="SITEMAP",
        depth=1,
        params_policy=policy,
    )
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/both",
        source="CRAWL",
        depth=2,
        params_policy=policy,
    )

    sitemap_only = list_job_urls(job_id=job_id, limit=20, offset=0, source="SITEMAP_ONLY")
    crawl_only = list_job_urls(job_id=job_id, limit=20, offset=0, source="CRAWL_ONLY")
    both = list_job_urls(job_id=job_id, limit=20, offset=0, source="BOTH")
    contains_crawl = list_job_urls(job_id=job_id, limit=20, offset=0, source="CRAWL")

    assert {row["url_key"] for row in sitemap_only} == {"https://example.com/sitemap-only"}
    assert {row["url_key"] for row in crawl_only} == {"https://example.com/crawl-only"}
    assert {row["url_key"] for row in both} == {"https://example.com/both"}
    assert {row["url_key"] for row in contains_crawl} == {
        "https://example.com/crawl-only",
        "https://example.com/both",
    }

    coverage = compute_coverage_stats(job_id=job_id)
    assert coverage["crawl_discovered_count"] == 2
    assert coverage["missing_from_sitemap_count"] == 1


def test_sitemap_discovery_rejects_media_before_queue_budget(test_env):
    from app.services.crawl_worker import _discover_from_sitemaps

    db = get_db()
    db["crawl_job_urls"].delete_many({})
    db["crawl_jobs"].delete_many({})

    job_id = "507f1f77bcf86cd799439061"
    project_id = "507f1f77bcf86cd799439062"
    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "created_by_user_id": "507f1f77bcf86cd799439063",
            "status": "RUNNING",
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {"max_urls_total": 2},
            "stats": {"queued_total": 0, "discovered_total": 0},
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

    stats = asyncio.run(
        _discover_from_sitemaps(
            fetcher=_FakeSitemapFetcher(),
            job_id=job_id,
            project_id=project_id,
            base_url="https://example.com",
            params_policy={"allow_params": ["page"], "pagination_max": 10},
            allowed_hosts={"example.com", "www.example.com"},
            allow_subdomains=False,
            max_queue_total=2,
        )
    )

    queued = list(db["crawl_job_urls"].find({"job_id": job_id}))
    assert stats == {"queued": 1, "rejected": 2}
    assert [doc["url_key"] for doc in queued] == ["https://example.com/products/widget"]

