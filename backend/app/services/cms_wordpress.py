from __future__ import annotations

from typing import Any
from urllib.parse import urlparse, unquote

import httpx

from app.services.utils import parse_datetime_optional


TIMEOUT_SECONDS = 20.0
MAX_PER_PAGE = 100


def is_wordpress_com_host(base_url: str) -> bool:
    host = (httpx.URL(base_url).host or "").lower()
    return host.endswith("wordpress.com")


class WordPressClient:
    def __init__(self, *, base_url: str, username: str, app_password: str):
        self.base_url = base_url.rstrip("/")
        self.wp_api_url = f"{self.base_url}/wp-json/wp/v2"
        self.wc_api_url = f"{self.base_url}/wp-json/wc/v3"
        self.auth = (username, app_password)
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> WordPressClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> tuple[dict | list, httpx.Response]:
        client = self._get_client()
        response = await client.get(f"{self.wp_api_url}{path}", params=params, auth=self.auth)
        response.raise_for_status()
        return response.json(), response

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        client = self._get_client()
        response = await client.post(f"{self.wp_api_url}{path}", json=payload, auth=self.auth)
        response.raise_for_status()
        parsed = response.json()
        return parsed if isinstance(parsed, dict) else {}

    async def _wc_get(self, path: str, params: dict[str, Any] | None = None) -> tuple[dict | list, httpx.Response]:
        client = self._get_client()
        response = await client.get(f"{self.wc_api_url}{path}", params=params, auth=self.auth)
        response.raise_for_status()
        return response.json(), response

    async def _wc_put(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        client = self._get_client()
        response = await client.put(f"{self.wc_api_url}{path}", json=payload, auth=self.auth)
        response.raise_for_status()
        parsed = response.json()
        return parsed if isinstance(parsed, dict) else {}

    async def test_connection(self) -> dict[str, Any]:
        payload, _ = await self._get("/users/me")
        capabilities = ["posts", "pages"]

        if self.base_url.startswith("https://"):
            try:
                await self._wc_get("/products", {"page": 1, "per_page": 1, "_fields": "id"})
                capabilities.append("products")
            except httpx.HTTPError:
                pass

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

    async def list_products(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        payload, response = await self._wc_get("/products", {"status": "publish", "page": page, "per_page": per_page})
        total_pages = int(response.headers.get("X-WP-TotalPages", "1") or 1)
        return [item for item in payload if isinstance(item, dict)], total_pages

    async def get_post(self, post_id: int) -> dict[str, Any]:
        payload, _ = await self._get(f"/posts/{post_id}")
        return payload if isinstance(payload, dict) else {}

    async def get_page(self, page_id: int) -> dict[str, Any]:
        payload, _ = await self._get(f"/pages/{page_id}")
        return payload if isinstance(payload, dict) else {}

    async def get_product(self, product_id: int) -> dict[str, Any]:
        payload, _ = await self._wc_get(f"/products/{product_id}")
        if not isinstance(payload, dict):
            return {}
        return self._normalize_product_resource(payload)

    async def get_media(self, media_id: int) -> dict[str, Any]:
        payload, _ = await self._get(f"/media/{media_id}")
        return payload if isinstance(payload, dict) else {}

    async def find_media_by_source_url(self, source_url: str) -> dict[str, Any] | None:
        parsed = urlparse(source_url or "")
        filename = unquote(parsed.path.rsplit("/", 1)[-1]) if parsed.path else ""
        if not filename:
            return None

        payload, _ = await self._get(
            "/media",
            {"search": filename, "per_page": 20},
        )
        if not isinstance(payload, list):
            return None

        source_url_normalized = str(source_url or "").rstrip("/")
        for item in payload:
            if not isinstance(item, dict):
                continue
            candidate = str(item.get("source_url") or "").rstrip("/")
            if candidate == source_url_normalized:
                return item
        return None

    async def update_media_alt_text(self, media_id: int, alt_text: str) -> dict[str, Any]:
        return await self._post(f"/media/{media_id}", {"alt_text": alt_text})

    async def get_resource(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        numeric_id = int(resource_id)
        if resource_type == "post":
            return await self.get_post(numeric_id)
        if resource_type == "page":
            return await self.get_page(numeric_id)
        if resource_type == "product":
            return await self.get_product(numeric_id)
        raise ValueError(f"Unsupported WordPress resource type: {resource_type}")

    async def update_post(self, post_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post(f"/posts/{post_id}", payload)

    async def update_page(self, page_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post(f"/pages/{page_id}", payload)

    async def update_product(self, product_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        wc_payload: dict[str, Any] = {}
        if "title" in payload:
            wc_payload["name"] = payload["title"]
        if "content" in payload:
            wc_payload["description"] = payload["content"]
        if "excerpt" in payload:
            wc_payload["short_description"] = payload["excerpt"]
        if not wc_payload:
            raise ValueError("Unsupported WooCommerce product payload fields")
        parsed = await self._wc_put(f"/products/{product_id}", wc_payload)
        return self._normalize_product_resource(parsed)

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        numeric_id = int(resource_id)
        if resource_type == "post":
            return await self.update_post(numeric_id, payload)
        if resource_type == "page":
            return await self.update_page(numeric_id, payload)
        if resource_type == "product":
            return await self.update_product(numeric_id, payload)
        raise ValueError(f"Unsupported WordPress resource type: {resource_type}")

    @staticmethod
    def extract_mapping_fields(resource: dict[str, Any], resource_type: str) -> dict[str, Any]:
        if resource_type == "product":
            title_text = str(resource.get("name") or resource.get("title") or "")
            modified = parse_datetime_optional(resource.get("date_modified_gmt") or resource.get("date_modified"))
            return {
                "cms_type": "wordpress",
                "cms_resource_type": resource_type,
                "cms_resource_id": str(resource.get("id") or ""),
                "cms_resource_slug": str(resource.get("slug") or ""),
                "cms_title": title_text,
                "cms_updated_at": modified,
                "url": str(resource.get("permalink") or resource.get("link") or ""),
            }

        title = resource.get("title")
        if isinstance(title, dict):
            title_text = str(title.get("rendered") or "")
        else:
            title_text = str(title or "")
        modified = parse_datetime_optional(resource.get("modified_gmt") or resource.get("modified"))
        return {
            "cms_type": "wordpress",
            "cms_resource_type": resource_type,
            "cms_resource_id": str(resource.get("id") or ""),
            "cms_resource_slug": str(resource.get("slug") or ""),
            "cms_title": title_text,
            "cms_updated_at": modified,
            "url": str(resource.get("link") or ""),
        }

    @staticmethod
    def _normalize_product_resource(resource: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": resource.get("id"),
            "slug": resource.get("slug") or "",
            "link": resource.get("permalink") or "",
            "name": str(resource.get("name") or ""),
            "description": str(resource.get("description") or ""),
            "short_description": str(resource.get("short_description") or ""),
            "title": {"rendered": str(resource.get("name") or "")},
            "content": {"rendered": str(resource.get("description") or "")},
            "excerpt": {"rendered": str(resource.get("short_description") or "")},
            "modified_gmt": resource.get("date_modified_gmt") or resource.get("date_modified"),
        }


class WordPressComClient:
    def __init__(self, *, base_url: str, username: str, app_password: str):
        self.base_url = base_url.rstrip("/")
        self.site = httpx.URL(self.base_url).host or self.base_url
        self.api_url = f"https://public-api.wordpress.com/rest/v1.1/sites/{self.site}"
        self.auth = (username, app_password)
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> WordPressComClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict:
        client = self._get_client()
        response = await client.get(f"{self.api_url}{path}", params=params, auth=self.auth)
        response.raise_for_status()
        payload = response.json()
        return payload if isinstance(payload, dict) else {}

    async def _post(self, path: str, payload: dict[str, Any]) -> dict:
        client = self._get_client()
        response = await client.post(f"{self.api_url}{path}", json=payload, auth=self.auth)
        response.raise_for_status()
        parsed = response.json()
        return parsed if isinstance(parsed, dict) else {}

    async def test_connection(self) -> dict[str, Any]:
        payload = await self._get("/")
        return {
            "connected": True,
            "user": str(payload.get("name") or payload.get("slug") or self.site),
            "capabilities": ["posts", "pages"],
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
        modified = parse_datetime_optional(resource.get("modified") or resource.get("date"))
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
