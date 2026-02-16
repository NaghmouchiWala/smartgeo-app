"""Middleware package for 1Click SEO."""

from app.middleware.rate_limit import (
    # Core functions
    get_redis,
    close_redis,
    check_rate_limit,
    
    # Rate limit dependencies
    rate_limit_login,
    rate_limit_signup,
    rate_limit_bootstrap,
    rate_limit_api,
    get_client_ip,
    
    # Legacy compatibility
    check_bootstrap_rate_limit_async,
    
    # Utilities
    get_rate_limit_status,
    reset_rate_limit,
)

__all__ = [
    "get_redis",
    "close_redis",
    "check_rate_limit",
    "rate_limit_login",
    "rate_limit_signup",
    "rate_limit_bootstrap",
    "rate_limit_api",
    "get_client_ip",
    "check_bootstrap_rate_limit_async",
    "get_rate_limit_status",
    "reset_rate_limit",
]
