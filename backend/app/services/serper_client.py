from __future__ import annotations

import os
import time
from typing import Any

import httpx

from app.services.utils import get_logger


logger = get_logger(__name__)

SERPER_SEARCH_URL = os.getenv("SERPER_SEARCH_URL", "https://google.serper.dev/search").strip()
SERPER_TIMEOUT_SECONDS = float(os.getenv("SERPER_TIMEOUT_SECONDS", "15"))
SERPER_RETRY_ATTEMPTS = max(1, int(os.getenv("SERPER_RETRY_ATTEMPTS", "2")))
SERPER_REQUEST_DELAY_SECONDS = max(0.0, float(os.getenv("SERPER_REQUEST_DELAY_SECONDS", "0.25")))


def is_serper_enabled() -> bool:
    value = (os.getenv("SERPER_ENABLED", "false") or "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def get_serper_api_key() -> str | None:
    value = (os.getenv("SERPER_API_KEY", "") or "").strip()
    return value or None


class SerperClient:
    def __init__(self, *, api_key: str | None = None, base_url: str = SERPER_SEARCH_URL) -> None:
        self.api_key = api_key or get_serper_api_key()
        self.base_url = base_url
        if not self.api_key:
            raise RuntimeError("SERPER_API_KEY is not configured")
        self._client = httpx.Client(timeout=SERPER_TIMEOUT_SECONDS)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SerperClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        self.close()

    def search(self, query: str, *, num: int = 10) -> dict[str, Any]:
        headers = {
            "X-API-KEY": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {"q": query, "num": max(1, min(int(num), 20))}

        last_error: Exception | None = None
        for attempt in range(1, SERPER_RETRY_ATTEMPTS + 1):
            try:
                response = self._client.post(self.base_url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                if SERPER_REQUEST_DELAY_SECONDS > 0:
                    time.sleep(SERPER_REQUEST_DELAY_SECONDS)
                return data if isinstance(data, dict) else {}
            except (httpx.TimeoutException, httpx.HTTPError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "Serper request failed for query=%r attempt=%s/%s: %s",
                    query,
                    attempt,
                    SERPER_RETRY_ATTEMPTS,
                    exc,
                )
                if attempt < SERPER_RETRY_ATTEMPTS:
                    time.sleep(min(1.5, 0.4 * attempt))

        raise RuntimeError(f"Serper search failed for query '{query}'") from last_error
