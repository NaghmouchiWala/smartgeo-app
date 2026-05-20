from __future__ import annotations

from app.services.action_payloads import propose_h1, propose_meta_description, propose_title
from app.services.action_payloads import build_action_payload
from app.services.action_policy import should_suppress_action_recommendations
from app.services.audit_engine import run_audit


def _base_features(**overrides) -> dict:
    base = {
        "page_id": "abc123",
        "url": "https://example.com/page",
        "title": "A Good Page Title Here",
        "title_length": 24,
        "meta_description": "A well-crafted meta description for this specific page content.",
        "meta_description_length": 62,
        "canonical": "https://example.com/page",
        "canonical_normalized": "https://example.com/page",
        "page_url_normalized": "https://example.com/page",
        "robots_meta": None,
        "h1": "Main Heading",
        "h1_count": 1,
        "h2_count": 2,
        "h3_count": 0,
        "word_count": 500,
        "links_internal": 10,
        "links_external": 2,
        "links_javascript_only": 0,
        "links_images_missing_alt": 0,
        "images_total": 5,
        "images_missing_alt": 0,
        "html_lang": "en",
        "viewport": "width=device-width, initial-scale=1",
        "og_tags_count": 3,
        "twitter_tags_count": 2,
        "jsonld_types": [],
        "jsonld_contexts": [],
        "jsonld_items_count": 0,
        "jsonld_objects": [],
        "charset": "utf-8",
        "title_missing": False,
        "meta_description_missing": False,
        "multiple_h1": False,
        "errors": [],
    }
    base.update(overrides)
    return base


def test_propose_title_strips_promotional_suffix_cleanly():
    current = "Carte Graphique Tunisie : Msi, Asus, Gigabyte au Meilleur Prix"
    proposed = propose_title(current=current, url="https://exampleshop.com/21-carte-graphique")
    assert proposed == "Carte Graphique Tunisie : Msi, Asus, Gigabyte"


def test_propose_title_strips_trailing_brand_suffix_cleanly():
    current = "MacBook : Vente de Mac au meilleur prix en Tunisie sur Exampleshop"
    proposed = propose_title(current=current, url="https://exampleshop.com/214-imac")
    assert proposed == "MacBook : Vente de Mac au meilleur prix en Tunisie"


def test_propose_title_returns_none_when_no_safe_improvement_exists():
    assert propose_title("Example Domain", "https://example.com/") is None


def test_propose_title_returns_none_when_only_blunt_truncation_would_help():
    current = "Vente composants ordinateur et périphériques informatique en Tunisie"
    proposed = propose_title(current=current, url="https://exampleshop.com/19-peripheriques-composants-informatique")
    assert proposed is None


def test_propose_title_does_not_drop_product_attributes_on_first_separator():
    current = 'PC Portable Apple MacBook Air M2 (2023) 15" / 8 Go / 512 Go SSD / Midnight'
    proposed = propose_title(current=current, url="https://tdiscount.tn/produit/mac-2/macbook-air-m2")
    assert proposed is None


def test_propose_title_strips_brand_suffix_for_article_page_types_even_when_not_too_long():
    current = "Guide SEO complet | ExampleShop"
    proposed = propose_title(
        current=current,
        url="https://exampleshop.com/blog/guide-seo-complet",
        page_type="article",
    )
    assert proposed == "Guide SEO complet"


def test_build_action_payload_suppresses_cleanup_only_article_title_changes():
    payload = build_action_payload(
        "UPDATE_TITLE",
        _base_features(
            title="Guide SEO complet | ExampleShop",
            title_length=len("Guide SEO complet | ExampleShop"),
            url="https://exampleshop.com/blog/guide-seo-complet",
        ),
        nlp_signals={
            "intent": "blog",
            "entities": [{"text": "SEO", "label": "ORG"}],
            "topics": [{"topic": "seo", "count": 8}],
        },
    )
    assert payload == {}


def test_propose_title_cleans_trailing_period_after_marketplace_suffix_removal():
    current = "Harman Kadon Onyx Studio Mini, Reviews & Experiences | Marketplace Tdiscount."
    proposed = propose_title(
        current=current,
        url="https://tdiscount.tn/harman-kadon-onyx-studio-mini-reviews-experiences",
        page_type="article",
    )
    assert proposed == "Harman Kadon Onyx Studio Mini, Reviews & Experiences"


