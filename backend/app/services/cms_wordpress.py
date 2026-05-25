from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse, unquote

import httpx

from app.services.cms_companion import WORDPRESS_COMPANION_NAMESPACE, build_wordpress_companion_state
from app.services.utils import parse_datetime_optional


TIMEOUT_SECONDS = 20.0
MAX_PER_PAGE = 100
SEO_PROVIDER_UNKNOWN = "unknown"
SEO_PROVIDER_NATIVE = "native"
SEO_PROVIDER_YOAST = "yoast"
SEO_PROVIDER_RANKMATH = "rankmath"
SEO_PROVIDER_SEOPRESS = "seopress"
SEO_PROVIDER_AIOSEO = "aioseo"

_SEO_PROVIDER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        SEO_PROVIDER_YOAST,
        re.compile(r"optimized with the Yoast SEO plugin", re.IGNORECASE),
    ),
    (
        SEO_PROVIDER_RANKMATH,
        re.compile(r"rank\s*math", re.IGNORECASE),
    ),
    (
        SEO_PROVIDER_SEOPRESS,
        re.compile(r"seopress", re.IGNORECASE),
    ),
    (
        SEO_PROVIDER_AIOSEO,
        re.compile(r"all in one seo|aioseo", re.IGNORECASE),
    ),
]


def is_wordpress_com_host(base_url: str) -> bool:
    host = (httpx.URL(base_url).host or "").lower()
    return host.endswith("wordpress.com")


