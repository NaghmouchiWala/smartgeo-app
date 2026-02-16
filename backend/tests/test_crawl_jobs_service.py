from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bson import ObjectId

from app.services.crawl_jobs import (
    STATUS_FAILED,
    STATUS_RUNNING,
    STATUS_QUEUED,
    claim_next_job,
    create_crawl_job,
    finalize_job,
    is_cancel_requested,
    list_crawl_jobs,
    request_cancel_crawl_job,
)
from app.config.limits import get_limit
from app.services.mongo import get_db


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def test_claim_next_job_reclaims_expired_running_job(test_env):
    db = get_db()
    col = db["crawl_jobs"]
    col.delete_many({})

    now = _utc_now()
    job_id = ObjectId()
    col.insert_one(
        {
            "_id": job_id,
            "project_id": str(ObjectId()),
            "created_by_user_id": str(ObjectId()),
            "status": STATUS_RUNNING,
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {},
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now - timedelta(minutes=5),
            "updated_at": now - timedelta(minutes=1),
            "started_at": now - timedelta(minutes=5),
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "old-worker",
            "lease_expires_at": now - timedelta(seconds=1),
            "heartbeat_at": now - timedelta(minutes=1),
        }
    )

    claimed = claim_next_job(worker_id="new-worker")
    assert claimed is not None
    assert claimed["id"] == str(job_id)
    assert claimed["locked_by"] == "new-worker"
    assert claimed["status"] == STATUS_RUNNING


def test_finalize_job_is_guarded_by_running_status(test_env):
    db = get_db()
    col = db["crawl_jobs"]
    col.delete_many({})

    now = _utc_now()
    failed_job_id = ObjectId()
    col.insert_one(
        {
            "_id": failed_job_id,
            "project_id": str(ObjectId()),
            "created_by_user_id": str(ObjectId()),
            "status": STATUS_FAILED,
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {},
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": now,
            "cancel_requested_at": None,
            "locked_by": None,
            "lease_expires_at": None,
            "heartbeat_at": now,
        }
    )

    changed = finalize_job(job_id=str(failed_job_id), status="DONE")
    assert changed is False

    failed_doc = col.find_one({"_id": failed_job_id})
    assert failed_doc is not None
    assert failed_doc["status"] == STATUS_FAILED

    running_job_id = ObjectId()
    col.insert_one(
        {
            "_id": running_job_id,
            "project_id": str(ObjectId()),
            "created_by_user_id": str(ObjectId()),
            "status": STATUS_RUNNING,
            "strategy": "HYBRID",
            "seed_url": "https://example.org",
            "config": {},
            "stats": {},
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "worker",
            "lease_expires_at": now + timedelta(seconds=30),
            "heartbeat_at": now,
        }
    )

    changed = finalize_job(job_id=str(running_job_id), status="DONE")
    assert changed is True
    running_doc = col.find_one({"_id": running_job_id})
    assert running_doc is not None
    assert running_doc["status"] == "DONE"


def test_request_cancel_sets_cancel_flag(test_env):
    db = get_db()
    col = db["crawl_jobs"]
    col.delete_many({})

    now = _utc_now()
    project_id = str(ObjectId())
    job_id = ObjectId()
    col.insert_one(
        {
            "_id": job_id,
            "project_id": project_id,
            "created_by_user_id": str(ObjectId()),
            "status": STATUS_QUEUED,
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {},
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": None,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": None,
            "lease_expires_at": None,
            "heartbeat_at": None,
        }
    )

    assert is_cancel_requested(job_id=str(job_id)) is False
    cancelled = request_cancel_crawl_job(project_id=project_id, job_id=str(job_id))
    assert cancelled is not None
    assert is_cancel_requested(job_id=str(job_id)) is True


def test_create_crawl_job_caps_limits_by_plan(test_env):
    db = get_db()
    col = db["crawl_jobs"]
    col.delete_many({})

    project_id = str(ObjectId())
    created_by_user_id = str(ObjectId())
    job = create_crawl_job(
        project_id=project_id,
        created_by_user_id=created_by_user_id,
        plan="free",
        base_url="https://example.com/?utm_source=newsletter",
        payload={
            "strategy": "HYBRID",
            "max_urls_total": 99999,
            "concurrency": 99,
            "crawl_discovery_budget_ratio": 0.5,
            "params_policy": {"allow_params": ["Page", "paged"], "pagination_max": 200},
        },
    )

    assert job["config"]["max_urls_total"] == get_limit("free", "crawl_max_urls_total")
    assert job["config"]["concurrency"] == get_limit("free", "crawl_concurrency")
    assert job["config"]["crawl_discovery_budget_ratio"] == 0.5
    assert job["config"]["params_policy"]["allow_params"] == ["page", "paged"]
    assert job["config"]["params_policy"]["pagination_max"] == 100
    assert job["config"]["seed_url"] == "https://example.com/"


def test_list_crawl_jobs_excludes_heavy_samples_but_keeps_lease(test_env):
    db = get_db()
    col = db["crawl_jobs"]
    col.delete_many({})

    now = _utc_now()
    project_id = str(ObjectId())
    lease_until = now + timedelta(seconds=45)
    col.insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "created_by_user_id": str(ObjectId()),
            "status": STATUS_RUNNING,
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {"fetched_ok": 1},
            "errors_sample": [{"url": "https://example.com/a", "error_code": "HTTP_500"}],
            "missing_from_sitemap_sample": [{"url": "https://example.com/b"}],
            "not_crawlable_from_sitemap_sample": [{"url": "https://example.com/c"}],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "worker-1",
            "lease_expires_at": lease_until,
            "heartbeat_at": now,
        }
    )

    jobs = list_crawl_jobs(project_id=project_id, limit=20, offset=0)
    assert len(jobs) == 1
    job = jobs[0]

    # Heavy/internal fields excluded from list payload
    assert "errors_sample" not in job
    assert "missing_from_sitemap_sample" not in job
    assert "not_crawlable_from_sitemap_sample" not in job
    assert "locked_by" not in job
    assert "heartbeat_at" not in job

    # Kept for onboarding stale-running detection
    lease_in_doc = job.get("lease_expires_at")
    assert lease_in_doc is not None
    expected_lease = lease_until.astimezone(timezone.utc).replace(tzinfo=None)
    assert abs((lease_in_doc - expected_lease).total_seconds()) < 1
