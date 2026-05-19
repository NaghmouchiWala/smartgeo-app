from __future__ import annotations

from app.services.business_context import (
    ACTION_AI_BOT_ACCESS_POLICY,
    ACTION_CATEGORY_BUSINESS_CONTENT_GAP,
    ACTION_CRAWL_ACCESS_BLOCKER,
    ACTION_PRODUCT_SCHEMA_QUALITY,
    build_crawl_access_blocker_action,
    enrich_action_with_business_context,
    generate_business_opportunity_actions,
)


def _features(**overrides):
    base = {
        "page_id": "507f1f77bcf86cd799439011",
        "project_id": "507f1f77bcf86cd799439012",
        "url": "https://example.com/products/test-product",
        "title": "Test Product",
        "h1": "Test Product",
        "word_count": 320,
        "robots_meta": "",
        "page_type": "product",
        "page_type_source": "jsonld",
        "page_type_confirmed": True,
        "page_type_confidence": 0.95,
        "snapshot_quality": {"reliable": True, "score": 0.95, "reasons": []},
        "primary_image_url": "https://example.com/p.jpg",
        "jsonld_types": [],
        "jsonld_objects": [],
    }
    base.update(overrides)
    return base


def test_ctr_business_context_requires_gsc_for_numeric_uplift():
    action = {
        "type": "UPDATE_TITLE",
        "url": "https://example.com/products/test-product",
        "payload": {"current": "Products", "proposed": "Test Product - Example"},
        "page_type": "product",
        "quality_gate": {
            "visible": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": True,
        },
    }

    no_gsc = enrich_action_with_business_context(action=action, project_id="project", features=_features())
    assert no_gsc["business_context"]["no_gsc_mode"] is True
    assert "estimated_click_uplift_month" not in no_gsc["business_context"]["impact"]

    with_gsc = enrich_action_with_business_context(
        action=action,
        project_id="project",
        features=_features(),
        gsc_metrics={"clicks": 10, "impressions": 2000, "position": 8, "ctr": 0.005},
    )
    assert with_gsc["business_context"]["category"] == "ctr_opportunity"
    assert with_gsc["business_context"]["impact"]["estimated_click_uplift_month"] > 0


def test_ctr_business_context_rejects_good_title_with_minor_proposal():
    action = {
        "type": "UPDATE_TITLE",
        "url": "https://example.com/products/galaxy-s25-ultra",
        "payload": {
            "current": "Samsung Galaxy S25 Ultra 256GB Titanium Black",
            "proposed": "Samsung Galaxy S25 Ultra 256GB Titanium Black - Example",
        },
        "page_type": "product",
        "quality_gate": {
            "visible": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": True,
        },
    }

    enriched = enrich_action_with_business_context(
        action=action,
        project_id="project",
        features=_features(
            title="Samsung Galaxy S25 Ultra 256GB Titanium Black",
            h1="Samsung Galaxy S25 Ultra 256GB Titanium Black",
        ),
        gsc_metrics={"clicks": 10, "impressions": 2000, "position": 8, "ctr": 0.005},
    )

    context = enriched["business_context"]
    assert context["category"] != "ctr_opportunity"
    assert "estimated_click_uplift_month" not in context["impact"]


def test_no_gsc_category_meta_becomes_qualitative_commerce_opportunity():
    action = {
        "type": "UPDATE_META_DESCRIPTION",
        "url": "https://example.com/category/business",
        "payload": {"current": "", "proposed": "Browse useful business books with current prices."},
        "page_type": "category",
        "quality_gate": {
            "visible": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": True,
        },
    }

    first = enrich_action_with_business_context(
        action=action,
        project_id="project",
        features=_features(
            url="https://example.com/category/business",
            page_type="category",
            title="Business",
            h1="Business",
            word_count=230,
        ),
    )
    second = enrich_action_with_business_context(
        action={**action, "url": "https://example.com/category/travel"},
        project_id="project",
        features=_features(
            url="https://example.com/category/travel",
            page_type="category",
            title="Travel",
            h1="Travel",
            word_count=230,
        ),
    )

    context = first["business_context"]
    assert context["category"] == "commerce_snippet_quality"
    assert context["outcome"] == "product_category_growth"
    assert context["grouping_scope"] == "template"
    assert context["no_gsc_mode"] is True
    assert "estimated_click_uplift_month" not in context["impact"]
    assert first["business_fingerprint"] == second["business_fingerprint"]


