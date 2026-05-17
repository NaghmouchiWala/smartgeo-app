from __future__ import annotations

from collections import Counter
from typing import Any

from pymongo.database import Database

from app.models.page_features import utc_now
from app.services.action_quality import build_action_quality_contract
from app.services.business_context import enrich_action_with_business_context
from app.services.mongo import get_db
from app.services.product_schema_builder import build_product_jsonld_preview
from app.services.recommendation_gate import apply_recommendation_gate
from app.services.template_detection import build_template_group_key, detect_template_fingerprint
from app.services.utils import validate_object_id


BACKFILL_VERSION = "v2_recommendations_backfill_2026_05_12"
_TECHNICAL_FOUNDATION_ACTIONS = {"SET_HTML_LANG", "SET_VIEWPORT", "SET_CANONICAL", "ADD_H1"}


def _db(db: Database | None = None) -> Database:
    return db if db is not None else get_db()


def _page_type(action: dict[str, Any], features: dict[str, Any] | None) -> str:
    return str(action.get("page_type") or (features or {}).get("page_type") or "other").lower()


def _derive_outcome(action: dict[str, Any], features: dict[str, Any] | None) -> str:
    action_type = str(action.get("type") or "")
    page_type = _page_type(action, features)
    url = str(action.get("url") or ((action.get("target") or {}).get("url")) or (features or {}).get("url") or "")
    commerce = page_type in {"product", "category"} or any(
        token in url.lower()
        for token in ("/produit/", "/product/", "/categorie-produit/", "/category/", "/shop/")
    )
    if action_type == "CRAWL_ACCESS_BLOCKER" or action_type == "AI_BOT_ACCESS_POLICY":
        return "crawl_indexing"
    if action_type == "ADD_ALT_TEXT":
        return "image_accessibility"
    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"} and commerce:
        return "product_category_growth"
    if action_type in {"ADD_STRUCTURED_DATA", "ADD_FAQ_SCHEMA", "PRODUCT_SCHEMA_QUALITY"}:
        return "structured_data_quality"
    if action_type == "INTERNAL_LINKING_OPPORTUNITY":
        return "internal_linking"
    if action_type in _TECHNICAL_FOUNDATION_ACTIONS:
        return "technical_foundation"
    if action_type.startswith("ADD_") or action_type.startswith("IMPROVE_"):
        return "ai_citation_readiness"
    return "template_impact"


def _desired_fields(action: dict[str, Any], features: dict[str, Any] | None, *, project_id: str) -> dict[str, Any]:
    context = action.get("business_context") if isinstance(action.get("business_context"), dict) else {}
    page_type = _page_type(action, features)
    url = action.get("url") or ((action.get("target") or {}).get("url")) or (features or {}).get("url")
    outcome = context.get("outcome")
    if not outcome or outcome == "template_impact":
        outcome = _derive_outcome(action, features)
    category = context.get("category") or "technical_improvement"
    template_fingerprint = (
        context.get("template_fingerprint")
        or action.get("template_fingerprint")
        or detect_template_fingerprint(str(url or ""), page_type)
    )
    merged_context = dict(context)
    merged_context.update(
        {
            "outcome": outcome,
            "category": category,
            "template_fingerprint": template_fingerprint,
        }
    )
    template_group_key = build_template_group_key(
        action={**action, "page_type": page_type, "template_fingerprint": template_fingerprint},
        business_context=merged_context,
        features=features,
    )
    merged_context["template_group_key"] = template_group_key
    desired: dict[str, Any] = {
        "template_fingerprint": template_fingerprint,
        "template_group_key": template_group_key,
        "business_context": merged_context,
    }
    action_type = str(action.get("type") or "")
    page_type_details = {
        "page_type": page_type,
        "source": str(action.get("page_type_source") or "backfill"),
        "confirmed": bool(action.get("page_type_confirmed") or page_type in {"product", "category", "article", "guide", "landing"}),
    }
    if action_type in _TECHNICAL_FOUNDATION_ACTIONS:
        quality_contract = build_action_quality_contract(
            action=action,
            page_type_details=page_type_details,
            engine_version=str(action.get("engine_version") or "2.4"),
            features=features,
        )
        desired.update(quality_contract)
    if action_type == "PRODUCT_SCHEMA_QUALITY" and features:
        payload = dict(action.get("payload") if isinstance(action.get("payload"), dict) else {})
        payload["schema_preview"] = build_product_jsonld_preview(features=features)
        desired["payload"] = payload
        existing_context = action.get("business_context") if isinstance(action.get("business_context"), dict) else {}
        existing_baseline = existing_context.get("baseline") if isinstance(existing_context.get("baseline"), dict) else {}
        existing_captured_at = existing_baseline.get("captured_at")
        enriched = enrich_action_with_business_context(
            action={**action, **desired},
            project_id=project_id,
            features=features,
        )
        business_context = enriched.get("business_context")
        if existing_captured_at and isinstance(business_context, dict):
            baseline = business_context.get("baseline") if isinstance(business_context.get("baseline"), dict) else {}
            business_context = {
                **business_context,
                "baseline": {
                    **baseline,
                    "captured_at": existing_captured_at,
                },
            }
        desired.update(
            {
                "business_context": business_context,
                "business_value_score": enriched.get("business_value_score"),
                "business_fingerprint": enriched.get("business_fingerprint"),
                "template_fingerprint": enriched.get("template_fingerprint"),
                "template_group_key": enriched.get("template_group_key"),
                "automation_level": enriched.get("automation_level"),
                "risk_level": enriched.get("risk_level"),
            }
        )
    if action_type == "ADD_ALT_TEXT" and features:
        gated = apply_recommendation_gate(
            action={**action, **desired},
            features=features,
            page_type_details=page_type_details,
        )
        desired.update(
            {
                "quality_gate": gated.get("quality_gate"),
                "snapshot_reliable": gated.get("snapshot_reliable"),
                "page_type_reliable": gated.get("page_type_reliable"),
                "payload_safe": gated.get("payload_safe"),
                "publish_eligible": gated.get("publish_eligible"),
                "suppression_reason": gated.get("suppression_reason"),
                "llm_validated": gated.get("llm_validated"),
            }
        )
    return desired


