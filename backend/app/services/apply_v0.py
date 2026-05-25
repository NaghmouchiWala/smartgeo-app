from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from pymongo.database import Database

from app.services.cms_connections import get_cms_connection
from app.services.cms_companion import is_wordpress_companion_taxonomy_seo_compatible
from app.services.cms_write_policy import resolve_action_write_policy
from app.services.mongo import get_db
from app.services.utils import stable_json, validate_object_id


COLLECTION_APPLY_V0_APPROVALS = "apply_v0_dry_run_approvals"
APPLY_V0_APPROVAL_STATUS_ACTIVE = "APPROVED_FOR_DRY_RUN"
APPLY_V0_APPROVAL_STATUS_REMOVED = "APPROVAL_REMOVED"
APPLY_V0_APPROVAL_PURPOSE = "dry_run"
APPLY_V0_MAX_DRY_RUN_BATCH = 3
APPLY_V0_SUPPORTED_ACTION_TYPES = {"UPDATE_META_DESCRIPTION"}
APPLY_V0_TAXONOMY_META_BLOCK_REASON = "category_meta_public_verification_pending"
_WEAK_ALT_TEXT_VALUES = {"image", "img", "photo", "picture", "product", "thumbnail", "logo"}
META_DESCRIPTION_REASON_GENERIC = "meta_description_generic"
META_DESCRIPTION_REASON_UNVERIFIED_CLAIM = "meta_description_unverified_claim"
META_DESCRIPTION_REASON_ENTITY_MISMATCH = "meta_description_entity_mismatch"
META_DESCRIPTION_REASON_TOO_SHORT = "meta_description_too_short"
META_DESCRIPTION_REASON_TITLE_LIKE = "meta_description_title_like"

