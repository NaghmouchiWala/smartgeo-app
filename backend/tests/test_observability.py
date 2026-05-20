from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from app.services.mongo import get_db
from app.services.observability import (
    get_project_media_mapping_diagnostic,
    get_project_demo_readiness,
    get_project_observability_funnel,
    get_project_product_schema_diagnostic,
    get_project_recommendation_mix_report,
    get_project_render_coverage_report,
)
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
    db.action_executions.insert_one(
        {"project_id": project_id, "execution_key": f"obs-{ObjectId()}", "status": "APPLIED"}
    )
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


def test_recommendation_mix_report_explains_distribution_and_commerce_gaps(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    product_page_id = str(ObjectId())
    category_page_id = str(ObjectId())
    empty_category_page_id = str(ObjectId())
    hidden_category_page_id = str(ObjectId())
    stale_confidence_category_page_id = str(ObjectId())
    support_page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
            "stats": {"actions_created": 5},
        }
    )
    db.crawl_job_urls.insert_many(
        [
            {"project_id": project_id, "job_id": job_id, "url_key": "product", "page_id": product_page_id},
            {"project_id": project_id, "job_id": job_id, "url_key": "category", "page_id": category_page_id},
            {"project_id": project_id, "job_id": job_id, "url_key": "empty-category", "page_id": empty_category_page_id},
            {"project_id": project_id, "job_id": job_id, "url_key": "hidden-category", "page_id": hidden_category_page_id},
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_key": "stale-confidence-category",
                "page_id": stale_confidence_category_page_id,
            },
            {"project_id": project_id, "job_id": job_id, "url_key": "support", "page_id": support_page_id},
        ]
    )
    db.page_features.insert_many(
        [
            {
                "project_id": project_id,
                "page_id": product_page_id,
                "page_type": "product",
                "page_type_confirmed": True,
                "title": "Product A",
                "h1": "Product A",
                "snapshot_quality": {"reliable": True},
            },
            {
                "project_id": project_id,
                "page_id": category_page_id,
                "page_type": "category",
                "page_type_confirmed": True,
                "title": "Category A",
                "h1": "Category A",
                "snapshot_quality": {"reliable": True},
            },
            {
                "project_id": project_id,
                "page_id": empty_category_page_id,
                "page_type": "category",
                "page_type_confirmed": True,
                "title": "Category B",
                "h1": "Category B",
                "snapshot_quality": {"reliable": True},
            },
            {
                "project_id": project_id,
                "page_id": hidden_category_page_id,
                "page_type": "category",
                "page_type_confirmed": True,
                "title": "Category C",
                "h1": "Category C",
                "snapshot_quality": {"reliable": True},
            },
            {
                "project_id": project_id,
                "page_id": stale_confidence_category_page_id,
                "page_type": "category",
                "page_type_source": "url",
                "page_type_confirmed": False,
                "page_type_confidence": 0.72,
                "title": "Category D",
                "h1": "Category D",
                "snapshot_quality": {"reliable": True},
            },
            {
                "project_id": project_id,
                "page_id": support_page_id,
                "page_type": "support",
                "page_type_confirmed": True,
                "title": "Support",
                "h1": "Support",
                "snapshot_quality": {"reliable": True},
            },
        ]
    )
    db.google_connections.insert_one(
        {
            "project_id": project_id,
            "status": "CONNECTED",
            "gsc_property_url": "sc-domain:example.test",
            "last_sync_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.gsc_metrics_latest.insert_one(
        {"project_id": project_id, "page_id": product_page_id, "clicks": 4, "impressions": 100, "position": 8}
    )
    db.actions.insert_many(
        [
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": product_page_id,
                "page_type": "product",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "product_category_growth"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": product_page_id,
                "page_type": "product",
                "type": "PRODUCT_SCHEMA_QUALITY",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": True,
                    "missing_schema_fields": ["Offer.price", "Offer.priceCurrency"],
                    "schema_preview": {"blockers": ["missing_visible_price", "missing_visible_currency"]},
                },
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "structured_data_quality"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": category_page_id,
                "page_type": "category",
                "type": "SET_HTML_LANG",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "technical_foundation"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": support_page_id,
                "page_type": "support",
                "type": "ADD_TLDR_SUMMARY",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "ai_citation_readiness"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": hidden_category_page_id,
                "page_type": "category",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "quality_gate": {
                    "visible": False,
                    "publish_eligible": False,
                    "suppression_reason": "snapshot_untrusted",
                },
                "business_context": {"outcome": "product_category_growth"},
            },
        ]
    )

    report = get_project_recommendation_mix_report(project_id, db=db)

    assert report["latest_completed_job_id"] == job_id
    assert report["totals"]["visible"] == 4
    assert report["totals"]["publishable"] == 3
    assert report["totals"]["gsc_backed_visible"] == 2
    assert report["totals"]["generic_cleanup_visible"] == 2
    assert report["generic_dominance"]["dominant_types"]
    assert {"key": "commerce", "count": 2} in report["distributions"]["by_family"]
    assert report["publishability_gap"]["top_reasons"][0]["code"] == "product_schema_needs_verified_offer_data"
    assert report["commerce_opportunity_audit"]["commerce_pages"] == 5
    assert report["commerce_opportunity_audit"]["commerce_pages_with_commerce_recommendation"] == 1
    assert {"key": "only_non_commerce_recommendations", "count": 1} in report["commerce_opportunity_audit"]["gap_reasons"]
    assert {"key": "no_recommendation_generated", "count": 1} in report["commerce_opportunity_audit"]["gap_reasons"]
    assert {"key": "commerce_recommendation_hidden_by_safety", "count": 1} in report["commerce_opportunity_audit"]["gap_reasons"]
    assert {"key": "commerce_url_confidence_needs_refresh", "count": 1} in report["commerce_opportunity_audit"]["gap_reasons"]
    serialized = str(report).lower()
    assert "https://" not in serialized
    assert "sc-domain" not in serialized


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
    assert report["render_coverage_report"]["summary"]["capacity_busy"] == 1
    assert report["render_qa"]["status"] == "needs_new_crawl_for_detail"
    assert report["render_qa"]["ready"] is False
    assert report["render_qa"]["label"] == "Run a fresh crawl for JavaScript detail"
    assert report["render_qa"]["attempted"] == 12