def test_connected_gsc_page_without_data_uses_page_level_copy():
    action = {
        "type": "UPDATE_META_DESCRIPTION",
        "url": "https://example.com/category/business",
        "payload": {"current": "", "proposed": "Browse useful business books."},
        "page_type": "category",
        "quality_gate": {
            "visible": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": True,
        },
    }

    enriched = enrich_action_with_business_context(
        action=action,
        project_id="project",
        features=_features(
            url="https://example.com/category/business",
            page_type="category",
            title="Business",
            h1="Business",
            word_count=230,
        ),
        search_console_status="synced_no_page_data",
    )

    context = enriched["business_context"]
    assert "Search Console has no data for this page yet" in context["user_problem"]
    assert "Search Console is not connected" not in context["user_problem"]
    assert context["impact"]["kpi"] == "GSC CTR once page data is available"


def test_commerce_snippet_with_gsc_baseline_does_not_use_connection_copy():
    action = {
        "type": "UPDATE_META_DESCRIPTION",
        "url": "https://example.com/category/business",
        "payload": {"current": "", "proposed": "Browse useful business books."},
        "page_type": "category",
        "quality_gate": {
            "visible": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": True,
        },
    }

    enriched = enrich_action_with_business_context(
        action=action,
        project_id="project",
        features=_features(
            url="https://example.com/category/business",
            page_type="category",
            title="Business",
            h1="Business",
            word_count=230,
        ),
        gsc_metrics={"clicks": 3, "impressions": 120, "position": 14.2},
        search_console_status="synced_with_data",
    )

    context = enriched["business_context"]
    assert "Search Console baseline data" in context["user_problem"]
    assert "Search Console is not connected" not in context["user_problem"]
    assert context["impact"]["kpi"] == "GSC CTR and clicks"
    assert context["no_gsc_mode"] is False


def test_action_level_gsc_metrics_are_used_for_baseline_when_param_omitted():
    action = {
        "type": "UPDATE_META_DESCRIPTION",
        "url": "https://example.com/category/business",
        "payload": {"current": "", "proposed": "Browse useful business books."},
        "page_type": "category",
        "gsc_metrics": {"clicks": 7, "impressions": 350, "position": 12.5},
        "quality_gate": {
            "visible": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": True,
        },
    }

    enriched = enrich_action_with_business_context(
        action=action,
        project_id="project",
        features=_features(
            url="https://example.com/category/business",
            page_type="category",
            title="Business",
            h1="Business",
            word_count=230,
        ),
        search_console_status="synced_with_data",
    )

    context = enriched["business_context"]
    assert context["baseline"]["clicks_28d"] == 7
    assert context["baseline"]["impressions_28d"] == 350
    assert context["baseline"]["avg_position_28d"] == 12.5
    assert context["evidence"]["gsc"]["clicks_28d"] == 7
    assert context["no_gsc_mode"] is False


def test_commerce_snippet_scores_above_generic_technical_foundation():
    base_gate = {
        "visible": True,
        "snapshot_reliable": True,
        "page_type_reliable": True,
        "payload_safe": True,
        "publish_eligible": True,
    }
    commerce = enrich_action_with_business_context(
        action={
            "type": "UPDATE_META_DESCRIPTION",
            "url": "https://example.com/category/business",
            "payload": {"current": "", "proposed": "Browse useful business books."},
            "page_type": "category",
            "quality_gate": base_gate,
        },
        project_id="project",
        features=_features(
            url="https://example.com/category/business",
            page_type="category",
            title="Business",
            h1="Business",
        ),
    )
    technical = enrich_action_with_business_context(
        action={
            "type": "SET_HTML_LANG",
            "url": "https://example.com/category/business",
            "payload": {"current": "", "proposed": "en"},
            "page_type": "category",
            "quality_gate": base_gate,
        },
        project_id="project",
        features=_features(
            url="https://example.com/category/business",
            page_type="category",
            title="Business",
            h1="Business",
        ),
    )

    assert commerce["business_value_score"] > technical["business_value_score"]


