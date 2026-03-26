# backend/app/services/utils.py
"""
Centralized utilities: logging, validation helpers, URL normalization.
DRY approach to avoid repeated try/except patterns.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

from bson import ObjectId
from bson.errors import InvalidId

from app.services.log_context import ContextFilter


# --- Logging setup ---
# Use __name__ for module-level loggers in other files:
#   logger = logging.getLogger(__name__)
# This root logger configures format for the whole app.

def get_logger(name: str) -> logging.Logger:
    """
    Get a configured logger for a module.
    Usage: logger = get_logger(__name__)
    """
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.addFilter(ContextFilter())
        handler.setFormatter(
            logging.Formatter(
                "[%(asctime)s] [%(levelname)s] [%(name)s] "
                "[rid=%(request_id)s uid=%(user_id)s pid=%(project_id)s] "
                "%(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


# --- URL Normalization ---
# "Safe" normalization: consistent canonical form without losing meaningful differences.
# Used for: uniqueness (index), lookup, comparison.
# Preserves: path, meaningful query params, explicit scheme.
# Removes: fragments, default ports, trailing dot on domain.

def normalize_url(url: str, default_scheme: str = "https") -> str:
    """
    Normalize URL to a canonical form for consistent storage and lookup.
    
    Rules (conservative, non-aggressive):
    - Strip whitespace
    - Add default_scheme:// ONLY if no scheme present (respects explicit http://)
    - Lowercase scheme and host
    - Remove trailing dot on domain (example.com. -> example.com)
    - Remove default ports (:80 for http, :443 for https)
    - Remove fragment (#section) - not sent to server
    - Remove trailing slash ONLY on root path (/ -> empty)
    - Keep query params as-is (important for e-commerce)
    - Keep path case as-is (case-sensitive on most servers)
    - Preserve userinfo (user:pass@) if present
    - Handle IPv6 addresses correctly ([::1])
    
    Examples:
        normalize_url("HTTPS://Example.Com./Path/")  -> "https://example.com/Path/"
        normalize_url("https://example.com:443/")    -> "https://example.com"
        normalize_url("http://example.com:80/page")  -> "http://example.com/page"
        normalize_url("https://example.com/#section") -> "https://example.com"
        normalize_url("example.com/page")            -> "https://example.com/page"
        normalize_url("http://example.com/page")     -> "http://example.com/page" (keeps http)
        normalize_url("http://user:pass@example.com") -> "http://user:pass@example.com"
    
    Semantic contract:
    - Input: any user-provided or fetched URL (raw)
    - Output: canonical URL suitable for storage/index/lookup
    
    Default scheme behavior:
    - URLs without scheme get default_scheme (https by default)
    - This is a product decision: assume HTTPS for user-entered URLs
    """
    if not url:
        return url
    
    # Strip whitespace
    url = url.strip()
    
    # Add scheme ONLY if missing (respect explicit http://)
    if not url.startswith(("http://", "https://")):
        url = f"{default_scheme}://{url}"
    
    # Parse URL
    parsed = urlparse(url)
    
    # Lowercase scheme
    scheme = parsed.scheme.lower()
    
    # Extract components properly (handles user:pass@host:port and IPv6)
    hostname = parsed.hostname or ""
    port = parsed.port
    username = parsed.username
    password = parsed.password
    
    # Lowercase hostname (but not username/password)
    hostname = hostname.lower()
    
    # Remove trailing dot on domain (RFC 3986)
    if hostname.endswith('.'):
        hostname = hostname[:-1]
    
    # Determine if port should be kept (non-default ports only)
    include_port = False
    if port is not None:
        if scheme == "https" and port != 443:
            include_port = True
        elif scheme == "http" and port != 80:
            include_port = True
        # Other schemes: keep port as-is
        elif scheme not in ("http", "https"):
            include_port = True
    
    # Reconstruct netloc properly
    # Handle IPv6: hostname comes without brackets from parsed.hostname
    if ":" in hostname:  # IPv6
        host_part = f"[{hostname}]"
    else:
        host_part = hostname
    
    if include_port and port:
        host_part = f"{host_part}:{port}"
    
    # Add userinfo if present
    if username:
        userinfo = username
        if password:
            userinfo = f"{userinfo}:{password}"
        netloc = f"{userinfo}@{host_part}"
    else:
        netloc = host_part
    
    # Keep path as-is (case-sensitive for most servers)
    path = parsed.path
    
    # Remove trailing slash only for root path
    if path == "/":
        path = ""
    
    # Remove fragment (not sent to server anyway)
    fragment = ""
    
    # Keep query params as-is (important for e-commerce)
    query = parsed.query
    
    # Reconstruct
    return urlunparse((scheme, netloc, path, parsed.params, query, fragment))


# --- ObjectId validation ---

class InvalidObjectIdError(ValueError):
    """Raised when a string is not a valid MongoDB ObjectId."""
    pass


def validate_object_id(value: str, field_name: str = "id") -> ObjectId:
    """
    Validate and convert a string to ObjectId.
    Raises InvalidObjectIdError with a clear message if invalid.
    
    Usage:
        oid = validate_object_id(page_id, "page_id")
    """
    if not value:
        raise InvalidObjectIdError(f"Invalid {field_name}: cannot be empty")
    try:
        return ObjectId(value)
    except (InvalidId, TypeError) as e:
        raise InvalidObjectIdError(f"Invalid {field_name}: {value}") from e


def is_valid_object_id(value: Optional[str]) -> bool:
    """
    Check if a string is a valid ObjectId without raising.
    """
    if not value:
        return False
    try:
        ObjectId(value)
        return True
    except (InvalidId, TypeError):
        return False


def parse_datetime_optional(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def parse_datetime_or(value: Any, fallback: datetime) -> datetime:
    parsed = parse_datetime_optional(value)
    return parsed if parsed is not None else fallback


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def with_id(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    out = dict(doc)
    if "_id" in out:
        out["id"] = str(out.pop("_id"))
    return out


def updated_at_sort_key(value: object) -> datetime:
    return parse_datetime_or(value, datetime.min.replace(tzinfo=timezone.utc))


def stable_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
