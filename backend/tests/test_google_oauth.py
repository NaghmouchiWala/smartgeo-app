from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.services import google_oauth


class _FakeCredentialsObj:
    def __init__(self):
        self.token = "access-token"
        self.refresh_token = "refresh-token"
        self.expiry = datetime.now(timezone.utc)
        self.scopes = ["scope-a"]


class _FakeFlow:
    def __init__(self, state: str | None = None):
        self.state = state
        self.redirect_uri = ""
        self.credentials = _FakeCredentialsObj()

    @classmethod
    def from_client_config(cls, _config, scopes, state=None):
        assert scopes
        return cls(state=state)

    def authorization_url(self, **_kwargs):
        return f"https://accounts.google.test/auth?state={self.state}", None

    def fetch_token(self, code: str):
        assert code


def test_build_authorization_url_requires_env(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GOOGLE_REDIRECT_URI", raising=False)
    with pytest.raises(RuntimeError):
        google_oauth._oauth_client_config()


def test_build_authorization_url_uses_state(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback")
    monkeypatch.setattr(google_oauth, "_require_google_libs", lambda: (_FakeFlow, object, object))

    url = google_oauth.build_authorization_url("state-123")
    assert "state=state-123" in url


def test_exchange_code_for_tokens_returns_expected_payload(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback")
    monkeypatch.setattr(google_oauth, "_require_google_libs", lambda: (_FakeFlow, object, object))

    payload = google_oauth.exchange_code_for_tokens("code-abc")
    assert payload["access_token"] == "access-token"
    assert payload["refresh_token"] == "refresh-token"
    assert payload["scopes"] == ["scope-a"]


def test_google_credentials_expiry_uses_google_auth_naive_utc():
    aware_expiry = datetime(2026, 5, 14, 12, 30, tzinfo=timezone.utc)

    normalized = google_oauth._google_credentials_expiry(aware_expiry)

    assert normalized == datetime(2026, 5, 14, 12, 30)
    assert normalized.tzinfo is None