def test_propose_title_returns_none_for_transactional_email_subject():
    proposed = propose_title(
        current="Re: Votre commande sur Marketplace Tdiscount est mai",
        url="https://tdiscount.tn/re-votre-commande-sur-marketplace-tdiscount-est-mai",
        page_type="article",
    )
    assert proposed is None


def test_propose_title_allows_editorial_tracking_guide_titles():
    proposed = propose_title(
        current="Tracking product usage across teams | ExampleShop",
        url="https://exampleshop.com/blog/tracking-product-usage-across-teams",
        page_type="article",
    )
    assert proposed == "Tracking product usage across teams"


def test_propose_title_allows_editorial_invoice_guide_titles():
    proposed = propose_title(
        current="Invoice reconciliation guide | ExampleShop",
        url="https://exampleshop.com/blog/invoice-reconciliation-guide",
        page_type="guide",
    )
    assert proposed == "Invoice reconciliation guide"


def test_propose_title_does_not_apply_article_cleanup_rules_to_product_titles():
    current = "MacBook Air M2 | ExampleShop"
    proposed = propose_title(
        current=current,
        url="https://exampleshop.com/produit/macbook-air-m2",
        page_type="product",
    )
    assert proposed is None


def test_propose_title_can_extend_short_category_titles_with_brand():
    proposed = propose_title(
        current="Laptops",
        url="https://exampleshop.com/category/laptops",
        page_type="category",
    )
    assert proposed == "Laptops | Exampleshop"


def test_propose_title_does_not_extend_short_product_titles_with_brand():
    proposed = propose_title(
        current="MacBook",
        url="https://exampleshop.com/produit/macbook",
        page_type="product",
    )
    assert proposed is None


def test_build_action_payload_keeps_title_value_metadata_for_meaningful_title_upgrade():
    payload = build_action_payload(
        "UPDATE_TITLE",
        _base_features(
            title="Laptops",
            title_length=len("Laptops"),
            url="https://exampleshop.com/category/laptops",
        ),
        nlp_signals={
            "intent": "category",
            "entities": [{"text": "Laptops", "label": "PRODUCT"}],
            "topics": [{"topic": "laptops", "count": 5}],
        },
    )
    assert payload["proposed"] == "Laptops | Exampleshop"
    assert payload["title_change_class"] == "semantic_enrichment"
    assert payload["title_strategy"] == "brand_completion"
    assert payload["title_value_score"] >= 50


def test_run_audit_skips_update_title_action_when_payload_would_be_noop():
    result = run_audit(
        _base_features(
            title="Example Domain",
            title_length=len("Example Domain"),
            url="https://example.com/",
        )
    )
    assert any(issue["code"] == "TITLE_TOO_SHORT" for issue in result["issues"])
    assert all(action["type"] != "UPDATE_TITLE" for action in result["actions"])


def test_propose_meta_description_missing_stays_clean_when_not_truncated():
    proposed = propose_meta_description(
        None,
        "Identifiant",
        "Connectez-vous à votre compte",
        "https://exampleshop.com/liste-de-souhait",
        html_lang="fr",
    )
    assert proposed == "Connectez-vous à votre compte - Exampleshop"


def test_run_audit_suppresses_actions_for_utility_urls():
    result = run_audit(
        _base_features(
            url="https://exampleshop.com/liste-de-souhait",
            title="Identifiant",
            title_length=len("Identifiant"),
            meta_description=None,
            meta_description_length=0,
            html_lang="fr",
        )
    )
    assert any(issue["code"] == "TITLE_TOO_SHORT" for issue in result["issues"])
    assert any(issue["code"] == "META_DESCRIPTION_MISSING" for issue in result["issues"])
    assert result["actions"] == []


def test_run_audit_suppresses_actions_for_transactional_email_subject_pages():
    result = run_audit(
        _base_features(
            url="https://example.com/re-votre-commande-sur-marketplace-est-mai",
            title="Re: Votre commande sur Marketplace Example est mai | Marketplace Example",
            title_length=len("Re: Votre commande sur Marketplace Example est mai | Marketplace Example"),
            meta_description=None,
            meta_description_length=0,
            word_count=1205,
            h2_count=5,
            h3_count=5,
            html_lang="fr",
        ),
        nlp_signals={"intent": "blog"},
    )
    assert result["page_type"] == "utility"
    assert result["actions"] == []