def _diff(action: dict[str, Any], desired: dict[str, Any]) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    for key, value in desired.items():
        if action.get(key) != value:
            changes[key] = value
    return changes


def run_v2_recommendations_backfill(
    *,
    project_id: str,
    apply: bool = False,
    db: Database | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    actions = database["actions"]
    features_col = database["page_features"]
    migration_log = database["migration_logs"]

    query = {"project_id": project_id}
    cursor = actions.find(query).sort("_id", 1)
    if limit:
        cursor = cursor.limit(int(limit))

    scanned = 0
    changed = 0
    ignored = 0
    ambiguous = 0
    by_type: Counter[str] = Counter()
    by_outcome: Counter[str] = Counter()
    by_group_key: Counter[str] = Counter()
    suppression_reasons: Counter[str] = Counter()
    samples: list[dict[str, Any]] = []

    for action in cursor:
        scanned += 1
        action_id = action.get("_id")
        page_id = action.get("page_id") or ((action.get("target") or {}).get("page_id"))
        features = features_col.find_one({"project_id": project_id, "page_id": page_id}) if page_id else None
        if not features:
            ambiguous += 1
        desired = _desired_fields(action, features, project_id=project_id)
        changes = _diff(action, desired)
        if not changes:
            ignored += 1
            continue
        changed += 1
        action_type = str(action.get("type") or "UNKNOWN")
        outcome = str(desired["business_context"].get("outcome") or "template_impact")
        group_key = str(desired.get("template_group_key") or "")
        by_type[action_type] += 1
        by_outcome[outcome] += 1
        if group_key:
            by_group_key[group_key] += 1
        quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
        reason = quality_gate.get("suppression_reason")
        if reason:
            suppression_reasons[str(reason)] += 1
        if len(samples) < 20:
            samples.append(
                {
                    "action_id": str(action_id),
                    "type": action_type,
                    "before_outcome": (action.get("business_context") or {}).get("outcome"),
                    "after_outcome": outcome,
                    "after_group_key": group_key,
                }
            )
        if apply and action_id is not None:
            actions.update_one({"_id": action_id, "project_id": project_id}, {"$set": changes})

    report = {
        "version": BACKFILL_VERSION,
        "project_id": project_id,
        "mode": "apply" if apply else "dry-run",
        "scanned": scanned,
        "changed": changed,
        "ignored": ignored,
        "ambiguous": ambiguous,
        "changes_by_type": dict(by_type),
        "changes_by_outcome": dict(by_outcome),
        "changes_by_group_key": dict(by_group_key),
        "suppression_reasons": dict(suppression_reasons),
        "samples": samples,
    }
    if apply:
        migration_log.insert_one(
            {
                "version": BACKFILL_VERSION,
                "project_id": project_id,
                "mode": report["mode"],
                "counts": {key: report[key] for key in ("scanned", "changed", "ignored", "ambiguous")},
                "created_at": utc_now(),
            }
        )
    return report
