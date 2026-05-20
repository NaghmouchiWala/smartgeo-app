from __future__ import annotations

from typing import Any

from app.services.cms_companion import (
    is_wordpress_companion_seo_compatible,
    is_wordpress_companion_taxonomy_seo_compatible,
)
from app.services.cms_wordpress import (
    SEO_PROVIDER_RANKMATH,
    SEO_PROVIDER_UNKNOWN,
    SEO_PROVIDER_YOAST,
    WordPressClient,
)

AUTO_SAFE = "auto_safe"
COMPANION_ENHANCED = "companion_enhanced"
MANUAL_REVIEW = "manual_review"


def _supports_companion_seo(cms_connection: dict[str, Any] | None) -> bool:
    connection = cms_connection or {}
    if not bool(connection.get("companion_installed")):
        return False
    compatible, _ = is_wordpress_companion_seo_compatible(
        version=str(connection.get("companion_version") or "").strip() or None,
        capabilities=list(connection.get("companion_capabilities") or []),
    )
    return compatible


def _supports_companion_taxonomy_seo(cms_connection: dict[str, Any] | None) -> bool:
    compatible, _ = is_wordpress_companion_taxonomy_seo_compatible(
        version=str((cms_connection or {}).get("companion_version") or "").strip() or None,
        capabilities=list((cms_connection or {}).get("companion_capabilities") or []),
    )
    return compatible


def _resolve_wordpress_policy(
    *,
    action_type: str,
    resource_type: str,
    cms_connection: dict[str, Any] | None = None,
    cms_client: Any | None = None,
) -> dict[str, Any]:
    seo_provider = str((cms_connection or {}).get("seo_provider") or SEO_PROVIDER_UNKNOWN).strip().lower() or SEO_PROVIDER_UNKNOWN
    companion_seo_enabled = _supports_companion_seo(cms_connection)
    provider = seo_provider

    if action_type == "UPDATE_TITLE":
        target = (
            cms_client.resolve_title_target(resource_type, seo_provider=seo_provider, companion_seo_enabled=companion_seo_enabled)
            if cms_client and hasattr(cms_client, "resolve_title_target")
            else WordPressClient.resolve_title_target(resource_type, seo_provider=seo_provider, companion_seo_enabled=companion_seo_enabled)
        )
        mode = COMPANION_ENHANCED if target["target"] == "companion_seo_title" else AUTO_SAFE if target.get("safe") else MANUAL_REVIEW
        return {
            "mode": mode,
            "write_target": target["target"],
            "safe": bool(target.get("safe")),
            "warning": target.get("warning"),
            "provider": target.get("provider") or provider,
            "applies_to_visible_content": bool(target.get("applies_to_visible_content")),
            "companion_recommended": not bool(target.get("safe")) and resource_type == "product" and seo_provider in {SEO_PROVIDER_YOAST, SEO_PROVIDER_RANKMATH},
        }

    if action_type == "UPDATE_META_DESCRIPTION":
        if resource_type == "product_cat":
            taxonomy_ready = _supports_companion_taxonomy_seo(cms_connection)
            safe_provider = provider == SEO_PROVIDER_YOAST
            safe = taxonomy_ready and safe_provider
            return {
                "mode": COMPANION_ENHANCED if safe else MANUAL_REVIEW,
                "write_target": "companion_seo_meta_description" if safe else "manual_only",
                "safe": safe,
                "warning": None
                if safe
                else (
                    "SmartGEO Companion category publishing is verified for Yoast SEO categories. "
                    "Other SEO plugins stay review-only until public rendering is verified."
                    if provider != SEO_PROVIDER_YOAST
                    else "SmartGEO Companion must support WooCommerce category SEO fields before this category meta description can be published automatically."
                ),
                "provider": provider,
                "applies_to_visible_content": False,
                "companion_recommended": not safe and provider in {SEO_PROVIDER_YOAST, SEO_PROVIDER_RANKMATH},
            }
        target = (
            cms_client.resolve_meta_description_target(resource_type, seo_provider=seo_provider, companion_seo_enabled=companion_seo_enabled)
            if cms_client and hasattr(cms_client, "resolve_meta_description_target")
            else WordPressClient.resolve_meta_description_target(resource_type, seo_provider=seo_provider, companion_seo_enabled=companion_seo_enabled)
        )
        mode = COMPANION_ENHANCED if target["target"] == "companion_seo_meta_description" else AUTO_SAFE if target.get("safe") else MANUAL_REVIEW
        return {
            "mode": mode,
            "write_target": target["target"],
            "safe": bool(target.get("safe")),
            "warning": target.get("warning"),
            "provider": target.get("provider") or provider,
            "applies_to_visible_content": bool(target.get("applies_to_visible_content")),
            "companion_recommended": not bool(target.get("safe")) and resource_type == "product" and seo_provider in {SEO_PROVIDER_YOAST, SEO_PROVIDER_RANKMATH},
        }

    if action_type == "ADD_H1":
        return {
            "mode": MANUAL_REVIEW,
            "write_target": "content_body",
            "safe": False,
            "warning": "This change would require editing visible page content. Review manually before publishing.",
            "provider": provider,
            "applies_to_visible_content": True,
            "companion_recommended": False,
        }

    if action_type == "SET_CANONICAL":
        return {
            "mode": MANUAL_REVIEW,
            "write_target": "manual_only",
            "safe": False,
            "warning": "Canonical changes are treated as manual review because they often depend on template-level or site-level decisions.",
            "provider": provider,
            "applies_to_visible_content": False,
            "companion_recommended": False,
        }

    if action_type == "ADD_FAQ_SCHEMA":
        faq_caps = {
            str(item or "").strip()
            for item in list((cms_connection or {}).get("companion_capabilities") or [])
            if str(item or "").strip()
        }
        faq_ready = bool((cms_connection or {}).get("companion_installed")) and bool((cms_connection or {}).get("companion_compatible")) and {
            "companion_faq_render",
            "companion_jsonld_render",
        }.issubset(faq_caps)
        return {
            "mode": AUTO_SAFE if faq_ready else MANUAL_REVIEW,
            "write_target": "companion_faq" if faq_ready else "manual_only",
            "safe": faq_ready,
            "warning": None if faq_ready else "Install or update SmartGEO Companion before publishing FAQ changes automatically.",
            "provider": provider,
            "applies_to_visible_content": False,
            "companion_recommended": not faq_ready,
        }

    if action_type == "ADD_STRUCTURED_DATA":
        return {
            "mode": MANUAL_REVIEW,
            "write_target": "structured_data",
            "safe": False,
            "warning": "Structured data payloads require manual review until a dedicated JSON-LD publishing path is available.",
            "provider": provider,
            "applies_to_visible_content": False,
            "companion_recommended": False,
        }

    if action_type == "ADD_ALT_TEXT":
        return {
            "mode": AUTO_SAFE,
            "write_target": "wp_media_alt_text",
            "safe": True,
            "warning": None,
            "provider": provider,
            "applies_to_visible_content": False,
            "companion_recommended": False,
        }

    return {
        "mode": MANUAL_REVIEW,
        "write_target": "manual_only",
        "safe": False,
        "warning": "This action type is not explicitly classified for safe auto-publishing yet. Review manually before publishing.",
        "provider": provider,
        "applies_to_visible_content": False,
        "companion_recommended": False,
    }


