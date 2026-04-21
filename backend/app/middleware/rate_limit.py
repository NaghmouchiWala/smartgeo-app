"""
Redis-based Rate Limiting for SmartGEO SaaS.

Production-ready implementation using Redis INCR + EXPIRE pattern.
Supports multiple instances and survives restarts.

Three essential limits:
1. Login (anti brute-force) - per IP
2. Bootstrap (expensive) - per user+project
3. API Global - per user
"""

import ipaddress
import os
from typing import Optional
from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit

import redis.asyncio as redis
from redis.exceptions import ConnectionError as RedisConnectionError, RedisError
from fastapi import HTTPException, Request, status

from app.config.limits import get_limit
from app.services.env import is_prod_env
from app.services.utils import get_logger

logger = get_logger(__name__)


# ==============================================================================
# Redis Connection
# ==============================================================================

@lru_cache()
def get_redis_url() -> str:
    """Get Redis URL from environment."""
    raw = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    parsed = urlsplit(raw)
    hostname = parsed.hostname or ""
    if hostname.lower() != "localhost":
        return raw

    # On Windows/Docker Desktop, `localhost` may resolve to `::1` first while
    # the Redis container is only reachable on IPv4 host forwarding.
    netloc = parsed.netloc.replace("localhost", "127.0.0.1")
    return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))


# Global Redis client (lazy initialized)
_redis_client: Optional[redis.Redis] = None


