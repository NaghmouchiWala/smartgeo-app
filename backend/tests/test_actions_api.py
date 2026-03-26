from __future__ import annotations

from datetime import datetime, timezone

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


def _insert_action(*, project_id: str, page_id: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    action_id = ObjectId()
    get_db()["actions"].insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id or str(ObjectId()),
            "url": "https://example.com/page",
            "type": "UPDATE_TITLE",
            "status": "PROPOSED",
            "payload": {"current": "Old", "proposed": "New"},
            "created_at": now,
            "updated_at": now,
        }
    )
    return str(action_id)


def test_get_action_returns_422_for_invalid_id(client):
    auth = _signup(client, name="Actions Invalid", email="actions_invalid@example.com", password="password123")

    res = client.get("/actions/not-an-object-id", headers=_auth_headers(auth["access_token"]))
    assert res.status_code == 422, res.text


def test_get_action_returns_404_for_missing_action(client):
    auth = _signup(client, name="Actions Missing", email="actions_missing@example.com", password="password123")

    res = client.get(f"/actions/{ObjectId()}", headers=_auth_headers(auth["access_token"]))
    assert res.status_code == 404, res.text


def test_get_action_returns_403_for_other_users_project(client):
    auth_a = _signup(client, name="Actions A", email="actions_a@example.com", password="password123")
    auth_b = _signup(client, name="Actions B", email="actions_b@example.com", password="password123")
    project_b = _create_project(client, token=auth_b["access_token"], name="Actions Project B", base_url="https://example.org")
    action_id = _insert_action(project_id=project_b)

    res = client.get(f"/actions/{action_id}", headers=_auth_headers(auth_a["access_token"]))
    assert res.status_code == 403, res.text


def test_get_action_returns_403_when_project_association_is_missing(client):
    auth = _signup(client, name="Actions Orphan", email="actions_orphan@example.com", password="password123")
    action_id = ObjectId()
    now = datetime.now(timezone.utc)
    get_db()["actions"].insert_one(
        {
            "_id": action_id,
            "url": "https://example.com/page",
            "type": "UPDATE_TITLE",
            "status": "PROPOSED",
            "payload": {"current": "Old", "proposed": "New"},
            "created_at": now,
            "updated_at": now,
        }
    )

    res = client.get(f"/actions/{action_id}", headers=_auth_headers(auth["access_token"]))
    assert res.status_code == 403, res.text
    assert res.json()["detail"] == "Action has no project association"
