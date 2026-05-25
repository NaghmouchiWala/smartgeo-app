from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bson import ObjectId

from app.services.mongo import get_db


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup(client, *, name: str, email: str, password: str) -> dict:
    res = client.post("/auth/signup", json={"name": name, "email": email, "password": password})
    assert res.status_code == 201, res.text
    return res.json()


def _create_project(client, *, token: str, name: str, base_url: str) -> str:
    res = client.post("/projects", headers=_auth_headers(token), json={"name": name, "base_url": base_url})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_observability_summary_aggregates_modes_counts_and_staleness(client):
    auth = _signup(client, name="Obs User", email="obs_user@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Obs Project", base_url="https://example.com")
    db = get_db()
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=8)
    product_page_id = str(ObjectId())
    post_page_id = str(ObjectId())

    db["cms_connections"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "user_id": auth["user"]["id"],
            "cms_type": "wordpress",
            "status": "CONNECTED",
            "capabilities": ["products", "posts", "pages"],
            "seo_provider": "yoast",
            "companion_installed": True,
            "companion_compatible": True,
            "companion_version": "0.2.1",
            "companion_capabilities": ["companion_seo_read", "companion_meta_description_write"],
            "last_sync_at": old,
            "updated_at": old,
            "created_at": old,
        }
    )
    db["cms_page_mappings"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": product_page_id,
                "cms_resource_type": "product",
                "cms_resource_id": "101",
                "updated_at": now,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": post_page_id,
                "cms_resource_type": "post",
                "cms_resource_id": "202",
                "updated_at": now,
            },
        ]
    )
    db["actions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": product_page_id,
                "url": "https://example.com/product/widget",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "APPROVED",
                "payload": {"current": "Old", "proposed": "New"},
                "created_at": now,
                "updated_at": now,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": post_page_id,
                "url": "https://example.com/blog/post",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "APPROVED",
                "payload": {"current": "Old", "proposed": "New"},
                "created_at": now,
                "updated_at": now,
            },
        ]
    )
    db["page_audits"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": post_page_id,
            "action_candidates_total": 10,
            "action_surfaced_total": 4,
            "action_suppressed_total": 6,
            "created_at": now,
            "updated_at": now,
        }
    )
    db["action_executions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "execution_key": "obs-applied",
                "status": "APPLIED",
                "reconcile_needed": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "execution_key": "obs-failed",
                "status": "APPLY_FAILED",
                "error_detail": "Write blocked",
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    res = client.get(
        f"/projects/{project_id}/observability/summary",
        headers=_auth_headers(auth["access_token"]),
    )
    assert res.status_code == 200, res.text
    payload = res.json()

    assert payload["action_mode_distribution"]["companion_enhanced"] == 2
    assert payload["action_mode_distribution"]["auto_safe"] == 0
    assert payload["suppression_rate"] == 0.6
    assert payload["execution_status_counts"]["APPLIED"] == 1
    assert payload["execution_status_counts"]["APPLY_FAILED"] == 1
    assert payload["reconcile_needed_count"] == 1
    assert payload["companion_enabled"] is True
    assert payload["companion_adoption_rate"] == 1.0
    assert payload["stale_sync_count"] == 1
    assert payload["stale_provider_count"] == 1


def test_observability_summary_is_project_scoped(client):
    auth_a = _signup(client, name="Obs A", email="obs_a@example.com", password="password123")
    auth_b = _signup(client, name="Obs B", email="obs_b@example.com", password="password123")
    project_b = _create_project(client, token=auth_b["access_token"], name="Obs B Project", base_url="https://example.org")

    res = client.get(f"/projects/{project_b}/observability/summary", headers=_auth_headers(auth_a["access_token"]))
    assert res.status_code == 403, res.text


def test_observability_summary_counts_actions_beyond_old_5000_cap(client):
    auth = _signup(client, name="Obs Bulk", email="obs_bulk@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Obs Bulk Project", base_url="https://example.com")
    db = get_db()
    now = datetime.now(timezone.utc)

    db["cms_connections"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "user_id": auth["user"]["id"],
            "cms_type": "wordpress",
            "status": "CONNECTED",
            "capabilities": ["posts"],
            "seo_provider": "yoast",
            "companion_installed": False,
            "companion_compatible": False,
            "last_sync_at": now,
            "updated_at": now,
            "created_at": now,
        }
    )

    actions = []
    for index in range(5001):
        page_id = str(ObjectId())
        actions.append(
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "url": f"https://example.com/blog/{index}",
                "type": "UPDATE_TITLE",
                "status": "APPROVED",
                "payload": {"current": "Old", "proposed": "New"},
                "created_at": now,
                "updated_at": now,
            }
        )
    db["actions"].insert_many(actions)

    res = client.get(
        f"/projects/{project_id}/observability/summary",
        headers=_auth_headers(auth["access_token"]),
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["action_mode_distribution"]["auto_safe"] == 5001


def test_render_coverage_endpoint_is_project_scoped_and_sanitized(client):
    auth = _signup(client, name="Render User", email="render_user@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Render Project", base_url="https://example.com")
    db = get_db()
    now = datetime.now(timezone.utc)
    job_id = str(ObjectId())
    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "created_at": now,
            "finished_at": now,
            "stats": {
                "render_attempted": 1,
                "render_succeeded": 1,
                "render_priority_high": 1,
            },
        }
    )
    db["crawl_job_urls"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "job_id": job_id,
            "url_normalized": "https://example.com/produit/private-product/",
            "state": "FETCHED",
            "fetch_backend": "playwright",
            "render_attempted": True,
            "render_priority": "high",
        }
    )

    res = client.get(
        f"/projects/{project_id}/observability/render-coverage?job_id={job_id}",
        headers=_auth_headers(auth["access_token"]),
    )

    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["job_id"] == job_id
    assert payload["by_priority"]["high"]["recovered_by_browser"] == 1
    assert "private-product" not in str(payload)


