from __future__ import annotations

import os
import sys
from typing import Any

_SENSITIVE_LOG_ATTRIBUTE_PARTS = (
    "authorization",
    "api_key",
    "apikey",
    "cookie",
    "password",
    "secret",
    "set-cookie",
    "token",
)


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


def _before_send_log(log: dict[str, Any], _hint: Any) -> dict[str, Any] | None:
    severity = str(log.get("severity_text") or "").lower()
    environment = os.getenv("SENTRY_ENVIRONMENT") or os.getenv("ENV") or "development"
    if environment == "production" and severity == "debug":
        return None

    attributes = log.get("attributes")
    if isinstance(attributes, dict):
        for key in list(attributes.keys()):
            folded = str(key).strip().lower()
            if any(part in folded for part in _SENSITIVE_LOG_ATTRIBUTE_PARTS):
                attributes.pop(key, None)

    return log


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
        "before_send_log": _before_send_log,
    }
    init_kwargs = {key: value for key, value in init_kwargs.items() if value is not None}

    try:
        sentry_sdk.init(**init_kwargs)
    except TypeError:
        # Keep startup compatible if the installed SDK is older than one of the
        # optional logs/profiling parameters.
        for optional_key in (
            "enable_logs",
            "before_send_log",
            "profile_session_sample_rate",
            "profile_lifecycle",
        ):
            init_kwargs.pop(optional_key, None)
        sentry_sdk.init(**init_kwargs)

    if init_kwargs.get("enable_logs"):
        sentry_sdk.logger.info(
            "Backend Sentry logging initialized",
            attributes={
                "service": "smartgeo_backend",
                "environment": environment,
                "release_configured": bool(release),
            },
        )

    return True
