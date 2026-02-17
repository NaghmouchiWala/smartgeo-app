from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx


TIMEOUT_SECONDS = 20.0
MAX_PER_PAGE = 100


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def is_wordpress_com_host(base_url: str) -> bool:
    host = (httpx.URL(base_url).host or "").lower()
    return host.endswith("wordpress.com")


class WordPressClient:
    def __init__(self, *, base_url: str, username: str, app_password: str):
        self.base_url = base_url.rstrip("/")
        self.api_url = f"{self.base_url}/wp-json/wp/v2"
        self.auth = (username, app_password)

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> tuple[dict | list, httpx.Response]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.get(f"{self.api_url}{path}", params=params, auth=self.auth)
            response.raise_for_status()
            return response.json(), response

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.post(f"{self.api_url}{path}", json=payload, auth=self.auth)
            response.raise_for_status()
            parsed = response.json()
            return parsed if isinstance(parsed, dict) else {}

    async def test_connection(self) -> dict[str, Any]:
        payload, _ = await self._get("/users/me")
        capabilities = list((payload.get("capabilities") or {}).keys())
        return {
            "connected": True,
            "user": payload.get("name") or payload.get("slug") or "",
            "capabilities": capabilities,
        }

    async def list_posts(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        payload, response = await self._get("/posts", {"status": "publish", "page": page, "per_page": per_page})
        total_pages = int(response.headers.get("X-WP-TotalPages", "1") or 1)
        return [item for item in payload if isinstance(item, dict)], total_pages

    async def list_pages(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        payload, response = await self._get("/pages", {"status": "publish", "page": page, "per_page": per_page})
        total_pages = int(response.headers.get("X-WP-TotalPages", "1") or 1)
        return [item for item in payload if isinstance(item, dict)], total_pages

    async def get_post(self, post_id: int) -> dict[str, Any]:
        payload, _ = await self._get(f"/posts/{post_id}")
        return payload if isinstance(payload, dict) else {}

    async def get_page(self, page_id: int) -> dict[str, Any]:
        payload, _ = await self._get(f"/pages/{page_id}")
        return payload if isinstance(payload, dict) else {}

    async def get_resource(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        numeric_id = int(resource_id)
        if resource_type == "post":
            return await self.get_post(numeric_id)
        if resource_type == "page":
            return await self.get_page(numeric_id)
        raise ValueError(f"Unsupported WordPress resource type: {resource_type}")

    async def update_post(self, post_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post(f"/posts/{post_id}", payload)

    async def update_page(self, page_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post(f"/pages/{page_id}", payload)

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        numeric_id = int(resource_id)
        if resource_type == "post":
            return await self.update_post(numeric_id, payload)
        if resource_type == "page":
            return await self.update_page(numeric_id, payload)
        raise ValueError(f"Unsupported WordPress resource type: {resource_type}")

    @staticmethod
    def extract_mapping_fields(resource: dict[str, Any], resource_type: str) -> dict[str, Any]:
        title = resource.get("title")
        if isinstance(title, dict):
            title_text = str(title.get("rendered") or "")
        else:
            title_text = str(title or "")
        modified = _parse_datetime(resource.get("modified_gmt") or resource.get("modified"))
        return {
            "cms_type": "wordpress",
            "cms_resource_type": resource_type,
            "cms_resource_id": str(resource.get("id") or ""),
            "cms_resource_slug": str(resource.get("slug") or ""),
            "cms_title": title_text,
            "cms_updated_at": modified,
            "url": str(resource.get("link") or ""),
        }


class WordPressComClient:
    def __init__(self, *, base_url: str, username: str, app_password: str):
        self.base_url = base_url.rstrip("/")
        self.site = httpx.URL(self.base_url).host or self.base_url
        self.api_url = f"https://public-api.wordpress.com/rest/v1.1/sites/{self.site}"
        self.auth = (username, app_password)

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.get(f"{self.api_url}{path}", params=params, auth=self.auth)
            response.raise_for_status()
            payload = response.json()
            return payload if isinstance(payload, dict) else {}

    async def _post(self, path: str, payload: dict[str, Any]) -> dict:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.post(f"{self.api_url}{path}", json=payload, auth=self.auth)
            response.raise_for_status()
            parsed = response.json()
            return parsed if isinstance(parsed, dict) else {}

    async def test_connection(self) -> dict[str, Any]:
        payload = await self._get("/")
        return {
            "connected": True,
            "user": str(payload.get("name") or payload.get("slug") or self.site),
            "capabilities": ["read_public_content", "wpcom_rest_v1"],
        }

    async def _list_by_type(self, *, resource_type: str, page: int, per_page: int) -> tuple[list[dict[str, Any]], int]:
        offset = max(0, (page - 1) * per_page)
        payload = await self._get("/posts/", {"type": resource_type, "number": per_page, "offset": offset})
        posts = payload.get("posts") or []
        found = int(payload.get("found") or 0)
        total_pages = max(1, (found + per_page - 1) // per_page)
        return [item for item in posts if isinstance(item, dict)], total_pages

    async def list_posts(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        return await self._list_by_type(resource_type="post", page=page, per_page=per_page)

    async def list_pages(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        return await self._list_by_type(resource_type="page", page=page, per_page=per_page)

    async def get_post(self, post_id: int) -> dict[str, Any]:
        return await self._get(f"/posts/{post_id}")

    async def get_page(self, page_id: int) -> dict[str, Any]:
        return await self._get(f"/posts/{page_id}")

    async def get_resource(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        numeric_id = int(resource_id)
        if resource_type in {"post", "product"}:
            return await self.get_post(numeric_id)
        if resource_type == "page":
            return await self.get_page(numeric_id)
        raise ValueError(f"Unsupported WordPress.com resource type: {resource_type}")

    async def update_post(self, post_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post(f"/posts/{post_id}", payload)

    async def update_page(self, page_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post(f"/posts/{page_id}", payload)

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        numeric_id = int(resource_id)
        if resource_type in {"post", "product"}:
            return await self.update_post(numeric_id, payload)
        if resource_type == "page":
            return await self.update_page(numeric_id, payload)
        raise ValueError(f"Unsupported WordPress.com resource type: {resource_type}")

    @staticmethod
    def extract_mapping_fields(resource: dict[str, Any], resource_type: str) -> dict[str, Any]:
        title = resource.get("title")
        if isinstance(title, dict):
            title_text = str(title.get("rendered") or "")
        else:
            title_text = str(title or "")
        modified = _parse_datetime(resource.get("modified") or resource.get("date"))
        resource_id = resource.get("id") or resource.get("ID")
        return {
            "cms_type": "wordpress",
            "cms_resource_type": resource_type,
            "cms_resource_id": str(resource_id or ""),
            "cms_resource_slug": str(resource.get("slug") or ""),
            "cms_title": title_text,
            "cms_updated_at": modified,
            "url": str(resource.get("link") or resource.get("URL") or ""),
        }
