from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.utils import get_logger


logger = get_logger(__name__)

PROMPT_TEMPLATES: dict[str, list[str]] = {
    "product": [
        "What are the best {topic} options in 2026?",
        "Compare {topic} and recommend one with reasons.",
    ],
    "category": [
        "What types of {topic} are available and how do I choose?",
        "Give me a practical buying guide for {topic}.",
    ],
    "faq": [
        "What are the most common questions about {topic}?",
        "How does {topic} work in simple terms?",
    ],
    "guide": [
        "Step-by-step: how to handle {topic}?",
        "Explain best practices for {topic}.",
    ],
    "blog": [
        "What are the latest trends around {topic}?",
        "Summarize key insights on {topic}.",
    ],
    "support": [
        "How do I fix common issues with {topic}?",
        "What troubleshooting steps should I follow for {topic}?",
    ],
    "other": [
        "Tell me about {topic}.",
        "What is {topic} and why does it matter?",
    ],
}


# Maximum pages to send through prompt tests per crawl (0 = unlimited).
# Reduces LLM cost on large crawls — only top-N pages are tested live.
def _prompt_test_page_limit() -> int:
    raw = os.getenv("MAX_PROMPT_TEST_PAGES", "25").strip()
    try:
        value = int(raw)
    except ValueError:
        logger.warning("Invalid MAX_PROMPT_TEST_PAGES=%r, falling back to 25", raw)
        return 25
    return max(0, value)


MAX_PROMPT_TEST_PAGES = _prompt_test_page_limit()


class OllamaClient:
    """Thin async wrapper around Ollama's /api/generate endpoint."""

    _TIMEOUT = 120  # seconds — 8B on CPU can take > 60 s
    _MAX_RETRIES = 1  # short retry on transient timeout

    def __init__(self, base_url: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def generate(self, prompt: str, max_tokens: int = 1000) -> str:
        """Send *prompt* to Ollama and return the generated text.

        Qwen3 models use "thinking" mode: the clean answer goes into the
        ``response`` field while internal reasoning ends up in ``thinking``.
        We read ``response`` first (preferred — cleaner) and fall back to
        ``thinking`` only when ``response`` is empty.
        """
        last_exc: Exception | None = None
        for attempt in range(1 + self._MAX_RETRIES):
            try:
                async with httpx.AsyncClient(timeout=self._TIMEOUT) as client:
                    resp = await client.post(
                        f"{self.base_url}/api/generate",
                        json={
                            "model": self.model,
                            "prompt": prompt,
                            "stream": False,
                            "options": {"num_predict": max_tokens},
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()

                    # 1. response (clean answer) — preferred
                    text = str(data.get("response") or "").strip()
                    # 2. thinking (raw reasoning) — fallback for Qwen3
                    if not text:
                        text = str(data.get("thinking") or "").strip()
                    return text
            except httpx.TimeoutException as exc:
                last_exc = exc
                if attempt < self._MAX_RETRIES:
                    logger.info("Ollama timeout, retrying (%d/%d)", attempt + 1, self._MAX_RETRIES)
                    continue
                raise
            except Exception:
                raise  # non-timeout errors fail immediately
        raise last_exc  # type: ignore[misc]  # unreachable, keeps mypy happy


def _mock_results() -> dict[str, Any]:
    return {
        "prompts_tested": 0,
        "presence_score": 0.0,
        "facts_reused_score": 0.0,
        "attribution_score": 0.0,
        "geo_visibility_score": 0.0,
        "results": [],
        "mock": True,
    }


def _get_llm_client() -> OllamaClient | None:
    provider = os.getenv("LLM_PROVIDER", "none").strip().lower()
    if provider != "ollama":
        return None
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    model = os.getenv("OLLAMA_MODEL", "mistral")
    return OllamaClient(base_url=base_url, model=model)


def _score_presence(page_text: str, llm_output: str) -> float:
    page_words = set(re.findall(r"\b[\w\-]{4,}\b", page_text.lower()))
    output_words = set(re.findall(r"\b[\w\-]{4,}\b", llm_output.lower()))
    if not page_words:
        return 0.0
    overlap = len(page_words & output_words)
    ratio = overlap / len(page_words)
    return round(max(0.0, min(1.0, ratio * 3.0)), 3)


def _score_facts_reused(page_text: str, llm_output: str) -> float:
    numbers_in_page = set(re.findall(r"\d+[.,]?\d*", page_text))
    numbers_in_output = set(re.findall(r"\d+[.,]?\d*", llm_output))
    if not numbers_in_page:
        return 0.0
    overlap = len(numbers_in_page & numbers_in_output)
    ratio = overlap / len(numbers_in_page)
    return round(max(0.0, min(1.0, ratio * 2.5)), 3)


def _score_attribution(page_url: str, llm_output: str) -> float:
    host = (urlparse(page_url).hostname or "").lower()
    if not host:
        return 0.0
    return 1.0 if host in llm_output.lower() else 0.0


async def _test_single_prompt(client: OllamaClient, *, prompt: str, page_text: str, page_url: str) -> dict[str, Any]:
    contextual_prompt = (
        f"Answer the following question based only on this source content.\n\n"
        f"Question: {prompt}\n\n"
        f"Source URL: {page_url}\n\n"
        f"Source Content:\n{page_text[:5000]}"
    )
    llm_output = await client.generate(contextual_prompt)
    return {
        "prompt": prompt,
        "presence": _score_presence(page_text, llm_output),
        "facts_reused": _score_facts_reused(page_text, llm_output),
        "attribution": _score_attribution(page_url, llm_output),
    }


async def run_prompt_tests(
    *,
    page_text: str,
    page_url: str,
    intent: str,
    topics: list[dict[str, Any]],
    max_prompts: int = 3,
) -> dict[str, Any]:
    client = _get_llm_client()
    if client is None:
        return _mock_results()

    topic = str(topics[0].get("topic")) if topics else "this topic"
    templates = PROMPT_TEMPLATES.get(intent, PROMPT_TEMPLATES["other"])
    prompts = [template.format(topic=topic) for template in templates[:max_prompts]]

    results: list[dict[str, Any]] = []
    for prompt in prompts:
        try:
            result = await _test_single_prompt(client, prompt=prompt, page_text=page_text, page_url=page_url)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Prompt test failed (%r), fallback to mock", exc)
            return _mock_results()
        results.append(result)

    if not results:
        return _mock_results()

    presence = sum(item["presence"] for item in results) / len(results)
    facts_reused = sum(item["facts_reused"] for item in results) / len(results)
    attribution = sum(item["attribution"] for item in results) / len(results)
    geo_visibility = (presence * 0.4) + (facts_reused * 0.4) + (attribution * 0.2)

    return {
        "prompts_tested": len(results),
        "presence_score": round(presence, 3),
        "facts_reused_score": round(facts_reused, 3),
        "attribution_score": round(attribution, 3),
        "geo_visibility_score": round(geo_visibility, 3),
        "results": results,
        "mock": False,
    }