def test_action_policy_does_not_confuse_cart_with_carte():
    assert should_suppress_action_recommendations("https://exampleshop.com/cart") is True
    assert should_suppress_action_recommendations("https://exampleshop.com/21-carte-graphique") is False


def test_action_policy_suppresses_generic_compound_utility_segments():
    assert should_suppress_action_recommendations("https://shop.example/module/extensions/mywishlist") is True
    assert should_suppress_action_recommendations("https://shop.example/module/extensions/productscompare") is True


def test_propose_meta_description_blocks_repetitive_candidate():
    proposed = propose_meta_description(
        "Comparaison des produits",
        "Comparaison des produits",
        "Comparaison des produits",
        "https://shop.example/module/extensions/productscompare",
        html_lang="fr",
    )
    assert proposed is not None
    assert "Comparaison des produits - Shop - Comparaison des produits" not in proposed


def test_propose_meta_description_builds_french_descriptive_sentence_for_category_page():
    proposed = propose_meta_description(
        None,
        "Pc Portable Gamer | Exampleshop",
        "Pc Portable Gamer",
        "https://exampleshop.com/pc-portable-gamer",
        html_lang="fr",
    )
    assert proposed is not None
    assert "Pc Portable Gamer" in proposed
    assert any(token in proposed for token in ("Parcourez", "Trouvez", "Comparez", "Sélection", "Découvrez", "Recherchez", "Pc Portable Gamer"))
    assert len(proposed) >= 55


def test_propose_meta_description_strips_wordpress_archive_prefixes():
    proposed = propose_meta_description(
        None,
        "Archives des DÃ©froisseur | Marketplace Tdiscount",
        "Archives des DÃ©froisseur | Marketplace Tdiscount",
        "https://tdiscount.tn/categorie-produit/electromenager/hygiene-soin-maison/defroisseur",
        html_lang="fr",
        page_type="category",
    )

    assert proposed is not None
    assert "DÃ©froisseur" in proposed
    assert "Tdiscount" in proposed
    assert "Archives" not in proposed
    assert "Marketplace" not in proposed


def test_build_action_payload_rejects_too_short_meta_description():
    payload = build_action_payload(
        "UPDATE_META_DESCRIPTION",
        _base_features(
            url="https://exampleshop.com/pc-portable-gamer",
            title="Pc Portable Gamer | Exampleshop",
            h1="Pc Portable Gamer",
            meta_description=None,
            meta_description_length=0,
            html_lang="fr",
        ),
    )
    assert "Pc Portable Gamer" in payload["proposed"]

    short_payload = build_action_payload(
        "UPDATE_META_DESCRIPTION",
        _base_features(
            url="https://example.com/page",
            title="",
            h1="",
            meta_description="Tiny",
            meta_description_length=4,
        ),
    )
    assert short_payload == {}


def test_propose_meta_description_short_existing_meta_falls_back_to_descriptive_sentence():
    proposed = propose_meta_description(
        "Pc Portable Pro",
        "Pc Portable Pro | Exampleshop",
        "Pc Portable Pro",
        "https://exampleshop.com/pc-portable-pro",
        html_lang="fr",
    )
    assert proposed is not None
    assert "Pc Portable Pro" in proposed
    assert len(proposed) >= 55


def test_build_action_payload_short_existing_meta_uses_descriptive_upgrade():
    payload = build_action_payload(
        "UPDATE_META_DESCRIPTION",
        _base_features(
            url="https://exampleshop.com/casque-ecouteurs",
            title="Casque & Écouteurs PC - Exampleshop",
            h1="Casque & Écouteurs",
            meta_description="Casque & Écouteurs",
            meta_description_length=len("Casque & Écouteurs"),
            html_lang="fr",
        ),
    )
    assert "Casque & Écouteurs" in payload["proposed"]
    assert len(payload["proposed"]) >= 55


def test_propose_meta_description_refuses_destructive_truncation():
    current = (
        "Achetez Bicyclettes City, Velo VTT, Velo classique et Velo adulte a prix pas cher "
        "avec livraison rapide et garantie officielle sur ExampleShop Tunisie."
    )

    proposed = propose_meta_description(
        current,
        "Bicyclettes City | ExampleShop",
        "Bicyclettes City",
        "https://exampleshop.com/bicyclettes-city",
        html_lang="fr",
        page_type="category",
        project_config={"custom_thresholds": {"meta_max_length": 95}},
    )

    assert proposed is None


