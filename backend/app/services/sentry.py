from __future__ import annotations

import os
import sys
from typing import Any


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return max(0.0, min(1.0, value))


def sentry_debug_route_enabled() -> bool:
    return _env_bool("SENTRY_DEBUG_ROUTE_ENABLED", False)


def init_sentry() -> bool:
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    if "pytest" in sys.modules and not _env_bool("SENTRY_ENABLE_IN_TESTS", False):
        return False

    try:
        import sentry_sdk
    except ImportError:
        return False

    environment = os.getenv("SENTRY_ENVIRONMENT") or os.getenv("ENV") or "development"
    release = os.getenv("SENTRY_RELEASE") or None

    init_kwargs: dict[str, Any] = {
        "dsn": dsn,
        "environment": environment,
        "release": release,
        "send_default_pii": _env_bool("SENTRY_SEND_DEFAULT_PII", False),
        "traces_sample_rate": _env_float("SENTRY_TRACES_SAMPLE_RATE", 0.05),
        "profile_session_sample_rate": _env_float("SENTRY_PROFILES_SAMPLE_RATE", 0.0),
        "profile_lifecycle": os.getenv("SENTRY_PROFILE_LIFECYCLE", "trace"),
        "enable_logs": _env_bool("SENTRY_ENABLE_LOGS", False),
    }
    init_kwargs = {key: value for key, value in init_kwargs.items() if value is not None}

    try:
        sentry_sdk.init(**init_kwargs)
    except TypeError:
        # Keep startup compatible if the installed SDK is older than one of the
        # optional logs/profiling parameters.
        for optional_key in ("enable_logs", "profile_session_sample_rate", "profile_lifecycle"):
            init_kwargs.pop(optional_key, None)
        sentry_sdk.init(**init_kwargs)

    return True
