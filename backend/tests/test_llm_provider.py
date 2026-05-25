from __future__ import annotations

import httpx
import pytest

from app.services.llm_provider import FallbackLLMClient, get_llm_client, get_llm_config


class _FakeClient:
    def __init__(self, *, provider: str, model: str, response: str = "ok", error: Exception | None = None) -> None:
        self.provider = provider
        self.model = model
        self.response = response
        self.error = error

    async def generate(self, prompt: str) -> str:
        _ = prompt
        if self.error:
            raise self.error
        return self.response

    async def chat(self, *, system_prompt: str, user_prompt: str) -> str:
        _ = (system_prompt, user_prompt)
        if self.error:
            raise self.error
        return self.response


def test_get_llm_client_builds_azure_primary_with_ollama_fallback(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "azure_openai")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "ollama")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com/")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "gpt-test")
    monkeypatch.setenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "mistral-nemo:12b")

    config = get_llm_config()
    client = get_llm_client(num_predict=64, allow_provider_fallback=True)

    assert config is not None
    assert config.provider == "azure_openai"
    assert config.model == "gpt-test"
    assert config.fallback_provider == "ollama"
    assert config.fallback_model == "mistral-nemo:12b"
    assert isinstance(client, FallbackLLMClient)
    assert client.provider == "azure_openai"
    assert client.model == "gpt-test"
    assert client.fallback.provider == "ollama"
    assert client.fallback.model == "mistral-nemo:12b"


def test_get_llm_client_can_disable_azure_provider_fallback(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "azure_openai")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "ollama")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com/")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "gpt-test")
    monkeypatch.setenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "mistral-nemo:12b")

    client = get_llm_client(num_predict=64, allow_provider_fallback=False)

    assert client is not None
    assert not isinstance(client, FallbackLLMClient)
    assert client.provider == "azure_openai"
    assert client.model == "gpt-test"


@pytest.mark.anyio
async def test_fallback_llm_client_uses_fallback_on_transient_error():
    primary = _FakeClient(
        provider="azure_openai",
        model="gpt-test",
        error=httpx.TimeoutException("timed out"),
    )
    fallback = _FakeClient(provider="ollama", model="local-test", response='{"status":"fallback"}')
    client = FallbackLLMClient(primary=primary, fallback=fallback)

    result = await client.chat(system_prompt="system", user_prompt="user")

    assert result == '{"status":"fallback"}'
    assert client.last_provider == "ollama"
    assert client.last_model == "local-test"
    assert client.last_fallback_reason == "TimeoutException"


@pytest.mark.anyio
async def test_fallback_llm_client_does_not_hide_non_transient_errors():
    primary = _FakeClient(provider="azure_openai", model="gpt-test", error=ValueError("bad payload"))
    fallback = _FakeClient(provider="ollama", model="local-test", response="fallback")
    client = FallbackLLMClient(primary=primary, fallback=fallback)

    with pytest.raises(ValueError):
        await client.generate("prompt")