_META_GENERIC_PATTERNS = (
    "√",
    "Ã",
    "Â",
    "�",
    "verifiez les informations importantes",
    "[",
    "]",
    "concrete detail from title",
    "informations importantes",
    "informations utiles",
    "informations completes",
    "faites un choix eclaire",
    "faire un choix eclaire",
    "details cles ici",
    "details cles",
    "details essentiels",
    "details essentiels pour comparer",
    "details complets",
    "acheter plus sereinement",
    "comparer et acheter plus sereinement",
    "avec d autres modeles",
    "d autres modeles",
    "autres modeles",
    "explorez la gamme",
    "la gamme d",
    "trouvez l option",
    "qui vous convient le mieux",
    "comparez les offres de",
    "identifiez rapidement les produits",
    "correspondent a votre recherche",
    "caracteristiques verifiees",
    "contexte de categorie",
    "specifications verifiees",
    "repaires utiles",
    "reperes utiles",
    "evaluer ce modele",
    "comparateur de",
    "fonctionnalites cles",
    "notre ",
    "nos ",
    "decouvrez",
    "decouvrez les details",
    "besoin d informations",
    "besoins",
    "plus d informations",
    "fiche detaillee",
    "fiche produit",
    "notre page de produit",
    "page de produit",
    "prendre votre decision",
    "decision d achat",
    "revele les details",
    "attention particuliere",
    "sans surprise",
    "solution pour vos besoins",
    "option ideale",
    "option adaptee",
    "adaptee a vos besoins",
    "parfait bon moyenne",
    "toutes les caracteristiques",
    "taux parfait",
    "tres pauvre",
    "nom du magasin",
    "votre categorie",
    "votre marche specialise",
    "a decouvrir",
    "en savoir plus",
    "trouvez le produit ideal",
    "produit ideal",
    "important information",
    "useful information",
    "complete information",
    "key details here",
    "key details",
    "make an informed choice",
    "learn more",
    "find the ideal product",
    "ideal product",
    "ideal option",
)
_META_UNVERIFIED_CLAIM_PATTERNS = (
    "prix",
    "pas cher",
    "promo",
    "promotion",
    "reduction",
    "en vente",
    "nous proposons",
    "stock",
    "disponible",
    "disponibilit",
    "livraison",
    "avis",
    "meilleur",
    "meilleure",
    "qualite",
    "performance",
    "parfait",
    "parfaite",
    "optimiser",
    "optimise",
    "optimale",
    "transmission optimale",
    "populaire",
    "pratique",
    "reference dans",
    "specialise",
    "compatible",
    "compatibilite",
    "comprend",
    "robuste",
    "facile",
    "facile a monter",
    "facile a installer",
    "facile a utiliser",
    "grandes familles",
    "ideal pour",
    "adapte aux",
    "adapte a",
    "design",
    "extreme",
    "offre a la peau",
    "garantie",
    "inclut",
    "inclus",
    "incluse",
    "incluses",
    "authentique",
    "original",
    "anti-irritation",
    "respirant",
    "resistant",
    "etanche",
    "price",
    "cheap",
    "sale",
    "in stock",
    "stock",
    "availability",
    "available",
    "delivery",
    "shipping",
    "reviews",
    "best",
    "quality",
    "performance",
    "perfect",
    "performant",
    "performants",
    "optimize",
    "optimized",
    "optimal",
    "popular",
    "market leader",
    "compatible",
    "compatibility",
    "easy to assemble",
    "easy to install",
    "easy to use",
    "durable",
    "robust",
    "ideal for",
    "extreme",
    "perfect for",
    "designed for",
    "warranty",
    "authentic",
    "original",
)
_META_ENTITY_MISMATCH_PATTERNS = (
    "retour a categorie",
    "retour categorie",
    "back to category",
    "return to category",
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalized_text(value: Any) -> str:
    return str(value or "").strip()


def _folded_text(value: Any) -> str:
    text = _normalized_text(value).lower()
    text = (
        text.replace("\u00c3\u00a9", "e")
        .replace("\u00c3\u00a8", "e")
        .replace("\u00c3\u00aa", "e")
        .replace("\u00c3\u00a0", "a")
        .replace("\u00c3\u00a2", "a")
        .replace("\u00c3\u00b9", "u")
        .replace("\u00c3\u00bb", "u")
        .replace("\u00c3\u00ae", "i")
        .replace("\u00c3\u00b4", "o")
        .replace("\u00c3\u00a7", "c")
    )
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", text).strip()


def _slug_like_alt_text(value: Any) -> bool:
    text = _normalized_text(value)
    normalized = text.lower()
    if not normalized:
        return True
    if normalized.startswith("-") or normalized.endswith("-"):
        return True
    if "/" in normalized or "\\" in normalized or "_" in normalized:
        return True
    if re.search(r"\.(jpe?g|png|webp|gif|svg)$", normalized):
        return True
    if re.search(r"\(\d+\)$", normalized):
        return True
    hyphen_count = normalized.count("-")
    space_count = normalized.count(" ")
    return (space_count == 0 and hyphen_count >= 2) or (space_count <= 1 and hyphen_count >= 4)


def strong_apply_v0_alt_suggestion(value: Any) -> bool:
    text = _normalized_text(value)
    normalized = re.sub(r"\s+", " ", text).lower()
    if len(normalized) < 4:
        return False
    if not re.search(r"[^\W\d_]{3,}", normalized, re.UNICODE):
        return False
    alnum_count = sum(1 for char in normalized if char.isalnum())
    digit_count = sum(1 for char in normalized if char.isdigit())
    if alnum_count and digit_count / alnum_count > 0.45:
        return False
    if normalized in _WEAK_ALT_TEXT_VALUES:
        return False
    if _slug_like_alt_text(text):
        return False
    return True


def _action_id(action: dict[str, Any]) -> str:
    return str(action.get("id") or action.get("_id") or "")


def _hash_payload(value: Any) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def compute_apply_v0_action_fingerprint(action: dict[str, Any]) -> str:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
    identity = {
        "action_id": _action_id(action),
        "type": str(action.get("type") or ""),
        "page_id": str(action.get("page_id") or ""),
        "status": str(action.get("status") or ""),
        "engine_version": str(action.get("engine_version") or ""),
        "needs_reaudit": bool(action.get("needs_reaudit")),
        "stale_engine": bool(action.get("stale_engine")),
        "automation_level": str(action.get("automation_level") or ""),
        "payload": payload,
        "quality_gate": quality_gate,
    }
    return _hash_payload(identity)


def _raw_alt_targets(action: dict[str, Any]) -> list[dict[str, Any]]:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    targets = payload.get("targets")
    if isinstance(targets, list) and targets:
        return [target for target in targets if isinstance(target, dict)]
    items = payload.get("items")
    if isinstance(items, list):
        return [item for item in items if isinstance(item, dict)]
    return []


def _proposed_text(action: dict[str, Any]) -> str:
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    proposed = payload.get("proposed")
    if proposed is None:
        proposed = payload.get("value")
    return _normalized_text(proposed)


def _meta_description_quality_block_reason(text: str) -> str | None:
    folded = _folded_text(text)
    if any(pattern in folded for pattern in _META_ENTITY_MISMATCH_PATTERNS):
        return META_DESCRIPTION_REASON_ENTITY_MISMATCH
    if any(pattern in folded for pattern in _META_UNVERIFIED_CLAIM_PATTERNS):
        return META_DESCRIPTION_REASON_UNVERIFIED_CLAIM
    if any(pattern in folded for pattern in _META_GENERIC_PATTERNS):
        return META_DESCRIPTION_REASON_GENERIC

    if not 120 <= len(text) <= 170:
        return META_DESCRIPTION_REASON_TOO_SHORT
    words = re.findall(r"[^\W\d_][\w'-]*", text, re.UNICODE)
    if len(words) < 16:
        return META_DESCRIPTION_REASON_TOO_SHORT
    if not re.search(r"[.!?]$", text):
        return META_DESCRIPTION_REASON_TITLE_LIKE
    if re.search(r"\s[-\u2013\u2014]\s*t?discount\s*$", text.lower()) and not re.search(r"[,.!?;:]", text):
        return META_DESCRIPTION_REASON_TITLE_LIKE

    commerce_context_markers = {
        "acheter",
        "achat",
        "browse",
        "choisir",
        "compare",
        "comparez",
        "consultez",
        "conseil",
        "conseils",
        "accessoire",
        "modele",
        "modeles",
        "review",
        "search",
        "selection",
        "shop",
        "specifications",
        "summary",
        "tunis",
        "tunisie",
    }
    if not any(marker in folded for marker in commerce_context_markers):
        return META_DESCRIPTION_REASON_GENERIC
    return None


def apply_v0_text_suggestion_block_reason(value: Any, *, action_type: str) -> str | None:
    text = _normalized_text(value)
    if action_type == "UPDATE_TITLE":
        return None if 10 <= len(text) <= 75 else "weak_proposed_text"
    if action_type == "UPDATE_META_DESCRIPTION":
        return _meta_description_quality_block_reason(text)
    return None if text else "weak_proposed_text"


def strong_apply_v0_text_suggestion(value: Any, *, action_type: str) -> bool:
    return apply_v0_text_suggestion_block_reason(value, action_type=action_type) is None


def _alt_target_snapshot(target: dict[str, Any], *, source: str) -> dict[str, Any]:
    media_id = str(target.get("media_id") or "").strip()
    img_src = str(target.get("img_src") or target.get("source_url") or "").strip()
    current_alt = _normalized_text(target.get("current_alt") if "current_alt" in target else target.get("img_alt"))
    proposed_alt = _normalized_text(
        target.get("proposed_alt") if "proposed_alt" in target else target.get("suggested_alt")
    )
    image_index = int(target.get("image_index") or 0)
    key = {
        "media_id": media_id,
        "img_src": img_src,
        "image_index": image_index,
        "current_alt": current_alt,
        "proposed_alt": proposed_alt,
        "source": source,
    }
    return {
        "media_id": media_id,
        "img_src_hash": _hash_payload(img_src) if img_src else "",
        "image_index": image_index,
        "current_value_hash": _hash_payload(current_alt),
        "proposed_value_hash": _hash_payload(proposed_alt),
        "target_hash": _hash_payload(key),
    }


def compute_apply_v0_alt_target_fingerprints_from_action(action: dict[str, Any]) -> list[dict[str, Any]]:
    snapshots = [
        _alt_target_snapshot(target, source="action_payload")
        for target in _raw_alt_targets(action)
        if _normalized_text(target.get("proposed_alt") if "proposed_alt" in target else target.get("suggested_alt"))
        and str(target.get("media_id") or target.get("img_src") or target.get("source_url") or "").strip()
    ]
    return sorted(snapshots, key=lambda item: (str(item["media_id"]), str(item["img_src_hash"]), int(item["image_index"])))


def compute_apply_v0_alt_target_fingerprints_from_resolved(targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    snapshots = [_alt_target_snapshot(target, source="action_payload") for target in targets]
    return sorted(snapshots, key=lambda item: (str(item["media_id"]), str(item["img_src_hash"]), int(item["image_index"])))


def _get_db(db: Database | None) -> Database:
    return db if db is not None else get_db()


def get_apply_v0_dry_run_approval(
    *,
    project_id: str,
    action_id: str,
    db: Database | None = None,
) -> dict[str, Any] | None:
    database = _get_db(db)
    return database[COLLECTION_APPLY_V0_APPROVALS].find_one(
        {
            "project_id": project_id,
            "action_id": action_id,
            "purpose": APPLY_V0_APPROVAL_PURPOSE,
            "status": APPLY_V0_APPROVAL_STATUS_ACTIVE,
        },
        sort=[("updated_at", -1), ("created_at", -1)],
    )


def approved_apply_v0_action_ids(project_id: str, *, db: Database | None = None) -> set[str]:
    validate_object_id(project_id, "project_id")
    database = _get_db(db)
    return {
        str(item.get("action_id") or "")
        for item in database[COLLECTION_APPLY_V0_APPROVALS].find(
            {
                "project_id": project_id,
                "purpose": APPLY_V0_APPROVAL_PURPOSE,
                "status": APPLY_V0_APPROVAL_STATUS_ACTIVE,
            },
            {"_id": 0, "action_id": 1},
        )
        if str(item.get("action_id") or "")
    }


def remove_apply_v0_dry_run_approval(
    *,
    project_id: str,
    action_ids: list[str],
    user_id: str,
    db: Database | None = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    cleaned_ids: list[str] = []
    for action_id in action_ids:
        cleaned = str(action_id or "").strip()
        validate_object_id(cleaned, "action_id")
        if cleaned not in cleaned_ids:
            cleaned_ids.append(cleaned)
    if not cleaned_ids or len(cleaned_ids) > APPLY_V0_MAX_DRY_RUN_BATCH:
        raise ValueError(f"Select 1..{APPLY_V0_MAX_DRY_RUN_BATCH} preview approvals to remove.")

    database = _get_db(db)
    now = _now()
    results: list[dict[str, Any]] = []
    for action_id in cleaned_ids:
        result = database[COLLECTION_APPLY_V0_APPROVALS].update_one(
            {
                "project_id": project_id,
                "action_id": action_id,
                "purpose": APPLY_V0_APPROVAL_PURPOSE,
                "status": APPLY_V0_APPROVAL_STATUS_ACTIVE,
            },
            {
                "$set": {
                    "status": APPLY_V0_APPROVAL_STATUS_REMOVED,
                    "removed_by": user_id,
                    "removed_at": now,
                    "updated_at": now,
                },
            },
        )
        if result.modified_count:
            results.append({"action_id": action_id, "status": APPLY_V0_APPROVAL_STATUS_REMOVED})
        else:
            results.append({"action_id": action_id, "status": "SKIPPED", "reason": "approval_not_active"})

    removed_count = sum(1 for item in results if item["status"] == APPLY_V0_APPROVAL_STATUS_REMOVED)
    return {
        "project_id": project_id,
        "removed": removed_count,
        "skipped": len(results) - removed_count,
        "max_batch": APPLY_V0_MAX_DRY_RUN_BATCH,
        "results": results,
        "guardrails": [
            "Removing approval only cancels the preview approval.",
            "No WordPress content is changed.",
            "The recommendation can be approved again later if it still passes the checks.",
        ],
    }


def validate_apply_v0_dry_run_approval(
    *,
    project_id: str,
    action: dict[str, Any],
    resolved_targets: list[dict[str, Any]] | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    action_id = _action_id(action)
    approval = get_apply_v0_dry_run_approval(project_id=project_id, action_id=action_id, db=db)
    if not approval:
        return {"ok": False, "reason": "dry_run_approval_missing", "approval": None}
    expected_action_fingerprint = str(approval.get("action_fingerprint") or "")
    current_action_fingerprint = compute_apply_v0_action_fingerprint(action)
    if expected_action_fingerprint != current_action_fingerprint:
        return {"ok": False, "reason": "candidate_changed_after_approval", "approval": approval}
    if resolved_targets is not None:
        expected_targets = list(approval.get("target_fingerprints") or [])
        current_targets = compute_apply_v0_alt_target_fingerprints_from_resolved(resolved_targets)
        if expected_targets != current_targets:
            return {"ok": False, "reason": "candidate_changed_after_approval", "approval": approval}
    return {"ok": True, "reason": None, "approval": approval}


def _load_apply_v0_mapping(action: dict[str, Any], *, project_id: str, db: Database) -> dict[str, Any] | None:
    page_id = str(action.get("page_id") or "")
    if not page_id:
        return None
    return db["cms_page_mappings"].find_one(
        {"project_id": project_id, "page_id": page_id},
        {"_id": 0, "cms_type": 1, "cms_resource_type": 1, "cms_resource_id": 1},
    )


def _apply_v0_write_policy_block_reason(
    action: dict[str, Any],
    *,
    project_id: str,
    db: Database,
) -> str | None:
    action_type = str(action.get("type") or "")
    if action_type not in APPLY_V0_SUPPORTED_ACTION_TYPES:
        return "unsupported_action_type"
    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"}:
        mapping = _load_apply_v0_mapping(action, project_id=project_id, db=db)
        if mapping is None:
            return "cms_mapping_missing"
        cms_connection = get_cms_connection(project_id, db=db) or {}
        cms_type = str(cms_connection.get("cms_type") or mapping.get("cms_type") or "wordpress")
        resource_type = str(mapping.get("cms_resource_type") or action.get("cms_resource_type") or "page")
        if resource_type == "product_cat":
            seo_provider = str(cms_connection.get("seo_provider") or "").strip().lower()
            ready, _ = is_wordpress_companion_taxonomy_seo_compatible(
                version=str(cms_connection.get("companion_version") or "").strip() or None,
                capabilities=list(cms_connection.get("companion_capabilities") or []),
            )
            if not ready or seo_provider != "yoast":
                return APPLY_V0_TAXONOMY_META_BLOCK_REASON
        policy = resolve_action_write_policy(
            action=action,
            cms_type=cms_type,
            resource_type=resource_type,
            cms_connection=cms_connection,
        )
        if not bool(policy.get("safe")):
            return "write_policy_not_safe"
    if action_type == "ADD_ALT_TEXT":
        policy = resolve_action_write_policy(
            action=action,
            cms_type="wordpress",
            resource_type="media",
            cms_connection=get_cms_connection(project_id, db=db) or {},
        )
        if not bool(policy.get("safe")):
            return "write_policy_not_safe"
    return None


def approve_apply_v0_dry_run(
    *,
    project_id: str,
    action_ids: list[str],
    user_id: str,
    target_fingerprints_by_action: dict[str, list[dict[str, Any]]] | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    cleaned_ids: list[str] = []
    for action_id in action_ids:
        cleaned = str(action_id or "").strip()
        validate_object_id(cleaned, "action_id")
        if cleaned not in cleaned_ids:
            cleaned_ids.append(cleaned)
    if not cleaned_ids or len(cleaned_ids) > APPLY_V0_MAX_DRY_RUN_BATCH:
        raise ValueError(f"Select 1..{APPLY_V0_MAX_DRY_RUN_BATCH} actions for the first dry-run preview.")

    database = _get_db(db)
    action_docs = list(
        database["actions"].find(
            {
                "_id": {"$in": [validate_object_id(action_id, "action_id") for action_id in cleaned_ids]},
                "project_id": project_id,
            }
        )
    )
    by_id = {str(action["_id"]): action for action in action_docs}
    now = _now()
    results: list[dict[str, Any]] = []

    for action_id in cleaned_ids:
        action = by_id.get(action_id)
        if not action:
            results.append({"action_id": action_id, "status": "SKIPPED", "reason": "action_not_found"})
            continue
        action_type = str(action.get("type") or "")
        if action_type not in APPLY_V0_SUPPORTED_ACTION_TYPES:
            results.append({"action_id": action_id, "status": "SKIPPED", "reason": "unsupported_action_type"})
            continue
        if str(action.get("status") or "") != "PROPOSED":
            results.append({"action_id": action_id, "status": "SKIPPED", "reason": "not_waiting_for_review"})
            continue
        quality_gate = action.get("quality_gate") if isinstance(action.get("quality_gate"), dict) else {}
        if action.get("needs_reaudit") or action.get("stale_engine"):
            results.append({"action_id": action_id, "status": "SKIPPED", "reason": "stale_data"})
            continue
        if quality_gate.get("visible") is False or quality_gate.get("payload_safe") is False:
            results.append({"action_id": action_id, "status": "SKIPPED", "reason": "quality_gate_failed"})
            continue
        if quality_gate.get("publish_eligible") is False:
            results.append({"action_id": action_id, "status": "SKIPPED", "reason": "not_publishable_policy"})
            continue
        write_policy_block_reason = _apply_v0_write_policy_block_reason(action, project_id=project_id, db=database)
        if write_policy_block_reason:
            results.append({"action_id": action_id, "status": "SKIPPED", "reason": write_policy_block_reason})
            continue
        target_fingerprints: list[dict[str, Any]] = []
        if action_type == "ADD_ALT_TEXT":
            raw_targets = _raw_alt_targets(action)
            if not raw_targets or not all(
                strong_apply_v0_alt_suggestion(target.get("proposed_alt") or target.get("suggested_alt"))
                for target in raw_targets
            ):
                results.append({"action_id": action_id, "status": "SKIPPED", "reason": "alt_text_suggestion_missing"})
                continue

            target_fingerprints = (
                list((target_fingerprints_by_action or {}).get(action_id) or [])
                or compute_apply_v0_alt_target_fingerprints_from_action(action)
            )
            if not target_fingerprints:
                results.append({"action_id": action_id, "status": "SKIPPED", "reason": "alt_text_targets_missing"})
                continue
        else:
            text_block_reason = apply_v0_text_suggestion_block_reason(_proposed_text(action), action_type=action_type)
            if text_block_reason:
                results.append({"action_id": action_id, "status": "SKIPPED", "reason": text_block_reason})
                continue

        doc = {
            "project_id": project_id,
            "action_id": action_id,
            "action_type": action_type,
            "purpose": APPLY_V0_APPROVAL_PURPOSE,
            "status": APPLY_V0_APPROVAL_STATUS_ACTIVE,
            "user_id": user_id,
            "approved_by": user_id,
            "approved_at": now,
            "action_fingerprint": compute_apply_v0_action_fingerprint(action),
            "target_fingerprints": target_fingerprints,
            "approval_scope": "dry_run_only",
            "batch_limit": APPLY_V0_MAX_DRY_RUN_BATCH,
            "updated_at": now,
        }
        database[COLLECTION_APPLY_V0_APPROVALS].update_one(
            {
                "project_id": project_id,
                "action_id": action_id,
                "purpose": APPLY_V0_APPROVAL_PURPOSE,
            },
            {
                "$set": doc,
                "$setOnInsert": {
                    "created_at": now,
                },
            },
            upsert=True,
        )
        approval = get_apply_v0_dry_run_approval(project_id=project_id, action_id=action_id, db=database)
        results.append(
            {
                "action_id": action_id,
                "status": APPLY_V0_APPROVAL_STATUS_ACTIVE,
                "approval_id": str((approval or {}).get("_id") or ""),
                "dry_run_only": True,
            }
        )

    approved_count = sum(1 for item in results if item["status"] == APPLY_V0_APPROVAL_STATUS_ACTIVE)
    return {
        "project_id": project_id,
        "approved": approved_count,
        "skipped": len(results) - approved_count,
        "max_batch": APPLY_V0_MAX_DRY_RUN_BATCH,
        "results": results,
        "guardrails": [
            "Approval enables preview only.",
            "No WordPress content is changed by this approval.",
            "A separate confirmation is required before any real publish.",
        ],
    }
