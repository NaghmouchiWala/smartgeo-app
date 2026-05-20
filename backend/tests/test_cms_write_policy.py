from __future__ import annotations

from app.services.cms_write_policy import (
    AUTO_SAFE,
    COMPANION_ENHANCED,
    MANUAL_REVIEW,
    resolve_action_write_policy,
)


def _base_connection(**overrides):
    connection = {
        "cms_type": "wordpress",
        "seo_provider": "unknown",
        "companion_installed": False,
        "companion_compatible": False,
        "companion_version": None,
        "companion_capabilities": [],
    }
    connection.update(overrides)
    return connection


def test_update_title_product_requires_manual_review_without_safe_seo_target():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_TITLE"},
        cms_type="wordpress",
        resource_type="product",
        cms_connection=_base_connection(seo_provider="yoast"),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "product_name"
    assert policy["applies_to_visible_content"] is True
    assert policy["companion_recommended"] is True


def test_update_title_product_stays_manual_even_when_companion_meta_description_is_available():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_TITLE"},
        cms_type="wordpress",
        resource_type="product",
        cms_connection=_base_connection(
            seo_provider="yoast",
            companion_installed=True,
            companion_compatible=True,
            companion_version="0.2.1",
            companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        ),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "product_name"
    assert policy["applies_to_visible_content"] is True


def test_update_meta_description_product_blocks_without_safe_seo_only_target():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_META_DESCRIPTION"},
        cms_type="wordpress",
        resource_type="product",
        cms_connection=_base_connection(seo_provider="rankmath"),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "manual_only"


def test_update_meta_description_product_prefers_companion_seo_when_available():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_META_DESCRIPTION"},
        cms_type="wordpress",
        resource_type="product",
        cms_connection=_base_connection(
            seo_provider="yoast",
            companion_installed=True,
            companion_compatible=True,
            companion_version="0.2.1",
            companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        ),
    )

    assert policy["mode"] == COMPANION_ENHANCED
    assert policy["safe"] is True
    assert policy["write_target"] == "companion_seo_meta_description"
    assert policy["applies_to_visible_content"] is False


def test_update_meta_description_product_category_blocks_without_taxonomy_companion_capability():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_META_DESCRIPTION"},
        cms_type="wordpress",
        resource_type="product_cat",
        cms_connection=_base_connection(
            seo_provider="yoast",
            companion_installed=True,
            companion_compatible=True,
            companion_version="0.3.0",
            companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        ),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "manual_only"
    assert policy["companion_recommended"] is True


def test_update_meta_description_product_category_requires_public_result_companion_version():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_META_DESCRIPTION"},
        cms_type="wordpress",
        resource_type="product_cat",
        cms_connection=_base_connection(
            seo_provider="yoast",
            companion_installed=True,
            companion_compatible=True,
            companion_version="0.3.1",
            companion_capabilities=[
                "companion_seo_read",
                "companion_meta_description_write",
                "companion_taxonomy_sync",
                "companion_taxonomy_meta_description_write",
            ],
        ),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "manual_only"
    assert policy["companion_recommended"] is True


def test_update_meta_description_product_category_uses_companion_when_taxonomy_capability_is_available():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_META_DESCRIPTION"},
        cms_type="wordpress",
        resource_type="product_cat",
        cms_connection=_base_connection(
            seo_provider="yoast",
            companion_installed=True,
            companion_compatible=True,
            companion_version="0.3.2",
            companion_capabilities=[
                "companion_seo_read",
                "companion_meta_description_write",
                "companion_taxonomy_sync",
                "companion_taxonomy_meta_description_write",
            ],
        ),
    )

    assert policy["mode"] == COMPANION_ENHANCED
    assert policy["safe"] is True
    assert policy["write_target"] == "companion_seo_meta_description"
    assert policy["applies_to_visible_content"] is False


def test_update_meta_description_product_category_keeps_rankmath_review_only_until_public_rendering_is_verified():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_META_DESCRIPTION"},
        cms_type="wordpress",
        resource_type="product_cat",
        cms_connection=_base_connection(
            seo_provider="rankmath",
            companion_installed=True,
            companion_compatible=True,
            companion_version="0.3.2",
            companion_capabilities=[
                "companion_seo_read",
                "companion_meta_description_write",
                "companion_taxonomy_sync",
                "companion_taxonomy_meta_description_write",
            ],
        ),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "manual_only"
    assert "public rendering is verified" in policy["warning"]


def test_update_meta_description_page_keeps_existing_safe_wordpress_chain():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_META_DESCRIPTION"},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(seo_provider="unknown"),
    )

    assert policy["mode"] == AUTO_SAFE
    assert policy["safe"] is True
    assert policy["write_target"] == "wp_meta_description_chain"