def test_recommendation_mix_endpoint_reports_latest_scan_without_raw_urls(client):
    auth = _signup(client, name="Mix User", email="mix_user@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Mix Project", base_url="https://example.com")
    db = get_db()
    now = datetime.now(timezone.utc)
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": now,
            "updated_at": now,
            "stats": {"actions_created": 1},
        }
    )
    db["crawl_job_urls"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "job_id": job_id,
            "page_id": page_id,
            "url_key": "private-product-url",
            "url_normalized": "https://example.com/produit/private-product/",
        }
    )
    db["page_features"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "page_type": "product",
            "page_type_confirmed": True,
            "title": "Private Product",
            "h1": "Private Product",
            "snapshot_quality": {"reliable": True},
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "source_job_id": job_id,
            "page_id": page_id,
            "page_type": "product",
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "quality_gate": {"visible": True, "publish_eligible": True},
            "business_context": {"outcome": "product_category_growth"},
        }
    )

    res = client.get(
        f"/projects/{project_id}/observability/recommendation-mix",
        headers=_auth_headers(auth["access_token"]),
    )

    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["latest_completed_job_id"] == job_id
    assert payload["totals"]["visible"] == 1
    assert payload["totals"]["publishable"] == 1
    assert {"key": "commerce", "count": 1} in payload["distributions"]["by_family"]
    serialized = str(payload)
    assert "private-product" not in serialized
    assert "https://example.com" not in serialized


def test_publishability_endpoint_is_project_scoped_and_sanitized(client):
    auth = _signup(client, name="Publishability User", email="publishability@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="Publishability Project",
        base_url="https://example.com",
    )
    db = get_db()
    now = datetime.now(timezone.utc)
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": now,
            "updated_at": now,
            "stats": {"actions_created": 1},
        }
    )
    db["google_connections"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "status": "CONNECTED",
            "gsc_property_url": "sc-domain:example.com",
            "last_sync_at": now,
        }
    )
    db["gsc_metrics_latest"].insert_one(
        {"_id": ObjectId(), "project_id": project_id, "page_id": page_id, "clicks": 1, "impressions": 20}
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "source_job_id": job_id,
            "page_id": page_id,
            "page_type": "product",
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "quality_gate": {"visible": True, "publish_eligible": True},
            "business_context": {"outcome": "product_category_growth"},
        }
    )

    res = client.get(
        f"/projects/{project_id}/observability/publishability",
        headers=_auth_headers(auth["access_token"]),
    )

    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["latest_completed_job_id"] == job_id
    assert payload["totals"]["publishable_and_measurable"] == 1
    assert payload["gsc"]["connected"] is True
    serialized = str(payload)
    assert "sc-domain" not in serialized
    assert "example.com" not in serialized


