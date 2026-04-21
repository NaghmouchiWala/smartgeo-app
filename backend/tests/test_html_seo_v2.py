# backend/tests/test_html_seo_v2.py
"""
Tests for V2 extractor enrichments in html_seo.py.
"""
from __future__ import annotations

from app.services.extractors.html_seo import extract_features


def test_jsonld_objects_extracted():
    """Full JSON-LD objects should be stored in jsonld_objects, not just types."""
    html = """
    <html lang="en">
    <head>
        <title>Shop</title>
        <script type="application/ld+json">
        {"@context": "https://schema.org", "@type": "Product", "name": "Widget", "image": "https://img.com/w.jpg"}
        </script>
    </head>
    <body><h1>Shop</h1></body>
    </html>
    """
    features = extract_features(html, "https://example.com/shop")
    assert len(features["jsonld_objects"]) == 1
    obj = features["jsonld_objects"][0]
    assert obj["@type"] == "Product"
    assert obj["name"] == "Widget"
    assert obj["image"] == "https://img.com/w.jpg"


def test_primary_image_url_is_extracted_from_og_or_first_img():
    html = """
    <html lang="en">
    <head>
        <title>Shop</title>
        <meta property="og:image" content="/media/og-widget.jpg">
    </head>
    <body>
        <h1>Shop</h1>
        <img src="/media/fallback-widget.jpg" alt="Widget">
    </body>
    </html>
    """
    features = extract_features(html, "https://example.com/shop")
    assert features["og_image"] == "https://example.com/media/og-widget.jpg"
    assert features["primary_image_url"] == "https://example.com/media/og-widget.jpg"


def test_links_images_missing_alt_count():
    """<a><img> without alt and without anchor text = missing alt counted."""
    html = """
    <html><head><title>Test</title></head>
    <body>
    <a href="/page1"><img src="logo.png"></a>
    <a href="/page2"><img src="hero.png" alt="Hero image"></a>
    <a href="/page3"><img src="icon.png" alt=""></a>
    <a href="/page4">Text link</a>
    </body></html>
    """
    features = extract_features(html, "https://example.com/")
    # Only the first link has <img> without alt AND no anchor text
    # Third link has alt="" (intentionally empty) AND no anchor text → counts
    assert features["links_images_missing_alt"] == 2


def test_links_images_with_anchor_text_not_counted():
    """<a>Some Text<img></a> — anchor text compensates for missing img alt."""
    html = """
    <html><head><title>Test</title></head>
    <body>
    <a href="/page1">Visit our store <img src="arrow.png"></a>
    </body></html>
    """
    features = extract_features(html, "https://example.com/")
    assert features["links_images_missing_alt"] == 0


def test_links_javascript_only_count():
    """Links with only onclick or javascript: href should be counted."""
    html = """
    <html><head><title>Test</title></head>
    <body>
    <a onclick="goto('/page1')">JS Link 1</a>
    <a href="javascript:void(0)" onclick="navigate()">JS Link 2</a>
    <a href="#" onclick="openModal()">JS Link 3</a>
    <a href="/real-page">Real Link</a>
    <a href="https://external.com">External</a>
    </body></html>
    """
    features = extract_features(html, "https://example.com/")
    assert features["links_javascript_only"] == 3
    assert features["links_internal"] == 1
    assert features["links_external"] == 1


def test_canonical_normalized():
    """Canonical normalization should strip trailing slash, lowercase host, remove fragments."""
    html = """
    <html><head>
    <title>Test</title>
    <link rel="canonical" href="https://Example.COM/Page/">
    </head><body><h1>X</h1></body></html>
    """
    features = extract_features(html, "https://example.com/page")
    # Path is case-sensitive per RFC 3986; only scheme+host are lowercased
    assert features["canonical_normalized"] == "https://example.com/Page"
    assert features["page_url_normalized"] == "https://example.com/page"


def test_canonical_self_referential_detection():
    """When canonical matches page URL after normalization, they should be equal."""
    html = """
    <html><head>
    <title>Test</title>
    <link rel="canonical" href="https://example.com/page">
    </head><body><h1>X</h1></body></html>
    """
    features = extract_features(html, "https://example.com/page")
    assert features["canonical_normalized"] == features["page_url_normalized"]


def test_canonical_cross_reference_detection():
    """When canonical points elsewhere, normalized values should differ."""
    html = """
    <html><head>
    <title>Test</title>
    <link rel="canonical" href="https://example.com/main-page">
    </head><body><h1>X</h1></body></html>
    """
    features = extract_features(html, "https://example.com/variant-page")
    assert features["canonical_normalized"] != features["page_url_normalized"]


def test_images_missing_alt_excludes_decorative():
    """alt="" (decorative) should NOT be counted as missing. Only alt=None counts."""
    html = """
    <html><head><title>Test</title></head>
    <body>
    <img src="hero.jpg">
    <img src="spacer.png" alt="">
    <img src="content.jpg" alt="Content image">
    </body></html>
    """
    features = extract_features(html, "https://example.com/")
    assert features["images_total"] == 3
    assert features["images_missing_alt"] == 1  # Only hero.jpg (alt=None)


def test_link_image_alt_gaps_capture_examples_and_suggestions():
    html = """
    <html><head><title>Gaming Laptops</title></head>
    <body>
      <h1>Gaming Laptops</h1>
      <a href="/products/gaming-laptop">
        <img src="https://example.com/wp-content/uploads/2026/03/laptop.jpg" class="wp-image-321" title="Gaming laptop hero">
      </a>
    </body></html>
    """
    features = extract_features(html, "https://example.com/gaming-laptops")
    assert features["links_images_missing_alt"] == 1
    assert len(features["link_image_alt_gaps"]) == 1
    gap = features["link_image_alt_gaps"][0]
    assert gap["img_src"] == "https://example.com/wp-content/uploads/2026/03/laptop.jpg"
    assert gap["link_href"] == "/products/gaming-laptop"
    assert gap["context_text"] == "Gaming laptop hero"
    assert gap["suggested_alt"] == "Gaming laptop hero"
    assert gap["image_index"] == 0
    assert gap["wp_media_id"] == "321"
