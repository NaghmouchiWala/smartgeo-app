from __future__ import annotations

from app.services.action_payloads import propose_meta_description, propose_title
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


def test_propose_title_trims_dangling_french_preposition():
    current = "Vente composants ordinateur et périphériques informatique en Tunisie"
    proposed = propose_title(current=current, url="https://exampleshop.com/19-peripheriques-composants-informatique")
    assert proposed == "Vente composants ordinateur et périphériques informatique"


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
    assert proposed.startswith("Découvrez notre sélection de Pc Portable Gamer")
    assert "Comparez les options" in proposed
    assert len(proposed) >= 55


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
    assert payload["proposed"].startswith("Découvrez notre sélection")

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
    assert proposed.startswith("Découvrez notre sélection de Pc Portable Pro")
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
    assert payload["proposed"].startswith("Découvrez notre sélection de Casque & Écouteurs")
    assert len(payload["proposed"]) >= 55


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
    assert proposed.startswith("Explore our selection of Gaming Laptop")
    assert "Compare options and find the right choice." in proposed


def test_propose_meta_description_falls_back_to_simple_suffix_for_unknown_language():
    proposed = propose_meta_description(
        None,
        "Gaming Laptop",
        "Gaming Laptop",
        "https://exampleshop.com/gaming-laptop",
        html_lang="de",
    )
    assert proposed == "Gaming Laptop - Exampleshop"
