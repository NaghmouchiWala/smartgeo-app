from __future__ import annotations

import pytest
from fastapi import HTTPException
from redis.exceptions import ConnectionError as RedisConnectionError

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