def test_alt_text_actions_get_image_accessibility_context():
    action = {
        "type": "ADD_ALT_TEXT",
        "url": "https://example.com/category/business",
        "value_summary": "Add alt text so linked images are easier to understand and index.",
        "page_type": "category",
        "quality_gate": {
            "visible": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": True,
        },
    }

    enriched = enrich_action_with_business_context(
        action=action,
        project_id="project",
        features=_features(
            url="https://example.com/category/business",
            page_type="category",
            title="Business",
            h1="Business",
        ),
    )

    context = enriched["business_context"]
    assert context["category"] == "image_alt_quality"
    assert context["outcome"] == "image_accessibility"
    assert context["grouping_scope"] == "template"
    assert context["title"] == "Add descriptive alt text to important images"
    assert context["impact"]["kpi"] == "Images with descriptive alt text"


def test_technical_foundation_actions_get_specific_context():
    action = {
        "type": "SET_HTML_LANG",
        "url": "https://example.com/products/test-product",
        "payload": {"current": "", "proposed": "fr"},
        "page_type": "product",
        "quality_gate": {
            "visible": True,
            "snapshot_reliable": True,
            "page_type_reliable": True,
            "payload_safe": True,
            "publish_eligible": True,
        },
    }

    enriched = enrich_action_with_business_context(
        action=action,
        project_id="project",
        features=_features(),
    )

    context = enriched["business_context"]
    assert context["category"] == "technical_page_foundation"
    assert context["outcome"] == "technical_foundation"
    assert context["grouping_scope"] == "template"
    assert context["title"] == "Fix technical page basics"
    assert context["impact"]["kpi"] == "Technical checks resolved after re-audit"


def test_product_schema_quality_never_invents_hidden_product_data():
    actions = generate_business_opportunity_actions(
        project_id="project",
        features=_features(jsonld_objects=[], jsonld_types=[], price=None, availability=None, brand=None, sku=None),
    )
    schema_action = next(item for item in actions if item["type"] == ACTION_PRODUCT_SCHEMA_QUALITY)

    payload = schema_action["payload"]
    preview = payload["schema_preview"]
    assert payload["manual_only"] is True
    assert "AggregateRating" not in str(preview["jsonld"])
    assert "rating" not in str(preview["jsonld"]).lower()
    assert preview["review_state"] == "needs_verified_product_data"
    assert "missing_visible_price" in preview["blockers"]
    assert "missing_visible_currency" in preview["blockers"]
    assert preview["publishable"] is False
    assert preview["schema_write_ready"] is False
    assert preview["write_path_available"] is False
    assert preview["offer_preview_available"] is False
    assert preview["offer_preview_full"] is False
    assert {"field": "AggregateRating", "reason": "Ratings are never inferred without trusted review data."} in preview["excluded_fields"]
    assert {"field": "Review", "reason": "Reviews are never inferred without trusted review data."} in preview["excluded_fields"]
    assert {"field": "Product.gtin", "reason": "GTIN is never inferred without a verified product identifier."} in preview["excluded_fields"]
    assert schema_action["business_context"]["category"] == "product_schema_quality"