def test_demo_readiness_marks_render_qa_ready_for_latest_crawl(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "created_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "stats": {"render_attempted": 1, "render_succeeded": 1, "render_priority_high": 1},
        }
    )
    db.crawl_job_urls.insert_one(
        {
            "project_id": project_id,
            "job_id": job_id,
            "url_normalized": "https://shop.test/produit/ready/",
            "url_key": "https://shop.test/produit/ready/",
            "state": "FETCHED",
            "fetch_backend": "playwright",
            "render_attempted": True,
            "render_priority": "high",
            "page_id": page_id,
        }
    )
    db.page_features.insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "fetch_backend": "playwright",
            "snapshot_quality": {"reliable": True},
        }
    )

    report = get_project_demo_readiness(project_id, db=db)

    assert report["render_qa"]["status"] == "ready"
    assert report["render_qa"]["ready"] is True
    assert report["render_qa"]["label"] == "JavaScript coverage ready"
    assert report["render_qa"]["pages_waiting_for_javascript"] == 0
    assert report["render_qa"]["recovered_by_browser"] == 1
    assert "shop.test" not in str(report["render_qa"])


def test_render_coverage_report_groups_by_priority_without_raw_urls(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    rendered_page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "created_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "finished_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "stats": {
                "render_attempted": 3,
                "render_succeeded": 1,
                "render_required": 1,
                "render_budget_exhausted": 1,
                "render_priority_high": 2,
                "render_priority_low": 1,
            },
        }
    )
    db.crawl_job_urls.insert_many(
        [
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_normalized": "https://shop.test/produit/laptop/",
                "url_key": "https://shop.test/produit/laptop/",
                "state": "FETCHED",
                "fetch_backend": "playwright",
                "render_attempted": True,
                "render_priority": "high",
                "page_id": rendered_page_id,
            },
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_normalized": "https://shop.test/categorie-produit/laptops/",
                "url_key": "https://shop.test/categorie-produit/laptops/",
                "state": "PENDING",
                "error_code": "RENDER_BUDGET_EXHAUSTED",
                "render_attempted": True,
                "render_priority": "high",
            },
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_normalized": "https://shop.test/search/?q=laptop",
                "url_key": "https://shop.test/search/",
                "state": "FAILED",
                "error_code": "RENDER_REQUIRED",
                "render_attempted": True,
                "render_priority": "low",
            },
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_normalized": "https://shop.test/produit/server-error/",
                "url_key": "https://shop.test/produit/server-error/",
                "state": "FAILED",
                "error_code": "HTTP_500",
                "render_priority": "high",
            },
        ]
    )
    db.page_features.insert_one(
        {
            "project_id": project_id,
            "page_id": rendered_page_id,
            "fetch_backend": "playwright",
            "snapshot_quality": {"reliable": True},
        }
    )

    report = get_project_render_coverage_report(project_id, job_id=job_id, db=db)

    assert report["summary"]["attempted"] == 3
    assert report["by_priority"]["high"]["total_urls"] == 3
    assert report["by_priority"]["high"]["recovered_by_browser"] == 1
    assert report["by_priority"]["high"]["capacity_busy"] == 1
    assert report["by_priority"]["high"]["not_loaded_for_other_reasons"] == 1
    assert report["by_priority"]["low"]["still_needs_browser"] == 1
    assert report["by_page_type"]["product"]["total_urls"] == 2
    assert report["by_page_type"]["category"]["capacity_busy"] == 1
    assert report["by_page_type"]["other"]["still_needs_browser"] == 1
    assert report["non_render_failures"]["total"] == 1
    assert report["non_render_failures"]["top_reasons"] == [
        {"code": "server_or_page_error", "label": "Server or page error", "count": 1}
    ]
    assert report["metadata"]["per_url_render_outcomes_complete"] is True
    assert report["acceptance"]["status"] == "needs_render_capacity"
    assert "shop.test" not in str(report)


