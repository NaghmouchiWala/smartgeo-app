from __future__ import annotations

from datetime import datetime
from typing import Any

from pymongo import ReturnDocument
from pymongo.database import Database

from app.services.mongo import get_db
from app.services.utils import utc_now, validate_object_id, with_id


COLLECTION = "confidence_signals"

CONFIDENCE_REVIEW_READY = "REVIEW_READY"
CONFIDENCE_AUTO_DRAFT = "AUTO_DRAFT"
CONFIDENCE_AUTO_PUBLISH_ELIGIBLE = "AUTO_PUBLISH_ELIGIBLE"
CONFIDENCE_DIAGNOSTIC = "DIAGNOSTIC"

DIAGNOSTIC_ACTION_TYPES = {
    "CRAWL_ACCESS_BLOCKER",
    "AI_BOT_ACCESS_POLICY",
    "INTERNAL_LINKING_OPPORTUNITY",
    "CATEGORY_BUSINESS_CONTENT_GAP",
    "PRODUCT_SCHEMA_QUALITY",
}


def _db(db: Database | None = None) -> Database:
    return db if db is not None else get_db()


def _key(
    *,
    project_id: str,
    action_type: str,
    template_fingerprint: str | None,
    cms_type: str | None,
) -> dict[str, str]:
    validate_object_id(project_id, "project_id")
    return {
        "project_id": project_id,
        "action_type": str(action_type or "UNKNOWN"),
        "template_fingerprint": str(template_fingerprint or "sitewide"),
        "cms_type": str(cms_type or "unknown").lower() or "unknown",
    }


def _bump_signal(
    *,
    project_id: str,
    action_type: str,
    template_fingerprint: str | None,
    cms_type: str | None = None,
    counters: dict[str, int],
    last_fields: dict[str, Any] | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    now = utc_now()
    inc = {f"counters.{name}": int(value) for name, value in counters.items() if int(value) != 0}
    set_fields = {
        "updated_at": now,
        **_key(
            project_id=project_id,
            action_type=action_type,
            template_fingerprint=template_fingerprint,
            cms_type=cms_type,
        ),
        **(last_fields or {}),
    }
    doc = _db(db)[COLLECTION].find_one_and_update(
        _key(
            project_id=project_id,
            action_type=action_type,
            template_fingerprint=template_fingerprint,
            cms_type=cms_type,
        ),
        {
            "$set": set_fields,
            "$setOnInsert": {"created_at": now},
            **({"$inc": inc} if inc else {}),
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return with_id(doc) or {}


def record_approval(
    *,
    project_id: str,
    action_type: str,
    template_fingerprint: str | None,
    cms_type: str | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    return _bump_signal(
        project_id=project_id,
        action_type=action_type,
        template_fingerprint=template_fingerprint,
        cms_type=cms_type,
        counters={"approvals": 1},
        last_fields={"last_approval_at": utc_now()},
        db=db,
    )


def record_rejection(
    *,
    project_id: str,
    action_type: str,
    template_fingerprint: str | None,
    cms_type: str | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    return _bump_signal(
        project_id=project_id,
        action_type=action_type,
        template_fingerprint=template_fingerprint,
        cms_type=cms_type,
        counters={"rejections": 1},
        last_fields={"last_rejection_at": utc_now()},
        db=db,
    )


def record_publish_result(
    *,
    project_id: str,
    action_type: str,
    template_fingerprint: str | None,
    verdict: str,
    cms_type: str | None = None,
    measured_at: datetime | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    normalized = str(verdict or "").strip().lower()
    counters: dict[str, int] = {}
    if normalized == "validated":
        counters["validated_publishes"] = 1
    elif normalized == "regressed":
        counters["regressed_publishes"] = 1
    elif normalized == "neutral":
        counters["neutral_publishes"] = 1
    else:
        counters["inconclusive_publishes"] = 1
    return _bump_signal(
        project_id=project_id,
        action_type=action_type,
        template_fingerprint=template_fingerprint,
        cms_type=cms_type,
        counters=counters,
        last_fields={"last_publish_result_at": measured_at or utc_now(), "last_verdict": normalized},
        db=db,
    )


def _counts(signal: dict[str, Any] | None) -> dict[str, int]:
    raw = (signal or {}).get("counters")
    if not isinstance(raw, dict):
        raw = {}
    return {key: int(raw.get(key) or 0) for key in {
        "approvals",
        "rejections",
        "validated_publishes",
        "regressed_publishes",
        "neutral_publishes",
        "inconclusive_publishes",
    }}


def compute_confidence_level(
    *,
    project_id: str,
    action_type: str,
    template_fingerprint: str | None,
    cms_type: str | None = None,
    has_cms: bool = False,
    publishable: bool = False,
    db: Database | None = None,
) -> dict[str, Any]:
    normalized_action_type = str(action_type or "UNKNOWN")
    if normalized_action_type in DIAGNOSTIC_ACTION_TYPES:
        return {
            "level": CONFIDENCE_DIAGNOSTIC,
            "reason": "Diagnostic or business-review recommendation; never auto-publishable.",
        }

    signal = _db(db)[COLLECTION].find_one(
        _key(
            project_id=project_id,
            action_type=normalized_action_type,
            template_fingerprint=template_fingerprint,
            cms_type=cms_type,
        )
    )
    counts = _counts(signal)
    if counts["regressed_publishes"] > 0:
        return {"level": CONFIDENCE_REVIEW_READY, "reason": "Downgraded after a measured regression."}
    if counts["rejections"] >= 3:
        return {"level": CONFIDENCE_DIAGNOSTIC, "reason": "Repeatedly rejected for this template."}
    if publishable and has_cms and counts["validated_publishes"] >= 5:
        return {
            "level": CONFIDENCE_AUTO_PUBLISH_ELIGIBLE,
            "reason": "At least five validated publishes on this template and action type.",
        }
    if has_cms and (counts["approvals"] >= 3 or counts["validated_publishes"] >= 1):
        return {
            "level": CONFIDENCE_AUTO_DRAFT,
            "reason": "Enough approvals or validated publishes to prepare drafts automatically.",
        }
    return {"level": CONFIDENCE_REVIEW_READY, "reason": "Needs human review until this template has proof."}
