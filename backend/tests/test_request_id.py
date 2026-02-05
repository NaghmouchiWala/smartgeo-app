from __future__ import annotations


def test_request_id_header_is_present(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert "X-Request-Id" in res.headers
    assert res.headers["X-Request-Id"]


def test_request_id_header_is_present_on_cors_preflight(client):
    res = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.status_code in (200, 204)
    assert res.headers.get("X-Request-Id")


def test_request_id_header_is_present_on_validation_error(client):
    res = client.post("/auth/signup", json={})
    assert res.status_code == 422
    assert res.headers.get("X-Request-Id")


def test_request_id_header_is_present_on_http_exception(client):
    res = client.get("/auth/me")
    assert res.status_code in (401, 403)
    assert res.headers.get("X-Request-Id")
