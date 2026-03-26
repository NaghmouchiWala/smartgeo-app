from __future__ import annotations

import asyncio
import os
import time
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

import redis.asyncio as redis

from app.services.utils import get_logger


logger = get_logger(__name__)


def _get_redis_url() -> str:
    raw = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    parsed = urlsplit(raw)
    hostname = parsed.hostname or ""
    if hostname.lower() != "localhost":
        return raw

    netloc = parsed.netloc.replace("localhost", "127.0.0.1")
    return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))


def _env_bool(name: str, default: str = "1") -> bool:
    value = os.getenv(name, default).strip().lower()
    return value not in {"0", "false", "no", "off"}


class DomainCircuitBreaker:
    def __init__(
        self,
        *,
        threshold: int = 5,
        timeout_seconds: int = 300,
        enabled: bool = True,
    ) -> None:
        self.threshold = max(1, int(threshold))
        self.timeout_seconds = max(1, int(timeout_seconds))
        self.enabled = enabled

        self._redis_client: Optional[redis.Redis] = None
        self._redis_lock = asyncio.Lock()
        self._redis_unavailable = False
        self._redis_warned = False

        self._memory_failures: dict[str, tuple[int, float]] = {}

    @staticmethod
    def _domain_key(domain: str) -> str:
        normalized = (domain or "").strip().lower().strip(".")
        if normalized.startswith("www."):
            normalized = normalized[4:]
        return normalized

    @staticmethod
    def _redis_key(domain: str) -> str:
        return f"crawl:cb:{DomainCircuitBreaker._domain_key(domain)}"

    def _memory_get_count(self, domain: str) -> int:
        key = self._domain_key(domain)
        current = self._memory_failures.get(key)
        if current is None:
            return 0
        count, expires_at = current
        if expires_at <= time.monotonic():
            self._memory_failures.pop(key, None)
            return 0
        return count

    def _memory_record_failure(self, domain: str) -> int:
        key = self._domain_key(domain)
        now = time.monotonic()
        count, expires_at = self._memory_failures.get(key, (0, 0.0))
        if expires_at <= now:
            count = 0
        count += 1
        self._memory_failures[key] = (count, now + self.timeout_seconds)
        return count

    def _memory_reset(self, domain: str) -> None:
        self._memory_failures.pop(self._domain_key(domain), None)

    async def _get_redis(self) -> Optional[redis.Redis]:
        if not self.enabled or self._redis_unavailable:
            return None
        if self._redis_client is not None:
            return self._redis_client

        async with self._redis_lock:
            if self._redis_client is not None:
                return self._redis_client
            if self._redis_unavailable:
                return None

            redis_url = _get_redis_url()
            socket_timeout = float(os.getenv("CRAWL_CIRCUIT_REDIS_TIMEOUT_SECONDS", "0.5"))
            try:
                client = redis.from_url(
                    redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                    socket_connect_timeout=socket_timeout,
                    socket_timeout=socket_timeout,
                )
                await client.ping()
                self._redis_client = client
                return self._redis_client
            except Exception as exc:  # noqa: BLE001
                self._redis_unavailable = True
                if not self._redis_warned:
                    self._redis_warned = True
                    logger.warning(
                        "Crawl circuit breaker Redis unavailable (%s), using in-memory fallback.",
                        exc,
                    )
                return None

    async def is_open(self, domain: str) -> bool:
        if not self.enabled:
            return False

        redis_client = await self._get_redis()
        if redis_client is not None:
            try:
                value = await redis_client.get(self._redis_key(domain))
                current = int(value) if value is not None else 0
                return current >= self.threshold
            except Exception:  # noqa: BLE001
                self._redis_unavailable = True
                if not self._redis_warned:
                    self._redis_warned = True
                    logger.warning("Crawl circuit breaker Redis read failed, switching to in-memory fallback.")

        return self._memory_get_count(domain) >= self.threshold

    async def record_failure(self, domain: str) -> bool:
        if not self.enabled:
            return False

        redis_client = await self._get_redis()
        if redis_client is not None:
            try:
                key = self._redis_key(domain)
                current = await redis_client.incr(key)
                if current == 1:
                    await redis_client.expire(key, self.timeout_seconds)
                return int(current) >= self.threshold
            except Exception:  # noqa: BLE001
                self._redis_unavailable = True
                if not self._redis_warned:
                    self._redis_warned = True
                    logger.warning("Crawl circuit breaker Redis write failed, switching to in-memory fallback.")

        return self._memory_record_failure(domain) >= self.threshold

    async def reset(self, domain: str) -> None:
        if not self.enabled:
            return

        redis_client = await self._get_redis()
        if redis_client is not None:
            try:
                await redis_client.delete(self._redis_key(domain))
            except Exception:  # noqa: BLE001
                self._redis_unavailable = True
                if not self._redis_warned:
                    self._redis_warned = True
                    logger.warning("Crawl circuit breaker Redis reset failed, switching to in-memory fallback.")
        self._memory_reset(domain)


_BREAKER: Optional[DomainCircuitBreaker] = None


def get_crawl_circuit_breaker() -> DomainCircuitBreaker:
    global _BREAKER
    if _BREAKER is None:
        _BREAKER = DomainCircuitBreaker(
            threshold=int(os.getenv("CRAWL_CIRCUIT_BREAKER_THRESHOLD", "5")),
            timeout_seconds=int(os.getenv("CRAWL_CIRCUIT_BREAKER_TIMEOUT_SECONDS", "300")),
            enabled=_env_bool("CRAWL_CIRCUIT_BREAKER_ENABLED", "1"),
        )
    return _BREAKER
