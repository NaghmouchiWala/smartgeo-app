from __future__ import annotations

from app.services.geo_analyzer import _is_internal_link, compute_geo_signals, compute_geo_total_score


def test_geo_total_score_respects_locked_weights():
    signals = {
        "answer_first_score": 1.0,
        "citation_readiness_score": 0.0,
        "entity_coverage_score": 0.5,
        "freshness_score": 0.0,
        "structure_score": 1.0,
    }
    # (1.0*25) + (0.0*25) + (0.5*20) + (0.0*15) + (1.0*15) = 50
    assert compute_geo_total_score(signals) == 50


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
    }
    strong_features = {
        "h1_count": 1,
        "h2_count": 1,
        "h3_count": 1,
        "meta_description": "Long enough description for testing structure score.",
        "meta_description_length": 54,
        "jsonld_items_count": 1,
        "jsonld_types": ["FAQPage"],
    }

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
    assert 0 <= strong["geo_total_score"] <= 100
