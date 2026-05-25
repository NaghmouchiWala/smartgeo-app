from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Protocol

import httpx


OLLAMA_TIMEOUT_SECONDS = 45.0
AZURE_OPENAI_TIMEOUT_SECONDS = 45.0


class ChatLLMClient(Protocol):
    provider: str
    model: str

    async def generate(self, prompt: str) -> str:
        ...

    async def chat(self, *, system_prompt: str, user_prompt: str) -> str:
        ...


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str
    fallback_provider: str | None = None
    fallback_model: str | None = None


def get_llm_config() -> LLMConfig | None:
    provider = os.getenv("LLM_PROVIDER", "none").strip().lower()
    if provider == "ollama":
        return LLMConfig(provider="ollama", model=os.getenv("OLLAMA_MODEL", "qwen3:8b").strip())
    if provider == "azure_openai":
        deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "").strip()
        if not deployment:
            return None
        fallback_provider = os.getenv("LLM_FALLBACK_PROVIDER", "").strip().lower() or None
        fallback_model = os.getenv("OLLAMA_MODEL", "").strip() if fallback_provider == "ollama" else None
        return LLMConfig(
            provider="azure_openai",
            model=deployment,
            fallback_provider=fallback_provider,
            fallback_model=fallback_model,
        )
    return None


def get_llm_client(*, num_predict: int = 900, allow_provider_fallback: bool = False) -> ChatLLMClient | None:
    provider = os.getenv("LLM_PROVIDER", "none").strip().lower()
    if provider == "ollama":
        return OllamaGenerateClient(
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip(),
            model=os.getenv("OLLAMA_MODEL", "qwen3:8b").strip(),
            num_predict=num_predict,
        )
    if provider != "azure_openai":
        return None

    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
    api_key = os.getenv("AZURE_OPENAI_API_KEY", "").strip()
    deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "").strip()
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview").strip()
    if not endpoint or not api_key or not deployment:
        return None

    primary = AzureOpenAIChatClient(
        endpoint=endpoint,
        api_key=api_key,
        deployment=deployment,
        api_version=api_version,
        max_completion_tokens=num_predict,
    )
    fallback_provider = os.getenv("LLM_FALLBACK_PROVIDER", "").strip().lower()
    if fallback_provider != "ollama" or not allow_provider_fallback:
        return primary

    fallback = OllamaGenerateClient(
        base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip(),
        model=os.getenv("OLLAMA_MODEL", "qwen3:8b").strip(),
        num_predict=num_predict,
    )
    return FallbackLLMClient(primary=primary, fallback=fallback)


def strip_markdown_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def extract_json_object(text: str) -> dict:
    cleaned = strip_markdown_fences(text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("LLM response must be a JSON object")
    return data


class OllamaGenerateClient:
    provider = "ollama"

    def __init__(self, *, base_url: str, model: str, num_predict: int = 900) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.num_predict = num_predict

    async def generate(self, prompt: str) -> str:
        async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                    "options": {
                        "num_predict": self.num_predict,
                        "temperature": 0.2,
                        "top_p": 0.9,
                    },
                },
            )
            if response.status_code == 400 and "does not support generate" in response.text.lower():
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.model,
                        "messages": [{"role": "user", "content": prompt}],
                        "stream": False,
                        "format": "json",
                        "options": {
                            "num_predict": self.num_predict,
                            "temperature": 0.2,
                            "top_p": 0.9,
                        },
                    },
                )
                response.raise_for_status()
                payload = response.json()
                message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
                return str(message.get("content") or payload.get("response") or "").strip()
            response.raise_for_status()
            payload = response.json()
            return str(payload.get("response") or payload.get("thinking") or "").strip()

    async def chat(self, *, system_prompt: str, user_prompt: str) -> str:
        async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "stream": False,
                    "format": "json",
                    "options": {
                        "num_predict": self.num_predict,
                        "temperature": 0.35,
                        "top_p": 0.9,
                    },
                },
            )
            response.raise_for_status()
            payload = response.json()
            message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
            return str(message.get("content") or payload.get("response") or "").strip()


class AzureOpenAIChatClient:
    provider = "azure_openai"

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        deployment: str,
        api_version: str,
        max_completion_tokens: int = 900,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.api_key = api_key
        self.model = deployment
        self.api_version = api_version
        self.max_completion_tokens = max_completion_tokens

    async def generate(self, prompt: str) -> str:
        return await self.chat(system_prompt="", user_prompt=prompt)

    async def chat(self, *, system_prompt: str, user_prompt: str) -> str:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})
        async with httpx.AsyncClient(timeout=AZURE_OPENAI_TIMEOUT_SECONDS) as client:
            response = await client.post(
                (
                    f"{self.endpoint}/openai/deployments/{self.model}/chat/completions"
                    f"?api-version={self.api_version}"
                ),
                headers={
                    "api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "messages": messages,
                    "max_completion_tokens": self.max_completion_tokens,
                },
            )
            response.raise_for_status()
            payload = response.json()
            choices = payload.get("choices") if isinstance(payload.get("choices"), list) else []
            first = choices[0] if choices else {}
            message = first.get("message") if isinstance(first, dict) and isinstance(first.get("message"), dict) else {}
            return str(message.get("content") or "").strip()


def _should_fallback(exc: Exception) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code
        return status_code in {408, 409, 425, 429} or status_code >= 500
    return False


class FallbackLLMClient:
    def __init__(self, *, primary: ChatLLMClient, fallback: ChatLLMClient) -> None:
        self.primary = primary
        self.fallback = fallback
        self.provider = primary.provider
        self.model = primary.model
        self.last_provider = primary.provider
        self.last_model = primary.model
        self.last_fallback_reason: str | None = None

    async def generate(self, prompt: str) -> str:
        try:
            self.last_provider = self.primary.provider
            self.last_model = self.primary.model
            self.last_fallback_reason = None
            return await self.primary.generate(prompt)
        except Exception as exc:
            if not _should_fallback(exc):
                raise
            self.last_provider = self.fallback.provider
            self.last_model = self.fallback.model
            self.last_fallback_reason = type(exc).__name__
            return await self.fallback.generate(prompt)

    async def chat(self, *, system_prompt: str, user_prompt: str) -> str:
        try:
            self.last_provider = self.primary.provider
            self.last_model = self.primary.model
            self.last_fallback_reason = None
            return await self.primary.chat(system_prompt=system_prompt, user_prompt=user_prompt)
        except Exception as exc:
            if not _should_fallback(exc):
                raise
            self.last_provider = self.fallback.provider
            self.last_model = self.fallback.model
            self.last_fallback_reason = type(exc).__name__
            return await self.fallback.chat(system_prompt=system_prompt, user_prompt=user_prompt)