def test_render_coverage_report_explains_non_render_failures_without_raw_urls(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "created_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "stats": {"render_attempted": 2, "render_required": 1, "render_budget_exhausted": 1},
        }
    )
    db.crawl_job_urls.insert_many(
        [
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_key": "https://shop.test/produit/render-required/",
                "url_normalized": "https://shop.test/produit/render-required/",
                "state": "FAILED",
                "error_code": "RENDER_REQUIRED",
                "render_attempted": True,
                "render_priority": "high",
            },
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_key": "https://shop.test/produit/render-capacity/",
                "url_normalized": "https://shop.test/produit/render-capacity/",
                "state": "FAILED",
                "error_code": "JS_RENDER_BUDGET_EXHAUSTED",
                "render_attempted": True,
                "render_priority": "high",
            },
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_key": "https://shop.test/robots-private/",
                "url_normalized": "https://shop.test/robots-private/",
                "state": "SKIPPED",
                "error_code": "ROBOTS_DISALLOWED",
                "issue_detail": "Blocked by robots.txt",
            },
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_key": "https://shop.test/slow-page/",
                "url_normalized": "https://shop.test/slow-page/",
                "state": "FAILED",
                "error_code": "TIMEOUT",
            },
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_key": "https://shop.test/protected-product/",
                "url_normalized": "https://shop.test/protected-product/",
                "state": "FAILED",
                "http_status": 403,
            },
            {
                "project_id": project_id,
                "job_id": job_id,
                "url_key": "https://shop.test/empty-response/",
                "url_normalized": "https://shop.test/empty-response/",
                "state": "FAILED",
                "error_code": "EMPTY_RESPONSE",
            },
        ]
    )

    report = get_project_render_coverage_report(project_id, job_id=job_id, db=db)

    assert report["non_render_failures"]["total"] == 4
    assert report["non_render_failures"]["summary"] == "4 pages failed for reasons outside JavaScript loading."
    reasons = {row["code"]: row for row in report["non_render_failures"]["top_reasons"]}
    assert reasons["blocked_by_crawl_rules"]["label"] == "Blocked by crawl rules"
    assert reasons["network_or_timeout"]["label"] == "Network or timeout"
    assert reasons["protected_or_blocked_page"]["label"] == "Protected or blocked page"
    assert reasons["empty_or_unsupported_response"]["label"] == "Empty or unsupported response"
    assert "shop.test" not in str(report)
    assert "robots-private" not in str(report)


def test_render_coverage_report_counts_unreliable_rendered_snapshots(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "created_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "stats": {"render_attempted": 1, "render_succeeded": 1, "render_priority_high": 1},
        }
    )
    db.crawl_job_urls.insert_one(
        {
            "project_id": project_id,
            "job_id": job_id,
            "url_normalized": "https://shop.test/produit/fragile/",
            "url_key": "https://shop.test/produit/fragile/",
            "state": "FETCHED",
            "fetch_backend": "playwright",
            "render_attempted": True,
            "render_priority": "high",
            "page_id": page_id,
        }
    )
    db.page_features.insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "fetch_backend": "playwright",
            "snapshot_quality": {"reliable": False},
        }
    )

    report = get_project_render_coverage_report(project_id, job_id=job_id, db=db)

    assert report["by_priority"]["high"]["recovered_by_browser"] == 1
    assert report["by_priority"]["high"]["unreliable_after_browser"] == 1
    assert report["acceptance"]["status"] == "needs_render_qa"


