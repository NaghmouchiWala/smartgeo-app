from __future__ import annotations

from datetime import datetime, timezone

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


def _seed_geo_docs(project_id: str, *, page_id: str, url: str, intent: str = "guide") -> None:
    db = get_db()
    now = datetime.now(timezone.utc)
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": url,
            "entities": [{"text": "SEO", "label": "ORG", "start": 0, "end": 3}],
            "entity_type_counts": {"ORG": 1},
            "topics": [{"topic": "seo", "count": 2}],
            "intent": intent,
            "word_count": 120,
            "sentence_count": 8,
            "avg_sentence_length": 15.0,
            "language": "en",
            "embedding": [0.0] * 384,
            "embedding_model": "all-MiniLM-L6-v2",
            "content_hash": "abc123",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["geo_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": url,
            "answer_first_score": 0.6,
            "citation_readiness_score": 0.4,
            "entity_coverage_score": 0.5,
            "freshness_score": 0.4,
            "structure_score": 0.6,
            "geo_total_score": 51,
            "prompt_test": {"prompts_tested": 0, "mock": True},
            "content_hash": "abc123",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["page_audits"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": url,
            "score": 82,
            "issues_count": 2,
            "issues": [],
            "actions": [],
            "created_at": now,
            "updated_at": now,
        }
    )
    db["gsc_metrics_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "clicks": 30,
            "impressions": 1300,
            "ctr": 0.023,
            "position": 5.1,
            "updated_at": now,
        }
    )


