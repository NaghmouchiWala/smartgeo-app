from __future__ import annotations

from bson import ObjectId

from app.services.meta_description_draft_refresh import refresh_meta_description_drafts


def test_refresh_meta_description_drafts_updates_only_weak_drafts(test_env):
    from app.services.mongo import get_db

    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    ready_action_id = ObjectId()
    db["page_features"].insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://tdiscount.tn/produit/electromenager/four-electrique-encastrable-ariston",
            "title": "Four Électrique Encastrable ARISTON FA3-530-H-IX-A 66L – Inox | Marketplace Tdiscount",
            "title_length": 91,
            "h1": "Four Électrique Encastrable ARISTON FA3-530-H-IX-A 66L – Inox",
            "html_lang": "fr-FR",
            "page_type": "product",
            "jsonld_types": ["Product"],
            "meta_description": None,
            "meta_description_length": 0,
            "meta_description_missing": True,
        }
    )
    db["actions"].insert_many(
        [
            {
                "_id": action_id,
                "project_id": project_id,
                "page_id": page_id,
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {"current": None, "proposed": "Four Électrique Encastrable ARISTON FA3-530-H-IX-A 66L – Inox - Tdiscount"},
            },
            {
                "_id": ready_action_id,
                "project_id": project_id,
                "page_id": page_id,
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {
                    "current": None,
                    "proposed": "Consultez Four Électrique Encastrable ARISTON chez Tdiscount : caractéristiques et informations utiles pour choisir en confiance.",
                },
            },
        ]
    )

    dry_run = refresh_meta_description_drafts(project_id=project_id, db=db)
    assert dry_run["mode"] == "dry-run"
    assert dry_run["changed"] == 1
    assert db["actions"].find_one({"_id": action_id})["payload"]["proposed"].endswith("- Tdiscount")

    applied = refresh_meta_description_drafts(project_id=project_id, db=db, apply=True)
    assert applied["changed"] == 1
    updated = db["actions"].find_one({"_id": action_id})
    assert updated["payload"]["proposed"] != "Four Électrique Encastrable ARISTON FA3-530-H-IX-A 66L – Inox - Tdiscount"
    assert "Four Électrique Encastrable ARISTON" in updated["payload"]["proposed"]
    unchanged = db["actions"].find_one({"_id": ready_action_id})
    assert unchanged["payload"]["proposed"].startswith("Consultez Four")
    assert db["migration_logs"].count_documents({"project_id": project_id}) == 1
