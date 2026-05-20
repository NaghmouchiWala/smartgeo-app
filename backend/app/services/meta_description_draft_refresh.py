from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pymongo.database import Database

from app.models.page_features import utc_now
from app.services.action_payloads import build_action_payload
from app.services.apply_v0 import strong_apply_v0_text_suggestion
from app.services.mongo import get_db
from app.services.utils import validate_object_id


REFRESH_VERSION = "meta_description_draft_refresh_2026_05_20"


def _db(db: Database | None = None) -> Database:
    return db if db is not None else get_db()


def _payload(action: Mapping[str, Any]) -> dict[str, Any]:
    value = action.get("payload")
    return dict(value) if isinstance(value, dict) else {}


def _proposed_text(payload: Mapping[str, Any]) -> str:
    proposed = payload.get("proposed")
    if proposed is None:
        proposed = payload.get("value")
    return str(proposed or "").strip()


def refresh_meta_description_drafts(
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

    query = {
        "project_id": project_id,
        "type": "UPDATE_META_DESCRIPTION",
        "status": "PROPOSED",
    }
    cursor = actions.find(query).sort("_id", 1)
    if limit:
        cursor = cursor.limit(int(limit))

    scanned = 0
    already_ready = 0
    missing_features = 0
    no_candidate = 0
    still_weak = 0
    changed = 0
    samples: list[dict[str, Any]] = []

    for action in cursor:
        scanned += 1
        action_id = action.get("_id")
        payload = _payload(action)
        current_proposed = _proposed_text(payload)
        if strong_apply_v0_text_suggestion(current_proposed, action_type="UPDATE_META_DESCRIPTION"):
            already_ready += 1
            continue

        page_id = action.get("page_id") or ((action.get("target") or {}).get("page_id"))
        features = features_col.find_one({"project_id": project_id, "page_id": page_id}) if page_id else None
        if not features:
            missing_features += 1
            continue

        refreshed_payload = build_action_payload("UPDATE_META_DESCRIPTION", features)
        if not refreshed_payload:
            no_candidate += 1
            continue

        refreshed_proposed = _proposed_text(refreshed_payload)
        if not strong_apply_v0_text_suggestion(refreshed_proposed, action_type="UPDATE_META_DESCRIPTION"):
            still_weak += 1
            continue
        if refreshed_proposed == current_proposed:
            still_weak += 1
            continue

        changed += 1
        if len(samples) < 20:
            samples.append(
                {
                    "action_id": str(action_id),
                    "url": action.get("url") or (features or {}).get("url"),
                    "before": current_proposed,
                    "after": refreshed_proposed,
                }
            )

        if apply and action_id is not None:
            next_payload = dict(payload)
            next_payload["proposed"] = refreshed_proposed
            actions.update_one(
                {"_id": action_id, "project_id": project_id},
                {
                    "$set": {
                        "payload": next_payload,
                        "updated_at": utc_now(),
                    }
                },
            )

    report = {
        "version": REFRESH_VERSION,
        "project_id": project_id,
        "mode": "apply" if apply else "dry-run",
        "scanned": scanned,
        "already_ready": already_ready,
        "missing_features": missing_features,
        "no_candidate": no_candidate,
        "still_weak": still_weak,
        "changed": changed,
        "samples": samples,
    }
    if apply:
        migration_log.insert_one(
            {
                "version": REFRESH_VERSION,
                "project_id": project_id,
                "mode": report["mode"],
                "counts": {
                    key: report[key]
                    for key in ("scanned", "already_ready", "missing_features", "no_candidate", "still_weak", "changed")
                },
                "created_at": utc_now(),
            }
        )
    return report