def test_render_coverage_report_marks_legacy_crawl_detail_incomplete(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "created_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "stats": {"render_attempted": 5, "render_succeeded": 5, "render_priority_high": 5},
        }
    )
    db.crawl_job_urls.insert_one(
        {
            "project_id": project_id,
            "job_id": job_id,
            "url_normalized": "https://shop.test/produit/legacy/",
            "url_key": "https://shop.test/produit/legacy/",
            "state": "FETCHED",
        }
    )

    report = get_project_render_coverage_report(project_id, job_id=job_id, db=db)

    assert report["metadata"]["per_url_render_outcomes_known"] == 0
    assert report["metadata"]["expected_render_attempts_from_job_stats"] == 5
    assert report["metadata"]["per_url_render_outcomes_complete"] is False
    assert report["acceptance"]["status"] == "needs_new_crawl_for_detail"
    assert report["acceptance"]["ready_for_bloc_b_qa"] is False


def test_render_coverage_report_treats_retry_attempts_as_complete_detail(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "created_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "stats": {"render_attempted": 3, "render_required": 3, "render_priority_normal": 3},
        }
    )
    db.crawl_job_urls.insert_one(
        {
            "project_id": project_id,
            "job_id": job_id,
            "url_normalized": "https://shop.test/admin/sur-mesure",
            "url_key": "https://shop.test/admin/sur-mesure",
            "state": "FAILED",
            "error_code": "RENDER_REQUIRED",
            "render_attempted": True,
            "render_priority": "normal",
        }
    )

    report = get_project_render_coverage_report(project_id, job_id=job_id, db=db)

    assert report["metadata"]["expected_render_attempts_from_job_stats"] == 3
    assert report["metadata"]["per_url_render_outcomes_known"] == 1
    assert report["metadata"]["per_url_render_outcomes_complete"] is True
    assert report["acceptance"]["status"] == "no_high_priority_pages"


def test_render_coverage_report_explains_recovered_capacity_retry(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "created_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
            "stats": {
                "render_attempted": 2,
                "render_succeeded": 1,
                "render_budget_exhausted": 1,
                "render_priority_high": 2,
            },
        }
    )
    db.crawl_job_urls.insert_one(
        {
            "project_id": project_id,
            "job_id": job_id,
            "url_normalized": "https://shop.test/produit/recovered/",
            "url_key": "https://shop.test/produit/recovered/",
            "state": "FETCHED",
            "fetch_backend": "playwright",
            "render_attempted": True,
            "render_priority": "high",
            "page_id": page_id,
        }
    )

    report = get_project_render_coverage_report(project_id, job_id=job_id, db=db)

    assert report["by_priority"]["high"]["capacity_busy"] == 0
    assert report["summary"]["capacity_busy"] == 1
    assert report["acceptance"]["status"] == "ready"
    assert any("no final URL remains blocked by capacity" in note for note in report["acceptance"]["notes"])


def test_worker_heartbeat_status_is_not_unknown(test_env):
    db = get_db()
    mark_worker_heartbeat("gsc_sync", status="running", db=db)

    payload = get_project_observability_funnel(str(ObjectId()), db=db)

    assert payload["worker_heartbeats"]["gsc_sync"]["status"] == "running"
    assert payload["worker_heartbeats"]["crawl"]["status"] in {"not_started", "running", "disabled", "stopped"}
    assert "unknown" not in str(payload["worker_heartbeats"]).lower()


def test_recommendation_mix_derives_outcomes_for_legacy_unenriched_actions(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.actions.insert_many(
        [
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": page_id,
                "page_type": "article",
                "type": "ADD_TLDR_SUMMARY",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "unknown"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": page_id,
                "page_type": "product",
                "type": "PRODUCT_SCHEMA_QUALITY",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": page_id,
                "page_type": "support",
                "type": "SET_HTML_LANG",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {},
            },
        ]
    )

    report = get_project_recommendation_mix_report(project_id, db=db)

    outcomes = report["distributions"]["by_business_outcome"]
    assert {"key": "ai_citation_readiness", "count": 1} in outcomes
    assert {"key": "structured_data_quality", "count": 1} in outcomes
    assert {"key": "technical_foundation", "count": 1} in outcomes
    assert all(item["key"] != "unknown" for item in outcomes)