def test_apply_v0_candidates_endpoint_is_read_only_and_sanitized(client):
    auth = _signup(client, name="Apply V0 User", email="apply_v0@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="Apply V0 Project",
        base_url="https://example.com",
    )
    db = get_db()
    now = datetime.now(timezone.utc)
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    weak_draft_page_id = str(ObjectId())
    unmapped_page_id = str(ObjectId())
    schema_page_id = str(ObjectId())
    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": now,
            "updated_at": now,
            "stats": {"actions_created": 2},
        }
    )
    db["cms_connections"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "user_id": auth["user"]["id"],
            "cms_type": "wordpress",
            "status": "CONNECTED",
            "seo_provider": "native",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["cms_page_mappings"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/blog/private-page",
            "cms_resource_type": "post",
            "cms_resource_id": "101",
            "updated_at": now,
        }
    )
    db["cms_page_mappings"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": weak_draft_page_id,
            "url": "https://example.com/blog/weak-draft-page",
            "cms_resource_type": "post",
            "cms_resource_id": "102",
            "updated_at": now,
        }
    )
    db["google_connections"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "status": "CONNECTED",
            "gsc_property_url": "sc-domain:example.com",
            "last_sync_at": now,
        }
    )
    db["gsc_metrics_latest"].insert_one(
        {"_id": ObjectId(), "project_id": project_id, "page_id": page_id, "clicks": 2, "impressions": 40}
    )
    db["actions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": page_id,
                "page_type": "article",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {
                    "current": "",
                    "proposed": "Comparez Casque Micro Logitech USB Noir sur Example : sensibilite casque et reponse en frequence indiquees sur la fiche. Rayon : casque micro.",
                    "candidate_score": 0.93,
                },
                "quality_gate": {"visible": True, "publish_eligible": True, "payload_safe": True},
                "business_context": {"outcome": "seo_clicks"},
                "priority_score": 88,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": weak_draft_page_id,
                "page_type": "article",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {
                    "current": "",
                    "proposed": "Consultez Casque Micro Logitech USB Noir sur Example : sensibilite casque et reponse en frequence indiquees sur la fiche. Rayon : casque micro.",
                },
                "quality_gate": {"visible": True, "publish_eligible": True, "payload_safe": True},
                "business_context": {"outcome": "seo_clicks"},
                "priority_score": 70,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": unmapped_page_id,
                "page_type": "product",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {
                    "current": "",
                    "proposed": "A concise product search summary with useful details for customers choosing this item.",
                },
                "quality_gate": {"visible": True, "publish_eligible": True, "payload_safe": True},
                "business_context": {"outcome": "seo_clicks"},
                "priority_score": 55,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "source_job_id": job_id,
                "page_id": schema_page_id,
                "page_type": "product",
                "type": "PRODUCT_SCHEMA_QUALITY",
                "status": "PROPOSED",
                "payload": {
                    "manual_only": True,
                    "schema_preview": {
                        "preview_only": True,
                        "schema_write_ready": False,
                        "offer_preview_available": True,
                    },
                },
                "quality_gate": {"visible": True, "publish_eligible": True},
                "business_context": {"outcome": "structured_data_quality"},
            },
        ]
    )

    res = client.get(
        f"/projects/{project_id}/observability/apply-v0-candidates?limit=5",
        headers=_auth_headers(auth["access_token"]),
    )

    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["read_only"] is True
    assert payload["totals"]["supported_action_types_checked"] == 3
    assert payload["totals"]["outside_apply_v0_scope"] == 1
    assert payload["totals"]["ready_for_review"] == 1
    assert payload["totals"]["ready_for_dry_run"] == 0
    assert payload["totals"]["approved_for_dry_run"] == 0
    assert payload["totals"]["first_batch_count"] == 1
    assert payload["first_batch"][0]["action_type"] == "UPDATE_META_DESCRIPTION"
    assert payload["first_batch"][0]["measurement_state"] == "measurable"
    assert payload["first_batch"][0]["dry_run_required"] is True
    assert payload["first_batch"][0]["dry_run_available_now"] is False
    assert payload["first_batch"][0]["approval_required_before_dry_run"] is True
    assert payload["first_batch"][0]["approval_state"] == "needs_approval"
    assert payload["first_batch"][0]["next_step"] == "approve_then_dry_run"
    assert payload["first_batch"][0]["manual_approval_required"] is True
    assert any(item["key"] == "needs_approval" for item in payload["distribution"]["approval_states"])
    assert any(item["key"] == "not_apply_v0_candidate" for item in payload["distribution"]["excluded_reasons"])
    assert any(
        item["key"] == "meta_description_quality_score_missing"
        for item in payload["distribution"]["excluded_reasons"]
    )
    assert any(item["key"] == "outside_v0_scope" for item in payload["distribution"]["excluded_reason_groups"])
    assert any(item["key"] == "wordpress_setup" for item in payload["distribution"]["supported_excluded_reason_groups"])
    assert payload["diagnostic"]["has_previewable_candidates"] is True
    assert payload["diagnostic"]["recommended_next_step"] == "Approve a tiny selected batch and run the dry-run preview."
    assert payload["diagnostic"]["publishability_separation"]["product_schema_in_apply_v0"] is False
    assert payload["diagnostic"]["publishability_separation"]["dry_run_approval_changes_cms"] is False
    assert payload["meta_description_path"]["scope"] == "UPDATE_META_DESCRIPTION only"
    assert payload["meta_description_path"]["safe_write_target"] == 2
    assert payload["meta_description_path"]["needs_companion_seo_target"] == 0
    assert payload["meta_description_path"]["companion"]["seo_write_available"] is False
    serialized = str(payload)
    assert "https://" not in serialized
    assert "example.com" not in serialized
    assert "private-page" not in serialized
    assert "private page summary" not in serialized


