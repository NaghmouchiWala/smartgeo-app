from __future__ import annotations

from datetime import date, timedelta, datetime, timezone
from bson import ObjectId

from app.services.mongo import get_db

def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup(client, *, name: str, email: str, password: str) -> str:
    res = client.post("/auth/signup", json={"name": name, "email": email, "password": password})
    assert res.status_code == 201, res.text
    return res.json()["access_token"]


def _create_project(client, *, token: str, name: str, base_url: str) -> str:
    res = client.post("/projects", headers=_auth_headers(token), json={"name": name, "base_url": base_url})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _create_page(client, *, token: str, project_id: str, url: str, html: str) -> str:
    res = client.post(
        "/pages/",
        headers=_auth_headers(token),
        json={"project_id": project_id, "url": url, "html": html, "source": "manual"},
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


def _extract_and_audit(client, *, token: str, page_id: str) -> None:
    features_res = client.post(f"/features/pages/{page_id}/extract", headers=_auth_headers(token))
    assert features_res.status_code == 200, features_res.text

    audit_res = client.post(f"/audit/pages/{page_id}", headers=_auth_headers(token))
    assert audit_res.status_code == 200, audit_res.text


def _insert_prioritized_action(
    *,
    project_id: str,
    page_id: str,
    url: str,
    status: str,
    updated_at: datetime,
    action_type: str = "UPDATE_TITLE",
    rationale: str | None = None,
    problem_summary: str | None = None,
    value_summary: str | None = None,
) -> str:
    action_id = ObjectId()
    get_db()["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "url": url,
            "type": action_type,
            "status": status,
            "payload": {"current": "Old", "proposed": "New"},
            "rationale": rationale,
            "problem_summary": problem_summary,
            "value_summary": value_summary,
            "created_at": updated_at,
            "updated_at": updated_at,
        }
    )
    return str(action_id)


def test_actions_prioritized_supports_status_all(client):
    token = _signup(client, name="Dashboard A", email="dashboard_a@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Dash Project", base_url="https://example.com")
    page_id = _create_page(
        client,
        token=token,
        project_id=project_id,
        url="https://example.com/landing",
        html="<html><body><h1>Landing</h1></body></html>",
    )
    _extract_and_audit(client, token=token, page_id=page_id)

    proposed = client.get(
        "/actions/prioritized",
        headers=_auth_headers(token),
        params={"project_id": project_id, "status": "PROPOSED", "limit": 50, "offset": 0},
    )
    assert proposed.status_code == 200, proposed.text
    proposed_items = proposed.json()["items"]
    assert proposed_items, "Expected at least one proposed action"

    first_action_id = proposed_items[0]["id"]
    get_db()["actions"].update_one(
        {"_id": ObjectId(first_action_id), "project_id": project_id},
        {"$set": {"status": "APPROVED", "approved_at": datetime.now(timezone.utc)}},
    )

    all_res = client.get(
        "/actions/prioritized",
        headers=_auth_headers(token),
        params={"project_id": project_id, "status": "ALL", "limit": 100, "offset": 0},
    )
    assert all_res.status_code == 200, all_res.text
    payload = all_res.json()
    assert payload["status"] == "ALL"
    statuses = {item["status"] for item in payload["items"]}
    assert "APPROVED" in statuses
    assert "PROPOSED" in statuses or len(payload["items"]) >= 1

    scoped_all_res = client.get(
        f"/projects/{project_id}/actions/prioritized",
        headers=_auth_headers(token),
        params={"status": "ALL", "limit": 100, "offset": 0},
    )
    assert scoped_all_res.status_code == 200, scoped_all_res.text
    scoped_payload = scoped_all_res.json()
    assert scoped_payload["status"] == "ALL"
    assert isinstance(scoped_payload["items"], list)
    assert [item["id"] for item in scoped_payload["items"]] == [item["id"] for item in payload["items"]]
    assert "status_counts" in scoped_payload


