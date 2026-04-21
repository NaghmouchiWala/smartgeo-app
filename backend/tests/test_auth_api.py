from __future__ import annotations

from unittest.mock import AsyncMock

from bson import ObjectId
from fastapi import HTTPException

from app.services.auth import create_user
from app.services.mongo import get_db


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_signup_requires_verification_before_protected_routes(client, monkeypatch):
    monkeypatch.setenv("AUTH_ENFORCE_EMAIL_VERIFICATION", "1")
    monkeypatch.setattr("app.api.auth._schedule_email", lambda coro: coro.close())

    signup_res = client.post(
        "/auth/signup",
        json={"name": "Verify User", "email": "verify_user@example.com", "password": "password123"},
    )
    assert signup_res.status_code == 201, signup_res.text
    payload = signup_res.json()
    assert payload["user"]["email_verified"] is False

    token = payload["access_token"]
    me_res = client.get("/auth/me", headers=_auth_headers(token))
    assert me_res.status_code == 403, me_res.text
    assert me_res.json()["detail"] == "email_not_verified"

    code_doc = get_db()["verification_codes"].find_one(
        {"type": "email_verification", "user_id": {"$exists": True}},
        sort=[("created_at", -1)],
    )
    assert code_doc is not None

    verify_res = client.post(
        "/auth/verify-email",
        headers=_auth_headers(token),
        json={"code": code_doc["code"]},
    )
    assert verify_res.status_code == 200, verify_res.text
    assert verify_res.json() == {"verified": True}

    me_res_after = client.get("/auth/me", headers=_auth_headers(token))
    assert me_res_after.status_code == 200, me_res_after.text
    assert me_res_after.json()["email_verified"] is True


def test_verify_email_rejects_invalid_code(client, monkeypatch):
    monkeypatch.setenv("AUTH_ENFORCE_EMAIL_VERIFICATION", "1")
    monkeypatch.setattr("app.api.auth._schedule_email", lambda coro: coro.close())

    signup_res = client.post(
        "/auth/signup",
        json={"name": "Wrong Code", "email": "wrong_code@example.com", "password": "password123"},
    )
    token = signup_res.json()["access_token"]

    res = client.post(
        "/auth/verify-email",
        headers=_auth_headers(token),
        json={"code": "000000"},
    )
    assert res.status_code == 400, res.text
    assert res.json()["detail"] == "Invalid or expired code"


def test_resend_verification_replaces_previous_code(client, monkeypatch):
    monkeypatch.setenv("AUTH_ENFORCE_EMAIL_VERIFICATION", "1")
    monkeypatch.setattr("app.api.auth._schedule_email", lambda coro: coro.close())

    signup_res = client.post(
        "/auth/signup",
        json={"name": "Resend User", "email": "resend_user@example.com", "password": "password123"},
    )
    signup_payload = signup_res.json()
    token = signup_payload["access_token"]
    user_id = ObjectId(signup_payload["user"]["id"])
    db = get_db()
    first_code = db["verification_codes"].find_one(
        {"type": "email_verification", "user_id": user_id},
        sort=[("created_at", -1)],
    )["code"]

    resend_res = client.post("/auth/resend-verification", headers=_auth_headers(token))
    assert resend_res.status_code == 200, resend_res.text
    assert resend_res.json()["sent"] is True

    codes = list(
        db["verification_codes"].find({"type": "email_verification", "user_id": user_id}).sort("created_at", -1)
    )
    assert len(codes) == 1
    assert codes[0]["code"] != first_code


def test_google_auth_creates_verified_user(client, monkeypatch):
    monkeypatch.setenv("AUTH_ENFORCE_EMAIL_VERIFICATION", "1")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "client-id.apps.googleusercontent.com")
    monkeypatch.setattr(
        "app.api.auth._verify_google_id_token",
        lambda _token, _client_id: {
            "email": "google_user@example.com",
            "email_verified": True,
            "name": "Google User",
            "sub": "google-sub-123",
        },
    )

    res = client.post("/auth/google", json={"id_token": "test-token"})
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["user"]["email"] == "google_user@example.com"
    assert payload["user"]["email_verified"] is True
    assert payload["user"]["auth_provider"] == "google"

    me_res = client.get("/auth/me", headers=_auth_headers(payload["access_token"]))
    assert me_res.status_code == 200, me_res.text


def test_password_reset_flow_updates_password(client, monkeypatch):
    monkeypatch.setattr("app.api.auth._schedule_email", lambda coro: coro.close())
    user = create_user(
        name="Reset User",
        email="reset_user@example.com",
        password="old-password-123",
        email_verified=True,
    )

    forgot_res = client.post("/auth/forgot-password", json={"email": user["email"]})
    assert forgot_res.status_code == 200, forgot_res.text
    assert forgot_res.json() == {"sent": True}

    code_doc = get_db()["verification_codes"].find_one(
        {"type": "password_reset"},
        sort=[("created_at", -1)],
    )
    assert code_doc is not None

    reset_res = client.post(
        "/auth/reset-password",
        json={"email": user["email"], "code": code_doc["code"], "new_password": "new-password-456"},
    )
    assert reset_res.status_code == 200, reset_res.text
    assert reset_res.json() == {"success": True}

    login_res = client.post(
        "/auth/login",
        json={"email": user["email"], "password": "new-password-456"},
    )
    assert login_res.status_code == 200, login_res.text


def test_forgot_password_does_not_enumerate_google_only_accounts(client, monkeypatch):
    monkeypatch.setattr("app.api.auth._schedule_email", lambda coro: coro.close())
    create_user(
        name="Google Only",
        email="google_only@example.com",
        password="",
        email_verified=True,
        auth_provider="google",
        google_sub="google-only-sub",
    )

    res = client.post("/auth/forgot-password", json={"email": "google_only@example.com"})
    assert res.status_code == 200, res.text
    assert res.json() == {"sent": True}

    code_doc = get_db()["verification_codes"].find_one(
        {"type": "password_reset"},
        sort=[("created_at", -1)],
    )
    assert code_doc is not None


def test_verify_email_endpoint_is_rate_limited(client, monkeypatch):
    monkeypatch.setenv("AUTH_ENFORCE_EMAIL_VERIFICATION", "1")
    monkeypatch.setattr("app.api.auth._schedule_email", lambda coro: coro.close())

    signup_res = client.post(
        "/auth/signup",
        json={"name": "Rate Verify", "email": "rate_verify@example.com", "password": "password123"},
    )
    token = signup_res.json()["access_token"]

    async def _raise_rate_limit(_request):
        raise HTTPException(status_code=429, detail="rate_limited")

    monkeypatch.setattr("app.api.auth.rate_limit_verify_email", _raise_rate_limit)

    res = client.post(
        "/auth/verify-email",
        headers=_auth_headers(token),
        json={"code": "123456"},
    )
    assert res.status_code == 429, res.text


def test_reset_password_endpoint_is_rate_limited(client, monkeypatch):
    async def _raise_rate_limit(_request):
        raise HTTPException(status_code=429, detail="rate_limited")

    monkeypatch.setattr("app.api.auth.rate_limit_reset_password", _raise_rate_limit)

    res = client.post(
        "/auth/reset-password",
        json={"email": "nobody@example.com", "code": "123456", "new_password": "password123"},
    )
    assert res.status_code == 429, res.text
