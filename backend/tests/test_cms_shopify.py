from __future__ import annotations

from datetime import datetime

import httpx
import pytest

from app.services.cms_shopify import ShopifyClient


def test_extract_mapping_fields_parses_shopify_product():
    client = ShopifyClient(base_url="https://store.example.com", access_token="token")
    resource = {
        "id": 42,
        "handle": "featured-product",
        "title": "Featured Product",
        "updated_at": "2026-02-01T10:20:30Z",
    }

    mapping = client.extract_mapping_fields(resource, "product")
    assert mapping["cms_type"] == "shopify"
    assert mapping["cms_resource_type"] == "product"
    assert mapping["cms_resource_id"] == "42"
    assert mapping["cms_title"] == "Featured Product"
    assert mapping["url"] == "https://store.example.com/products/featured-product"
    assert isinstance(mapping["cms_updated_at"], datetime)


@pytest.mark.anyio
async def test_get_resource_rejects_unsupported_type():
    client = ShopifyClient(base_url="https://store.example.com", access_token="token")

    with pytest.raises(ValueError):
        await client.get_resource("article", "1")


def test_normalize_resource_exposes_preview_fields():
    normalized = ShopifyClient._normalize_resource(
        {
            "id": 7,
            "title": "Page title",
            "body_html": "<p>Body</p>",
            "metafields_global_description_tag": "Meta description",
            "updated_at": "2026-02-01T10:20:30Z",
            "handle": "about-brand",
        },
        "page",
    )

    assert normalized["title"] == "Page title"
    assert normalized["content"] == "<p>Body</p>"
    assert normalized["excerpt"] == "Meta description"
    assert normalized["meta"]["_yoast_wpseo_metadesc"] == "Meta description"
    assert normalized["handle"] == "about-brand"


@pytest.mark.anyio
async def test_get_retries_on_429_then_succeeds(monkeypatch):
    responses = [
        httpx.Response(429, headers={"Retry-After": "0"}, request=httpx.Request("GET", "https://store.example.com")),
        httpx.Response(
            200,
            json={"shop": {"name": "Demo Store"}},
            request=httpx.Request("GET", "https://store.example.com"),
        ),
    ]
    sleep_calls: list[float] = []

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def request(self, method, url, params=None, json=None, headers=None):
            return responses.pop(0)

    async def _fake_sleep(delay: float):
        sleep_calls.append(delay)

    monkeypatch.setattr("app.services.cms_shopify.httpx.AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr("app.services.cms_shopify.asyncio.sleep", _fake_sleep)

    client = ShopifyClient(base_url="https://store.example.com", access_token="token")
    payload = await client.test_connection()

    assert payload["connected"] is True
    assert payload["user"] == "Demo Store"
    assert sleep_calls == [0.0]


@pytest.mark.anyio
async def test_client_reuses_async_client_and_closes_cleanly():
    client = ShopifyClient(base_url="https://store.example.com", access_token="token")

    first = client._get_client()
    second = client._get_client()

    assert first is second
    await client.aclose()
    assert client._client is None
