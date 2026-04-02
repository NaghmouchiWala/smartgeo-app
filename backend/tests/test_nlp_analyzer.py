from __future__ import annotations

from app.services import nlp_analyzer


def test_extract_nlp_signals_product_intent_with_fallback(monkeypatch):
    monkeypatch.setattr(nlp_analyzer, "_load_spacy_model", lambda: None)

    html = """
    <html>
      <body>
        <h1>Samsung S24</h1>
        <p>Buy now at the best price. Add to cart and checkout.</p>
      </body>
    </html>
    """
    signals = nlp_analyzer.extract_nlp_signals(html, "https://example.com/product/s24")

    assert signals["intent"] == "product"
    assert signals["word_count"] > 0
    assert signals["sentence_count"] >= 1
    assert isinstance(signals["topics"], list)


def test_extract_nlp_signals_schema_org_intent(monkeypatch):
    """Schema.org @type should override URL heuristics."""
    monkeypatch.setattr(nlp_analyzer, "_load_spacy_model", lambda: None)

    html = "<html><body><p>General content about a topic.</p></body></html>"
    features = {"jsonld_types": ["HowTo"]}
    signals = nlp_analyzer.extract_nlp_signals(
        html, "https://example.com/random-page", features=features
    )
    assert signals["intent"] == "guide"


def test_extract_nlp_signals_faq_intent_with_questions(monkeypatch):
    monkeypatch.setattr(nlp_analyzer, "_load_spacy_model", lambda: None)

    html = """
    <html>
      <body>
        <p>What is GEO? How does it work? Why use it? When to apply it? Who benefits?</p>
      </body>
    </html>
    """
    signals = nlp_analyzer.extract_nlp_signals(html, "https://example.com/help")
    assert signals["intent"] == "faq"


def test_extract_nlp_signals_empty_html_returns_neutral_payload(monkeypatch):
    monkeypatch.setattr(nlp_analyzer, "_load_spacy_model", lambda: None)

    signals = nlp_analyzer.extract_nlp_signals("<html><body></body></html>", "https://example.com")
    assert signals["intent"] == "other"
    assert signals["word_count"] == 0
    assert signals["sentence_count"] == 0
    assert signals["topics"] == []
    assert signals["entities"] == []


def test_extract_nlp_signals_builds_clean_text_excerpt_on_sentence_boundary(monkeypatch):
    monkeypatch.setattr(nlp_analyzer, "_load_spacy_model", lambda: None)
    long_sentence = " ".join(["portable"] * 900)
    html = f"<html><body><p>{long_sentence}. Another short sentence.</p></body></html>"

    signals = nlp_analyzer.extract_nlp_signals(html, "https://example.com/guide")

    excerpt = signals["clean_text_excerpt"]
    assert excerpt
    assert len(excerpt) <= nlp_analyzer.MAX_CLEAN_TEXT_EXCERPT_CHARS
    assert not excerpt.endswith("portab")


def test_extract_nlp_signals_prefers_sentence_boundary_when_available(monkeypatch):
    monkeypatch.setattr(nlp_analyzer, "_load_spacy_model", lambda: None)
    first = " ".join(["portable"] * 250)
    second = " ".join(["router"] * 250)
    html = f"<html><body><p>{first}. {second}. Final note.</p></body></html>"

    signals = nlp_analyzer.extract_nlp_signals(html, "https://example.com/guide")

    excerpt = signals["clean_text_excerpt"]
    assert excerpt
    assert len(excerpt) <= nlp_analyzer.MAX_CLEAN_TEXT_EXCERPT_CHARS
    assert excerpt.endswith(".")
