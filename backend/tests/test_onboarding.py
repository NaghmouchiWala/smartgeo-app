from __future__ import annotations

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


def test_quick_scan_creates_limited_job(client):
    token = _signup(client, name="Onboard 1", email="onboard1@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Onboard project", base_url="https://example.com")

    res = client.post(f"/projects/{project_id}/quick-scan", headers=_auth_headers(token))
    assert res.status_code == 202, res.text
    data = res.json()
    assert data["max_urls"] == 50
    assert data["status"] in {"QUEUED", "RUNNING"}

    jobs_res = client.get(f"/projects/{project_id}/crawl-jobs", headers=_auth_headers(token))
    assert jobs_res.status_code == 200, jobs_res.text
    jobs = jobs_res.json()
    assert jobs
    assert jobs[0]["config"]["max_urls_total"] == 50


def test_onboarding_status_project_created(client):
    token = _signup(client, name="Onboard 2", email="onboard2@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Onboard project 2", base_url="https://example.org")

    res = client.get(f"/projects/{project_id}/onboarding-status", headers=_auth_headers(token))
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["step"] == "PROJECT_CREATED"
    assert data["progress"] == 0
    assert data["job_id"] is None


def test_onboarding_status_scan_running(client):
    token = _signup(client, name="Onboard 3", email="onboard3@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Onboard project 3", base_url="https://example.net")

    start_res = client.post(f"/projects/{project_id}/quick-scan", headers=_auth_headers(token))
    assert start_res.status_code == 202, start_res.text
    job_id = start_res.json()["job_id"]

    db = get_db()
    db["crawl_jobs"].update_one(
        {"project_id": project_id},
        {
            "$set": {
                "status": "RUNNING",
                "stats.queued_total": 10,
                "stats.fetched_ok": 4,
                "stats.actions_created": 2,
            }
        },
    )

    res = client.get(f"/projects/{project_id}/onboarding-status", headers=_auth_headers(token))
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["step"] == "SCAN_RUNNING"
    assert data["progress"] == 40
    assert data["job_id"] == job_id
    assert data["pages_scanned"] == 4
    assert data["actions_generated"] == 2


def test_onboarding_status_scan_done(client):
    token = _signup(client, name="Onboard 4", email="onboard4@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Onboard project 4", base_url="https://example.edu")

    start_res = client.post(f"/projects/{project_id}/quick-scan", headers=_auth_headers(token))
    assert start_res.status_code == 202, start_res.text

    db = get_db()
    db["crawl_jobs"].update_one(
        {"project_id": project_id},
        {
            "$set": {
                "status": "DONE",
                "stats.queued_total": 12,
                "stats.fetched_ok": 12,
                "stats.actions_created": 5,
            }
        },
    )

    res = client.get(f"/projects/{project_id}/onboarding-status", headers=_auth_headers(token))
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["step"] == "SCAN_DONE"
    assert data["progress"] == 100
    assert data["pages_scanned"] == 12
    assert data["actions_generated"] == 5


def test_project_url_rejects_private_ip(client):
    token = _signup(client, name="Onboard 5", email="onboard5@example.com", password="password123")
    res = client.post(
        "/projects",
        headers=_auth_headers(token),
        json={"name": "Invalid private", "base_url": "http://127.0.0.1"},
    )
    assert res.status_code == 422, res.text


def test_project_url_rejects_non_http_schemes(client):
    token = _signup(client, name="Onboard 6", email="onboard6@example.com", password="password123")
    res = client.post(
        "/projects",
        headers=_auth_headers(token),
        json={"name": "Invalid scheme", "base_url": "ftp://example.com"},
    )
    assert res.status_code == 422, res.text


def test_onboarding_isolation(client):
    token_a = _signup(client, name="Onboard A", email="onboarda@example.com", password="password123")
    token_b = _signup(client, name="Onboard B", email="onboardb@example.com", password="password123")

    project_b = _create_project(client, token=token_b, name="B project", base_url="https://example.io")
    create_res = client.post(f"/projects/{project_b}/quick-scan", headers=_auth_headers(token_b))
    assert create_res.status_code == 202, create_res.text

    status_res = client.get(f"/projects/{project_b}/onboarding-status", headers=_auth_headers(token_a))
    assert status_res.status_code == 403, status_res.text

    launch_res = client.post(f"/projects/{project_b}/quick-scan", headers=_auth_headers(token_a))
    assert launch_res.status_code == 403, launch_res.text