def test_build_action_payload_add_alt_text_manual_only_payload():
    payload = build_action_payload(
        "ADD_ALT_TEXT",
        _base_features(
            links_images_missing_alt=2,
            link_image_alt_gaps=[
                {
                    "img_src": "https://cdn.example.com/a.jpg",
                    "link_href": "/products/a",
                    "anchor_text": None,
                    "context_text": "Product A",
                    "img_alt": None,
                    "suggested_alt": "Product A",
                    "image_index": 0,
                    "wp_media_id": None,
                },
                {
                    "img_src": "https://cdn.example.com/b.jpg",
                    "link_href": "/products/b",
                    "anchor_text": None,
                    "context_text": None,
                    "img_alt": None,
                    "suggested_alt": None,
                    "image_index": 1,
                    "wp_media_id": None,
                },
            ],
        ),
    )
    assert payload["manual_only"] is True
    assert payload["support_mode"] == "manual_only"
    assert payload["count"] == 2
    assert payload["display_count"] == 2
    assert len(payload["items"]) == 2
    assert "suggestion" in payload["summary"].lower()


def test_build_action_payload_meta_description_skips_non_commerce_pages():
    payload = build_action_payload(
        "UPDATE_META_DESCRIPTION",
        _base_features(
            url="https://example.com/blog/old-post",
            page_type="article",
            title="Old blog post",
            h1="Old blog post",
            meta_description=None,
        ),
    )

    assert payload == {}


def test_build_action_payload_add_alt_text_does_not_copy_page_heading_for_linked_thumbnails():
    payload = build_action_payload(
        "ADD_ALT_TEXT",
        _base_features(
            h1="Apple AirPods 3 Blanc",
            links_images_missing_alt=1,
            link_image_alt_gaps=[
                {
                    "img_src": "https://cdn.example.com/karcher.jpg",
                    "link_href": "/products/karcher-window-cleaner",
                    "anchor_text": None,
                    "context_text": None,
                    "img_alt": None,
                    "suggested_alt": "Apple AirPods 3 Blanc",
                    "suggested_alt_source": "page_h1",
                    "image_index": 0,
                    "wp_media_id": "42",
                },
            ],
        ),
    )

    assert payload == {}


def test_build_action_payload_add_alt_text_auto_supported_for_wordpress_like_targets():
    payload = build_action_payload(
        "ADD_ALT_TEXT",
        _base_features(
            links_images_missing_alt=2,
            link_image_alt_gaps=[
                {
                    "img_src": "https://example.com/wp-content/uploads/2026/03/a.jpg",
                    "link_href": "/products/a",
                    "anchor_text": None,
                    "context_text": "Gaming laptop",
                    "img_alt": None,
                    "suggested_alt": "Gaming laptop",
                    "image_index": 0,
                    "wp_media_id": "42",
                },
                {
                    "img_src": "https://example.com/wp-content/uploads/2026/03/b.jpg",
                    "link_href": "/products/b",
                    "anchor_text": None,
                    "context_text": "Ultrabook",
                    "img_alt": None,
                    "suggested_alt": "Ultrabook",
                    "image_index": 1,
                    "wp_media_id": None,
                },
            ],
        ),
    )
    assert payload["manual_only"] is False
    assert payload["support_mode"] == "auto_supported"
    assert len(payload["targets"]) == 2
    assert payload["targets"][0]["resolved_by"] == "wp-image-class"
    assert payload["targets"][1]["resolved_by"] == "source_url"


def test_build_action_payload_add_alt_text_support_ratio_uses_inspected_gaps():
    gaps = []
    for idx in range(12):
        gaps.append(
            {
                "img_src": f"https://example.com/wp-content/uploads/2026/03/{idx}.jpg",
                "link_href": f"/products/{idx}",
                "anchor_text": None,
                "context_text": f"Product {idx}",
                "img_alt": None,
                "suggested_alt": f"Product {idx}",
                "image_index": idx,
                "wp_media_id": str(100 + idx),
            }
        )

    payload = build_action_payload(
        "ADD_ALT_TEXT",
        _base_features(
            links_images_missing_alt=23,
            link_image_alt_gaps=gaps,
        ),
    )

    assert payload["count"] == 23
    assert payload["manual_only"] is False
    assert payload["support_mode"] == "auto_supported"
    assert len(payload["targets"]) == 12


