from __future__ import annotations

from datetime import datetime, timezone

import pytest
from bson import ObjectId

from app.services.cms_visible_descriptions import sync_cms_visible_descriptions_for_meta_actions


class _FakeCmsClient:
    async def get_resource(self, *, resource_type: str, resource_id: str):
        assert resource_type == "product"
        assert resource_id == "303"
        return {
            "id": 303,
            "short_description": "<p>Clavier mecanique avec retroeclairage RGB et format compact.</p>",
            "description": "<p>Long content should not be needed.</p>",
        }


@pytest.mark.anyio
async def test_sync_cms_visible_descriptions_updates_local_facts_only_when_applied(test_env):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    user_id = str(ObjectId())
    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db["cms_connections"].insert_one(
        {
            "project_id": project_id,
            "user_id": user_id,
            "cms_type": "wordpress",
            "base_url": "https://example.com",
            "auth_method": "application_password",
            "status": "CONNECTED",
            "updated_at": now,
        }
    )
    db["actions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"proposed": "Details cles ici pour faire un choix eclaire."},
            "created_at": now,
            "updated_at": now,
        }
    )
    db["cms_page_mappings"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "cms_type": "wordpress",
            "cms_resource_type": "product",
            "cms_resource_id": "303",
            "sync_status": "SYNCED",
            "created_at": now,
            "updated_at": now,
        }
    )
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/product/clavier-k100",
            "title": "Clavier K100",
            "h1": "Clavier K100",
            "page_type": "product",
            "created_at": now,
            "updated_at": now,
        }
    )

    dry_run = await sync_cms_visible_descriptions_for_meta_actions(
        project_id=project_id,
        db=db,
        client=_FakeCmsClient(),
    )

    assert dry_run["mode"] == "dry-run"
    assert dry_run["updated"] == 1
    assert db["page_features"].find_one({"project_id": project_id, "page_id": page_id}).get("cms_visible_description") is None

    applied = await sync_cms_visible_descriptions_for_meta_actions(
        project_id=project_id,
        db=db,
        client=_FakeCmsClient(),
        apply=True,
    )

    assert applied["mode"] == "apply"
    assert applied["updated"] == 1
    features = db["page_features"].find_one({"project_id": project_id, "page_id": page_id})
    assert features["cms_visible_description"] == "Clavier mecanique avec retroeclairage RGB et format compact."
    assert features["fact_bank"]["facts"]["page_type"]["value"] == "product"
    mapping = db["cms_page_mappings"].find_one({"project_id": project_id, "page_id": page_id})
    assert mapping["cms_excerpt"] == "Clavier mecanique avec retroeclairage RGB et format compact."
