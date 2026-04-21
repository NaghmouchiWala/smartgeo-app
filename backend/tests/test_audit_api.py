from __future__ import annotations

from datetime import datetime, timedelta, timezone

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


def _create_page(client, *, token: str, project_id: str, url: str) -> str:
    res = client.post(
        "/pages/",
        headers=_auth_headers(token),
        json={"project_id": project_id, "url": url, "html": "<html><body><h1>Audit</h1></body></html>", "source": "manual"},
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_audit_history_endpoint_returns_series_payload(client):
    token = _signup(client, name="Audit History", email="audit_history@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Audit History Project", base_url="https://example.com")
    page_id = _create_page(client, token=token, project_id=project_id, url="https://example.com/history")

    db = get_db()
    history = db["page_audits_history"]
    now = datetime.now(timezone.utc)
    history.insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "score": 72,
                "issues": [{"code": "A"}, {"code": "B"}],
                "actions": [{"type": "UPDATE_TITLE"}, {"type": "ADD_H1"}],
                "created_at": now - timedelta(days=1),
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "score": 81,
                "issues": [{"code": "A"}],
                "actions": [{"type": "UPDATE_TITLE"}],
                "created_at": now,
            },
        ]
    )

    res = client.get(f"/audit/pages/{page_id}/history", headers=_auth_headers(token))
    assert res.status_code == 200, res.text
    payload = res.json()

    assert len(payload["items"]) == 2
    assert len(payload["series"]) == 2
    assert payload["series"][0]["score"] == 72
    assert payload["series"][1]["score"] == 81
    assert payload["series"][0]["score_delta_from_previous"] is None
    assert payload["series"][1]["score_delta_from_previous"] == 9
    assert payload["series"][0]["issues_count"] == 2
    assert payload["series"][1]["actions_count"] == 1
