from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from app.services.mongo import get_db
from app.services.observability import get_project_demo_readiness, get_project_observability_funnel
from app.services.worker_heartbeat import mark_worker_heartbeat


def test_observability_funnel_counts_and_sanitizes_output(test_env):
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    db.pages.insert_one({"project_id": project_id, "page_id": page_id, "url": "https://example.test/p"})
    db.page_features.insert_one({"project_id": project_id, "page_id": page_id, "snapshot_quality": {"reliable": True}})
    db.actions.insert_many(
        [
            {
                "project_id": project_id,
                "page_id": page_id,
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"no_gsc_mode": True},
            },
            {
                "project_id": project_id,
                "page_id": page_id,
                "type": "ADD_ALT_TEXT",
                "status": "PROPOSED",
                "quality_gate": {"visible": False, "suppression_reason": "payload_unsafe"},
            },
        ]
    )
    db.action_executions.insert_one({"project_id": project_id, "status": "APPLIED"})
    db.measurement_jobs.insert_one({"project_id": project_id, "status": "pending"})

    payload = get_project_observability_funnel(project_id, db=db)
    assert payload["funnel"]["crawled"] == 1
    assert payload["funnel"]["usable_snapshot"] == 1
    assert payload["funnel"]["opportunity_detected"] == 2
    assert payload["funnel"]["visible_recommendation"] == 1
    assert payload["funnel"]["publishable_recommendation"] == 1
    assert payload["funnel"]["applied"] == 1
    assert payload["block_reasons"]["payload_unsafe"] == 1
    assert payload["block_reasons"]["search_console_not_connected"] == 1
    assert payload["block_reasons"]["measurement_pending"] == 1
    assert payload["project_blockers"]["search_console_not_connected"]["label"] == "Search Console not connected"
    assert payload["page_action_blockers"]["payload_unsafe"]["label"] == "Hidden by safety checks"

    serialized = str(payload).lower()
    assert "access_token" not in serialized
    assert "refresh_token" not in serialized
    assert "<html" not in serialized
    assert "prompt" not in serialized


def test_demo_readiness_reuses_funnel(test_env):
    db = get_db()
    project_id = str(ObjectId())
    db.actions.insert_one(
        {
            "project_id": project_id,
            "type": "UPDATE_TITLE",
            "status": "PROPOSED",
            "quality_gate": {"visible": True, "publish_eligible": True},
        }
    )

    report = get_project_demo_readiness(project_id, db=db)
    assert report["funnel_available"] is True
    assert report["visible_recommendations_count"] == report["funnel"]["visible_recommendation"]
    assert report["publishable_recommendations_count"] == 1
    assert report["gsc_connected"] is False
    assert report["gsc_synced"] is False
    assert report["pages_with_gsc_metrics"] == 0
    assert report["recommendations_with_gsc_metrics"] == 0
    assert "top_block_reasons" in report


def test_observability_distinguishes_connected_gsc_page_without_data(test_env):
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    db.google_connections.insert_one(
        {
            "project_id": project_id,
            "status": "CONNECTED",
            "gsc_property_url": "sc-domain:example.test",
            "last_sync_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
            "last_sync_summary": {
                "rows_fetched": 10,
                "pages_matched": 1,
                "pages_updated": 1,
                "unmatched_top_count": 0,
            },
        }
    )
    db.actions.insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "quality_gate": {"visible": True, "publish_eligible": True},
            "business_context": {"no_gsc_mode": True},
        }
    )

    payload = get_project_observability_funnel(project_id, db=db)

    assert payload["gsc"]["connected"] is True
    assert payload["gsc"]["synced"] is True
    assert payload["block_reasons"]["no_search_console_data_for_page"] == 1
    assert "search_console_not_connected" not in payload["block_reasons"]
    assert payload["page_action_blockers"]["no_search_console_data_for_page"]["label"] == (
        "No Search Console data for this page yet"
    )


