from __future__ import annotations

from bson import ObjectId

from app.models.page_features import utc_now
from app.services.actions import (
    STATUS_APPROVED,
    approve_action,
    build_prioritized_action_groups_payload,
)
from app.services.business_context import build_business_context
from app.services.fact_bank import build_fact_bank
from app.services.measurement_worker import create_measurement_job
from app.services.mongo import get_db
from app.services.observability import get_project_observability_funnel


def test_v2_recommendation_pipeline_e2e_without_external_workers(test_env):
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    execution_id = ObjectId()
    now = utc_now()
    url = "https://example.test/produit/informatique/pc-portable-lenovo-x1/"
    features = {
        "project_id": project_id,
        "page_id": page_id,
        "url": url,
        "page_type": "product",
        "page_type_source": "url",
        "page_type_confidence": 0.95,
        "title": "Lenovo ThinkPad X1 Carbon",
        "h1": "Lenovo ThinkPad X1 Carbon",
        "meta_description": None,
        "snapshot_quality": {"reliable": True},
    }
    features["fact_bank"] = build_fact_bank(features)
    db.pages.insert_one({"project_id": project_id, "page_id": page_id, "url": url})
    db.page_features.insert_one(features)

    action = {
        "_id": action_id,
        "id": str(action_id),
        "project_id": project_id,
        "page_id": page_id,
        "url": url,
        "type": "UPDATE_META_DESCRIPTION",
        "status": "PROPOSED",
        "page_type": "product",
        "payload": {"field": "meta_description", "value": "Review-ready product description."},
        "write_policy": {"mode": "auto_safe", "safe": True, "write_target": "seo_meta"},
        "needs_reaudit": False,
        "quality_gate": {
            "visible": True,
            "payload_safe": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "publish_eligible": True,
        },
        "value_summary": "Add a specific product meta description",
        "created_at": now,
        "updated_at": now,
    }
    context = build_business_context(action=action, project_id=project_id, features=features)
    action["business_context"] = context
    action["template_fingerprint"] = context["template_fingerprint"]
    action["template_group_key"] = context["template_group_key"]
    db.actions.insert_one(action)

    groups = build_prioritized_action_groups_payload(
        project_id=project_id,
        status="PROPOSED",
        group_by="template",
        scan_scope="all_current",
        db=db,
    )
    assert groups["groups"]
    assert groups["groups"][0]["reviewable_count"] == 1
    assert "fact_bank" in groups["groups"][0]["items"][0]["business_context"]["evidence"]

    approved = approve_action(str(action_id), db=db)
    assert approved is not None
    assert approved["status"] == STATUS_APPROVED
    assert db.confidence_signals.count_documents({"project_id": project_id, "action_type": "UPDATE_META_DESCRIPTION"}) == 1

    execution = {
        "_id": execution_id,
        "id": str(execution_id),
        "project_id": project_id,
        "action_id": str(action_id),
        "page_id": page_id,
        "url": url,
        "action_type": "UPDATE_META_DESCRIPTION",
        "cms_type": "fake_cms",
        "status": "APPLIED",
        "applied_at": now,
        "audit_trail": [{"event": "fake_apply", "reason": "e2e_pipeline_test", "created_at": now}],
    }
    db.action_executions.insert_one(execution)
    measurement = create_measurement_job(project_id=project_id, action=approved, execution=execution, db=db)
    assert measurement["status"] == "pending"
    assert measurement["action_id"] == str(action_id)
    assert db.action_executions.find_one({"_id": execution_id})["audit_trail"]

    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "source": "post_apply_recrawl",
            "status": "QUEUED",
            "created_at": now,
            "stats": {"urls_found": 1},
        }
    )
    funnel = get_project_observability_funnel(project_id, db=db)
    assert funnel["funnel"]["visible_recommendation"] == 1
    assert funnel["funnel"]["publishable_recommendation"] == 0
    assert funnel["funnel"]["approved"] == 1
    assert funnel["funnel"]["applied"] == 1
    assert funnel["funnel"]["measured"] == 0
    assert funnel["block_reasons"]["measurement_pending"] == 1