def test_product_schema_quality_uses_trusted_offer_facts_for_preview():
    actions = generate_business_opportunity_actions(
        project_id="project",
        features=_features(
            jsonld_objects=[],
            jsonld_types=[],
            fact_bank={
                "facts": {
                    "price": {"value": "1299.900", "source": "cms_or_visible_offer", "confidence": "high"},
                    "price_currency": {"value": "TND", "source": "cms_or_visible_offer", "confidence": "high"},
                    "availability": {"value": "InStock", "source": "cms_or_visible_offer", "confidence": "medium"},
                    "brand": {"value": "Lenovo", "source": "woocommerce_rest_readonly", "confidence": "high"},
                    "sku": {"value": "X1-CARBON-11", "source": "woocommerce_rest_readonly", "confidence": "high"},
                    "gtin": {"value": "1234567890123", "source": "woocommerce_rest_readonly", "confidence": "high"},
                },
                "blocked_facts": [],
            },
        ),
    )
    schema_action = next(item for item in actions if item["type"] == ACTION_PRODUCT_SCHEMA_QUALITY)

    preview = schema_action["payload"]["schema_preview"]
    assert preview["publishable"] is False
    assert preview["preview_only"] is True
    assert preview["schema_write_ready"] is False
    assert preview["write_path_available"] is False
    assert preview["offer_preview_available"] is True
    assert preview["offer_preview_full"] is True
    assert preview["offer_fields_verified"] is True
    assert "missing_visible_price" not in preview["blockers"]
    assert "missing_visible_currency" not in preview["blockers"]
    assert preview["review_state"] == "ready_for_schema_review"
    assert "Offer.price" in preview["included_fields"]
    assert "Offer.priceCurrency" in preview["included_fields"]
    assert "Product.brand" in preview["included_fields"]
    assert "Product.sku" in preview["included_fields"]
    assert "Product.gtin" in preview["included_fields"]
    assert any(item["field"] == "AggregateRating" for item in preview["excluded_fields"])
    assert preview["jsonld"]["offers"]["price"] == "1299.900"
    assert preview["jsonld"]["offers"]["priceCurrency"] == "TND"
    assert preview["jsonld"]["brand"]["name"] == "Lenovo"
    assert preview["jsonld"]["sku"] == "X1-CARBON-11"
    assert preview["jsonld"]["gtin"] == "1234567890123"
    assert preview["field_sources"]["Offer.price"]["confidence"] == "high"


def test_product_schema_quality_excludes_low_confidence_commercial_facts():
    actions = generate_business_opportunity_actions(
        project_id="project",
        features=_features(
            jsonld_objects=[],
            jsonld_types=[],
            fact_bank={
                "facts": {
                    "price": {"value": "1299.900", "source": "weak_extract", "confidence": "low"},
                    "price_currency": {"value": "TND", "source": "weak_extract", "confidence": "low"},
                    "brand": {"value": "Lenovo", "source": "weak_extract", "confidence": "low"},
                    "sku": {"value": "X1-CARBON-11", "source": "weak_extract", "confidence": "low"},
                    "gtin": {"value": "1234567890123", "source": "weak_extract", "confidence": "low"},
                },
                "blocked_facts": [],
            },
        ),
    )
    schema_action = next(item for item in actions if item["type"] == ACTION_PRODUCT_SCHEMA_QUALITY)

    preview = schema_action["payload"]["schema_preview"]
    serialized_jsonld = str(preview["jsonld"])
    assert preview["offer_preview_available"] is False
    assert preview["offer_preview_full"] is False
    assert "1299.900" not in serialized_jsonld
    assert "Lenovo" not in serialized_jsonld
    assert "X1-CARBON-11" not in serialized_jsonld
    assert "1234567890123" not in serialized_jsonld
    assert {"field": "Product.brand", "reason": "Brand was not verified from trusted product facts."} in preview["excluded_fields"]
    assert {"field": "Product.sku", "reason": "SKU was not verified from trusted product facts."} in preview["excluded_fields"]
    assert {"field": "Product.gtin", "reason": "GTIN is never inferred without a verified product identifier."} in preview["excluded_fields"]