def test_propose_meta_description_builds_english_descriptive_sentence_for_category_page():
    proposed = propose_meta_description(
        None,
        "Gaming Laptop | ExampleShop",
        "Gaming Laptop",
        "https://exampleshop.com/gaming-laptop",
        html_lang="en",
    )
    assert proposed is not None
    assert "Gaming Laptop" in proposed
    assert any(token in proposed for token in ("Browse", "Explore", "Compare", "Shop", "Search", "Discover", "Gaming Laptop"))


def test_propose_meta_description_falls_back_to_simple_suffix_for_unknown_language():
    proposed = propose_meta_description(
        None,
        "Gaming Laptop",
        "Gaming Laptop",
        "https://exampleshop.com/gaming-laptop",
        html_lang="de",
    )
    assert proposed == "Gaming Laptop - Exampleshop"


def test_build_action_payload_uses_project_title_length_thresholds():
    payload = build_action_payload(
        "UPDATE_TITLE",
        _base_features(
            url="https://exampleshop.com/blog/guide-seo-complet",
            title="Guide SEO complet | ExampleShop",
            title_length=len("Guide SEO complet | ExampleShop"),
        ),
        project_config={"custom_thresholds": {"title_max_len_guide": 30}},
        nlp_signals={"intent": "blog"},
    )
    assert payload["proposed"] == "Guide SEO complet"


def test_build_action_payload_respects_locale_preference_for_meta_templates():
    payload = build_action_payload(
        "UPDATE_META_DESCRIPTION",
        _base_features(
            url="https://exampleshop.com/gaming-laptop",
            title="Gaming Laptop | ExampleShop",
            h1="Gaming Laptop",
            meta_description=None,
            meta_description_length=0,
            html_lang="de",
        ),
        project_config={"locale_preference": "en"},
        nlp_signals={"intent": "category"},
    )
    assert "Gaming Laptop" in payload["proposed"]


def test_build_action_payload_uses_project_meta_length_thresholds():
    payload = build_action_payload(
        "UPDATE_META_DESCRIPTION",
        _base_features(
            url="https://exampleshop.com/pc-portable-gamer",
            title="Pc Portable Gamer | Exampleshop",
            h1="Pc Portable Gamer",
            meta_description="Short meta",
            meta_description_length=len("Short meta"),
            html_lang="fr",
        ),
        project_config={"custom_thresholds": {"meta_min_length": 70, "meta_max_length": 140}},
    )
    assert "Pc Portable Gamer" in payload["proposed"]
    assert len(payload["proposed"]) >= 70


def test_build_action_payload_skips_attribute_heavy_meta_rewrite_for_product_like_labels():
    payload = build_action_payload(
        "UPDATE_META_DESCRIPTION",
        _base_features(
            url="https://tdiscount.tn/produit/mac-2/macbook-air-m2",
            title='PC Portable Apple MacBook Air M2 (2023) 15" / 8 Go / 512 Go SSD / Midnight',
            h1='PC Portable Apple MacBook Air M2 (2023) 15" / 8 Go / 512 Go SSD / Midnight',
            meta_description=None,
            meta_description_length=0,
            html_lang="fr",
        ),
    )
    assert payload == {}


def test_propose_h1_strips_safe_branding_suffix():
    proposed = propose_h1("Guide SEO complet | ExampleShop", "https://exampleshop.com/guide-seo")
    assert proposed == "Guide SEO complet"


def test_propose_h1_returns_none_for_ambiguous_separator_title():
    proposed = propose_h1("Support : compte et livraison", "https://example.com/support")
    assert proposed is None


def test_propose_h1_support_rejects_multi_topic_heading_without_separator():
    proposed = propose_h1(
        "Account and delivery help",
        "https://example.com/support",
        page_type="support",
    )
    assert proposed is None


def test_propose_h1_landing_allows_clean_short_heading():
    proposed = propose_h1(
        "Free Trial",
        "https://example.com/pricing",
        page_type="landing",
    )
    assert proposed == "Free Trial"


def test_propose_h1_landing_rejects_support_markers():
    proposed = propose_h1(
        "Support Center",
        "https://example.com/pricing",
        page_type="landing",
    )
    assert proposed is None