def test_publishability_diagnostic_separates_publishable_from_measurable(test_env):
    from app.services.observability import get_project_publishability_diagnostic

    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    measured_page_id = str(ObjectId())
    unmeasured_page_id = str(ObjectId())
    manual_page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.google_connections.insert_one(
        {
            "project_id": project_id,
            "status": "CONNECTED",
            "gsc_property_url": "sc-domain:example.test",
            "last_sync_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.gsc_metrics_latest.insert_one(
        {"project_id": project_id, "page_id": measured_page_id, "clicks": 3, "impressions": 80}
    )
    db.actions.insert_many(
        [
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": measured_page_id,
                "page_type": "category",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "product_category_growth"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": unmeasured_page_id,
                "page_type": "category",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "product_category_growth"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": manual_page_id,
                "page_type": "product",
                "type": "PRODUCT_SCHEMA_QUALITY",
                "status": "PROPOSED",
                "payload": {"manual_only": True},
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "structured_data_quality"},
            },
        ]
    )

    report = get_project_publishability_diagnostic(project_id, db=db)

    assert report["totals"]["visible"] == 3
    assert report["totals"]["publishable"] == 2
    assert report["totals"]["measurable"] == 1
    assert report["totals"]["publishable_and_measurable"] == 1
    assert report["totals"]["publishable_not_measurable"] == 1
    assert report["totals"]["not_publishable_not_measurable"] == 1
    assert {"key": "measurable", "count": 1} in report["gsc"]["measurement_state_counts"]
    assert {"key": "no_search_console_data_for_page", "count": 2} in report["gsc"]["measurement_state_counts"]
    assert report["publishability_gap"]["top_reasons"][0]["code"] == "schema_preview_only"
    serialized = str(report).lower()
    assert "sc-domain" not in serialized
    assert "example.test" not in serialized


def test_publishability_diagnostic_explains_alt_text_blockers(test_env):
    from app.services.observability import get_project_publishability_diagnostic

    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    stale_gate_page_id = str(ObjectId())
    unresolved_media_page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
            "stats": {"actions_created": 2},
        }
    )
    db.actions.insert_many(
        [
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": stale_gate_page_id,
                "page_type": "product",
                "type": "ADD_ALT_TEXT",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": False,
                    "support_mode": "auto_supported",
                    "items": [{"suggested_alt": "Product"}],
                    "targets": [{"media_id": "123", "proposed_alt": "Product"}],
                },
                "quality_gate": {"visible": True, "publish_eligible": False},
                "business_context": {"outcome": "image_accessibility"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": unresolved_media_page_id,
                "page_type": "product",
                "type": "ADD_ALT_TEXT",
                "status": "PROPOSED",
                "payload": {},
                "quality_gate": {"visible": True, "publish_eligible": False},
                "business_context": {"outcome": "image_accessibility"},
            },
        ]
    )

    report = get_project_publishability_diagnostic(project_id, db=db)

    reasons = report["publishability_gap"]["top_reasons"]
    assert {"code": "quality_gate_needs_refresh", "label": "Needs a fresh audit before it can be published", "scope": "page_action", "count": 1} in reasons
    assert {"code": "media_target_not_resolved", "label": "Image is not matched to a site media item yet", "scope": "page_action", "count": 1} in reasons


