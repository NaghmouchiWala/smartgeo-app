from __future__ import annotations

import pytest

from app.services import geo_llm_actions


@pytest.mark.anyio
async def test_generate_faq_schema_recommendation_returns_manual_only_payload(monkeypatch):
    async def _fake_generate(self, prompt: str) -> str:
        _ = prompt
        return """
        {
          "faq_candidates": [
            {
              "question": "What is GEO optimization?",
              "answer": "GEO optimization helps content surface more clearly in AI answers through stronger structure and citations.",
              "evidence_excerpt": "GEO optimization helps content surface more clearly in AI answers through stronger structure and citations."
            },
            {
              "question": "Why does structure matter?",
              "answer": "Clear headings and summary blocks make the page easier for AI systems to parse and reuse accurately.",
              "evidence_excerpt": "Clear headings and summary blocks make the page easier for AI systems to parse and reuse accurately."
            },
            {
              "question": "What improves citation readiness?",
              "answer": "Adding trusted sources and quantified claims improves citation readiness for AI systems.",
              "evidence_excerpt": "Adding trusted sources and quantified claims improves citation readiness for AI systems."
            }
          ]
        }
        """

    monkeypatch.setattr(geo_llm_actions, "_get_llm_config", lambda: ("http://ollama.local", "qwen3:8b"))
    monkeypatch.setattr(geo_llm_actions._OllamaClient, "generate", _fake_generate)

    clean_text_excerpt = (
        "GEO optimization helps content surface more clearly in AI answers through stronger structure and citations. "
        "Clear headings and summary blocks make the page easier for AI systems to parse and reuse accurately. "
        "Adding trusted sources and quantified claims improves citation readiness for AI systems."
    )
    recommendation = await geo_llm_actions.generate_faq_schema_recommendation(
        title="GEO guide",
        h1="GEO guide",
        html_lang="en",
        intent="guide",
        topics=["geo", "seo"],
        entities=["AI systems", "citations", "structure"],
        clean_text_excerpt=clean_text_excerpt,
        page_url="https://example.com/geo-guide",
    )

    assert recommendation is not None
    payload = recommendation["payload"]
    assert payload["manual_only"] is True
    assert payload["support_mode"] == "manual_only"
    assert len(payload["faq_candidates"]) == 3
    assert payload["jsonld"]["@type"] == "FAQPage"
    assert recommendation["debug_context"]["generation_model"] == "qwen3:8b"


@pytest.mark.anyio
async def test_generate_faq_schema_recommendation_rejects_ungrounded_excerpt(monkeypatch):
    async def _fake_generate(self, prompt: str) -> str:
        _ = prompt
        return """
        {
          "faq_candidates": [
            {
              "question": "What is GEO optimization?",
              "answer": "GEO optimization helps content surface more clearly in AI answers through stronger structure and citations.",
              "evidence_excerpt": "This sentence does not exist in the source."
            },
            {
              "question": "Why does structure matter?",
              "answer": "Clear headings and summary blocks make the page easier for AI systems to parse and reuse accurately.",
              "evidence_excerpt": "Another missing excerpt."
            },
            {
              "question": "What improves citation readiness?",
              "answer": "Adding trusted sources and quantified claims improves citation readiness for AI systems.",
              "evidence_excerpt": "Also missing from the page."
            }
          ]
        }
        """

    monkeypatch.setattr(geo_llm_actions, "_get_llm_config", lambda: ("http://ollama.local", "qwen3:8b"))
    monkeypatch.setattr(geo_llm_actions._OllamaClient, "generate", _fake_generate)

    recommendation = await geo_llm_actions.generate_faq_schema_recommendation(
        title="GEO guide",
        h1="GEO guide",
        html_lang="en",
        intent="guide",
        topics=["geo"],
        entities=["AI systems"],
        clean_text_excerpt="Grounded source text only.",
        page_url="https://example.com/geo-guide",
    )
    assert recommendation is None


@pytest.mark.anyio
async def test_generate_faq_schema_recommendation_rejects_wrong_item_count(monkeypatch):
    async def _fake_generate(self, prompt: str) -> str:
        _ = prompt
        return """
        {
          "faq_candidates": [
            {
              "question": "Only one question?",
              "answer": "This answer is long enough to avoid weak-answer rejection in isolation.",
              "evidence_excerpt": "This answer is long enough to avoid weak-answer rejection in isolation."
            }
          ]
        }
        """

    monkeypatch.setattr(geo_llm_actions, "_get_llm_config", lambda: ("http://ollama.local", "qwen3:8b"))
    monkeypatch.setattr(geo_llm_actions._OllamaClient, "generate", _fake_generate)

    recommendation = await geo_llm_actions.generate_faq_schema_recommendation(
        title="GEO guide",
        h1="GEO guide",
        html_lang="en",
        intent="guide",
        topics=["geo"],
        entities=["AI systems"],
        clean_text_excerpt="This answer is long enough to avoid weak-answer rejection in isolation.",
        page_url="https://example.com/geo-guide",
    )
    assert recommendation is None