class WordPressClient:
    def __init__(self, *, base_url: str, username: str, app_password: str):
        self.base_url = base_url.rstrip("/")
        self.wp_api_url = f"{self.base_url}/wp-json/wp/v2"
        self.wc_api_url = f"{self.base_url}/wp-json/wc/v3"
        self.companion_api_url = f"{self.base_url}/wp-json/{WORDPRESS_COMPANION_NAMESPACE}"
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

    async def _companion_request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        client = self._get_client()
        response = await client.request(
            method,
            f"{self.companion_api_url}{path}",
            json=payload,
            auth=self.auth,
        )
        response.raise_for_status()
        parsed = response.json()
        return parsed if isinstance(parsed, dict) else {}

    async def _public_get(self, url: str) -> httpx.Response:
        client = self._get_client()
        response = await client.get(url)
        response.raise_for_status()
        return response

    async def get_companion_health(self) -> dict[str, Any] | None:
        try:
            return await self._companion_request("GET", "/health")
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise

    async def get_companion_status(self) -> dict[str, Any]:
        try:
            health = await self.get_companion_health()
            return build_wordpress_companion_state(health)
        except httpx.HTTPStatusError as exc:
            return build_wordpress_companion_state(
                None,
                error=f"Companion health check failed with HTTP {exc.response.status_code}",
            )
        except httpx.HTTPError as exc:
            return build_wordpress_companion_state(
                None,
                error=f"Companion health check failed: {type(exc).__name__}",
            )

    async def get_companion_seo(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        return await self._companion_request(
            "GET",
            f"/resources/{resource_type}/{self._parse_resource_id(resource_id)}/seo",
        )

    async def update_companion_seo(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._companion_request(
            "POST",
            f"/resources/{resource_type}/{self._parse_resource_id(resource_id)}/seo",
            payload=payload,
        )

    async def detect_seo_provider(self) -> dict[str, Any]:
        details: dict[str, Any] = {"source": "homepage_html"}
        try:
            response = await self._public_get(self.base_url)
            html = response.text or ""
        except httpx.HTTPError as exc:
            return {
                "seo_provider": SEO_PROVIDER_UNKNOWN,
                "seo_provider_details": {
                    **details,
                    "error": type(exc).__name__,
                },
            }

        for provider, pattern in _SEO_PROVIDER_PATTERNS:
            if pattern.search(html):
                return {
                    "seo_provider": provider,
                    "seo_provider_details": {
                        **details,
                        "matched_via": provider,
                    },
                }

        return {
            "seo_provider": SEO_PROVIDER_UNKNOWN,
            "seo_provider_details": details,
        }

    @staticmethod
    def resolve_title_target(
        resource_type: str,
        *,
        seo_provider: str | None = None,
        companion_seo_enabled: bool = False,
    ) -> dict[str, Any]:
        resource_kind = str(resource_type or "").strip().lower()
        provider = str(seo_provider or SEO_PROVIDER_UNKNOWN).strip().lower() or SEO_PROVIDER_UNKNOWN
        if resource_kind == "product":
            return {
                "target": "product_name",
                "safe": False,
                "provider": SEO_PROVIDER_NATIVE,
                "warning": "Publishing this title directly would change the visible WooCommerce product name, not only the SEO title.",
                "applies_to_visible_content": True,
            }

        return {
            "target": "wp_title",
            "safe": True,
            "provider": SEO_PROVIDER_NATIVE,
            "applies_to_visible_content": False,
        }

    @staticmethod
    def resolve_meta_description_target(
        resource_type: str,
        *,
        seo_provider: str | None = None,
        companion_seo_enabled: bool = False,
    ) -> dict[str, Any]:
        resource_kind = str(resource_type or "").strip().lower()
        provider = str(seo_provider or SEO_PROVIDER_UNKNOWN).strip().lower() or SEO_PROVIDER_UNKNOWN
        if companion_seo_enabled and provider in {SEO_PROVIDER_YOAST, SEO_PROVIDER_RANKMATH}:
            return {
                "target": "companion_seo_meta_description",
                "safe": True,
                "provider": provider,
                "applies_to_visible_content": False,
            }

        if resource_kind == "product":
            return {
                "target": "manual_only",
                "safe": False,
                "provider": provider,
                "warning": "Publishing this meta description directly is blocked because WooCommerce products would otherwise fall back to visible short description fields.",
                "applies_to_visible_content": False,
            }

        return {
            "target": "wp_meta_description_chain",
            "safe": True,
            "provider": provider if provider != SEO_PROVIDER_UNKNOWN else SEO_PROVIDER_NATIVE,
            "applies_to_visible_content": False,
        }

    @staticmethod
    def _parse_resource_id(resource_id: str) -> int:
        try:
            return int(str(resource_id).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid WordPress resource id: {resource_id!r}") from exc

    @staticmethod
    def _normalize_companion_source(value: Any) -> dict[str, Any] | str | None:
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            try:
                decoded = json.loads(text)
            except json.JSONDecodeError:
                return text
            return decoded if isinstance(decoded, dict) else text
        return None

    async def get_companion_faq(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        try:
            payload = await self._companion_request(
                "GET",
                f"/resources/{resource_type}/{self._parse_resource_id(resource_id)}/faq",
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return {"enabled": False, "faq_candidates": [], "jsonld": None, "updated_at": None}
            raise
        return {
            "enabled": bool(payload.get("enabled")),
            "faq_candidates": list(payload.get("faq_candidates") or []),
            "jsonld": payload.get("jsonld"),
            "summary": str(payload.get("summary") or ""),
            "updated_at": payload.get("updated_at"),
            "source": self._normalize_companion_source(payload.get("source")),
        }

    async def upsert_companion_faq(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._companion_request(
            "POST",
            f"/resources/{resource_type}/{self._parse_resource_id(resource_id)}/faq",
            payload=payload,
        )

    async def delete_companion_faq(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        return await self._companion_request(
            "DELETE",
            f"/resources/{resource_type}/{self._parse_resource_id(resource_id)}/faq",
        )

    async def test_connection(self) -> dict[str, Any]:
        payload, _ = await self._get("/users/me")
        capabilities = ["posts", "pages"]

        if self.base_url.startswith("https://"):
            try:
                await self._wc_get("/products", {"page": 1, "per_page": 1, "_fields": "id"})
                capabilities.append("products")
            except httpx.HTTPError:
                pass
            try:
                categories, _ = await self.list_product_categories(page=1, per_page=1)
                if any(str(item.get("link") or item.get("permalink") or "").strip() for item in categories):
                    capabilities.append("product_categories")
            except httpx.HTTPError:
                pass

        provider_info = await self.detect_seo_provider()
        companion_state = await self.get_companion_status()

        connection = {
            "connected": True,
            "user": payload.get("name") or payload.get("slug") or "",
            "capabilities": capabilities,
        }
        connection.update(provider_info)
        connection.update(companion_state)
        companion_provider = str(companion_state.get("seo_provider") or "").strip().lower()
        if companion_provider and companion_provider != SEO_PROVIDER_UNKNOWN:
            connection["seo_provider"] = companion_provider
            connection["seo_provider_details"] = dict(companion_state.get("seo_provider_details") or {})
        elif not connection.get("seo_provider"):
            connection["seo_provider"] = provider_info.get("seo_provider")
            connection["seo_provider_details"] = dict(provider_info.get("seo_provider_details") or {})
        return connection

    async def list_posts(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        payload, response = await self._get(
            "/posts",
            {
                "status": "publish",
                "page": page,
                "per_page": per_page,
                "_fields": "id,slug,modified,modified_gmt,link,title,excerpt",
            },
        )
        total_pages = int(response.headers.get("X-WP-TotalPages", "1") or 1)
        return [item for item in payload if isinstance(item, dict)], total_pages

    async def list_pages(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        payload, response = await self._get(
            "/pages",
            {
                "status": "publish",
                "page": page,
                "per_page": per_page,
                "_fields": "id,slug,modified,modified_gmt,link,title,excerpt",
            },
        )
        total_pages = int(response.headers.get("X-WP-TotalPages", "1") or 1)
        return [item for item in payload if isinstance(item, dict)], total_pages

    async def list_products(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        payload, response = await self._wc_get(
            "/products",
            {
                "status": "publish",
                "page": page,
                "per_page": per_page,
                "_fields": (
                    "id,slug,date_modified,date_modified_gmt,permalink,name,"
                    "price,regular_price,sale_price,stock_status,images"
                ),
            },
        )
        total_pages = int(response.headers.get("X-WP-TotalPages", "1") or 1)
        return [item for item in payload if isinstance(item, dict)], total_pages

    async def list_product_categories(
        self,
        *,
        page: int = 1,
        per_page: int = MAX_PER_PAGE,
    ) -> tuple[list[dict[str, Any]], int]:
        try:
            payload = await self._companion_request(
                "GET",
                "/taxonomies/product_cat/terms",
                payload=None,
            )
            items = list(payload.get("items") or []) if isinstance(payload, dict) else []
            if page == 1:
                return [item for item in items if isinstance(item, dict)], 1
            return [], 1
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise

        payload, response = await self._wc_get(
            "/products/categories",
            {
                "page": page,
                "per_page": per_page,
                "_fields": "id,slug,name,permalink,link,description",
            },
        )
        total_pages = int(response.headers.get("X-WP-TotalPages", "1") or 1)
        return [item for item in payload if isinstance(item, dict)], total_pages

    async def get_store_currency(self) -> str | None:
        payload, _ = await self._wc_get("/data/currencies/current")
        if not isinstance(payload, dict):
            return None
        code = str(payload.get("code") or payload.get("currency") or "").strip().upper()
        return code or None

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

    async def get_product_category(self, term_id: int) -> dict[str, Any]:
        payload, _ = await self._wc_get(f"/products/categories/{term_id}")
        if not isinstance(payload, dict):
            return {}
        return {
            "id": payload.get("id"),
            "slug": payload.get("slug") or "",
            "name": str(payload.get("name") or ""),
            "title": {"rendered": str(payload.get("name") or "")},
            "content": {"rendered": str(payload.get("description") or "")},
            "excerpt": {"rendered": str(payload.get("description") or "")},
            "link": str(payload.get("permalink") or payload.get("link") or ""),
        }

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
        numeric_id = self._parse_resource_id(resource_id)
        if resource_type == "post":
            return await self.get_post(numeric_id)
        if resource_type == "page":
            return await self.get_page(numeric_id)
        if resource_type == "product":
            return await self.get_product(numeric_id)
        if resource_type == "product_cat":
            return await self.get_product_category(numeric_id)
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
        # Guard: reject meta payloads on products instead of silently failing.
        # Without Yoast/RankMath exposing meta fields in the WC REST API,
        # meta updates would fall through to the excerpt fallback, overwriting
        # the visible short_description field on the product page.
        if "meta" in payload:
            raise ValueError(
                "WooCommerce product meta update requires Yoast or Rank Math "
                "with REST API meta fields exposed. "
                "Cannot update meta_description without a supported SEO plugin."
            )
        if not wc_payload:
            raise ValueError("Unsupported WooCommerce product payload fields")
        parsed = await self._wc_put(f"/products/{product_id}", wc_payload)
        return self._normalize_product_resource(parsed)

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        numeric_id = self._parse_resource_id(resource_id)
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
            offer = _extract_woocommerce_offer(resource)
            return {
                "cms_type": "wordpress",
                "cms_resource_type": resource_type,
                "cms_resource_id": str(resource.get("id") or ""),
                "cms_resource_slug": str(resource.get("slug") or ""),
                "cms_title": title_text,
                "cms_updated_at": modified,
                "url": str(resource.get("permalink") or resource.get("link") or ""),
                "cms_offer": offer,
                "cms_media": _extract_woocommerce_media(resource),
                "cms_excerpt": str(resource.get("short_description") or ""),
            }

        if resource_type == "product_cat":
            modified = parse_datetime_optional(resource.get("date_modified_gmt") or resource.get("date_modified"))
            return {
                "cms_type": "wordpress",
                "cms_resource_type": resource_type,
                "cms_resource_id": str(resource.get("id") or ""),
                "cms_resource_slug": str(resource.get("slug") or ""),
                "cms_title": str(resource.get("name") or resource.get("title") or ""),
                "cms_updated_at": modified,
                "url": str(resource.get("permalink") or resource.get("link") or ""),
                "cms_excerpt": str(resource.get("description") or ""),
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
            "cms_excerpt": _rendered_text(resource.get("excerpt")),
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
            "price": str(resource.get("price") or ""),
            "regular_price": str(resource.get("regular_price") or ""),
            "sale_price": str(resource.get("sale_price") or ""),
            "currency": str(resource.get("currency") or resource.get("price_currency") or ""),
            "stock_status": str(resource.get("stock_status") or ""),
            "images": [item for item in resource.get("images") or [] if isinstance(item, dict)],
            "title": {"rendered": str(resource.get("name") or "")},
            "content": {"rendered": str(resource.get("description") or "")},
            "excerpt": {"rendered": str(resource.get("short_description") or "")},
            "modified_gmt": resource.get("date_modified_gmt") or resource.get("date_modified"),
            # Preserve SEO plugin meta fields (Yoast, Rank Math) so that
            # _extract_current_field_value() and CMS preview can read them.
            "meta": resource.get("meta") or {},
        }


def _extract_woocommerce_media(resource: dict[str, Any]) -> list[dict[str, Any]]:
    media_items: list[dict[str, Any]] = []
    for item in resource.get("images") or []:
        if not isinstance(item, dict):
            continue
        source_url = str(item.get("src") or item.get("source_url") or "").strip()
        media_id = str(item.get("id") or "").strip()
        if not source_url and not media_id:
            continue
        media_items.append(
            {
                "media_id": media_id,
                "source_url": source_url,
                "alt_text": str(item.get("alt") or item.get("alt_text") or "").strip(),
                "name": str(item.get("name") or item.get("title") or "").strip(),
            }
        )
    return media_items


def _rendered_text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("rendered") or value.get("raw") or "")
    return str(value or "")


def _extract_woocommerce_offer(resource: dict[str, Any]) -> dict[str, Any]:
    price = str(resource.get("price") or "").strip()
    regular_price = str(resource.get("regular_price") or "").strip()
    sale_price = str(resource.get("sale_price") or "").strip()
    currency = str(resource.get("currency") or resource.get("price_currency") or "").strip().upper()
    stock_status = str(resource.get("stock_status") or "").strip().lower()
    availability_map = {
        "instock": "InStock",
        "outofstock": "OutOfStock",
        "onbackorder": "BackOrder",
        "backorder": "BackOrder",
        "preorder": "PreOrder",
    }
    offer: dict[str, Any] = {"source": "woocommerce_rest_readonly"}
    if price:
        offer["price"] = price
    if regular_price:
        offer["regular_price"] = regular_price
    if sale_price:
        offer["sale_price"] = sale_price
    if currency:
        offer["currency"] = currency
    if stock_status:
        offer["stock_status"] = stock_status
        offer["availability"] = availability_map.get(stock_status, stock_status)
    return {key: value for key, value in offer.items() if value not in (None, "")}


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
