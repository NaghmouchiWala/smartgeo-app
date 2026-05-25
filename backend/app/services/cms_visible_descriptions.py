from __future__ import annotations

import html
import re
from typing import Any

from pymongo.database import Database

from app.services.cms_connections import get_cms_connection, get_cms_credentials
from app.services.cms_factory import build_cms_client_from_credentials
from app.services.fact_bank import build_fact_bank
from app.services.mongo import get_db
from app.services.utils import utc_now, validate_object_id


def clean_cms_visible_description(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()[:800]


def rendered_text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("rendered") or value.get("raw") or value.get("value") or "")
    return str(value or "")


def extract_cms_visible_description(resource: dict[str, Any], resource_type: str) -> str:
    if resource_type == "product":
        candidates = [
            resource.get("short_description"),
            rendered_text(resource.get("excerpt")),
            resource.get("description"),
            rendered_text(resource.get("content")),
        ]
    elif resource_type == "product_cat":
        candidates = [
            resource.get("description"),
            rendered_text(resource.get("excerpt")),
            rendered_text(resource.get("content")),
        ]
    else:
        candidates = [
            rendered_text(resource.get("excerpt")),
            resource.get("description"),
        ]

    for candidate in candidates:
        text = clean_cms_visible_description(candidate)
        if text:
            return text
    return ""


def _db(db: Database | None = None) -> Database:
    return db if db is not None else get_db()


def _apply_visible_description(
    *,
    database: Database,
    project_id: str,
    page_id: str,
    mapping_id: Any,
    description: str,
) -> None:
    now = utc_now()
    database["cms_page_mappings"].update_one(
        {"_id": mapping_id, "project_id": project_id},
        {"$set": {"cms_excerpt": description, "updated_at": now}},
    )
    current = database["page_features"].find_one({"project_id": project_id, "page_id": page_id}) or {}
    merged = dict(current)
    merged["cms_visible_description"] = description
    database["page_features"].update_one(
        {"project_id": project_id, "page_id": page_id},
        {
            "$set": {
                "project_id": project_id,
                "page_id": page_id,
                "cms_visible_description": description,
                "cms_data_updated_at": now,
                "fact_bank": build_fact_bank(merged),
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )


async def sync_cms_visible_descriptions_for_meta_actions(
    *,
    project_id: str,
    apply: bool = False,
    db: Database | None = None,
    limit: int | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)

    connection = get_cms_connection(project_id, db=database)
    if connection is None or connection.get("status") == "DISCONNECTED":
        return {
            "project_id": project_id,
            "mode": "apply" if apply else "dry-run",
            "error": "cms_connection_missing",
            "scanned": 0,
            "updated": 0,
        }

    owned_client = False
    if client is None:
        credentials = get_cms_credentials(project_id, db=database)
        if credentials is None:
            return {
                "project_id": project_id,
                "mode": "apply" if apply else "dry-run",
                "error": "cms_credentials_missing",
                "scanned": 0,
                "updated": 0,
            }
        client = build_cms_client_from_credentials(connection=connection, credentials=credentials)
        owned_client = True

    action_query = {
        "project_id": project_id,
        "type": "UPDATE_META_DESCRIPTION",
        "status": "PROPOSED",
    }
    cursor = database["actions"].find(action_query, {"page_id": 1, "url": 1}).sort("_id", 1)
    if limit:
        cursor = cursor.limit(int(limit))

    page_ids: list[str] = []
    for action in cursor:
        page_id = str(action.get("page_id") or "").strip()
        if page_id and page_id not in page_ids:
            page_ids.append(page_id)

    mappings = list(
        database["cms_page_mappings"].find(
            {
                "project_id": project_id,
                "page_id": {"$in": page_ids},
                "cms_resource_id": {"$nin": [None, ""]},
            }
        )
    )
    mappings_by_page = {str(item.get("page_id")): item for item in mappings}

    scanned = len(page_ids)
    missing_mapping = 0
    fetched = 0
    empty_description = 0
    errors = 0
    updated = 0
    samples: list[dict[str, Any]] = []

    try:
        for page_id in page_ids:
            mapping = mappings_by_page.get(page_id)
            if mapping is None:
                missing_mapping += 1
                continue

            resource_type = str(mapping.get("cms_resource_type") or "page")
            resource_id = str(mapping.get("cms_resource_id") or "")
            try:
                resource = await client.get_resource(resource_type=resource_type, resource_id=resource_id)
            except Exception:
                errors += 1
                continue

            fetched += 1
            description = extract_cms_visible_description(resource, resource_type)
            if not description:
                empty_description += 1
                continue

            updated += 1
            if len(samples) < 10:
                samples.append(
                    {
                        "page_id": page_id,
                        "resource_type": resource_type,
                        "resource_id": resource_id,
                        "description_preview": description[:160],
                    }
                )
            if apply:
                _apply_visible_description(
                    database=database,
                    project_id=project_id,
                    page_id=page_id,
                    mapping_id=mapping.get("_id"),
                    description=description,
                )
    finally:
        if owned_client and callable(getattr(client, "aclose", None)):
            await client.aclose()

    return {
        "project_id": project_id,
        "mode": "apply" if apply else "dry-run",
        "scanned": scanned,
        "mapped": len(mappings),
        "missing_mapping": missing_mapping,
        "fetched": fetched,
        "empty_description": empty_description,
        "errors": errors,
        "updated": updated,
        "samples": samples,
    }