def test_media_mapping_diagnostic_classifies_alt_text_read_only(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    confirmed_page_id = str(ObjectId())
    unresolved_page_id = str(ObjectId())
    logo_page_id = str(ObjectId())
    review_page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.cms_page_mappings.insert_one(
        {
            "project_id": project_id,
            "page_id": confirmed_page_id,
            "url": "https://shop.test/produit/laptop/",
            "cms_resource_type": "product",
            "cms_media": [
                {
                    "media_id": "501",
                    "source_url": "https://shop.test/wp-content/uploads/2026/04/laptop.jpg",
                    "alt_text": "",
                },
                {
                    "media_id": "502",
                    "source_url": "https://shop.test/wp-content/uploads/2026/04/laptop-side.jpg",
                    "alt_text": "",
                    "name": "Lenovo ThinkPad side view",
                }
            ],
        }
    )
    db.actions.insert_many(
        [
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": confirmed_page_id,
                "page_type": "product",
                "url": "https://shop.test/produit/laptop/",
                "type": "ADD_ALT_TEXT",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": False,
                    "support_mode": "auto_supported",
                    "targets": [
                        {
                            "media_id": "501",
                            "img_src": "https://shop.test/wp-content/uploads/2026/04/laptop-300x300.jpg",
                            "current_alt": "",
                            "proposed_alt": "Lenovo ThinkPad laptop",
                        },
                        {
                            "media_id": "502",
                            "img_src": "https://shop.test/wp-content/uploads/2026/04/laptop-side-300x300.jpg",
                            "current_alt": "",
                        }
                    ],
                },
                "quality_gate": {"visible": True, "publish_eligible": False},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": unresolved_page_id,
                "page_type": "product",
                "url": "https://shop.test/produit/tablet/",
                "type": "ADD_ALT_TEXT",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": True,
                    "items": [
                        {
                            "img_src": "https://shop.test/wp-content/uploads/2026/04/tablet.jpg",
                            "suggested_alt": "Samsung tablet",
                        }
                    ],
                },
                "quality_gate": {"visible": True, "publish_eligible": False},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": logo_page_id,
                "page_type": "category",
                "url": "https://shop.test/categorie/tablets/",
                "type": "ADD_ALT_TEXT",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": True,
                    "items": [
                        {
                            "img_src": "https://cdn.shop.test/assets/logo.png",
                            "suggested_alt": "Logo",
                        }
                    ],
                },
                "quality_gate": {"visible": True, "publish_eligible": False},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": review_page_id,
                "page_type": "product",
                "url": "https://shop.test/produit/phone/",
                "type": "ADD_ALT_TEXT",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": True,
                    "items": [
                        {
                            "wp_media_id": "777",
                            "img_src": "https://shop.test/wp-content/uploads/2026/04/phone.jpg",
                            "suggested_alt": "iPhone case",
                        }
                    ],
                },
                "quality_gate": {"visible": True, "publish_eligible": False},
            },
        ]
    )

    report = get_project_media_mapping_diagnostic(project_id, db=db)

    assert report["read_only"] is True
    assert report["totals"]["actions"] == 4
    assert report["totals"]["items"] == 5
    assert report["totals"]["confirmed_wordpress_media"] == 2
    assert report["totals"]["unmatched_images"] == 3
    assert report["totals"]["effective_suggestion_present"] == 4
    assert report["totals"]["effective_suggestion_missing"] == 1
    assert any(item["key"] == "publishable_candidate" and item["label"] == "Image matched to WordPress media" and item["count"] == 2 for item in report["classification"])
    assert any(item["key"] == "needs_media_mapping" and item["label"] == "Needs media match" and item["count"] == 1 for item in report["classification"])
    assert any(item["key"] == "diagnostic_only" and item["label"] == "Diagnostic only" and item["count"] == 1 for item in report["classification"])
    assert any(item["key"] == "review_ready" and item["label"] == "Needs manual review" and item["count"] == 1 for item in report["classification"])
    assert any(item["key"] == "likely_brand_or_decorative_asset" and item["label"] == "Likely logo or decorative image" and item["count"] == 1 for item in report["top_reasons"])
    assert any(item["key"] == "no_confirmed_wordpress_media" and item["label"] == "Image is not matched to WordPress media yet" and item["count"] == 3 for item in report["top_reasons"])
    assert any(item["key"] == "suggestion_from_existing_payload" and item["count"] == 3 for item in report["suggestion_sources"])
    assert any(item["key"] == "suggestion_from_wordpress_media_name" and item["count"] == 1 for item in report["suggestion_sources"])
    serialized = str(report).lower()
    assert "https://" not in serialized
    assert "shop.test" not in serialized