@lru_cache()
def _trust_proxy_headers() -> bool:
    raw = os.getenv("TRUST_PROXY_HEADERS", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


@lru_cache()
def _trusted_proxy_networks() -> tuple[ipaddress._BaseNetwork, ...]:
    raw = os.getenv("TRUSTED_PROXY_IPS", "").strip()
    values = [item.strip() for item in raw.split(",") if item.strip()]
    if not values and _trust_proxy_headers():
        values = ["127.0.0.1/32", "::1/128"]

    networks: list[ipaddress._BaseNetwork] = []
    for value in values:
        try:
            networks.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid TRUSTED_PROXY_IPS entry: %r", value)
    return tuple(networks)


def _remote_host_is_trusted_proxy(host: str | None) -> bool:
    if not host or not _trust_proxy_headers():
        return False
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(addr in network for network in _trusted_proxy_networks())


def _is_redis_runtime_failure(error: Exception) -> bool:
    return isinstance(error, (RedisConnectionError, RedisError, RuntimeError, OSError, AttributeError))


async def _reset_redis_client() -> None:
    global _redis_client
    client = _redis_client
    _redis_client = None
    if client is None:
        return
    try:
        aclose = getattr(client, "aclose", None)
        if callable(aclose):
            await aclose()
        else:
            await client.close()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis client reset failed: %s", exc)


def _redis_socket_timeout() -> float:
    raw = os.getenv("REDIS_SOCKET_TIMEOUT_SECONDS", "0.5").strip()
    try:
        value = float(raw)
    except ValueError:
        logger.warning("Invalid REDIS_SOCKET_TIMEOUT_SECONDS=%r, using default 0.5s", raw)
        return 0.5
    return max(0.1, value)


async def get_redis() -> redis.Redis:
    """Get or create Redis async client."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(
            get_redis_url(),
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=_redis_socket_timeout(),
            socket_timeout=_redis_socket_timeout(),
            retry_on_timeout=False,
        )
        # Test connection
        try:
            await _redis_client.ping()
            logger.info("✅ Redis connected successfully")
        except Exception as e:  # noqa: BLE001
            await _reset_redis_client()
            logger.error(f"❌ Redis connection failed: {e}")
            raise
    return _redis_client


async def close_redis():
    """Close Redis connection (call on shutdown)."""
    global _redis_client
    if _redis_client is not None:
        # redis-py asyncio deprecates `close()` in favor of `aclose()` (>=5.0.1).
        aclose = getattr(_redis_client, "aclose", None)
        if callable(aclose):
            await aclose()
        else:
            await _redis_client.close()
        _redis_client = None
        logger.info("Redis connection closed")


# ==============================================================================
# Core Rate Limiting Function
# ==============================================================================

async def check_rate_limit(
    key: str,
    limit: int,
    window_seconds: int,
    error_message: str = "Rate limit exceeded"
) -> int:
    """
    Check if request is within rate limit using Redis INCR + EXPIRE.
    
    Args:
        key: Unique identifier for the rate limit bucket
        limit: Maximum requests allowed in window
        window_seconds: Time window in seconds
        error_message: Message to show when limit exceeded
    
    Returns:
        Current request count
    
    Raises:
        HTTPException 429 if limit exceeded
    """
    for attempt in range(2):
        try:
            r = await get_redis()

            # Atomic increment
            current = await r.incr(key)

            # Set expiry only on first request (when count is 1)
            if current == 1:
                await r.expire(key, window_seconds)

            # Check limit
            if current > limit:
                # Get TTL for Retry-After header
                ttl = await r.ttl(key)

                # Edge case: TTL = -1 means no expiry (shouldn't happen, but defensive)
                if ttl == -1:
                    await r.expire(key, window_seconds)
                    ttl = window_seconds

                logger.warning(f"Rate limit exceeded: {key} ({current}/{limit})")
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "error": error_message,
                        "limit": limit,
                        "window_seconds": window_seconds,
                        "retry_after": ttl if ttl > 0 else window_seconds,
                    },
                    headers={"Retry-After": str(ttl if ttl > 0 else window_seconds)}
                )

            return current

        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            if attempt == 0 and _is_redis_runtime_failure(e):
                logger.warning("Redis client unhealthy, resetting and retrying once: %s", e)
                await _reset_redis_client()
                continue

            logger.error(f"Redis unavailable: {e}")
            # Fail-closed in production, fail-open in dev
            if is_prod_env():
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Rate limiter unavailable. Please try again later."
                )
            return 0

    return 0


# ==============================================================================
# Rate Limit Decorators / Dependencies
# ==============================================================================

def get_client_ip(request: Request) -> str:
    """Extract client IP, trusting proxy headers only from configured proxies."""
    direct_host = request.client.host if request.client else None
    if _remote_host_is_trusted_proxy(direct_host):
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            candidate = forwarded.split(",")[0].strip()
            if candidate:
                return candidate

        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            candidate = real_ip.strip()
            if candidate:
                return candidate

    return direct_host or "unknown"


async def rate_limit_login(request: Request) -> int:
    """
    Rate limit login attempts - Anti brute-force protection.
    
    Limit: 10 attempts per minute per IP (free tier)
    Key format: rl:login:{ip}
    """
    ip = get_client_ip(request)
    key = f"rl:login:{ip}"
    
    # Use free tier limit (login is pre-auth)
    limit = get_limit("free", "login_per_minute_per_ip")
    
    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=60,
        error_message="Too many login attempts. Please try again later."
    )


async def rate_limit_signup(request: Request) -> int:
    """
    Rate limit signup attempts - Anti spam/abuse protection.

    Limit: 10 attempts per minute per IP (free tier)
    Key format: rl:signup:{ip}
    """
    ip = get_client_ip(request)
    key = f"rl:signup:{ip}"

    # Signup is pre-auth, reuse free-tier login ceiling by IP.
    limit = get_limit("free", "login_per_minute_per_ip")

    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=60,
        error_message="Too many signup attempts. Please try again later."
    )


async def rate_limit_oauth_callback_ip(ip: str, plan: str = "free") -> int:
    """
    Rate limit OAuth callback endpoint (anti-abuse).

    Key format: rl:oauth_callback:{ip}
    """
    key = f"rl:oauth_callback:{ip}"
    limit = get_limit(plan, "oauth_callback_per_minute_per_ip")
    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=60,
        error_message="Too many OAuth callback attempts. Please try again later.",
    )


async def rate_limit_verify_email(request: Request, plan: str = "free") -> int:
    ip = get_client_ip(request)
    key = f"rl:verify_email:{ip}"
    limit = get_limit(plan, "verify_email_attempts_per_10_minutes_per_ip")
    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=600,
        error_message="Too many verification attempts. Please try again later.",
    )


async def rate_limit_resend_verification(user_id: str, plan: str = "free") -> int:
    key = f"rl:resend_verification:{user_id}"
    limit = get_limit(plan, "resend_verification_per_hour_per_user")
    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=3600,
        error_message="Too many verification code requests. Please try again later.",
    )


async def rate_limit_forgot_password(request: Request, plan: str = "free") -> int:
    ip = get_client_ip(request)
    key = f"rl:forgot_password:{ip}"
    limit = get_limit(plan, "forgot_password_per_hour_per_ip")
    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=3600,
        error_message="Too many password reset requests. Please try again later.",
    )


async def rate_limit_reset_password(request: Request, plan: str = "free") -> int:
    ip = get_client_ip(request)
    key = f"rl:reset_password:{ip}"
    limit = get_limit(plan, "reset_password_per_10_minutes_per_ip")
    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=600,
        error_message="Too many password reset attempts. Please try again later.",
    )


async def rate_limit_bootstrap(user_id: str, project_id: str, plan: str = "free") -> int:
    """
    Rate limit bootstrap/scrape operations - Expensive operations.
    
    Limit: 10 per hour (free) / 100 per hour (pro)
    Key format: rl:bootstrap:{user_id}:{project_id}
    """
    key = f"rl:bootstrap:{user_id}:{project_id}"
    limit = get_limit(plan, "bootstrap_per_hour")
    
    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=3600,  # 1 hour
        error_message="Bootstrap limit reached. Upgrade to Pro for more."
    )


async def rate_limit_api(user_id: str, plan: str = "free") -> int:
    """
    Global API rate limit per user.
    
    Limit: 180 per minute (free) / 600 per minute (pro)
    Key format: rl:api:{user_id}
    """
    key = f"rl:api:{user_id}"
    limit = get_limit(plan, "api_per_minute")
    
    return await check_rate_limit(
        key=key,
        limit=limit,
        window_seconds=60,
        error_message="API rate limit exceeded. Please slow down or upgrade."
    )


# ==============================================================================
# Legacy compatibility (for existing code)
# ==============================================================================

async def check_bootstrap_rate_limit_async(request: Request):
    """
    Legacy async rate limit check for bootstrap.
    
    Extracts project_id from path params.
    NOTE: For full protection, use rate_limit_bootstrap with user_id.
    """
    project_id = request.path_params.get("project_id", "unknown")
    # Use project_id as pseudo user_id for backward compatibility
    await rate_limit_bootstrap(
        user_id=project_id,
        project_id=project_id,
        plan="free"
    )


# ==============================================================================
# Utility Functions
# ==============================================================================

async def get_rate_limit_status(key: str) -> dict:
    """Get current rate limit status for a key (for debugging/monitoring)."""
    try:
        r = await get_redis()
        current = await r.get(key)
        ttl = await r.ttl(key)
        return {
            "key": key,
            "current": int(current) if current else 0,
            "ttl_seconds": ttl if ttl > 0 else 0,
        }
    except Exception:
        return {"key": key, "error": "Redis unavailable"}


async def reset_rate_limit(key: str) -> bool:
    """Reset a rate limit key (admin use only)."""
    try:
        r = await get_redis()
        await r.delete(key)
        logger.info(f"Rate limit reset: {key}")
        return True
    except Exception:
        return False
