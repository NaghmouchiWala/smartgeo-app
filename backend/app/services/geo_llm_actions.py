from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from app.services.utils import get_logger


logger = get_logger(__name__)

_OLLAMA_TIMEOUT_SECONDS = 45.0
_MAX_FAQ_ITEMS = 5
_MIN_FAQ_ITEMS = 3
_FAQ_MAX_CONTEXT_CHARS = 4_000
_WEAK_ANSWER_PATTERNS = (
    "i do not know",
    "je ne sais pas",
    "maybe",
    "peut-etre",
    "peut être",
    "learn more",
    "consultez le site",
)


def _normalize_text(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _language_hint(raw_language: str) -> str:
    lowered = str(raw_language or "").strip().lower()
    if lowered.startswith("fr"):
        return "French"
    if lowered.startswith("en"):
        return "English"
    return "the page language"


def _get_llm_config() -> tuple[str, str] | None:
    provider = os.getenv("LLM_PROVIDER", "none").strip().lower()
    if provider != "ollama":
        return None
    return (
        os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip(),
        os.getenv("OLLAMA_MODEL", "qwen3:8b").strip(),
    )


def _strip_markdown_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = _strip_markdown_fences(text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("FAQ generation response must be a JSON object")
    return data


def _looks_weak_answer(answer: str) -> bool:
    normalized = _normalize_text(answer)
    if len(normalized) < 30:
        return True
    return any(pattern in normalized for pattern in _WEAK_ANSWER_PATTERNS)


def _build_faq_jsonld(items: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": item["question"],
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": item["answer"],
                },
            }
            for item in items
        ],
    }


def _validate_faq_candidates(
    *,
    faq_candidates: Any,
    clean_text_excerpt: str,
) -> list[dict[str, str]]:
    if not isinstance(faq_candidates, list):
        raise ValueError("faq_candidates must be a list")
    if not (_MIN_FAQ_ITEMS <= len(faq_candidates) <= _MAX_FAQ_ITEMS):
        raise ValueError("faq_candidates must contain between 3 and 5 items")

    normalized_excerpt = _normalize_text(clean_text_excerpt)
    validated: list[dict[str, str]] = []
    seen_questions: set[str] = set()

    for item in faq_candidates:
        if not isinstance(item, dict):
            raise ValueError("each FAQ candidate must be an object")
        question = str(item.get("question") or "").strip()
        answer = str(item.get("answer") or "").strip()
        evidence_excerpt = str(item.get("evidence_excerpt") or "").strip()
        if not question or not answer or not evidence_excerpt:
            raise ValueError("question, answer, and evidence_excerpt are required")
        normalized_question = _normalize_text(question)
        if not normalized_question or normalized_question in seen_questions:
            raise ValueError("duplicate or empty FAQ question")
        normalized_evidence = _normalize_text(evidence_excerpt)
        if not normalized_evidence or normalized_evidence not in normalized_excerpt:
            raise ValueError("evidence_excerpt must be grounded in clean_text_excerpt")
        if _looks_weak_answer(answer):
            raise ValueError("FAQ answer is too weak to surface")
        seen_questions.add(normalized_question)
        validated.append(
            {
                "question": question,
                "answer": answer,
                "evidence_excerpt": evidence_excerpt,
            }
        )

    return validated


def _build_faq_prompt(
    *,
    title: str,
    h1: str,
    html_lang: str,
    intent: str,
    topics: list[str],
    entities: list[str],
    clean_text_excerpt: str,
    page_url: str,
) -> str:
    language_hint = _language_hint(html_lang)
    topics_hint = ", ".join(topic for topic in topics[:8] if topic) or "n/a"
    entities_hint = ", ".join(entity for entity in entities[:8] if entity) or "n/a"
    return (
        "You are helping generate a manual FAQ schema recommendation for a webpage.\n"
        "Use only the source content provided below.\n"
        "Return JSON only, with this exact shape:\n"
        '{ "faq_candidates": [ { "question": "...", "answer": "...", "evidence_excerpt": "..." } ] }\n'
        "Rules:\n"
        "- Produce between 3 and 5 FAQ items.\n"
        "- Stay in the page language.\n"
        "- Every answer must be directly supported by the source content.\n"
        "- Every evidence_excerpt must be copied from the source content.\n"
        "- Do not invent facts, pricing, guarantees, or support details.\n"
        "- Do not add markdown fences.\n\n"
        f"Page URL: {page_url}\n"
        f"Page language: {language_hint}\n"
        f"Intent: {intent}\n"
        f"Title: {title or 'n/a'}\n"
        f"H1: {h1 or 'n/a'}\n"
        f"Topics: {topics_hint}\n"
        f"Entities: {entities_hint}\n\n"
        f"Source content:\n{clean_text_excerpt[:_FAQ_MAX_CONTEXT_CHARS]}"
    )


class _OllamaClient:
    def __init__(self, *, base_url: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def generate(self, prompt: str) -> str:
        async with httpx.AsyncClient(timeout=_OLLAMA_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"num_predict": 900},
                },
            )
            response.raise_for_status()
            payload = response.json()
            return str(payload.get("response") or payload.get("thinking") or "").strip()


async def generate_faq_schema_recommendation(
    *,
    title: str,
    h1: str,
    html_lang: str,
    intent: str,
    topics: list[str],
    entities: list[str],
    clean_text_excerpt: str,
    page_url: str,
) -> dict[str, Any] | None:
    llm_config = _get_llm_config()
    if llm_config is None:
        logger.info("FAQ schema generation skipped because no supported LLM provider is configured")
        return None
    normalized_excerpt = str(clean_text_excerpt or "").strip()
    if not normalized_excerpt:
        return None

    base_url, model = llm_config
    client = _OllamaClient(base_url=base_url, model=model)
    prompt = _build_faq_prompt(
        title=title,
        h1=h1,
        html_lang=html_lang,
        intent=intent,
        topics=topics,
        entities=entities,
        clean_text_excerpt=normalized_excerpt,
        page_url=page_url,
    )

    raw = await client.generate(prompt)
    parsed = _extract_json_object(raw)
    try:
        validated_candidates = _validate_faq_candidates(
            faq_candidates=parsed.get("faq_candidates"),
            clean_text_excerpt=normalized_excerpt,
        )
    except ValueError as exc:
        logger.info("FAQ schema draft rejected during validation page_url=%s reason=%s", page_url, exc)
        return None
    payload = {
        "manual_only": True,
        "support_mode": "manual_only",
        "summary": f"{len(validated_candidates)} FAQ candidates generated from page content. Manual review required.",
        "faq_candidates": validated_candidates,
        "jsonld": _build_faq_jsonld(validated_candidates),
    }
    debug_context = {
        "generation_provider": "ollama",
        "generation_model": model,
        "intent": intent,
        "clean_text_excerpt_length": len(normalized_excerpt),
        "topics_used": topics[:8],
        "entities_used": entities[:8],
    }
    return {
        "payload": payload,
        "debug_context": debug_context,
    }