def test_project_dashboard_endpoints_return_expected_shapes(client):
    token = _signup(client, name="Dashboard B", email="dashboard_b@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Dash Project B", base_url="https://example.org")

    page_id = _create_page(
        client,
        token=token,
        project_id=project_id,
        url="https://example.org/services",
        html="<html><head><title>Services</title></head><body><h1>Services</h1></body></html>",
    )
    _extract_and_audit(client, token=token, page_id=page_id)

    metrics_day = date.today() - timedelta(days=6)
    gsc_res = client.post(
        f"/gsc/pages/{page_id}/metrics",
        headers=_auth_headers(token),
        json={
            "clicks": 120,
            "impressions": 2400,
            "ctr": 0.05,
            "position": 4.3,
            "metrics_date": metrics_day.isoformat(),
        },
    )
    assert gsc_res.status_code == 200, gsc_res.text

    pages_res = client.get(
        f"/projects/{project_id}/pages",
        headers=_auth_headers(token),
        params={"limit": 20, "offset": 0},
    )
    assert pages_res.status_code == 200, pages_res.text
    pages_payload = pages_res.json()
    assert "items" in pages_payload
    assert "total" in pages_payload
    assert "summary" in pages_payload
    assert "limit" in pages_payload
    assert "offset" in pages_payload
    assert pages_payload["items"], "Expected at least one page in project snapshot"
    first_page = pages_payload["items"][0]
    for expected in ("id", "url", "title", "seo_score", "health_status", "issues_count", "clicks", "impressions"):
        assert expected in first_page

    overview_res = client.get(f"/projects/{project_id}/stats/overview", headers=_auth_headers(token))
    assert overview_res.status_code == 200, overview_res.text
    overview_payload = overview_res.json()
    assert "seo_health_score" in overview_payload
    assert "kpis" in overview_payload
    assert "quick_wins" in overview_payload
    assert "indexability_summary" in overview_payload
    assert "measured_impact" in overview_payload
    assert "search_visibility" in overview_payload
    traffic_by_day = {item["date"]: item for item in overview_payload["traffic_trend"]}
    assert traffic_by_day[metrics_day.isoformat()]["clicks"] == 120
    assert traffic_by_day[metrics_day.isoformat()]["impressions"] == 2400

    insights_res = client.get(f"/projects/{project_id}/insights/performance", headers=_auth_headers(token))
    assert insights_res.status_code == 200, insights_res.text
    insights_payload = insights_res.json()
    assert "kpis" in insights_payload
    assert "weekly_performance" in insights_payload
    assert "top_pages" in insights_payload

    audit_res = client.get(f"/projects/{project_id}/audit/summary", headers=_auth_headers(token))
    assert audit_res.status_code == 200, audit_res.text
    audit_payload = audit_res.json()
    assert "audit_score" in audit_payload
    assert "issues_by_severity" in audit_payload
    assert "issue_details" in audit_payload
    assert "indexability_summary" in audit_payload

    counts_res = client.get(f"/projects/{project_id}/stats/counts", headers=_auth_headers(token))
    assert counts_res.status_code == 200, counts_res.text
    counts_payload = counts_res.json()
    assert "pending_actions" in counts_payload
    assert "total_pages" in counts_payload
    assert "active_crawls" in counts_payload

    impact_res = client.get(f"/projects/{project_id}/impact-summary", headers=_auth_headers(token))
    assert impact_res.status_code == 200, impact_res.text
    impact_payload = impact_res.json()
    assert "status" in impact_payload
    assert "window_days" in impact_payload
    assert "measured_pages_count" in impact_payload


