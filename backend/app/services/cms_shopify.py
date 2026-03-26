from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.services.utils import parse_datetime_optional


TIMEOUT_SECONDS = 20.0
MAX_PER_PAGE = 100
API_VERSION = "2025-01"
MAX_RETRIES = 3
RETRYABLE_STATUS_CODES = {429}


class ShopifyClient:
    def __init__(self, *, base_url: str, access_token: str):
        parsed = httpx.URL(base_url if "://" in base_url else f"https://{base_url}")
        self.base_url = f"{parsed.scheme}://{parsed.host}".rstrip("/")
        self.shop_domain = parsed.host or ""
        self.api_url = f"https://{self.shop_domain}/admin/api/{API_VERSION}"
        self.headers = {
            "X-Shopify-Access-Token": access_token,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> ShopifyClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], httpx.Response]:
        client = self._get_client()
        for attempt in range(MAX_RETRIES + 1):
            response = await client.request(
                method,
                f"{self.api_url}{path}",
                params=params,
                json=payload,
                headers=self.headers,
            )
            if response.status_code in RETRYABLE_STATUS_CODES and attempt < MAX_RETRIES:
                await asyncio.sleep(self._retry_delay(response, attempt))
                continue

            response.raise_for_status()
            parsed = response.json()
            return parsed if isinstance(parsed, dict) else {}, response

        raise RuntimeError("Shopify request retry loop exited unexpectedly")

    async def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], httpx.Response]:
        return await self._request("GET", path, params=params)

    async def _put(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        parsed, _ = await self._request("PUT", path, payload=payload)
        return parsed

    async def test_connection(self) -> dict[str, Any]:
        payload, _ = await self._get("/shop.json")
        shop = payload.get("shop") or {}
        return {
            "connected": True,
            "user": str(shop.get("name") or self.shop_domain),
            "capabilities": ["read_products", "read_pages", "write_products", "write_pages"],
        }

    async def list_products(
        self,
        *,
        limit: int = MAX_PER_PAGE,
        page_info: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        params: dict[str, Any] = {"limit": limit}
        if page_info:
            params["page_info"] = page_info
        payload, response = await self._get("/products.json", params=params)
        products = payload.get("products") or []
        return [item for item in products if isinstance(item, dict)], self._extract_next_page(response)

    async def list_pages(
        self,
        *,
        limit: int = MAX_PER_PAGE,
        page_info: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        params: dict[str, Any] = {"limit": limit}
        if page_info:
            params["page_info"] = page_info
        payload, response = await self._get("/pages.json", params=params)
        pages = payload.get("pages") or []
        return [item for item in pages if isinstance(item, dict)], self._extract_next_page(response)

    async def get_resource(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        if resource_type == "product":
            payload, _ = await self._get(f"/products/{int(resource_id)}.json")
            return self._normalize_resource(payload.get("product") or {}, resource_type)
        if resource_type == "page":
            payload, _ = await self._get(f"/pages/{int(resource_id)}.json")
            return self._normalize_resource(payload.get("page") or {}, resource_type)
        raise ValueError(f"Unsupported Shopify resource type: {resource_type}")

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        resource_name = self._resource_name(resource_type)
        update_payload = {resource_name: {"id": int(resource_id)}}

        if "title" in payload:
            update_payload[resource_name]["title"] = payload["title"]
        if "content" in payload:
            update_payload[resource_name]["body_html"] = payload["content"]
        if "excerpt" in payload:
            update_payload[resource_name]["metafields_global_description_tag"] = payload["excerpt"]

        meta_payload = payload.get("meta")
        if isinstance(meta_payload, dict):
            description = meta_payload.get("_yoast_wpseo_metadesc") or meta_payload.get("rank_math_description")
            if description is not None:
                update_payload[resource_name]["metafields_global_description_tag"] = description

        response = await self._put(f"/{resource_name}s/{int(resource_id)}.json", update_payload)
        return self._normalize_resource(response.get(resource_name) or {}, resource_type)

    def extract_mapping_fields(self, resource: dict[str, Any], resource_type: str) -> dict[str, Any]:
        handle = str(resource.get("handle") or "")
        resource_url = ""
        if resource_type == "product":
            resource_url = f"{self.base_url}/products/{handle}"
        elif resource_type == "page":
            resource_url = f"{self.base_url}/pages/{handle}"

        return {
            "cms_type": "shopify",
            "cms_resource_type": resource_type,
            "cms_resource_id": str(resource.get("id") or ""),
            "cms_resource_slug": handle,
            "cms_title": str(resource.get("title") or ""),
            "cms_updated_at": parse_datetime_optional(resource.get("updated_at")),
            "url": resource_url,
        }

    @staticmethod
    def _extract_next_page(response: httpx.Response) -> str | None:
        link = response.headers.get("Link") or response.headers.get("link") or ""
        if 'rel="next"' not in link:
            return None
        marker = "page_info="
        if marker not in link:
            return None
        tail = link.split(marker, 1)[1]
        return tail.split("&", 1)[0].split(">", 1)[0]

    @staticmethod
    def _resource_name(resource_type: str) -> str:
        if resource_type in {"product", "page"}:
            return resource_type
        raise ValueError(f"Unsupported Shopify resource type: {resource_type}")

    @staticmethod
    def _retry_delay(response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return max(float(retry_after), 0.0)
            except ValueError:
                pass
        return float(2 ** (attempt + 1))

    @staticmethod
    def _normalize_resource(resource: dict[str, Any], resource_type: str) -> dict[str, Any]:
        seo_description = str(resource.get("metafields_global_description_tag") or "")
        normalized = {
            "id": resource.get("id"),
            "resource_type": resource_type,
            "title": str(resource.get("title") or ""),
            "content": str(resource.get("body_html") or ""),
            "excerpt": seo_description,
            "meta": {"_yoast_wpseo_metadesc": seo_description} if seo_description else {},
            "modified_gmt": resource.get("updated_at"),
            "updated_at": resource.get("updated_at"),
            "handle": resource.get("handle"),
        }
        return normalized