def test_geo_endpoints_return_expected_shapes(client):
    token = _signup(client, name="Geo A", email="geo_a@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Geo Project", base_url="https://example.com")
    page_id = str(ObjectId())
    _seed_geo_docs(project_id, page_id=page_id, url="https://example.com/geo-page", intent="guide")

    overview_res = client.get(f"/projects/{project_id}/geo/overview", headers=_auth_headers(token))
    assert overview_res.status_code == 200, overview_res.text
    overview = overview_res.json()
    assert overview["project_id"] == project_id
    assert overview["pages_analyzed"] >= 1
    assert "averages" in overview

    db = get_db()
    now = datetime.now(timezone.utc)
    db["actions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "url": "https://example.com/geo-page",
                "type": "ADD_TLDR_SUMMARY",
                "status": "PROPOSED",
                "source": "geo_analyzer",
                "payload": {"current": None, "proposed": "Summary"},
                "created_at": now,
                "updated_at": now,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "url": "https://example.com/geo-page",
                "type": "ADD_CITATION_SOURCES",
                "status": "PROPOSED",
                "source": "geo_analyzer",
                "payload": {"current": None, "proposed": "Sources"},
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    actions_summary_res = client.get(
        f"/projects/{project_id}/geo/actions/summary",
        headers=_auth_headers(token),
    )
    assert actions_summary_res.status_code == 200, actions_summary_res.text
    actions_summary = actions_summary_res.json()
    assert actions_summary["pending_geo_actions"] == 2
    assert actions_summary["top_geo_action_types"][0]["count"] >= 1

    pages_res = client.get(
        f"/projects/{project_id}/geo/pages",
        headers=_auth_headers(token),
        params={"limit": 20, "offset": 0, "sort_by": "geo_total_score", "order": "asc"},
    )
    assert pages_res.status_code == 200, pages_res.text
    pages_payload = pages_res.json()
    assert pages_payload["total"] >= 1
    assert pages_payload["items"][0]["page_id"] == page_id

    detail_res = client.get(f"/projects/{project_id}/geo/pages/{page_id}", headers=_auth_headers(token))
    assert detail_res.status_code == 200, detail_res.text
    detail = detail_res.json()
    assert detail["page_id"] == page_id
    assert "nlp_signals" in detail
    assert "prompt_test" in detail

    opportunities_res = client.get(
        f"/projects/{project_id}/geo/opportunities",
        headers=_auth_headers(token),
        params={"limit": 20, "offset": 0},
    )
    assert opportunities_res.status_code == 200, opportunities_res.text
    opportunities = opportunities_res.json()
    assert "items" in opportunities
    assert opportunities["total"] >= 1


def test_geo_endpoints_are_multi_tenant_isolated(client):
    token_a = _signup(client, name="Geo B1", email="geo_b1@example.com", password="password123")
    token_b = _signup(client, name="Geo B2", email="geo_b2@example.com", password="password123")

    project_b = _create_project(client, token=token_b, name="Private Geo Project", base_url="https://example.org")
    page_id_b = str(ObjectId())
    _seed_geo_docs(project_b, page_id=page_id_b, url="https://example.org/private")

    res_overview = client.get(f"/projects/{project_b}/geo/overview", headers=_auth_headers(token_a))
    assert res_overview.status_code == 403, res_overview.text

    res_pages = client.get(f"/projects/{project_b}/geo/pages", headers=_auth_headers(token_a))
    assert res_pages.status_code == 403, res_pages.text

    res_detail = client.get(f"/projects/{project_b}/geo/pages/{page_id_b}", headers=_auth_headers(token_a))
    assert res_detail.status_code == 403, res_detail.text

    res_opps = client.get(f"/projects/{project_b}/geo/opportunities", headers=_auth_headers(token_a))
    assert res_opps.status_code == 403, res_opps.text


def test_geo_endpoints_ignore_quick_scan_placeholder_scores(client):
    token = _signup(client, name="Geo Quick", email="geo_quick@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Geo Quick Project", base_url="https://example.net")
    page_id = str(ObjectId())

    db = get_db()
    now = datetime.now(timezone.utc)
    db["nlp_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.net/placeholder",
            "intent": "guide",
            "entities": [],
            "entity_type_counts": {},
            "topics": [],
            "word_count": 100,
            "sentence_count": 4,
            "avg_sentence_length": 12.0,
            "language": "fr",
            "embedding": [0.0] * 384,
            "embedding_model": "all-MiniLM-L6-v2",
            "content_hash": "skip123",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["geo_signals_latest"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.net/placeholder",
            "answer_first_score": 0.0,
            "citation_readiness_score": 0.0,
            "entity_coverage_score": 0.0,
            "freshness_score": 0.0,
            "structure_score": 0.0,
            "geo_total_score": 0,
            "prompt_test": {"skipped": True, "skip_reason": "QUICK_SCAN", "prompts_tested": 0},
            "content_hash": "skip123",
            "created_at": now,
            "updated_at": now,
        }
    )

    overview_res = client.get(f"/projects/{project_id}/geo/overview", headers=_auth_headers(token))
    assert overview_res.status_code == 200, overview_res.text
    overview = overview_res.json()
    assert overview["pages_analyzed"] == 0

    pages_res = client.get(f"/projects/{project_id}/geo/pages", headers=_auth_headers(token))
    assert pages_res.status_code == 200, pages_res.text
    assert pages_res.json()["total"] == 0

    opps_res = client.get(f"/projects/{project_id}/geo/opportunities", headers=_auth_headers(token))
    assert opps_res.status_code == 200, opps_res.text
    assert opps_res.json()["total"] == 0

    detail_res = client.get(f"/projects/{project_id}/geo/pages/{page_id}", headers=_auth_headers(token))
    assert detail_res.status_code == 404, detail_res.text


def test_geo_actions_summary_aligns_with_latest_completed_scan(client):
    token = _signup(client, name="Geo Latest", email="geo_latest@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Geo Latest Project", base_url="https://example.ai")
    page_id = str(ObjectId())
    _seed_geo_docs(project_id, page_id=page_id, url="https://example.ai/geo-page", intent="guide")

    db = get_db()
    now = datetime.now(timezone.utc)
    old_job_id = ObjectId()
    latest_job_id = ObjectId()
    db["crawl_jobs"].insert_many(
        [
            {
                "_id": old_job_id,
                "project_id": project_id,
                "status": "DONE",
                "stats": {"actions_created": 2},
                "finished_at": datetime(2026, 4, 19, 9, 0, tzinfo=timezone.utc),
                "updated_at": datetime(2026, 4, 19, 9, 0, tzinfo=timezone.utc),
            },
            {
                "_id": latest_job_id,
                "project_id": project_id,
                "status": "DONE",
                "stats": {"actions_created": 2},
                "finished_at": datetime(2026, 4, 20, 9, 0, tzinfo=timezone.utc),
                "updated_at": datetime(2026, 4, 20, 9, 0, tzinfo=timezone.utc),
            },
        ]
    )
    db["actions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "url": "https://example.ai/geo-page",
                "type": "ADD_TLDR_SUMMARY",
                "status": "PROPOSED",
                "source": "geo_analyzer",
                "source_job_id": str(old_job_id),
                "payload": {"current": None, "proposed": "Old summary"},
                "created_at": now,
                "updated_at": now,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "url": "https://example.ai/geo-page",
                "type": "ADD_FAQ_SECTION",
                "status": "PROPOSED",
                "source": "geo_analyzer",
                "source_job_id": str(latest_job_id),
                "payload": {"current": None, "proposed": "FAQ"},
                "created_at": now,
                "updated_at": now,
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "url": "https://example.ai/geo-page",
                "type": "ADD_CITATION_SOURCES",
                "status": "PROPOSED",
                "source": "geo_analyzer",
                "source_job_id": str(latest_job_id),
                "superseded_by_job_id": str(ObjectId()),
                "payload": {"current": None, "proposed": "Sources"},
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    actions_summary_res = client.get(
        f"/projects/{project_id}/geo/actions/summary",
        headers=_auth_headers(token),
    )
    assert actions_summary_res.status_code == 200, actions_summary_res.text
    actions_summary = actions_summary_res.json()
    assert actions_summary["pending_geo_actions"] == 1
    assert actions_summary["top_geo_action_types"] == [{"type": "ADD_FAQ_SECTION", "count": 1}]