def test_media_mapping_endpoint_is_read_only_and_sanitized(client):
    auth = _signup(client, name="Media User", email="media@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="Media Project",
        base_url="https://example.com",
    )
    db = get_db()
    now = datetime.now(timezone.utc)
    job_id = str(ObjectId())
    page_id = str(ObjectId())
    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": now,
            "updated_at": now,
            "stats": {"actions_created": 1},
        }
    )
    db["cms_page_mappings"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/product/widget",
            "cms_resource_type": "product",
            "cms_media": [
                {
                    "media_id": "901",
                    "source_url": "https://example.com/wp-content/uploads/widget.jpg",
                    "alt_text": "",
                }
            ],
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "source_job_id": job_id,
            "page_id": page_id,
            "page_type": "product",
            "url": "https://example.com/product/widget",
            "type": "ADD_ALT_TEXT",
            "status": "PROPOSED",
            "payload": {
                "manual_only": False,
                "targets": [
                    {
                        "media_id": "901",
                        "img_src": "https://example.com/wp-content/uploads/widget.jpg",
                        "current_alt": "",
                        "proposed_alt": "Widget product image",
                    }
                ],
            },
            "quality_gate": {"visible": True, "publish_eligible": False},
        }
    )

    res = client.get(
        f"/projects/{project_id}/observability/media-mapping",
        headers=_auth_headers(auth["access_token"]),
    )

    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["read_only"] is True
    assert payload["totals"]["confirmed_wordpress_media"] == 1
    assert any(
        item["key"] == "publishable_candidate"
        and item["label"] == "Image matched to WordPress media"
        and item["count"] == 1
        for item in payload["classification"]
    )
    serialized = str(payload)
    assert "https://" not in serialized
    assert "example.com" not in serialized


def test_product_schema_endpoint_is_read_only_and_sanitized(client):
    auth = _signup(client, name="Schema User", email="schema@example.com", password="password123")
    project_id = _create_project(
        client,
        token=auth["access_token"],
        name="Schema Project",
        base_url="https://example.com",
    )
    db = get_db()
    now = datetime.now(timezone.utc)
    job_id = str(ObjectId())
    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "status": "DONE",
            "finished_at": now,
            "updated_at": now,
            "stats": {"actions_created": 1},
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "source_job_id": job_id,
            "page_id": str(ObjectId()),
            "page_type": "product",
            "url": "https://example.com/product/private-widget",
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
        }
    )

    res = client.get(
        f"/projects/{project_id}/observability/product-schema",
        headers=_auth_headers(auth["access_token"]),
    )

    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["read_only"] is True
    assert payload["totals"]["actions"] == 1
    assert payload["totals"]["offer_preview_available"] == 1
    assert payload["totals"]["offer_preview_full"] == 1
    assert payload["totals"]["schema_write_ready"] == 0
    assert any(
        item["key"] == "ready_for_schema_review"
        and item["label"] == "Ready for Product Schema review"
        and item["count"] == 1
        for item in payload["states"]
    )
    serialized = str(payload)
    assert "https://" not in serialized
    assert "example.com" not in serialized