def test_build_action_payload_skips_add_h1_for_category_pages():
    payload = build_action_payload(
        "ADD_H1",
        _base_features(
            url="https://exampleshop.com/category/laptops",
            title="Laptops",
            h1=None,
            h1_count=0,
        ),
        nlp_signals={"intent": "category"},
        cms_mapping={"cms_resource_type": "category"},
    )
    assert payload == {}


def test_build_action_payload_skips_add_h1_when_only_ambiguous_title_exists():
    payload = build_action_payload(
        "ADD_H1",
        _base_features(
            title="Support : compte et livraison",
            h1=None,
            h1_count=0,
        ),
    )
    assert payload == {}


def test_build_action_payload_set_canonical_uses_normalized_url_and_rejects_query_guess():
    payload = build_action_payload(
        "SET_CANONICAL",
        _base_features(
            canonical=None,
            url="https://example.com/page?utm_source=newsletter",
            page_url_normalized="https://example.com/page",
        ),
    )
    assert payload["proposed"] == "https://example.com/page"

    rejected = build_action_payload(
        "SET_CANONICAL",
        _base_features(
            canonical=None,
            url="https://example.com/page?utm_source=newsletter",
            page_url_normalized=None,
        ),
    )
    assert rejected == {}


def test_run_audit_skips_add_h1_when_title_is_ambiguous():
    result = run_audit(
        _base_features(
            title="Support : compte et livraison",
            title_length=len("Support : compte et livraison"),
            h1=None,
            h1_count=0,
        )
    )
    assert any(issue["code"] == "MAIN_HEADING_MISSING" for issue in result["issues"])
    assert all(action["type"] != "ADD_H1" for action in result["actions"])


def test_run_audit_skips_set_canonical_when_only_query_url_is_available():
    result = run_audit(
        _base_features(
            canonical=None,
            canonical_normalized=None,
            url="https://example.com/page?utm_source=newsletter",
            page_url_normalized=None,
        )
    )
    assert any(issue["code"] == "CANONICAL_MISSING" for issue in result["issues"])
    assert all(action["type"] != "SET_CANONICAL" for action in result["actions"])


# ------------------------------------------------------------------ #
# Missing title/meta/H1 — TDiscount-style product page scenario     #
# ------------------------------------------------------------------ #

_TDISCOUNT_PRODUCT_URL = (
    "https://tdiscount.tn/produit/mac-2/"
    "apple-macbook-air-m3-13-2024-8-go-256-go-bleu-minuit"
)
_TDISCOUNT_SHORT_URL = (
    "https://tdiscount.tn/produit/telephonie-tablette/"
    "accessoire-telephonie/support-telephone/godox-selfie-ging-light-led-m32"
)
_GENERIC_LONG_PRODUCT_URL = (
    "https://example.com/produit/"
    "premium-wireless-noise-cancelling-headphones-bluetooth-long-battery-life"
)


def _empty_product_features(url=_TDISCOUNT_PRODUCT_URL):
    """Simulate a TDiscount product page with no title, h1, or meta desc."""
    return _base_features(
        url=url,
        title=None,
        title_length=0,
        h1=None,
        h1_count=0,
        meta_description=None,
        meta_description_length=0,
        canonical=None,
        canonical_normalized=None,
        page_url_normalized=url,
    )


