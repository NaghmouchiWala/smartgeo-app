from __future__ import annotations

from app.services.page_type_inference import infer_page_type_details, page_type_confidence


def test_infer_page_type_prefers_cms_mapping_when_explicit():
    details = infer_page_type_details(
        features={"url": "https://example.com/anything"},
        cms_mapping={"cms_resource_type": "product"},
        nlp_signals={"intent": "blog"},
    )
    assert details == {"page_type": "product", "source": "cms_mapping", "confirmed": True}


def test_infer_page_type_uses_jsonld_before_nlp_and_url():
    details = infer_page_type_details(
        features={
            "url": "https://example.com/blog/how-it-works",
            "jsonld_types": ["https://schema.org/FAQPage"],
        },
        nlp_signals={"intent": "guide"},
    )
    assert details == {"page_type": "support", "source": "jsonld", "confirmed": True}


def test_infer_page_type_prefers_specific_product_jsonld_over_webpage():
    details = infer_page_type_details(
        features={
            "url": "https://tdiscount.tn/produit/audio/apple-airpods-3-blanc/",
            "jsonld_types": ["WebPage", "BreadcrumbList", "Product"],
        },
        nlp_signals={"intent": "other"},
    )
    assert details == {"page_type": "product", "source": "jsonld", "confirmed": True}


def test_infer_page_type_detects_my_account_as_utility_before_webpage_jsonld():
    details = infer_page_type_details(
        features={
            "url": "https://tdiscount.tn/my-account/",
            "jsonld_types": ["WebPage"],
            "word_count": 900,
        },
        nlp_signals={"intent": "guide"},
    )
    assert details == {"page_type": "utility", "source": "url", "confirmed": False}


def test_infer_page_type_falls_back_to_url_markers():
    details = infer_page_type_details(
        features={"url": "https://example.com/support/refunds"},
        cms_mapping=None,
        nlp_signals=None,
    )
    assert details == {"page_type": "support", "source": "url", "confirmed": False}


def test_infer_page_type_detects_category_from_url_markers():
    details = infer_page_type_details(
        features={"url": "https://example.com/category/laptops"},
        cms_mapping=None,
        nlp_signals=None,
    )
    assert details == {"page_type": "category", "source": "url", "confirmed": False}


def test_infer_page_type_prefers_product_marker_before_shop_category_marker():
    details = infer_page_type_details(
        features={"url": "https://example.com/shop/product/widget-pro"},
        cms_mapping=None,
        nlp_signals=None,
    )
    assert details == {"page_type": "product", "source": "url", "confirmed": False}
    assert page_type_confidence(details) >= 0.75


def test_infer_page_type_detects_landing_from_url_markers():
    details = infer_page_type_details(
        features={"url": "https://example.com/pricing/demo"},
        cms_mapping=None,
        nlp_signals=None,
    )
    assert details == {"page_type": "landing", "source": "url", "confirmed": False}


def test_infer_page_type_treats_commerce_url_markers_as_reliable_but_unconfirmed():
    product = infer_page_type_details(features={"url": "https://example.com/produit/frigo-candy-521l/"})
    category = infer_page_type_details(features={"url": "https://example.com/categorie-produit/electromenager/"})
    support = infer_page_type_details(features={"url": "https://example.com/support/refunds"})

    assert product == {"page_type": "product", "source": "url", "confirmed": False}
    assert category == {"page_type": "category", "source": "url", "confirmed": False}
    assert page_type_confidence(product) >= 0.75
    assert page_type_confidence(category) >= 0.75
    assert page_type_confidence(support) < 0.75


def test_infer_page_type_uses_structure_for_long_page_resource():
    details = infer_page_type_details(
        features={
            "url": "https://example.com/services/seo-audit",
            "cms_resource_type": "page",
            "word_count": 720,
            "h2_count": 3,
            "h3_count": 2,
        },
    )
    assert details == {"page_type": "guide", "source": "structure", "confirmed": False}


def test_infer_page_type_keeps_utility_pages_out_of_article_bucket():
    details = infer_page_type_details(
        features={
            "url": "https://example.com/cart",
            "word_count": 1200,
            "h2_count": 4,
            "h3_count": 3,
        },
        nlp_signals={"intent": "other"},
    )
    assert details == {"page_type": "utility", "source": "url", "confirmed": False}


def test_infer_page_type_detects_transactional_email_subject_titles_as_utility():
    details = infer_page_type_details(
        features={
            "url": "https://example.com/re-votre-commande-sur-marketplace-est-mai",
            "title": "Re: Votre commande sur Marketplace Example est mai",
            "word_count": 1200,
            "h2_count": 5,
            "h3_count": 4,
        },
        nlp_signals={"intent": "blog"},
    )
    assert details == {"page_type": "utility", "source": "title", "confirmed": False}
