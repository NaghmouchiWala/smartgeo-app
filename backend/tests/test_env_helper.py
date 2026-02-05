from __future__ import annotations

from app.services.env import is_prod_env


def test_is_prod_env_normalizes_whitespace_and_case(monkeypatch):
    monkeypatch.setenv("ENV", " Production ")
    assert is_prod_env() is True

