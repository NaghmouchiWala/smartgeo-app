from __future__ import annotations

from typing import Any

WORDPRESS_COMPANION_SLUG = "smartgeo-companion"
WORDPRESS_COMPANION_NAMESPACE = "smartgeo/v1"
WORDPRESS_COMPANION_VERSION = "0.3.2"
WORDPRESS_COMPANION_MIN_VERSION = "0.1.0"
WORDPRESS_COMPANION_SEO_MIN_VERSION = "0.2.0"
WORDPRESS_COMPANION_TAXONOMY_SEO_MIN_VERSION = "0.3.2"
WORDPRESS_COMPANION_FAQ_CAPABILITIES = [
    "companion_faq_render",
    "companion_jsonld_render",
]
WORDPRESS_COMPANION_SEO_CAPABILITIES = [
    "companion_seo_read",
    "companion_meta_description_write",
]
WORDPRESS_COMPANION_TAXONOMY_SEO_CAPABILITIES = [
    "companion_taxonomy_sync",
    "companion_taxonomy_meta_description_write",
]
WORDPRESS_COMPANION_ALL_CAPABILITIES = [
    "companion_installed",
    *WORDPRESS_COMPANION_FAQ_CAPABILITIES,
    *WORDPRESS_COMPANION_SEO_CAPABILITIES,
    *WORDPRESS_COMPANION_TAXONOMY_SEO_CAPABILITIES,
    "companion_meta_sync",
]


def _parse_semver(value: str | None) -> tuple[int, int, int]:
    text = str(value or "0.0.0").strip()
    parts = text.split(".")[:3]
    normalized: list[int] = []
    for part in parts:
        # Accept lightweight suffixes such as "0.1.0-beta" by comparing only
        # the numeric portions. This is compatibility gating, not full semver.
        digits = "".join(ch for ch in part if ch.isdigit())
        normalized.append(int(digits or "0"))
    while len(normalized) < 3:
        normalized.append(0)
    return tuple(normalized[:3])


def is_wordpress_companion_compatible(
    *,
    version: str | None,
    capabilities: list[str] | None,
) -> tuple[bool, str | None]:
    version_value = str(version or "").strip()
    capability_list = [str(item or "").strip() for item in list(capabilities or []) if str(item or "").strip()]

    missing = [cap for cap in WORDPRESS_COMPANION_FAQ_CAPABILITIES if cap not in capability_list]
    if missing:
        return False, f"Missing companion capabilities: {', '.join(sorted(missing))}"

    if _parse_semver(version_value) < _parse_semver(WORDPRESS_COMPANION_MIN_VERSION):
        return False, f"Companion version {version_value or 'unknown'} is below required {WORDPRESS_COMPANION_MIN_VERSION}"

    return True, None


def is_wordpress_companion_seo_compatible(
    *,
    version: str | None,
    capabilities: list[str] | None,
) -> tuple[bool, str | None]:
    version_value = str(version or "").strip()
    capability_list = [str(item or "").strip() for item in list(capabilities or []) if str(item or "").strip()]

    missing = [cap for cap in WORDPRESS_COMPANION_SEO_CAPABILITIES if cap not in capability_list]
    if missing:
        return False, f"Missing companion SEO capabilities: {', '.join(sorted(missing))}"

    if _parse_semver(version_value) < _parse_semver(WORDPRESS_COMPANION_SEO_MIN_VERSION):
        return (
            False,
            f"Companion version {version_value or 'unknown'} is below required {WORDPRESS_COMPANION_SEO_MIN_VERSION} for SEO writes",
        )

    return True, None


def is_wordpress_companion_taxonomy_seo_compatible(
    *,
    version: str | None,
    capabilities: list[str] | None,
) -> tuple[bool, str | None]:
    seo_compatible, seo_error = is_wordpress_companion_seo_compatible(version=version, capabilities=capabilities)
    if not seo_compatible:
        return False, seo_error

    version_value = str(version or "").strip()
    capability_list = [str(item or "").strip() for item in list(capabilities or []) if str(item or "").strip()]
    missing = [cap for cap in WORDPRESS_COMPANION_TAXONOMY_SEO_CAPABILITIES if cap not in capability_list]
    if missing:
        return False, f"Missing companion category SEO capabilities: {', '.join(sorted(missing))}"

    if _parse_semver(version_value) < _parse_semver(WORDPRESS_COMPANION_TAXONOMY_SEO_MIN_VERSION):
        return (
            False,
            f"Companion version {version_value or 'unknown'} is below required {WORDPRESS_COMPANION_TAXONOMY_SEO_MIN_VERSION} for category SEO publishing",
        )

    return True, None


def build_wordpress_companion_state(
    health: dict[str, Any] | None,
    *,
    error: str | None = None,
) -> dict[str, Any]:
    if not health:
        return {
            "companion_installed": False,
            "companion_compatible": False,
            "companion_version": None,
            "companion_capabilities": [],
            "companion_error": error,
            "seo_provider": None,
            "seo_provider_details": {},
        }

    version = str(health.get("version") or "").strip() or None
    capabilities = [
        str(item or "").strip()
        for item in list(health.get("capabilities") or [])
        if str(item or "").strip()
    ]
    compatible, compatibility_error = is_wordpress_companion_compatible(
        version=version,
        capabilities=capabilities,
    )
    return {
        "companion_installed": True,
        "companion_compatible": compatible,
        "companion_version": version,
        "companion_capabilities": capabilities,
        "companion_error": error or compatibility_error,
        "seo_provider": str(health.get("seo_provider") or "").strip() or None,
        "seo_provider_details": dict(health.get("seo_provider_details") or {}),
    }