def test_product_schema_diagnostic_groups_review_states_without_urls(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime.now(timezone.utc),
            "stats": {"actions_created": 3},
        }
    )
    db.actions.insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": str(ObjectId()),
                "page_type": "product",
                "url": "https://shop.test/products/needs-price",
                "type": "PRODUCT_SCHEMA_QUALITY",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": True,
                    "schema_preview": {
                        "blockers": ["missing_visible_price", "missing_visible_currency"],
                        "jsonld": {"@type": "Product", "name": "Needs price"},
                        "included_fields": ["Product.name"],
                        "excluded_fields": [{"field": "Offer.price", "reason": "Price was not verified."}],
                    },
                },
                "quality_gate": {"visible": True, "publish_eligible": True},
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": str(ObjectId()),
                "page_type": "product",
                "url": "https://shop.test/products/ready",
                "type": "PRODUCT_SCHEMA_QUALITY",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": True,
                    "schema_preview": {
                        "preview_only": True,
                        "schema_write_ready": False,
                        "offer_preview_available": True,
                        "offer_preview_full": True,
                        "blockers": [],
                        "jsonld": {"@type": "Product", "offers": {"price": "1299.900", "priceCurrency": "TND", "availability": "https://schema.org/InStock"}},
                        "included_fields": ["Offer.price", "Offer.priceCurrency", "Offer.availability"],
                        "excluded_fields": [{"field": "AggregateRating", "reason": "Ratings are never inferred."}],
                    },
                },
                "quality_gate": {"visible": True, "publish_eligible": True},
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": str(ObjectId()),
                "page_type": "product",
                "url": "https://shop.test/products/incomplete",
                "type": "PRODUCT_SCHEMA_QUALITY",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": True,
                    "jsonld_types": ["Product"],
                    "missing_schema_fields": ["Offer.price"],
                    "schema_preview": {
                        "blockers": [],
                        "jsonld": {"@type": "Product", "name": "Incomplete"},
                    },
                },
                "quality_gate": {"visible": True, "publish_eligible": True},
            },
        ]
    )

    report = get_project_product_schema_diagnostic(project_id, db=db)

    assert report["read_only"] is True
    assert report["totals"]["actions"] == 3
    assert report["totals"]["previews_with_jsonld"] == 3
    assert report["totals"]["offer_preview_available"] == 1
    assert report["totals"]["offer_preview_full"] == 1
    assert report["totals"]["schema_write_ready"] == 0
    assert report["totals"]["publishable"] == 0
    assert {"key": "needs_verified_product_data", "label": "Needs verified product data", "count": 1} in report["states"]
    assert {"key": "ready_for_schema_review", "label": "Ready for Product Schema review", "count": 1} in report["states"]
    assert {
        "key": "existing_schema_incomplete",
        "label": "Existing Product Schema is incomplete",
        "count": 1,
    } in report["states"]
    assert any(item["key"] == "missing_visible_price" and item["label"] == "Price is not verified" for item in report["top_reasons"])
    assert {"key": "Offer.price", "count": 1} in report["included_fields"]
    assert {"key": "Offer.availability", "count": 1} in report["included_fields"]
    assert {"key": "Offer.price", "count": 1} in report["excluded_fields"]
    assert report["field_coverage"]["price"] == 1
    assert report["field_coverage"]["price_currency"] == 1
    assert report["field_coverage"]["availability"] == 1
    assert report["field_coverage"]["rating_review_excluded"] == 1
    assert any("Full Offer preview" in item for item in report["interpretation"])
    serialized = str(report).lower()
    assert "https://" not in serialized
    assert "shop.test" not in serialized


def test_publishability_diagnostic_includes_media_mapping_summary(test_env):
    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.actions.insert_one(
        {
            "project_id": project_id,
            "source_job_id": job_id,
            "page_id": page_id,
            "page_type": "product",
            "type": "ADD_ALT_TEXT",
            "status": "PROPOSED",
            "payload": {"items": [{"img_src": "https://shop.test/img.jpg", "suggested_alt": "Product photo"}]},
            "quality_gate": {"visible": True, "publish_eligible": False},
        }
    )

    from app.services.observability import get_project_publishability_diagnostic

    report = get_project_publishability_diagnostic(project_id, db=db)

    assert report["media_mapping"]["read_only"] is True
    assert report["media_mapping"]["totals"]["actions"] == 1
    assert report["media_mapping"]["totals"]["items"] == 1


def test_publishability_diagnostic_uses_schema_preview_over_legacy_missing_fields(test_env):
    from app.services.observability import get_project_publishability_diagnostic

    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.actions.insert_one(
        {
            "project_id": project_id,
            "source_job_id": job_id,
            "page_id": page_id,
            "page_type": "product",
            "type": "PRODUCT_SCHEMA_QUALITY",
            "status": "PROPOSED",
            "payload": {
                "manual_only": True,
                "missing_schema_fields": ["Offer.price", "Offer.priceCurrency"],
                "schema_preview": {
                    "blockers": [],
                    "jsonld": {"offers": {"price": "1299.900", "priceCurrency": "TND"}},
                },
            },
            "quality_gate": {"visible": True, "publish_eligible": True},
            "business_context": {"outcome": "structured_data_quality"},
        }
    )

    report = get_project_publishability_diagnostic(project_id, db=db)

    assert report["publishability_gap"]["top_reasons"][0]["code"] == "schema_write_path_disabled"
    assert report["capabilities"]["visible"] == 1
    assert report["capabilities"]["reviewable"] == 1
    assert report["capabilities"]["publishable"] == 0
    assert report["capabilities"]["not_measurement_ready"] == 1
    assert report["product_schema"]["totals"]["schema_write_ready"] == 0
    assert report["product_schema"]["totals"]["publishable"] == 0
    assert report["sanity_checks"]["passed"] is True
    assert all(item["count"] == 0 for item in report["sanity_checks"]["details"])


