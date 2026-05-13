from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from app.services.mongo import get_db
from app.services.observability import get_project_demo_readiness, get_project_observability_funnel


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
    assert payload["block_reasons"]["measurement_pending"] == 1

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
    assert "top_block_reasons" in report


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
