from __future__ import annotations

from app.services.crawl_queue import URL_STATE_FAILED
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


def test_crawl_job_owner_lifecycle(client):
    token = _signup(client, name="Crawler", email="crawler@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Crawler project", base_url="https://example.com")

    create_res = client.post(
        f"/projects/{project_id}/crawl-jobs",
        headers=_auth_headers(token),
        json={"strategy": "HYBRID", "max_urls_total": 100, "concurrency": 3},
    )
    assert create_res.status_code == 201, create_res.text
    job = create_res.json()
    job_id = job["id"]
    assert job["project_id"] == project_id
    assert job["status"] in {"QUEUED", "RUNNING"}

    list_res = client.get(f"/projects/{project_id}/crawl-jobs", headers=_auth_headers(token))
    assert list_res.status_code == 200, list_res.text
    assert any(item["id"] == job_id for item in list_res.json())

    detail_res = client.get(f"/projects/{project_id}/crawl-jobs/{job_id}", headers=_auth_headers(token))
    assert detail_res.status_code == 200, detail_res.text
    assert detail_res.json()["id"] == job_id

    cancel_res = client.post(f"/projects/{project_id}/crawl-jobs/{job_id}/cancel", headers=_auth_headers(token))
    assert cancel_res.status_code == 200, cancel_res.text
    assert cancel_res.json()["job_id"] == job_id


def test_crawl_jobs_are_project_isolated(client):
    token_a = _signup(client, name="User A", email="crawl_a@example.com", password="password123")
    token_b = _signup(client, name="User B", email="crawl_b@example.com", password="password123")

    project_b = _create_project(client, token=token_b, name="B project", base_url="https://example.org")
    create_res = client.post(
        f"/projects/{project_b}/crawl-jobs",
        headers=_auth_headers(token_b),
        json={"strategy": "HYBRID"},
    )
    assert create_res.status_code == 201, create_res.text
    job_id = create_res.json()["id"]

    for method, path in (
        ("get", f"/projects/{project_b}/crawl-jobs"),
        ("get", f"/projects/{project_b}/crawl-jobs/{job_id}"),
        ("post", f"/projects/{project_b}/crawl-jobs/{job_id}/cancel"),
        ("get", f"/projects/{project_b}/crawl-jobs/{job_id}/errors"),
        ("get", f"/projects/{project_b}/crawl-jobs/{job_id}/urls"),
    ):
        response = getattr(client, method)(path, headers=_auth_headers(token_a))
        assert response.status_code == 403, f"{method} {path} -> {response.status_code} {response.text}"


def test_crawl_job_errors_endpoint_reads_failed_urls(client):
    token = _signup(client, name="Errors", email="errors@example.com", password="password123")
    project_id = _create_project(client, token=token, name="Err project", base_url="https://example.net")

    create_res = client.post(f"/projects/{project_id}/crawl-jobs", headers=_auth_headers(token), json={})
    assert create_res.status_code == 201, create_res.text
    job_id = create_res.json()["id"]

    db = get_db()
    db["crawl_job_urls"].insert_one(
        {
            "job_id": job_id,
            "project_id": project_id,
            "url": "https://example.net/a",
            "url_normalized": "https://example.net/a",
            "url_key": "https://example.net/a",
            "sources": ["SITEMAP"],
            "state": URL_STATE_FAILED,
            "depth": 1,
            "priority": 10,
            "attempts": 3,
            "next_retry_at": None,
            "error_code": "HTTP_500",
            "error_detail": "boom",
            "updated_at": create_res.json()["created_at"],
        }
    )

    errors_res = client.get(f"/projects/{project_id}/crawl-jobs/{job_id}/errors", headers=_auth_headers(token))
    assert errors_res.status_code == 200, errors_res.text
    items = errors_res.json()["items"]
    assert len(items) == 1
    assert items[0]["error_code"] == "HTTP_500"
