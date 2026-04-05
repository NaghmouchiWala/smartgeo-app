from __future__ import annotations

from datetime import datetime
from math import ceil
from typing import Any

from pymongo.database import Database

from app.services.cms_companion import (
    WORDPRESS_COMPANION_ALL_CAPABILITIES,
    WORDPRESS_COMPANION_VERSION,
    build_wordpress_companion_state,
)
from app.services.cms_wordpress import WordPressClient
from app.services.mongo import get_db
from app.services.utils import parse_datetime_optional, utc_now


COLLECTION_RESOURCES = "demo_cms_resources"
COLLECTION_MEDIA = "demo_cms_media"
MAX_PER_PAGE = 100


class DemoWordPressClient:
    """
    Lightweight in-app CMS client used only for seeded demo accounts.

    It mimics the WordPress client contract closely enough for:
    - CMS mappings / sync
    - preview / dry-run
    - apply / rollback
    - Companion FAQ execution
    - media alt text execution
    """

    def __init__(self, *, project_id: str, base_url: str, db: Database | None = None):
        self.project_id = project_id
        self.base_url = base_url.rstrip("/")
        self.db = db if db is not None else get_db()

    async def aclose(self) -> None:
        return None

    def _resources(self):
        return self.db[COLLECTION_RESOURCES]

    def _media(self):
        return self.db[COLLECTION_MEDIA]

    @staticmethod
    def _parse_resource_id(resource_id: str) -> int:
        try:
            return int(str(resource_id).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid demo resource id: {resource_id!r}") from exc

    @staticmethod
    def _serialize_resource(doc: dict[str, Any] | None) -> dict[str, Any]:
        if not doc:
            return {}
        out = dict(doc)
        out.pop("_id", None)
        out.pop("project_id", None)
        out.pop("resource_type", None)
        out.pop("resource_id", None)
        out.pop("source_page_id", None)
        out.pop("companion_faq", None)
        out.pop("updated_at", None)
        return out

    async def get_companion_health(self) -> dict[str, Any]:
        return {
            "version": WORDPRESS_COMPANION_VERSION,
            "capabilities": WORDPRESS_COMPANION_ALL_CAPABILITIES,
            "resource_types": ["post", "page", "product"],
        }

    async def get_companion_status(self) -> dict[str, Any]:
        return build_wordpress_companion_state(await self.get_companion_health())

    async def test_connection(self) -> dict[str, Any]:
        status = await self.get_companion_status()
        return {
            "connected": True,
            "user": "SmartGEO Demo Publisher",
            "capabilities": ["posts", "pages", "products"],
            **status,
        }

    async def list_posts(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        return self._list_resources("post", page=page, per_page=per_page)

    async def list_pages(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        return self._list_resources("page", page=page, per_page=per_page)

    async def list_products(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> tuple[list[dict[str, Any]], int]:
        return self._list_resources("product", page=page, per_page=per_page)

    def _list_resources(self, resource_type: str, *, page: int, per_page: int) -> tuple[list[dict[str, Any]], int]:
        query = {"project_id": self.project_id, "resource_type": resource_type}
        total = self._resources().count_documents(query)
        rows = (
            self._resources()
            .find(query)
            .sort("resource_id", 1)
            .skip(max(page - 1, 0) * per_page)
            .limit(per_page)
        )
        items = [self._serialize_resource(row) for row in rows]
        total_pages = max(1, ceil(total / max(per_page, 1))) if total else 1
        return items, total_pages

    async def get_resource(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        numeric_id = self._parse_resource_id(resource_id)
        doc = self._resources().find_one(
            {
                "project_id": self.project_id,
                "resource_type": resource_type,
                "resource_id": numeric_id,
            }
        )
        if not doc:
            raise ValueError(f"Demo resource not found: {resource_type}:{resource_id}")
        return self._serialize_resource(doc)

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        numeric_id = self._parse_resource_id(resource_id)
        doc = self._resources().find_one(
            {
                "project_id": self.project_id,
                "resource_type": resource_type,
                "resource_id": numeric_id,
            }
        )
        if not doc:
            raise ValueError(f"Demo resource not found: {resource_type}:{resource_id}")

        set_doc: dict[str, Any] = {"updated_at": utc_now()}
        if "title" in payload:
            set_doc["title"] = {"rendered": str(payload.get("title") or "")}
        if "content" in payload:
            set_doc["content"] = {"rendered": str(payload.get("content") or "")}
        if "meta_description" in payload:
            meta = dict(doc.get("meta") or {})
            value = str(payload.get("meta_description") or "")
            meta["_yoast_wpseo_metadesc"] = value
            meta["rank_math_description"] = value
            set_doc["meta"] = meta
            set_doc["excerpt"] = {"rendered": value}

        if not any(key in payload for key in {"title", "content", "meta_description"}):
            raise ValueError("Unsupported demo WordPress payload fields")

        modified = utc_now().isoformat()
        set_doc["modified_gmt"] = modified
        self._resources().update_one(
            {"_id": doc["_id"]},
            {"$set": set_doc},
        )
        updated = self._resources().find_one({"_id": doc["_id"]})
        return self._serialize_resource(updated)

    async def get_media(self, media_id: int) -> dict[str, Any]:
        doc = self._media().find_one({"project_id": self.project_id, "media_id": int(media_id)})
        if not doc:
            raise ValueError(f"Demo media not found: {media_id}")
        out = dict(doc)
        out.pop("_id", None)
        out.pop("project_id", None)
        return out

    async def find_media_by_source_url(self, source_url: str) -> dict[str, Any] | None:
        doc = self._media().find_one({"project_id": self.project_id, "source_url": str(source_url or "")})
        if not doc:
            return None
        out = dict(doc)
        out.pop("_id", None)
        out.pop("project_id", None)
        return out

    async def update_media_alt_text(self, media_id: int, alt_text: str) -> dict[str, Any]:
        self._media().update_one(
            {"project_id": self.project_id, "media_id": int(media_id)},
            {"$set": {"alt_text": str(alt_text or ""), "updated_at": utc_now(), "modified_gmt": utc_now().isoformat()}},
        )
        return await self.get_media(int(media_id))

    async def get_companion_faq(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        numeric_id = self._parse_resource_id(resource_id)
        doc = self._resources().find_one(
            {
                "project_id": self.project_id,
                "resource_type": resource_type,
                "resource_id": numeric_id,
            }
        )
        state = dict((doc or {}).get("companion_faq") or {})
        return {
            "enabled": bool(state.get("enabled")),
            "faq_candidates": list(state.get("faq_candidates") or []),
            "jsonld": state.get("jsonld"),
            "summary": str(state.get("summary") or ""),
            "updated_at": state.get("updated_at"),
            "source": state.get("source"),
        }

    async def upsert_companion_faq(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        numeric_id = self._parse_resource_id(resource_id)
        state = {
            "enabled": bool(payload.get("enabled")),
            "summary": str(payload.get("summary") or ""),
            "faq_candidates": [item for item in list(payload.get("faq_candidates") or []) if isinstance(item, dict)],
            "jsonld": payload.get("jsonld"),
            "updated_at": utc_now().isoformat(),
            "source": payload.get("source"),
        }
        self._resources().update_one(
            {
                "project_id": self.project_id,
                "resource_type": resource_type,
                "resource_id": numeric_id,
            },
            {"$set": {"companion_faq": state, "updated_at": utc_now(), "modified_gmt": utc_now().isoformat()}},
        )
        return await self.get_companion_faq(resource_type, resource_id)

    async def delete_companion_faq(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        numeric_id = self._parse_resource_id(resource_id)
        state = {
            "enabled": False,
            "summary": "",
            "faq_candidates": [],
            "jsonld": None,
            "updated_at": utc_now().isoformat(),
            "source": None,
        }
        self._resources().update_one(
            {
                "project_id": self.project_id,
                "resource_type": resource_type,
                "resource_id": numeric_id,
            },
            {"$set": {"companion_faq": state, "updated_at": utc_now(), "modified_gmt": utc_now().isoformat()}},
        )
        return await self.get_companion_faq(resource_type, resource_id)

    @staticmethod
    def extract_mapping_fields(resource: dict[str, Any], resource_type: str) -> dict[str, Any]:
        return WordPressClient.extract_mapping_fields(resource, resource_type)

    @staticmethod
    def parse_updated_at(value: str | None) -> datetime | None:
        return parse_datetime_optional(value)
