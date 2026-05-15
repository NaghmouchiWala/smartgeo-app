from __future__ import annotations

from bson import ObjectId

from app.services.mongo import get_db
from app.services.v2_backfill import run_v2_recommendations_backfill


def test_v2_backfill_is_project_scoped_and_idempotent(test_env):
    db = get_db()
    project_id = str(ObjectId())
    other_project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()
    other_action_id = ObjectId()

    db.page_features.insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.test/categorie-produit/informatique/accessoires/",
            "page_type": "category",
        }
    )
    db.actions.insert_many(
        [
            {
                "_id": action_id,
                "project_id": project_id,
                "page_id": page_id,
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "url": "https://example.test/categorie-produit/informatique/accessoires/",
                "business_context": {"outcome": "template_impact"},
            },
            {
                "_id": other_action_id,
                "project_id": other_project_id,
                "page_id": str(ObjectId()),
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "url": "https://other.test/produit/demo/",
                "business_context": {"outcome": "template_impact"},
            },
        ]
    )

    dry_run = run_v2_recommendations_backfill(project_id=project_id, db=db)
    assert dry_run["mode"] == "dry-run"
    assert dry_run["changed"] == 1
    assert db.actions.find_one({"_id": action_id})["business_context"]["outcome"] == "template_impact"
    assert db.migration_logs.count_documents({"project_id": project_id}) == 0

    applied = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)
    assert applied["changed"] == 1
    updated = db.actions.find_one({"_id": action_id})
    assert updated["business_context"]["outcome"] == "product_category_growth"
    assert updated["template_group_key"].endswith("::UPDATE_META_DESCRIPTION")
    assert db.actions.find_one({"_id": other_action_id})["business_context"]["outcome"] == "template_impact"
    assert db.migration_logs.count_documents({"project_id": project_id}) == 1

    second_apply = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)
    assert second_apply["changed"] == 0


def test_v2_backfill_derives_technical_foundation_actions(test_env):
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = ObjectId()

    db.page_features.insert_one(
        {
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.test/produit/demo/",
            "page_type": "product",
        }
    )
    db.actions.insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "SET_HTML_LANG",
            "status": "PROPOSED",
            "url": "https://example.test/produit/demo/",
            "business_context": {"outcome": "template_impact"},
        }
    )

    applied = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)

    assert applied["changed"] == 1
    updated = db.actions.find_one({"_id": action_id})
    assert updated["business_context"]["outcome"] == "technical_foundation"
    assert updated["template_group_key"].endswith("::SET_HTML_LANG")