def test_update_title_page_without_companion_stays_auto_safe():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_TITLE"},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(seo_provider="unknown"),
    )

    assert policy["mode"] == AUTO_SAFE
    assert policy["safe"] is True
    assert policy["write_target"] == "wp_title"
    assert policy["applies_to_visible_content"] is False


def test_add_h1_is_always_manual_review():
    policy = resolve_action_write_policy(
        action={"type": "ADD_H1"},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "content_body"


def test_set_canonical_is_always_manual_review():
    policy = resolve_action_write_policy(
        action={"type": "SET_CANONICAL"},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "manual_only"


def test_add_faq_schema_requires_companion_capabilities():
    manual = resolve_action_write_policy(
        action={"type": "ADD_FAQ_SCHEMA"},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(),
    )
    safe = resolve_action_write_policy(
        action={"type": "ADD_FAQ_SCHEMA"},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(
            companion_installed=True,
            companion_compatible=True,
            companion_capabilities=["companion_faq_render", "companion_jsonld_render"],
        ),
    )

    assert manual["mode"] == MANUAL_REVIEW
    assert safe["mode"] == AUTO_SAFE
    assert safe["write_target"] == "companion_faq"


def test_add_structured_data_is_manual_review_until_dedicated_writer_exists():
    policy = resolve_action_write_policy(
        action={"type": "ADD_STRUCTURED_DATA"},
        cms_type="wordpress",
        resource_type="product",
        cms_connection=_base_connection(),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "structured_data"


def test_add_alt_text_respects_payload_support_mode():
    manual = resolve_action_write_policy(
        action={"type": "ADD_ALT_TEXT", "payload": {"manual_only": True, "support_mode": "manual_only"}},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(),
    )
    safe = resolve_action_write_policy(
        action={"type": "ADD_ALT_TEXT", "payload": {"manual_only": False, "support_mode": "auto_supported"}},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(),
    )

    assert manual["mode"] == MANUAL_REVIEW
    assert manual["safe"] is False
    assert safe["mode"] == AUTO_SAFE
    assert safe["safe"] is True


def test_shopify_title_policy_is_auto_safe_for_products():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_TITLE"},
        cms_type="shopify",
        resource_type="product",
        cms_connection={"cms_type": "shopify", "seo_provider": "unknown"},
    )

    assert policy["mode"] == AUTO_SAFE
    assert policy["safe"] is True
    assert policy["write_target"] == "shopify_title"
    assert policy["applies_to_visible_content"] is True


def test_shopify_meta_description_policy_uses_dedicated_seo_field():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_META_DESCRIPTION"},
        cms_type="shopify",
        resource_type="product",
        cms_connection={"cms_type": "shopify", "seo_provider": "unknown"},
    )

    assert policy["mode"] == AUTO_SAFE
    assert policy["safe"] is True
    assert policy["write_target"] == "shopify_metafields_global_description_tag"
    assert policy["applies_to_visible_content"] is False


def test_shopify_alt_text_stays_manual_review():
    policy = resolve_action_write_policy(
        action={"type": "ADD_ALT_TEXT", "payload": {"manual_only": True}},
        cms_type="shopify",
        resource_type="product",
        cms_connection={"cms_type": "shopify", "seo_provider": "unknown"},
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "manual_only"


def test_unsupported_cms_defaults_to_manual_review():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_TITLE"},
        cms_type="prestashop",
        resource_type="product",
        cms_connection={"cms_type": "prestashop", "seo_provider": "unknown"},
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "manual_only"


def test_companion_seopress_detection_does_not_enable_companion_seo_write_path():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_TITLE"},
        cms_type="wordpress",
        resource_type="product",
        cms_connection=_base_connection(
            seo_provider="seopress",
            companion_installed=True,
            companion_compatible=True,
            companion_version="0.2.1",
            companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        ),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "product_name"


def test_unknown_wordpress_action_defaults_to_manual_review():
    policy = resolve_action_write_policy(
        action={"type": "ADD_STATISTICS"},
        cms_type="wordpress",
        resource_type="page",
        cms_connection=_base_connection(),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "manual_only"


def test_companion_old_version_does_not_enable_companion_seo_write_path():
    policy = resolve_action_write_policy(
        action={"type": "UPDATE_TITLE"},
        cms_type="wordpress",
        resource_type="product",
        cms_connection=_base_connection(
            seo_provider="yoast",
            companion_installed=True,
            companion_compatible=True,
            companion_version="0.1.0",
            companion_capabilities=["companion_seo_read", "companion_meta_description_write"],
        ),
    )

    assert policy["mode"] == MANUAL_REVIEW
    assert policy["safe"] is False
    assert policy["write_target"] == "product_name"