def test_product_schema_quality_runs_for_reliable_url_inferred_product_pages():
    actions = generate_business_opportunity_actions(
        project_id="project",
        features=_features(
            url="https://example.com/produit/beaute/2490/lisseur-ceramique-techwood",
            page_type="product",
            page_type_source="url",
            page_type_confirmed=False,
            page_type_confidence=0.82,
            jsonld_objects=[],
            jsonld_types=[],
        ),
    )

    assert any(item["type"] == ACTION_PRODUCT_SCHEMA_QUALITY for item in actions)


def test_category_content_gap_rejects_utility_pages():
    actions = generate_business_opportunity_actions(
        project_id="project",
        features=_features(
            url="https://example.com/account",
            page_type="utility",
            page_type_source="url",
            word_count=40,
            product_count=50,
        ),
    )
    assert all(item["type"] != ACTION_CATEGORY_BUSINESS_CONTENT_GAP for item in actions)


def test_ai_bot_access_policy_is_manual_only():
    actions = generate_business_opportunity_actions(
        project_id="project",
        features=_features(
            page_type="guide",
            url="https://example.com/guide",
            ai_bot_access={"oai_searchbot": "blocked", "gptbot": "allowed"},
        ),
    )
    action = next(item for item in actions if item["type"] == ACTION_AI_BOT_ACCESS_POLICY)
    assert action["business_context"]["action_plan"]["automation_level"] == "manual_only"
    assert action["publish_eligible"] is False


def test_crawl_access_blocker_converts_mass_unreliable_snapshots_to_site_recommendation():
    action = build_crawl_access_blocker_action(
        project_id="project",
        job={
            "seed_url": "https://example.com/",
            "stats": {
                "audits_done": 30,
                "queued_total": 40,
                "unreliable_snapshots": 18,
                "error_snapshots": 2,
                "sitemap_noise_rejected": 0,
            },
        },
        page={"id": "507f1f77bcf86cd799439011", "url": "https://example.com/"},
    )
    assert action is not None
    assert action["type"] == ACTION_CRAWL_ACCESS_BLOCKER
    assert action["business_context"]["category"] == "crawl_access_blocker"
    assert action["business_context"]["action_plan"]["automation_level"] == "manual_only"


def test_crawl_access_blocker_ignores_sitemap_media_noise_when_pages_are_reliable():
    action = build_crawl_access_blocker_action(
        project_id="project",
        job={
            "seed_url": "https://example.com/",
            "stats": {
                "audits_done": 885,
                "queued_total": 927,
                "unreliable_snapshots": 17,
                "error_snapshots": 0,
                "sitemap_noise_rejected": 1056,
            },
        },
        page={"id": "507f1f77bcf86cd799439011", "url": "https://example.com/"},
    )

    assert action is None


def test_internal_linking_ignores_cross_category_source_candidates():
    actions = generate_business_opportunity_actions(
        project_id="project",
        features=_features(
            url="https://example.com/produit/electromenager/lave-vaisselle/product-a",
            page_type="product",
            internal_inlinks=1,
            internal_link_source_candidates=[
                {
                    "page_id": "507f1f77bcf86cd799439011",
                    "url": "https://example.com/produit/informatique/macbook/product-b",
                }
            ],
        ),
    )

    assert all(item["type"] != "INTERNAL_LINKING_OPPORTUNITY" for item in actions)


def test_internal_linking_keeps_same_category_source_candidates():
    actions = generate_business_opportunity_actions(
        project_id="project",
        features=_features(
            url="https://example.com/produit/electromenager/lave-vaisselle/product-a",
            page_type="product",
            internal_inlinks=1,
            internal_link_source_candidates=[
                {
                    "page_id": "507f1f77bcf86cd799439011",
                    "url": "https://example.com/produit/electromenager/lave-vaisselle/product-b",
                }
            ],
        ),
    )

    action = next(item for item in actions if item["type"] == "INTERNAL_LINKING_OPPORTUNITY")
    assert action["payload"]["source_candidates"][0]["url"].endswith("/product-b")
