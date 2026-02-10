from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from app.services import token_encryption as te


@pytest.fixture(autouse=True)
def _reset_token_encryption_state(monkeypatch):
    te._get_fernet.cache_clear()
    monkeypatch.setattr(te, "_DEV_FALLBACK_WARNED", False)


def test_encrypt_decrypt_roundtrip_with_explicit_key(monkeypatch):
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))
    monkeypatch.setenv("JWT_SECRET_KEY", "unused-when-token-key-is-set")

    encrypted = te.encrypt_token("sensitive-token")
    assert encrypted != "sensitive-token"
    assert te.decrypt_token(encrypted) == "sensitive-token"


def test_encrypt_decrypt_roundtrip_with_dev_fallback(monkeypatch):
    monkeypatch.setenv("ENV", "development")
    monkeypatch.delenv("TOKEN_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("JWT_SECRET_KEY", "dev-secret-for-fallback")

    encrypted = te.encrypt_token("oauth-refresh-token")
    assert te.decrypt_token(encrypted) == "oauth-refresh-token"


def test_missing_token_key_in_production_raises(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("TOKEN_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("JWT_SECRET_KEY", "prod-secret-without-token-key")

    with pytest.raises(RuntimeError):
        te.encrypt_token("should-fail")
