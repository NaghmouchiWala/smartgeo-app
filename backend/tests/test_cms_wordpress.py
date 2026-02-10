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