def _resolve_shopify_policy(
    *,
    action_type: str,
    resource_type: str,
    cms_connection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    provider = str((cms_connection or {}).get("seo_provider") or SEO_PROVIDER_UNKNOWN)
    if resource_type not in {"product", "page"}:
        return {
            "mode": MANUAL_REVIEW,
            "write_target": "manual_only",
            "safe": False,
            "warning": "Shopify auto-publishing is currently limited to products and pages.",
            "provider": provider,
            "applies_to_visible_content": False,
            "companion_recommended": False,
        }
    if action_type == "UPDATE_TITLE":
        return {
            "mode": AUTO_SAFE,
            "write_target": "shopify_title",
            "safe": True,
            "warning": None,
            "provider": provider,
            "applies_to_visible_content": True,
            "companion_recommended": False,
        }
    if action_type == "UPDATE_META_DESCRIPTION":
        return {
            "mode": AUTO_SAFE,
            "write_target": "shopify_metafields_global_description_tag",
            "safe": True,
            "warning": None,
            "provider": provider,
            "applies_to_visible_content": False,
            "companion_recommended": False,
        }
    return {
        "mode": MANUAL_REVIEW,
        "write_target": "manual_only",
        "safe": False,
        "warning": "This Shopify action type is not classified for safe auto-publishing yet.",
        "provider": provider,
        "applies_to_visible_content": False,
        "companion_recommended": False,
    }


def resolve_action_write_policy(
    *,
    action: dict[str, Any],
    cms_type: str,
    resource_type: str,
    cms_connection: dict[str, Any] | None = None,
    cms_client: Any | None = None,
) -> dict[str, Any]:
    action_type = str(action.get("type") or "").strip()
    normalized_cms_type = str(cms_type or "").strip().lower()
    normalized_resource_type = str(resource_type or "").strip().lower()

    if action_type == "ADD_ALT_TEXT":
        payload = action.get("payload") or {}
        support_mode = str(payload.get("support_mode") or "").strip().lower()
        manual_only = bool(payload.get("manual_only"))
        safe = support_mode == "auto_supported" and not manual_only
        return {
            "mode": AUTO_SAFE if safe else MANUAL_REVIEW,
            "write_target": "wp_media_alt_text" if safe else "manual_only",
            "safe": safe,
            "warning": None if safe else "This alt text change still needs manual review or media resolution.",
            "provider": str((cms_connection or {}).get("seo_provider") or SEO_PROVIDER_UNKNOWN),
            "applies_to_visible_content": False,
            "companion_recommended": False,
        }

    if normalized_cms_type == "wordpress":
        return _resolve_wordpress_policy(
            action_type=action_type,
            resource_type=normalized_resource_type,
            cms_connection=cms_connection,
            cms_client=cms_client,
        )

    if normalized_cms_type == "shopify":
        return _resolve_shopify_policy(
            action_type=action_type,
            resource_type=normalized_resource_type,
            cms_connection=cms_connection,
        )

    return {
        "mode": MANUAL_REVIEW,
        "write_target": "manual_only",
        "safe": False,
        "warning": "This CMS write path is not explicitly classified yet. Review manually until a safe target is implemented.",
        "provider": str((cms_connection or {}).get("seo_provider") or SEO_PROVIDER_UNKNOWN),
        "applies_to_visible_content": False,
        "companion_recommended": False,
    }
