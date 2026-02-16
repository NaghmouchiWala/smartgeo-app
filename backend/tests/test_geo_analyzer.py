from __future__ import annotations

from unittest.mock import patch

from app.services.geo_analyzer import (
    _count_answer_capsules,
    _is_internal_link,
    _score_semantic_coherence,
    compute_geo_signals,
    compute_geo_total_score,
)


def test_geo_total_score_respects_locked_weights():
    signals = {
        "answer_first_score": 1.0,
        "citation_readiness_score": 0.0,
        "entity_coverage_score": 0.5,
        "freshness_score": 0.0,
        "structure_score": 1.0,
        "semantic_coherence_score": 0.8,
    }
    # (1.0*20) + (0.0*25) + (0.5*15) + (0.0*15) + (1.0*15) + (0.8*10) = 20+0+7.5+0+15+8 = 50.5 -> 50 or 51
    score = compute_geo_total_score(signals)
    assert 50 <= score <= 51


def test_internal_link_detection_handles_absolute_urls():
    assert _is_internal_link("/contact", base_host="example.com", allow_subdomains=False)
    assert _is_internal_link("https://example.com/about", base_host="example.com", allow_subdomains=False)
    assert not _is_internal_link("https://other.com/about", base_host="example.com", allow_subdomains=False)
    assert _is_internal_link("https://blog.example.com/post", base_host="example.com", allow_subdomains=True)


def test_structure_score_increases_with_richer_markup():
    nlp_signals = {
        "entities": [{"text": "Samsung", "label": "ORG"}],
        "entity_type_counts": {"ORG": 1},
        "topics": [{"topic": "phone", "count": 3}],
        "word_count": 300,
    }

    weak_html = "<html><body><h1>Title</h1><p>Short content</p></body></html>"
    strong_html = """
    <html>
      <head><meta name="description" content="Long enough description for testing structure score." /></head>
      <body>
        <h1>H1</h1><h2>H2</h2><h3>H3</h3>
        <ul><li>a</li><li>b</li></ul>
        <ol><li>c</li><li>d</li></ol>
        <table><tr><td>x</td></tr></table>
        <script type="application/ld+json">{"@type":"FAQPage"}</script>
      </body>
    </html>
    """
    weak_features = {
        "h1_count": 1,
        "h2_count": 0,
        "h3_count": 0,
        "meta_description": "",
        "meta_description_length": 0,
        "jsonld_items_count": 0,
        "jsonld_types": [],
        "title": "Title",
    }
    strong_features = {
        "h1_count": 1,
        "h2_count": 1,
        "h3_count": 1,
        "meta_description": "Long enough description for testing structure score.",
        "meta_description_length": 54,
        "jsonld_items_count": 1,
        "jsonld_types": ["FAQPage"],
        "title": "H1 FAQ Page",
    }

    # Mock compute_similarity to avoid loading the embedding model in tests
    with patch("app.services.geo_analyzer.compute_similarity", return_value=0.5):
        weak = compute_geo_signals(
            weak_html,
            nlp_signals,
            weak_features,
            base_host="example.com",
            allow_subdomains=False,
        )
        strong = compute_geo_signals(
            strong_html,
            nlp_signals,
            strong_features,
            base_host="example.com",
            allow_subdomains=False,
        )

    assert strong["structure_score"] >= weak["structure_score"]
    assert "semantic_coherence_score" in strong
    assert 0 <= strong["geo_total_score"] <= 100


def test_answer_capsule_detection():
    html = """
    <html><body>
      <h2>What is GEO?</h2>
      <p>Generative Engine Optimization is a modern approach to SEO that focuses
         on making content citable by AI systems. It involves structuring information
         so that large language models can extract and reference it accurately in
         their synthesized responses to user queries.</p>
      <h2>Why it Matters</h2>
      <p>Short paragraph.</p>
      <h3>Key Steps</h3>
      <p>First you need to understand how the AI reasoning pipeline works and how
         content is selected for inclusion in generated answers. Then you structure
         your pages with clear headings tables and concise summary paragraphs that
         make extraction straightforward for the models.</p>
    </body></html>
    """
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    # The first and third paragraphs after headings have ~40-60 words -> capsules
    # The second paragraph ("Short paragraph.") is too short -> not a capsule
    assert _count_answer_capsules(soup) >= 2


def test_schema_intent_overrides_url_pattern():
    """JSON-LD @type should take priority over URL-based heuristics."""
    from app.services import nlp_analyzer

    html = '<html><body><p>Some informational content about products.</p></body></html>'
    features = {"jsonld_types": ["FAQPage"]}
    signals = nlp_analyzer.extract_nlp_signals(
        html, "https://example.com/product/test", features=features
    )
    # Despite "/product" in URL, FAQPage @type should win
    assert signals["intent"] == "faq"


def test_semantic_coherence_score_returns_float():
    features = {"title": "Best Smartphones 2026"}
    body = (
        "The best smartphones of 2026 reviewed with detailed specs display quality "
        "camera performance battery life software experience build quality value for "
        "money comparison benchmark results user experience design and accessories "
        "pricing availability and final recommendations for buyers"
    )
    with patch("app.services.geo_analyzer.compute_similarity", return_value=0.85):
        score = _score_semantic_coherence(features, body)
    assert score == 0.85


def test_semantic_coherence_score_empty_title():
    assert _score_semantic_coherence({"title": ""}, "Some body text here") == 0.0
    assert _score_semantic_coherence({}, "Some body text here") == 0.0


def test_schema_org_prefixed_types_detected():
    """@type with full URL or compact prefix should still resolve intent."""
    from app.services import nlp_analyzer

    html = "<html><body><p>Content about products and offers.</p></body></html>"

    # Full URL prefix
    features_url = {"jsonld_types": ["https://schema.org/FAQPage"]}
    signals = nlp_analyzer.extract_nlp_signals(html, "https://example.com/x", features=features_url)
    assert signals["intent"] == "faq"

    # Compact prefix
    features_compact = {"jsonld_types": ["schema:Product"]}
    signals2 = nlp_analyzer.extract_nlp_signals(html, "https://example.com/x", features=features_compact)
    assert signals2["intent"] == "product"