def test_demo_readiness_exposes_gsc_sync_counts(test_env):
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    summary = {
        "rows_fetched": 20,
        "pages_matched": 1,
        "pages_updated": 1,
        "history_points_written": 7,
        "chunks_processed": 2,
        "unmatched_top_count": 3,
    }
    db.google_connections.insert_one(
        {
            "project_id": project_id,
            "status": "CONNECTED",
            "gsc_property_url": "sc-domain:example.test",
            "last_sync_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
            "last_sync_summary": summary,
        }
    )
    db.gsc_metrics_latest.insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "clicks": 5,
            "impressions": 100,
            "position": 4.2,
        }
    )
    db.actions.insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_TITLE",
            "status": "PROPOSED",
            "quality_gate": {"visible": True, "publish_eligible": True},
        }
    )

    report = get_project_demo_readiness(project_id, db=db)

    assert report["gsc_qa"] == "synced"
    assert report["gsc_connected"] is True
    assert report["gsc_synced"] is True
    assert report["pages_with_gsc_metrics"] == 1
    assert report["recommendations_with_gsc_metrics"] == 1
    assert report["gsc_sync_summary"]["rows_fetched"] == 20
    assert "sc-domain" not in str(report["gsc_sync_summary"])


def test_demo_readiness_exposes_browser_render_coverage(test_env):
    db = get_db()
    project_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "project_id": project_id,
            "status": "DONE",
            "created_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "stats": {
                "render_attempted": 12,
                "render_succeeded": 9,
                "render_required": 2,
                "render_budget_exhausted": 1,
                "render_priority_high": 4,
                "render_priority_normal": 6,
                "render_priority_low": 2,
            },
        }
    )

    report = get_project_demo_readiness(project_id, db=db)

    assert report["render_coverage_summary"] == {
        "attempted": 12,
        "succeeded": 9,
        "still_needs_render": 2,
        "capacity_busy": 1,
        "success_rate": 0.75,
        "priority": {"high": 4, "normal": 6, "low": 2},
    }
    assert report["last_crawl_reliability_summary"]["browser_render"]["capacity_busy"] == 1


def test_worker_heartbeat_status_is_not_unknown(test_env):
    db = get_db()
    mark_worker_heartbeat("gsc_sync", status="running", db=db)

    payload = get_project_observability_funnel(str(ObjectId()), db=db)

    assert payload["worker_heartbeats"]["gsc_sync"]["status"] == "running"
    assert payload["worker_heartbeats"]["crawl"]["status"] in {"not_started", "running", "disabled", "stopped"}
    assert "unknown" not in str(payload["worker_heartbeats"]).lower()


def test_observability_funnel_uses_latest_completed_scan_scope(test_env):
    db = get_db()
    project_id = str(ObjectId())
    old_job_id = str(ObjectId())
    latest_job_id = str(ObjectId())
    old_page_id = str(ObjectId())
    latest_page_id = str(ObjectId())
    superseded_page_id = str(ObjectId())
    db.crawl_jobs.insert_many(
        [
            {
                "_id": ObjectId(old_job_id),
                "project_id": project_id,
                "status": "DONE",
                "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
                "stats": {"actions_created": 1},
            },
            {
                "_id": ObjectId(latest_job_id),
                "project_id": project_id,
                "status": "DONE",
                "finished_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
                "stats": {"actions_created": 2},
            },
        ]
    )
    db.actions.insert_many(
        [
            {
                "project_id": project_id,
                "page_id": old_page_id,
                "source_job_id": old_job_id,
                "type": "UPDATE_TITLE",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
            },
            {
                "project_id": project_id,
                "page_id": latest_page_id,
                "source_job_id": latest_job_id,
                "type": "UPDATE_TITLE",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
            },
            {
                "project_id": project_id,
                "page_id": superseded_page_id,
                "source_job_id": latest_job_id,
                "superseded_by_job_id": str(ObjectId()),
                "type": "ADD_ALT_TEXT",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
            },
        ]
    )

    payload = get_project_observability_funnel(project_id, db=db)

    assert payload["latest_completed_job_id"] == latest_job_id
    assert payload["funnel"]["opportunity_detected"] == 1
    assert payload["funnel"]["visible_recommendation"] == 1
    assert payload["funnel"]["publishable_recommendation"] == 1
