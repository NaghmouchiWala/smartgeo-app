from __future__ import annotations

import pytest

from app.services import prompt_tester


def test_prompt_templates_cover_supported_intents():
    expected = {"product", "category", "faq", "guide", "blog", "support", "other"}
    assert expected.issubset(set(prompt_tester.PROMPT_TEMPLATES.keys()))


def test_prompt_test_page_limit_defaults_to_reasonable_budget(monkeypatch):
    monkeypatch.delenv("MAX_PROMPT_TEST_PAGES", raising=False)
    assert prompt_tester._prompt_test_page_limit() == 25


@pytest.mark.anyio
async def test_prompt_tester_returns_mock_when_provider_none(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    payload = await prompt_tester.run_prompt_tests(
        page_text="Sample content",
        page_url="https://example.com",
        intent="other",
        topics=[{"topic": "seo"}],
    )
    assert payload["mock"] is True
    assert payload["prompts_tested"] == 0


@pytest.mark.anyio
async def test_prompt_tester_fallback_when_ollama_generation_fails(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")

    class FailingClient:
        async def generate(self, prompt: str, max_tokens: int = 500) -> str:
            raise RuntimeError("ollama down")

    monkeypatch.setattr(prompt_tester, "_get_llm_client", lambda: FailingClient())
    payload = await prompt_tester.run_prompt_tests(
        page_text="Some GEO content with 42% metric and source data.",
        page_url="https://example.com/article",
        intent="guide",
        topics=[{"topic": "geo"}],
    )
    assert payload["mock"] is True
    assert payload["prompts_tested"] == 0