class TestMissingTitleProductPage:
    """Verify the full pipeline for pages with no title/meta/H1."""

    def test_update_title_generates_from_slug(self):
        payload = build_action_payload("UPDATE_TITLE", _empty_product_features())
        assert payload, "UPDATE_TITLE must produce a non-empty payload"
        assert payload["current"] is None
        assert "Apple Macbook Air" in payload["proposed"]
        assert payload["title_change_class"] == "missing_title"
        assert payload["title_strategy"] == "url_slug_derived"

    def test_title_value_score_scales_with_slug_quality(self):
        # Long product slug (10 words) -> high score
        long_payload = build_action_payload(
            "UPDATE_TITLE", _empty_product_features(_TDISCOUNT_PRODUCT_URL)
        )
        # Short slug (3 words) -> lower score
        short_payload = build_action_payload(
            "UPDATE_TITLE", _empty_product_features(
                "https://tdiscount.tn/produit/sac-sport-bleu"
            )
        )
        assert long_payload and short_payload
        assert long_payload["title_value_score"] > short_payload["title_value_score"]
        # No score should exceed 85 (max for slug-derived)
        assert long_payload["title_value_score"] <= 85.0
        # No score should be below 55 (min for slug-derived)
        assert short_payload["title_value_score"] >= 55.0

    def test_add_h1_generates_from_slug(self):
        payload = build_action_payload("ADD_H1", _empty_product_features())
        assert payload, "ADD_H1 must produce a non-empty payload"
        assert "Apple Macbook Air" in payload["proposed"]
        # H1 should NOT include brand suffix
        assert "Tdiscount" not in payload["proposed"]

    def test_update_meta_description_generates_from_slug(self):
        payload = build_action_payload(
            "UPDATE_META_DESCRIPTION", _empty_product_features()
        )
        assert payload, "UPDATE_META_DESCRIPTION must produce a non-empty payload"
        assert payload["current"] is None
        assert "Apple Macbook Air" in payload["proposed"]

    def test_update_meta_description_expands_product_title_into_summary(self):
        payload = build_action_payload(
            "UPDATE_META_DESCRIPTION",
            _base_features(
                url="https://tdiscount.tn/produit/electromenager/four-electrique-encastrable-ariston",
                title="Four Électrique Encastrable ARISTON FA3-530-H-IX-A 66L – Inox | Marketplace Tdiscount",
                title_length=91,
                h1="Four Électrique Encastrable ARISTON FA3-530-H-IX-A 66L – Inox",
                html_lang="fr-FR",
                page_type="product",
                jsonld_types=["Product"],
                meta_description=None,
                meta_description_length=0,
                meta_description_missing=True,
            ),
        )
        assert payload, "UPDATE_META_DESCRIPTION must produce a non-empty payload"
        assert payload["current"] is None
        assert "Four Électrique Encastrable ARISTON" in payload["proposed"]
        assert not payload["proposed"].endswith("- Tdiscount")
        assert len(payload["proposed"].split()) >= 12

    def test_existing_title_not_affected(self):
        """Pages that already have a title should go through normal assessment."""
        features = _base_features(title="MacBook Air", title_length=10)
        payload = build_action_payload("UPDATE_TITLE", features)
        # Normal path: must NOT use "missing_title" class.
        if payload:
            assert payload.get("title_change_class") != "missing_title"

    def test_product_title_compression_preserves_material_qualifiers(self):
        features = _base_features(
            url="https://tdiscount.tn/produit/maison/socle-machine-laver/",
            title="Socle Machine a Laver 4 Roulettes Verrouillables - Support Refrigerateur Aluminium | Marketplace Tdiscount",
            title_length=102,
            h1="Socle Machine a Laver 4 Roulettes Verrouillables - Support Refrigerateur Aluminium",
            jsonld_types=["Product"],
            page_type="product",
        )
        payload = build_action_payload("UPDATE_TITLE", features)
        assert payload == {}

    def test_root_url_no_title_returns_empty(self):
        """Root URLs with no slug should not generate a slug-based title."""
        features = _empty_product_features("https://tdiscount.tn/")
        payload = build_action_payload("UPDATE_TITLE", features)
        assert payload == {}

    def test_propose_h1_page_type_guards(self):
        """Verify page_type guards on propose_h1 slug fallback."""
        url = _TDISCOUNT_PRODUCT_URL
        # product and category are allowed
        assert propose_h1(None, url, page_type="product") is not None
        assert propose_h1(None, url, page_type="category") is not None
        # utility is blocked
        assert propose_h1(None, url, page_type="utility") is None
        # other is allowed
        assert propose_h1(None, url, page_type="other") is not None

    def test_long_slug_truncation_clean(self):
        """Long slugs should be truncated at word boundaries."""
        url = (
            "https://example.com/produit/"
            "this-is-an-extremely-long-product-title-that-exceeds-sixty"
        )
        from app.services.action_payloads import _title_from_url_slug
        result = _title_from_url_slug(url, brand="Example", max_len=60)
        if result:
            assert len(result) <= 60
            assert not result.endswith((" ", "|", "-"))

    def test_end_to_end_run_audit_missing_seo_on_long_clean_slug(self):
        """Full run_audit should surface title, meta, and H1 for a clean long slug."""
        result = run_audit(_empty_product_features(_GENERIC_LONG_PRODUCT_URL))
        action_types = {a["type"] for a in result["actions"]}
        assert result["page_type"] == "product"
        assert action_types == {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION", "ADD_H1"}
