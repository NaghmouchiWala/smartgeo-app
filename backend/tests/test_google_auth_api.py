from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

from app.services.google_connections import sanitize_sync_summary, upsert_google_tokens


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


def test_gsc_sync_summary_hides_unmatched_urls():
    summary = sanitize_sync_summary(
        {
            "rows_fetched": 12,
            "pages_matched": 2,
            "pages_updated": 2,
            "history_points_written": 8,
            "chunks_processed": 1,
            "unmatched_urls": ["https://example.test/private-a", "https://example.test/private-b"],
            "start_date": datetime(2026, 5, 1, tzinfo=timezone.utc).date(),
            "end_date": datetime(2026, 5, 19, tzinfo=timezone.utc).date(),
        }
    )

    assert summary["rows_fetched"] == 12
    assert summary["unmatched_top_count"] == 2
    serialized = str(summary)
    assert "private-a" not in serialized
    assert "https://" not in serialized


def test_google_authorize_returns_authorization_url(client, monkeypatch):
    auth = _signup(client, name="GA User", email="ga_user@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="GA Project", base_url="https://example.com")

    monkeypatch.setattr(
        "app.api.google_auth.build_authorization_url",
        lambda state: f"https://accounts.google.test/auth?state={state}",
    )

    res = client.get(
        "/auth/google/authorize",
        headers=_auth_headers(auth["access_token"]),
        params={"project_id": project_id},
    )
    assert res.status_code == 200, res.text
    assert "authorization_url" in res.json()
    assert "state=" in res.json()["authorization_url"]


def test_google_authorize_is_multi_tenant_isolated(client):
    auth_a = _signup(client, name="GA A", email="ga_a@example.com", password="password123")
    auth_b = _signup(client, name="GA B", email="ga_b@example.com", password="password123")
    project_b = _create_project(client, token=auth_b["access_token"], name="B Project", base_url="https://example.org")

    res = client.get(
        "/auth/google/authorize",
        headers=_auth_headers(auth_a["access_token"]),
        params={"project_id": project_b},
    )
    assert res.status_code == 403, res.text


def test_google_callback_success_redirects_and_stores_connection(client, monkeypatch):
    auth = _signup(client, name="Callback User", email="ga_callback@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Callback Project", base_url="https://example.net")

    monkeypatch.setattr(
        "app.api.google_auth.build_authorization_url",
        lambda state: f"https://accounts.google.test/auth?state={state}",
    )
    authorize_res = client.get(
        "/auth/google/authorize",
        headers=_auth_headers(auth["access_token"]),
        params={"project_id": project_id},
    )
    assert authorize_res.status_code == 200, authorize_res.text
    state = parse_qs(urlparse(authorize_res.json()["authorization_url"]).query)["state"][0]

    monkeypatch.setattr(
        "app.api.google_auth.exchange_code_for_tokens",
        lambda _code: {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "token_expiry": datetime.now(timezone.utc),
            "scopes": ["https://www.googleapis.com/auth/webmasters.readonly"],
        },
    )

    callback_res = client.get(
        "/auth/google/callback",
        params={"code": "code-123", "state": state},
        follow_redirects=False,
    )
    assert callback_res.status_code == 302, callback_res.text
    assert "oauth=success" in callback_res.headers["location"]
    assert f"project_id={project_id}" in callback_res.headers["location"]

    status_res = client.get(f"/projects/{project_id}/gsc/status", headers=_auth_headers(auth["access_token"]))
    assert status_res.status_code == 200, status_res.text
    assert status_res.json()["status"] == "CONNECTED"


def test_google_callback_invalid_state_redirects_to_login(client):
    callback_res = client.get(
        "/auth/google/callback",
        params={"code": "code-123", "state": "invalid"},
        follow_redirects=False,
    )
    assert callback_res.status_code == 302, callback_res.text
    assert "/login?oauth=invalid_state" in callback_res.headers["location"]


def test_gsc_project_endpoints_properties_connect_sync_disconnect(client, monkeypatch):
    auth = _signup(client, name="GSC User", email="gsc_user@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="GSC Project", base_url="https://example.io")

    upsert_google_tokens(
        project_id=project_id,
        user_id=auth["user"]["id"],
        access_token="access-token",
        refresh_token="refresh-token",
        token_expiry=datetime.now(timezone.utc),
        scopes=["https://www.googleapis.com/auth/webmasters.readonly"],
    )

    monkeypatch.setattr(
        "app.api.google_auth.list_gsc_properties",
        lambda **_kwargs: [{"site_url": "https://example.io/", "permission_level": "siteOwner"}],
    )
    class _FakeThread:
        def __init__(self, target=None, kwargs=None, **_extras):
            self.target = target
            self.kwargs = kwargs or {}

        def start(self):
            return None

    monkeypatch.setattr("app.api.google_auth.threading.Thread", _FakeThread)

    properties_res = client.get(f"/projects/{project_id}/gsc/properties", headers=_auth_headers(auth["access_token"]))
    assert properties_res.status_code == 200, properties_res.text
    assert properties_res.json()["items"][0]["site_url"] == "https://example.io/"

    connect_res = client.post(
        f"/projects/{project_id}/gsc/connect",
        headers=_auth_headers(auth["access_token"]),
        json={"gsc_property_url": "https://example.io/"},
    )
    assert connect_res.status_code == 200, connect_res.text
    assert connect_res.json()["gsc_property_url"] == "https://example.io/"

    sync_res = client.post(f"/projects/{project_id}/gsc/sync", headers=_auth_headers(auth["access_token"]))
    assert sync_res.status_code == 200, sync_res.text
    assert sync_res.json()["accepted"] is True
    assert sync_res.json()["in_progress"] is True

    status_res = client.get(f"/projects/{project_id}/gsc/status", headers=_auth_headers(auth["access_token"]))
    assert status_res.status_code == 200, status_res.text
    assert status_res.json()["status"] == "CONNECTED"
    assert status_res.json()["syncing"] is True

    disconnect_res = client.delete(f"/projects/{project_id}/gsc/disconnect", headers=_auth_headers(auth["access_token"]))
    assert disconnect_res.status_code == 200, disconnect_res.text
    assert disconnect_res.json()["status"] == "REVOKED"

    status_res_after_disconnect = client.get(f"/projects/{project_id}/gsc/status", headers=_auth_headers(auth["access_token"]))
    assert status_res_after_disconnect.status_code == 200, status_res_after_disconnect.text
    assert status_res_after_disconnect.json()["status"] == "REVOKED"


def test_gsc_status_clears_stale_sync_flag(client):
    auth = _signup(client, name="GSC Stale", email="gsc_stale@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="GSC Stale Project", base_url="https://example.io")

    stale_started = datetime.now(timezone.utc) - timedelta(minutes=45)
    upsert_google_tokens(
        project_id=project_id,
        user_id=auth["user"]["id"],
        access_token="access-token",
        refresh_token="refresh-token",
        token_expiry=datetime.now(timezone.utc),
        scopes=["https://www.googleapis.com/auth/webmasters.readonly"],
    )

    from app.services.mongo import get_db

    get_db()["google_connections"].update_one(
        {"project_id": project_id},
        {
            "$set": {
                "gsc_property_url": "https://example.io/",
                "status": "CONNECTED",
                "sync_in_progress": True,
                "sync_started_at": stale_started,
                "sync_error": None,
            }
        },
    )

    status_res = client.get(f"/projects/{project_id}/gsc/status", headers=_auth_headers(auth["access_token"]))
    assert status_res.status_code == 200, status_res.text
    payload = status_res.json()
    assert payload["status"] == "CONNECTED"
    assert payload["syncing"] is False
    assert payload["sync_started_at"] is None
    assert "timed out" in (payload["sync_error"] or "").lower()
