from __future__ import annotations

import pytest
from fastapi import HTTPException
from redis.exceptions import ConnectionError as RedisConnectionError
from types import SimpleNamespace

from app.middleware import rate_limit as rl


@pytest.mark.anyio
async def test_rate_limit_fail_closed_in_prod(monkeypatch):
    monkeypatch.setenv("ENV", "production")

    async def boom():
        raise RedisConnectionError("boom")

    monkeypatch.setattr(rl, "get_redis", boom)

    with pytest.raises(HTTPException) as exc:
        await rl.check_rate_limit("rl:test:prod", limit=1, window_seconds=1)

    assert exc.value.status_code == 503


@pytest.mark.anyio
async def test_rate_limit_fail_open_in_dev(monkeypatch):
    monkeypatch.setenv("ENV", "development")

    async def boom():
        raise RedisConnectionError("boom")

    monkeypatch.setattr(rl, "get_redis", boom)

    result = await rl.check_rate_limit("rl:test:dev", limit=1, window_seconds=1)
    assert result == 0


def test_get_client_ip_ignores_forwarded_headers_without_trusted_proxy(monkeypatch):
    monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    rl._trust_proxy_headers.cache_clear()
    rl._trusted_proxy_networks.cache_clear()

    request = SimpleNamespace(
        headers={
            "X-Forwarded-For": "203.0.113.9",
            "X-Real-IP": "203.0.113.10",
        },
        client=SimpleNamespace(host="198.51.100.7"),
    )

    assert rl.get_client_ip(request) == "198.51.100.7"


def test_get_client_ip_uses_forwarded_headers_for_trusted_proxy(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "127.0.0.1/32")
    rl._trust_proxy_headers.cache_clear()
    rl._trusted_proxy_networks.cache_clear()

    request = SimpleNamespace(
        headers={
            "X-Forwarded-For": "203.0.113.9, 127.0.0.1",
            "X-Real-IP": "203.0.113.10",
        },
        client=SimpleNamespace(host="127.0.0.1"),
    )

    assert rl.get_client_ip(request) == "203.0.113.9"