def test_publishability_diagnostic_uses_verified_cms_offer_facts(test_env):
    from app.services.observability import get_project_publishability_diagnostic

    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.page_features.insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "fact_bank": {
                "facts": {
                    "price": {"value": "1299.900", "source": "woocommerce_rest_readonly", "confidence": "high"},
                    "price_currency": {"value": "TND", "source": "woocommerce_rest_readonly", "confidence": "high"},
                }
            },
        }
    )
    db.actions.insert_one(
        {
            "project_id": project_id,
            "source_job_id": job_id,
            "page_id": page_id,
            "page_type": "product",
            "type": "PRODUCT_SCHEMA_QUALITY",
            "status": "PROPOSED",
            "payload": {
                "manual_only": True,
                "missing_schema_fields": ["Offer.price", "Offer.priceCurrency"],
                "schema_preview": {
                    "blockers": ["missing_visible_price", "missing_visible_currency"],
                    "jsonld": {},
                },
            },
            "quality_gate": {"visible": True, "publish_eligible": True},
            "business_context": {"outcome": "structured_data_quality"},
        }
    )

    report = get_project_publishability_diagnostic(project_id, db=db)

    assert report["publishability_gap"]["top_reasons"][0]["code"] == "schema_write_path_disabled"


def test_publishability_diagnostic_reports_sanity_check_failures(test_env):
    from app.services.observability import get_project_publishability_diagnostic

    db = get_db()
    project_id = str(ObjectId())
    job_id = str(ObjectId())
    execution_id = str(ObjectId())
    db.crawl_jobs.insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
        }
    )
    db.actions.insert_many(
        [
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": str(ObjectId()),
                "page_type": "category",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "quality_gate": {"visible": False, "publish_eligible": True},
                "business_context": {"outcome": "product_category_growth"},
            },
            {
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": str(ObjectId()),
                "page_type": "product",
                "type": "PRODUCT_SCHEMA_QUALITY",
                "status": "PROPOSED",
                "quality_gate": {"visible": True, "publish_eligible": True},
                "payload": {
                    "schema_preview": {
                        "preview_only": True,
                        "schema_write_ready": True,
                        "jsonld": {"@type": "Product"},
                        "field_sources": {
                            "Offer.price": {
                                "field": "price",
                                "source": "weak_extract",
                                "confidence": "low",
                            }
                        },
                    }
                },
                "business_context": {"outcome": "structured_data_quality"},
            },
        ]
    )
    db.measurement_jobs.insert_many(
        [
            {"project_id": project_id, "execution_id": execution_id, "status": "validated"},
            {"project_id": project_id, "execution_id": str(ObjectId()), "status": "pending"},
        ]
    )

    report = get_project_publishability_diagnostic(project_id, db=db)
    sanity = {item["code"]: item for item in report["sanity_checks"]["details"]}

    assert report["sanity_checks"]["passed"] is False
    assert sanity["publishable_but_not_visible"]["count"] == 1
    assert sanity["measured_without_applied_execution"]["count"] == 1
    assert sanity["measurement_pending_without_applied_execution"]["count"] == 1
    assert sanity["product_schema_publishable"]["count"] == 1
    assert sanity["product_schema_write_ready"]["count"] == 1
    assert sanity["low_confidence_schema_preview_fact"]["count"] == 1


def test_observability_funnel_uses_latest_completed_scan_scope(test_env):
    db = get_db()
    project_id = str(ObjectId())
    old_job_id = str(ObjectId())
    latest_job_id = str(ObjectId())
    post_apply_job_id = str(ObjectId())
    old_page_id = str(ObjectId())
    latest_page_id = str(ObjectId())
    post_apply_page_id = str(ObjectId())
    superseded_page_id = str(ObjectId())
    db.crawl_jobs.insert_many(
        [
            {
                "_id": ObjectId(old_job_id),
                "project_id": project_id,
                "status": "DONE",
                "source": "site_scan",
                "finished_at": datetime(2026, 5, 1, tzinfo=timezone.utc),
                "stats": {"actions_created": 1},
            },
            {
                "_id": ObjectId(latest_job_id),
                "project_id": project_id,
                "status": "DONE",
                "source": "site_scan",
                "finished_at": datetime(2026, 5, 2, tzinfo=timezone.utc),
                "stats": {"actions_created": 2},
            },
            {
                "_id": ObjectId(post_apply_job_id),
                "project_id": project_id,
                "status": "DONE",
                "source": "post_apply_recrawl",
                "finished_at": datetime(2026, 5, 3, tzinfo=timezone.utc),
                "stats": {"actions_created": 1},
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
            {
                "project_id": project_id,
                "page_id": post_apply_page_id,
                "source_job_id": post_apply_job_id,
                "type": "UPDATE_META_DESCRIPTION",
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
