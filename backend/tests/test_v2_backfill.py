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
            "payload": {"current": "", "proposed": "fr"},
            "status": "PROPOSED",
            "url": "https://example.test/produit/demo/",
            "problem_summary": "SET_HTML_LANG detected on this page.",
            "value_summary": "Improve the page with a targeted recommendation. Page length: 710 words.",
            "business_context": {"outcome": "template_impact"},
        }
    )

    applied = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)

    assert applied["changed"] == 1
    updated = db.actions.find_one({"_id": action_id})
    assert updated["business_context"]["outcome"] == "technical_foundation"
    assert updated["template_group_key"].endswith("::SET_HTML_LANG")
    assert updated["problem_summary"] == "This product page is missing a page language value."
    assert updated["value_summary"] == (
        "Set the page language so browsers, search engines and assistive tools interpret the content correctly. "
        "Proposed language: fr."
    )

    second_apply = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)
    assert second_apply["changed"] == 0


def test_v2_backfill_hides_empty_alt_text_actions(test_env):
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
            "title": "Demo product",
            "h1": "Demo product",
            "canonical": "https://example.test/produit/demo/",
            "html_lang": "fr-FR",
            "viewport": "width=device-width, initial-scale=1",
            "jsonld_types": ["Product"],
            "jsonld_items_count": 1,
            "word_count": 420,
        }
    )
    db.actions.insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "type": "ADD_ALT_TEXT",
            "payload": {},
            "status": "PROPOSED",
            "url": "https://example.test/produit/demo/",
            "quality_gate": {"visible": True, "payload_safe": True, "publish_eligible": False},
            "business_context": {"outcome": "image_accessibility"},
        }
    )

    applied = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)

    assert applied["changed"] == 1
    updated = db.actions.find_one({"_id": action_id})
    assert updated["quality_gate"]["visible"] is False
    assert updated["quality_gate"]["payload_safe"] is False
    assert updated["quality_gate"]["suppression_reason"] == "unsafe_payload"
    assert updated["publish_eligible"] is False

    second_apply = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)
    assert second_apply["changed"] == 0


def test_v2_backfill_refreshes_product_schema_preview_from_verified_facts(test_env):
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
            "page_type_source": "jsonld",
            "page_type_confirmed": True,
            "title": "Demo product",
            "h1": "Demo product",
            "canonical": "https://example.test/produit/demo/",
            "html_lang": "fr-FR",
            "viewport": "width=device-width, initial-scale=1",
            "jsonld_types": ["Product"],
            "jsonld_items_count": 1,
            "word_count": 420,
            "primary_image_url": "https://example.test/wp-content/uploads/demo.jpg",
            "fact_bank": {
                "facts": {
                    "price": {"value": "1299.900", "source": "woocommerce_rest_readonly", "confidence": "high"},
                    "price_currency": {"value": "TND", "source": "woocommerce_rest_readonly", "confidence": "high"},
                    "availability": {"value": "InStock", "source": "woocommerce_rest_readonly", "confidence": "medium"},
                },
                "blocked_facts": [],
            },
        }
    )
    db.actions.insert_one(
        {
            "_id": action_id,
            "project_id": project_id,
            "page_id": page_id,
            "page_type": "product",
            "type": "PRODUCT_SCHEMA_QUALITY",
            "payload": {
                "manual_only": True,
                "missing_schema_fields": ["Offer.price", "Offer.priceCurrency"],
                "schema_preview": {
                    "jsonld": {"@context": "https://schema.org", "@type": "Product", "name": "Demo product"},
                    "publishable": False,
                    "preview_only": True,
                    "blockers": ["missing_visible_price", "missing_visible_currency"],
                },
            },
            "status": "PROPOSED",
            "url": "https://example.test/produit/demo/",
            "quality_gate": {"visible": True, "payload_safe": True, "publish_eligible": False},
            "business_context": {"outcome": "structured_data_quality", "category": "product_schema_quality"},
        }
    )

    applied = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)

    assert applied["changed"] == 1
    updated = db.actions.find_one({"_id": action_id})
    preview = updated["payload"]["schema_preview"]
    assert "missing_visible_price" not in preview["blockers"]
    assert "missing_visible_currency" not in preview["blockers"]
    assert preview["jsonld"]["offers"]["price"] == "1299.900"
    assert preview["jsonld"]["offers"]["priceCurrency"] == "TND"
    assert updated["business_context"]["evidence"]["crawl"]["product_schema_preview"]["jsonld"]["offers"]["price"] == "1299.900"
    assert updated["automation_level"] == "manual_only"

    second_apply = run_v2_recommendations_backfill(project_id=project_id, apply=True, db=db)
    assert second_apply["changed"] == 0
