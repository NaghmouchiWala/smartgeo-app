from __future__ import annotations

from datetime import datetime

import pytest

from app.services.cms_wordpress import WordPressClient


def test_extract_mapping_fields_parses_wordpress_resource():
    resource = {
        "id": 42,
        "slug": "my-post",
        "title": {"rendered": "My Post"},
        "modified_gmt": "2026-02-01T10:20:30Z",
        "link": "https://example.com/blog/my-post",
    }

    mapping = WordPressClient.extract_mapping_fields(resource, "post")
    assert mapping["cms_type"] == "wordpress"
    assert mapping["cms_resource_type"] == "post"
    assert mapping["cms_resource_id"] == "42"
    assert mapping["cms_title"] == "My Post"
    assert mapping["url"] == "https://example.com/blog/my-post"
    assert isinstance(mapping["cms_updated_at"], datetime)


def test_extract_mapping_fields_parses_woocommerce_product_resource():
    resource = {
        "id": 77,
        "slug": "galaxy-s25",
        "name": "Galaxy S25",
        "date_modified_gmt": "2026-02-01T10:20:30Z",
        "permalink": "https://example.com/product/galaxy-s25",
        "price": "1299.900",
        "regular_price": "1399.900",
        "sale_price": "1299.900",
        "currency": "TND",
        "stock_status": "instock",
        "images": [
            {
                "id": 900,
                "src": "https://example.com/wp-content/uploads/galaxy-s25.jpg",
                "alt": "Galaxy S25 phone",
                "name": "Galaxy S25",
            }
        ],
    }

    mapping = WordPressClient.extract_mapping_fields(resource, "product")
    assert mapping["cms_type"] == "wordpress"
    assert mapping["cms_resource_type"] == "product"
    assert mapping["cms_resource_id"] == "77"
    assert mapping["cms_title"] == "Galaxy S25"
    assert mapping["url"] == "https://example.com/product/galaxy-s25"
    assert isinstance(mapping["cms_updated_at"], datetime)
    assert mapping["cms_offer"] == {
        "source": "woocommerce_rest_readonly",
        "price": "1299.900",
        "regular_price": "1399.900",
        "sale_price": "1299.900",
        "currency": "TND",
        "stock_status": "instock",
        "availability": "InStock",
    }
    assert mapping["cms_media"] == [
        {
            "media_id": "900",
            "source_url": "https://example.com/wp-content/uploads/galaxy-s25.jpg",
            "alt_text": "Galaxy S25 phone",
            "name": "Galaxy S25",
        }
    ]


def test_extract_mapping_fields_parses_woocommerce_product_category_resource():
    resource = {
        "id": 12,
        "slug": "electromenager",
        "name": "Electromenager",
        "link": "https://example.com/categorie-produit/electromenager/",
    }

    mapping = WordPressClient.extract_mapping_fields(resource, "product_cat")

    assert mapping["cms_type"] == "wordpress"
    assert mapping["cms_resource_type"] == "product_cat"
    assert mapping["cms_resource_id"] == "12"
    assert mapping["cms_resource_slug"] == "electromenager"
    assert mapping["cms_title"] == "Electromenager"
    assert mapping["url"] == "https://example.com/categorie-produit/electromenager/"


@pytest.mark.anyio
async def test_get_resource_delegates_to_page_or_post(monkeypatch):
    client = WordPressClient(base_url="https://example.com", username="user", app_password="pass")

    async def fake_get_post(post_id: int):
        return {"kind": "post", "id": post_id}

    async def fake_get_page(page_id: int):
        return {"kind": "page", "id": page_id}

    monkeypatch.setattr(client, "get_post", fake_get_post)
    monkeypatch.setattr(client, "get_page", fake_get_page)

    post = await client.get_resource("post", "123")
    page = await client.get_resource("page", "321")

    assert post == {"kind": "post", "id": 123}
    assert page == {"kind": "page", "id": 321}

    with pytest.raises(ValueError):
        await client.get_resource("unknown", "1")


@pytest.mark.anyio
async def test_get_resource_delegates_to_product(monkeypatch):
    client = WordPressClient(base_url="https://example.com", username="user", app_password="pass")

    async def fake_get_product(product_id: int):
        return {"kind": "product", "id": product_id}

    monkeypatch.setattr(client, "get_product", fake_get_product)
    product = await client.get_resource("product", "456")
    assert product == {"kind": "product", "id": 456}


@pytest.mark.anyio
async def test_get_resource_delegates_to_product_category(monkeypatch):
    client = WordPressClient(base_url="https://example.com", username="user", app_password="pass")

    async def fake_get_product_category(term_id: int):
        return {"kind": "product_cat", "id": term_id}

    monkeypatch.setattr(client, "get_product_category", fake_get_product_category)
    category = await client.get_resource("product_cat", "789")
    assert category == {"kind": "product_cat", "id": 789}


@pytest.mark.anyio
async def test_update_product_maps_generic_fields_to_woocommerce_payload(monkeypatch):
    client = WordPressClient(base_url="https://example.com", username="user", app_password="pass")
    captured: dict[str, object] = {}

    async def fake_wc_put(path: str, payload: dict[str, object]):
        captured["path"] = path
        captured["payload"] = payload
        return {
            "id": 88,
            "slug": "updated-product",
            "name": payload.get("name"),
            "description": payload.get("description"),
            "short_description": payload.get("short_description"),
            "permalink": "https://example.com/product/updated-product",
            "date_modified_gmt": "2026-02-01T10:20:30Z",
        }

    monkeypatch.setattr(client, "_wc_put", fake_wc_put)
    updated = await client.update_product(
        88,
        {"title": "Updated Product", "content": "<p>Body</p>", "excerpt": "Short body"},
    )

    assert captured["path"] == "/products/88"
    assert captured["payload"] == {
        "name": "Updated Product",
        "description": "<p>Body</p>",
        "short_description": "Short body",
    }
    assert updated["title"]["rendered"] == "Updated Product"
    assert updated["content"]["rendered"] == "<p>Body</p>"
    assert updated["excerpt"]["rendered"] == "Short body"


@pytest.mark.anyio
async def test_client_reuses_async_client_and_closes_cleanly():
    client = WordPressClient(base_url="https://example.com", username="user", app_password="pass")

    first = client._get_client()
    second = client._get_client()

    assert first is second
    await client.aclose()
    assert client._client is None