def test_sidebar_counts_use_latest_completed_scan_actions(client):
    token = _signup(client, name="Dashboard Counts", email="dashboard_counts@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Dash Counts", base_url="https://counts.example")
    db = get_db()
    old_job_id = ObjectId()
    latest_job_id = ObjectId()
    post_apply_job_id = ObjectId()
    now = datetime.now(timezone.utc)
    db["crawl_jobs"].insert_many(
        [
            {
                "_id": old_job_id,
                "project_id": project_id,
                "status": "DONE",
                "source": "site_scan",
                "stats": {"actions_created": 2},
                "finished_at": now - timedelta(days=1),
                "updated_at": now - timedelta(days=1),
            },
            {
                "_id": latest_job_id,
                "project_id": project_id,
                "status": "DONE",
                "source": "site_scan",
                "stats": {"actions_created": 1},
                "finished_at": now,
                "updated_at": now,
            },
            {
                "_id": post_apply_job_id,
                "project_id": project_id,
                "status": "DONE",
                "source": "post_apply_recrawl",
                "stats": {"actions_created": 5},
                "finished_at": now + timedelta(minutes=5),
                "updated_at": now + timedelta(minutes=5),
            },
        ]
    )
    db["actions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": str(ObjectId()),
                "url": "https://counts.example/old",
                "type": "UPDATE_TITLE",
                "status": "PROPOSED",
                "source_job_id": str(old_job_id),
                "created_at": now - timedelta(days=1),
                "updated_at": now - timedelta(days=1),
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": str(ObjectId()),
                "url": "https://counts.example/latest",
                "type": "UPDATE_TITLE",
                "status": "PROPOSED",
                "source_job_id": str(latest_job_id),
                "created_at": now,
                "updated_at": now,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": str(ObjectId()),
                "url": "https://counts.example/post-apply",
                "type": "UPDATE_TITLE",
                "status": "PROPOSED",
                "source_job_id": str(post_apply_job_id),
                "created_at": now + timedelta(minutes=5),
                "updated_at": now + timedelta(minutes=5),
            },
        ]
    )

    counts_res = client.get(f"/projects/{project_id}/stats/counts", headers=_auth_headers(token))

    assert counts_res.status_code == 200, counts_res.text
    assert counts_res.json()["pending_actions"] == 1


def test_actions_prioritized_includes_cms_resource_type_when_mapping_exists(client):
    token = _signup(client, name="Dashboard E", email="dashboard_e@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Dash Project E", base_url="https://example.store")

    page_id = _create_page(
        client,
        token=token,
        project_id=project_id,
        url="https://example.store/products/widget",
        html="<html><head><title>Widget</title></head><body><h1>Widget</h1></body></html>",
    )
    _extract_and_audit(client, token=token, page_id=page_id)

    get_db()["cms_page_mappings"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.store/products/widget",
            "cms_type": "wordpress",
            "cms_resource_type": "product",
            "cms_resource_id": "501",
            "cms_resource_slug": "widget",
            "cms_title": "Widget",
            "sync_status": "SYNCED",
        }
    )

    prioritized_res = client.get(
        "/actions/prioritized",
        headers=_auth_headers(token),
        params={"project_id": project_id, "status": "PROPOSED", "limit": 50, "offset": 0},
    )
    assert prioritized_res.status_code == 200, prioritized_res.text
    payload = prioritized_res.json()
    assert payload["items"], "Expected prioritized actions"
    assert any(item.get("cms_resource_type") == "product" for item in payload["items"])


