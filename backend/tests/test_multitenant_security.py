from __future__ import annotations

from datetime import date
import importlib

import pytest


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


def test_user_cannot_read_other_users_page(client):
    token_a = _signup(client, name="User A", email="a@example.com", password="password123")
    token_b = _signup(client, name="User B", email="b@example.com", password="password123")

    project_b = _create_project(client, token=token_b, name="B", base_url="https://example.com")
    page_b = _create_page(
        client,
        token=token_b,
        project_id=project_b,
        url="https://example.com/b",
        html="<html><body><h1>B</h1></body></html>",
    )

    res = client.get(f"/pages/{page_b}", headers=_auth_headers(token_a))
    assert res.status_code == 403, res.text


def test_user_cannot_extract_features_for_other_users_page(client):
    token_a = _signup(client, name="User A2", email="a2@example.com", password="password123")
    token_b = _signup(client, name="User B2", email="b2@example.com", password="password123")

    project_b = _create_project(client, token=token_b, name="B2", base_url="https://example.org")
    page_b = _create_page(
        client,
        token=token_b,
        project_id=project_b,
        url="https://example.org/b2",
        html="<html><body>no title</body></html>",
    )

    res = client.post(f"/features/pages/{page_b}/extract", headers=_auth_headers(token_a))
    assert res.status_code == 403, res.text


def test_user_cannot_audit_other_users_page(client):
    token_a = _signup(client, name="User A3", email="a3@example.com", password="password123")
    token_b = _signup(client, name="User B3", email="b3@example.com", password="password123")

    project_b = _create_project(client, token=token_b, name="B3", base_url="https://example.net")
    page_b = _create_page(
        client,
        token=token_b,
        project_id=project_b,
        url="https://example.net/b3",
        html="<html><body><h1>Hello</h1></body></html>",
    )

    # B extracts first
    res = client.post(f"/features/pages/{page_b}/extract", headers=_auth_headers(token_b))
    assert res.status_code == 200, res.text

    # A cannot audit B's page_id
    res = client.post(f"/audit/pages/{page_b}", headers=_auth_headers(token_a))
    assert res.status_code == 403, res.text


def test_user_cannot_ingest_gsc_metrics_for_other_users_page(client):
    token_a = _signup(client, name="User A4", email="a4@example.com", password="password123")
    token_b = _signup(client, name="User B4", email="b4@example.com", password="password123")

    project_b = _create_project(client, token=token_b, name="B4", base_url="https://example.edu")
    page_b = _create_page(
        client,
        token=token_b,
        project_id=project_b,
        url="https://example.edu/b4",
        html="<html><body><h1>Edu</h1></body></html>",
    )

    payload = {
        "clicks": 10,
        "impressions": 100,
        "ctr": 0.1,
        "position": 8.2,
        "metrics_date": date.today().isoformat(),
    }

    res = client.post(f"/gsc/pages/{page_b}/metrics", headers=_auth_headers(token_a), json=payload)
    assert res.status_code == 403, res.text


def test_listing_by_project_returns_only_that_projects_docs(client):
    from app.services.actions import upsert_action_proposals

    token = _signup(client, name="User X", email="x@example.com", password="password123")

    project_1 = _create_project(client, token=token, name="P1", base_url="https://site1.example")
    project_2 = _create_project(client, token=token, name="P2", base_url="https://site2.example")

    page_1 = _create_page(
        client,
        token=token,
        project_id=project_1,
        url="https://site1.example/category/running-shoes",
        html="<html><body><h1>Running Shoes</h1><p>Browse running shoes for daily training.</p></body></html>",
    )
    page_2 = _create_page(
        client,
        token=token,
        project_id=project_2,
        url="https://site2.example/category/hiking-boots",
        html="<html><body><h1>Hiking Boots</h1><p>Browse hiking boots for outdoor trips.</p></body></html>",
    )

    # Extract + audit for both so actions exist
    for page_id in (page_1, page_2):
        r1 = client.post(f"/features/pages/{page_id}/extract", headers=_auth_headers(token))
        assert r1.status_code == 200, r1.text
        r2 = client.post(f"/audit/pages/{page_id}", headers=_auth_headers(token))
        assert r2.status_code == 200, r2.text

    # The recommendation engine is intentionally conservative; this test is
    # about tenant isolation, so seed stable visible actions instead of relying
    # on a weak HTML fixture to generate one.
    fixture_action = {
        "type": "UPDATE_META_DESCRIPTION",
        "target": {"field": "meta_description"},
        "payload": {"current": "", "proposed": "Clear category description for buyers."},
        "severity": "MEDIUM",
        "ease": "EASY",
        "rationale": "Tenant isolation fixture action",
        "problem_summary": "Fixture action for project listing isolation.",
        "value_summary": "Visible fixture recommendation.",
        "quality_gate": {"visible": True, "payload_safe": True, "publish_eligible": False},
    }
    upsert_action_proposals(
        page_id=page_1,
        url="https://site1.example/category/running-shoes",
        actions=[fixture_action],
        project_id=project_1,
    )
    upsert_action_proposals(
        page_id=page_2,
        url="https://site2.example/category/hiking-boots",
        actions=[fixture_action],
        project_id=project_2,
    )

    # Pages listing
    res = client.get(
        "/pages/",
        headers=_auth_headers(token),
        params={"project_id": project_1, "limit": 100, "offset": 0},
    )
    assert res.status_code == 200, res.text
    items = res.json()["items"]
    assert items, "expected at least one page in project_1"
    assert all(i["project_id"] == project_1 for i in items)
    assert all(i["id"] != page_2 for i in items)

    # Actions listing
    res = client.get(
        "/actions/prioritized",
        headers=_auth_headers(token),
        params={"project_id": project_1, "status": "PROPOSED", "limit": 100, "offset": 0},
    )
    assert res.status_code == 200, res.text
    actions = res.json()["items"]
    assert actions, "expected at least one action in project_1"
    assert all(a["project_id"] == project_1 for a in actions)


def test_services_refuse_projectless_reads_in_prod(monkeypatch):
    monkeypatch.setenv("ENV", "production")

    from app.services import audits as audits_svc
    from app.services import features as features_svc
    from app.services import gsc as gsc_svc

    importlib.reload(features_svc)
    importlib.reload(audits_svc)
    importlib.reload(gsc_svc)

    with pytest.raises(ValueError):
        features_svc.get_features_by_page_id("507f1f77bcf86cd799439011", project_id=None)
    with pytest.raises(ValueError):
        audits_svc.get_audit_by_page_id("507f1f77bcf86cd799439011", project_id=None)
    with pytest.raises(ValueError):
        gsc_svc.get_gsc_metrics_latest("507f1f77bcf86cd799439011", project_id=None)
    with pytest.raises(ValueError):
        gsc_svc.get_gsc_metrics_bulk(["507f1f77bcf86cd799439011"], project_id=None)