def test_project_prioritized_actions_support_search_sort_and_pagination(client):
    token = _signup(client, name="Dashboard F", email="dashboard_f@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Dash Project F", base_url="https://example.search")

    page_a = str(ObjectId())
    page_b = str(ObjectId())
    page_c = str(ObjectId())
    now = datetime.now(timezone.utc)

    _insert_prioritized_action(
        project_id=project_id,
        page_id=page_a,
        url="https://example.search/blog/beats-battery-life",
        status="PROPOSED",
        updated_at=now - timedelta(hours=3),
        problem_summary="Battery life entity is missing from the title",
        value_summary="Add battery life to better match the article intent",
    )
    _insert_prioritized_action(
        project_id=project_id,
        page_id=page_b,
        url="https://example.search/guides/payment-tracking",
        status="PROPOSED",
        updated_at=now - timedelta(hours=1),
        problem_summary="Tracking guide title could be clearer",
        value_summary="Highlight the payment tracking workflow",
    )
    _insert_prioritized_action(
        project_id=project_id,
        page_id=page_c,
        url="https://example.search/category/headphones",
        status="APPROVED",
        updated_at=now - timedelta(hours=2),
        problem_summary="Category title needs stronger commercial framing",
        value_summary="Improve category title click-through",
    )

    get_db()["gsc_metrics_latest"].insert_many(
        [
            {"_id": ObjectId(), "project_id": project_id, "page_id": page_a, "clicks": 33, "impressions": 400, "position": 8.2},
            {"_id": ObjectId(), "project_id": project_id, "page_id": page_b, "clicks": 8, "impressions": 120, "position": 10.4},
            {"_id": ObjectId(), "project_id": project_id, "page_id": page_c, "clicks": 19, "impressions": 250, "position": 5.1},
        ]
    )

    search_res = client.get(
        f"/projects/{project_id}/actions/prioritized",
        headers=_auth_headers(token),
        params={
            "status": "PROPOSED",
            "search": "battery",
            "sort_by": "clicks",
            "sort_dir": "desc",
            "limit": 10,
            "offset": 0,
        },
    )
    assert search_res.status_code == 200, search_res.text
    search_payload = search_res.json()
    assert search_payload["total"] == 1
    assert len(search_payload["items"]) == 1
    assert search_payload["items"][0]["url"] == "https://example.search/blog/beats-battery-life"
    assert search_payload["sorted_by"] == "clicks"
    assert search_payload["sort_dir"] == "desc"
    assert search_payload["status_counts"]["ALL"] == 3

    paged_res = client.get(
        f"/projects/{project_id}/actions/prioritized",
        headers=_auth_headers(token),
        params={
            "status": "ALL",
            "sort_by": "updated_at",
            "sort_dir": "desc",
            "limit": 1,
            "offset": 1,
        },
    )
    assert paged_res.status_code == 200, paged_res.text
    paged_payload = paged_res.json()
    assert paged_payload["total"] == 3
    assert len(paged_payload["items"]) == 1
    assert paged_payload["items"][0]["url"] == "https://example.search/category/headphones"


def test_prioritized_actions_treat_synced_gsc_error_as_connected_page_no_data(client):
    token = _signup(client, name="GSC Connected", email="dashboard_gsc_connected@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Dash GSC", base_url="https://example.gsc")
    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    _insert_prioritized_action(
        project_id=project_id,
        page_id=page_id,
        url="https://example.gsc/product/widget",
        status="PROPOSED",
        updated_at=now,
        action_type="UPDATE_META_DESCRIPTION",
        problem_summary="Meta description is missing",
        value_summary="Add a page-specific meta description",
    )
    get_db()["google_connections"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "user_id": str(ObjectId()),
            "gsc_property_url": "sc-domain:example.gsc",
            "status": "ERROR",
            "sync_error": "Last sync failed",
            "last_sync_at": now,
            "sync_in_progress": False,
            "created_at": now,
            "updated_at": now,
        }
    )

    res = client.get(
        f"/projects/{project_id}/actions/prioritized",
        headers=_auth_headers(token),
        params={"status": "PROPOSED", "limit": 10, "offset": 0},
    )

    assert res.status_code == 200, res.text
    item = res.json()["items"][0]
    assert item["search_console_status"] == "synced_no_page_data"
    assert item["search_console_message"] == "No Search Console data for this page yet"


def test_project_dashboard_endpoints_are_isolated(client):
    token_a = _signup(client, name="Dashboard C", email="dashboard_c@example.com", password="password123")
    token_b = _signup(client, name="Dashboard D", email="dashboard_d@example.com", password="password123")

    project_b = _create_project(client, token=token_b, name="Project B", base_url="https://example.net")

    pages_res = client.get(f"/projects/{project_b}/pages", headers=_auth_headers(token_a))
    assert pages_res.status_code == 403, pages_res.text

    overview_res = client.get(f"/projects/{project_b}/stats/overview", headers=_auth_headers(token_a))
    assert overview_res.status_code == 403, overview_res.text

    insights_res = client.get(f"/projects/{project_b}/insights/performance", headers=_auth_headers(token_a))
    assert insights_res.status_code == 403, insights_res.text

    audit_res = client.get(f"/projects/{project_b}/audit/summary", headers=_auth_headers(token_a))
    assert audit_res.status_code == 403, audit_res.text

    counts_res = client.get(f"/projects/{project_b}/stats/counts", headers=_auth_headers(token_a))
    assert counts_res.status_code == 403, counts_res.text

    impact_res = client.get(f"/projects/{project_b}/impact-summary", headers=_auth_headers(token_a))
    assert impact_res.status_code == 403, impact_res.text
