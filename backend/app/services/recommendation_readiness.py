from __future__ import annotations

from typing import Any

from app.services.apply_v0 import (
    APPLY_V0_SUPPORTED_ACTION_TYPES,
    apply_v0_text_suggestion_block_reason,
    compute_apply_v0_alt_target_fingerprints_from_action,
    strong_apply_v0_alt_suggestion,
)
from app.services.meta_description_quality_policy import META_DESCRIPTION_MIN_CANDIDATE_SCORE


READINESS_ALL = "ALL"
READINESS_NEEDS_APPROVAL = "NEEDS_APPROVAL"
READINESS_CAN_PUBLISH = "CAN_PUBLISH"
READINESS_NEEDS_SETUP = "NEEDS_SETUP"
READINESS_MANUAL_WORK = "MANUAL_WORK"
READINESS_SAFETY_CHECKS = "SAFETY_CHECKS"
READINESS_DONE = "DONE"

READINESS_FILTERS = {
    READINESS_ALL,
    READINESS_NEEDS_APPROVAL,
    READINESS_CAN_PUBLISH,
    READINESS_NEEDS_SETUP,
    READINESS_MANUAL_WORK,
    READINESS_SAFETY_CHECKS,
}

_MANUAL_REVIEW_ACTION_TYPES = {
    "PRODUCT_SCHEMA_QUALITY",
    "ADD_STRUCTURED_DATA",
    "ADD_FAQ_SCHEMA",
    "ADD_H1",
    "SET_CANONICAL",
}

_DRAFT_QUALITY_BLOCK_REASONS = {
    "weak_proposed_text",
    "meta_description_generic",
    "meta_description_unverified_claim",
    "meta_description_entity_mismatch",
    "meta_description_too_short",
    "meta_description_title_like",
    "meta_description_quality_score_low",
    "meta_description_quality_score_missing",
}


def normalize_readiness_filter(value: str | None) -> str | None:
    cleaned = str(value or "").strip().upper()
    if not cleaned or cleaned == READINESS_ALL:
        return None
    if cleaned not in READINESS_FILTERS:
        raise ValueError("Invalid readiness")
    return cleaned


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _manual_only(action: dict[str, Any]) -> bool:
    payload = _dict(action.get("payload"))
    business = _dict(action.get("business_context"))
    action_plan = _dict(business.get("action_plan"))
    return (
        action.get("automation_level") == "manual_only"
        or action_plan.get("automation_level") == "manual_only"
        or payload.get("manual_only") is True
        or payload.get("support_mode") == "manual_only"
    )


def _measurement_ready(action: dict[str, Any]) -> bool:
    metrics = _dict(action.get("gsc_metrics"))
    return any(metrics.get(key) is not None for key in ("clicks", "impressions", "position"))


def _proposed_text(action: dict[str, Any]) -> str:
    payload = _dict(action.get("payload"))
    proposed = payload.get("proposed")
    if proposed is None:
        proposed = payload.get("value")
    return str(proposed or "").strip()


def _candidate_score(payload: dict[str, Any]) -> float | None:
    try:
        return float(payload.get("candidate_score"))
    except (TypeError, ValueError):
        return None


def _meta_description_quality_block_reason(action_type: str, payload: dict[str, Any], status: str) -> str | None:
    if action_type != "UPDATE_META_DESCRIPTION" or status != "PROPOSED":
        return None
    score = _candidate_score(payload)
    if score is None:
        return "meta_description_quality_score_missing"
    if score < META_DESCRIPTION_MIN_CANDIDATE_SCORE:
        return "meta_description_quality_score_low"
    return None


def _apply_v0_payload_block_reason(action: dict[str, Any]) -> str | None:
    action_type = str(action.get("type") or "")
    payload = _dict(action.get("payload"))
    if action_type not in APPLY_V0_SUPPORTED_ACTION_TYPES:
        return "unsupported_action_type"
    if action_type == "ADD_ALT_TEXT":
        targets = payload.get("targets")
        if not isinstance(targets, list) or not targets:
            return "alt_text_targets_missing"
        if not all(
            isinstance(target, dict)
            and strong_apply_v0_alt_suggestion(target.get("proposed_alt") or target.get("suggested_alt"))
            for target in targets
        ):
            return "alt_text_suggestion_missing"
        if not compute_apply_v0_alt_target_fingerprints_from_action(action):
            return "alt_text_targets_missing"
        return None
    return apply_v0_text_suggestion_block_reason(_proposed_text(action), action_type=action_type)


def _readiness(
    *,
    bucket: str,
    label: str,
    detail: str,
    next_step: str,
    reasons: list[str],
    action: dict[str, Any],
    ready_to_publish: bool = False,
    reviewable: bool = False,
    needs_setup: bool = False,
    manual_work: bool = False,
    safety_blocked: bool = False,
) -> dict[str, Any]:
    return {
        "bucket": bucket,
        "label": label,
        "detail": detail,
        "next_step": next_step,
        "reason_codes": reasons,
        "reviewable": reviewable,
        "ready_to_publish": ready_to_publish,
        "needs_setup": needs_setup,
        "manual_work": manual_work,
        "safety_blocked": safety_blocked,
        "measurement_ready": _measurement_ready(action),
    }


def _setup_detail(reason: str) -> tuple[str, str]:
    if reason == "cms_mapping_missing":
        return "SmartGEO has not matched this page to a WordPress item yet.", "Match page in WordPress"
    if reason == "write_policy_not_safe":
        return "The current WordPress setup does not expose a safe write target for this change.", "Check WordPress setup"
    if reason == "alt_text_targets_missing":
        return "SmartGEO has not matched the image to a WordPress media item yet.", "Match image in WordPress"
    if reason == "alt_text_suggestion_missing":
        return "The alt text suggestion is not specific enough to publish safely.", "Improve alt text"
    if reason == "weak_proposed_text":
        return "The proposed text is too weak for the controlled publish workflow.", "Improve draft"
    if reason == "meta_description_generic":
        return "The meta description is too generic for a safe publish test.", "Improve meta description"
    if reason == "meta_description_unverified_claim":
        return "The meta description mentions a claim SmartGEO cannot verify yet.", "Use verified facts only"
    if reason == "meta_description_entity_mismatch":
        return "The meta description does not match the page closely enough.", "Fix page-specific draft"
    if reason in {"meta_description_too_short", "meta_description_title_like"}:
        return "The meta description needs a clearer page-specific summary.", "Improve meta description"
    if reason == "meta_description_quality_score_missing":
        return "The meta description needs a quality score before review.", "Refresh draft"
    if reason == "meta_description_quality_score_low":
        return "The meta description is not specific enough for review yet.", "Improve meta description"
    return "WordPress is not ready to publish this change automatically yet.", "Resolve WordPress setup"


def classify_recommendation_readiness(action: dict[str, Any]) -> dict[str, Any]:
    """Classify the customer-visible execution path for one recommendation.

    This is intentionally separate from the final publish guards. It explains
    where the recommendation sits before the execution engine performs its own
    dry-run and write-policy checks.
    """
    action_type = str(action.get("type") or "")
    status = str(action.get("status") or "PROPOSED")
    quality_gate = _dict(action.get("quality_gate"))
    payload = _dict(action.get("payload"))
    policy = _dict(action.get("write_policy"))
    safe_policy = bool(policy.get("safe"))

    if status == "APPLIED":
        return _readiness(
            bucket=READINESS_DONE,
            label="Published",
            detail="This recommendation has already been applied.",
            next_step="Review result later",
            reasons=[],
            action=action,
            ready_to_publish=False,
        )

    if status == "REJECTED":
        return _readiness(
            bucket=READINESS_DONE,
            label="Rejected",
            detail="This recommendation was rejected and is not in the publish queue.",
            next_step="Reopen if needed",
            reasons=["rejected"],
            action=action,
            manual_work=True,
        )

    if action.get("needs_reaudit") is True or action.get("stale_engine") is True:
        return _readiness(
            bucket=READINESS_SAFETY_CHECKS,
            label="Needs fresh scan",
            detail="The recommendation was created from older evidence.",
            next_step="Scan again",
            reasons=["stale_data"],
            action=action,
            safety_blocked=True,
        )

    if quality_gate.get("visible") is False or action.get("snapshot_reliable") is False:
        return _readiness(
            bucket=READINESS_SAFETY_CHECKS,
            label="Hidden by safety checks",
            detail="The page evidence is not reliable enough for a customer-facing action.",
            next_step="Refresh evidence",
            reasons=["quality_gate_failed"],
            action=action,
            safety_blocked=True,
        )

    if quality_gate.get("payload_safe") is False or action.get("payload_safe") is False:
        return _readiness(
            bucket=READINESS_SAFETY_CHECKS,
            label="Safety check failed",
            detail="The proposed change is not safe enough to approve in bulk.",
            next_step="Regenerate change",
            reasons=["payload_unsafe"],
            action=action,
            safety_blocked=True,
        )

    if _manual_only(action) or action_type in _MANUAL_REVIEW_ACTION_TYPES or payload.get("schema_preview"):
        label = "Product Schema preview" if action_type == "PRODUCT_SCHEMA_QUALITY" else "Manual work"
        detail = (
            "Product Schema publishing is not enabled from this workflow."
            if action_type == "PRODUCT_SCHEMA_QUALITY"
            else "This recommendation is useful, but SmartGEO should not publish it automatically yet."
        )
        return _readiness(
            bucket=READINESS_MANUAL_WORK,
            label=label,
            detail=detail,
            next_step="Review manually",
            reasons=["manual_review_required"],
            action=action,
            manual_work=True,
        )

    if quality_gate.get("publish_eligible") is False or action.get("publish_eligible") is False:
        detail, next_step = _setup_detail("not_publishable_policy")
        return _readiness(
            bucket=READINESS_NEEDS_SETUP,
            label="WordPress setup",
            detail=detail,
            next_step=next_step,
            reasons=["not_publishable_policy"],
            action=action,
            needs_setup=True,
        )

    if action_type in APPLY_V0_SUPPORTED_ACTION_TYPES and not safe_policy:
        reason = "cms_mapping_missing" if not policy else "write_policy_not_safe"
        detail, next_step = _setup_detail(reason)
        return _readiness(
            bucket=READINESS_NEEDS_SETUP,
            label="WordPress setup",
            detail=detail,
            next_step=next_step,
            reasons=[reason],
            action=action,
            needs_setup=True,
        )

    if action_type not in APPLY_V0_SUPPORTED_ACTION_TYPES:
        return _readiness(
            bucket=READINESS_MANUAL_WORK,
            label="Manual task",
            detail="This recommendation is useful, but it is not part of the controlled publish workflow yet.",
            next_step="Review manually",
            reasons=["manual_work_required"],
            action=action,
            manual_work=True,
        )

    apply_v0_block_reason = _apply_v0_payload_block_reason(action)
    if apply_v0_block_reason:
        detail, next_step = _setup_detail(apply_v0_block_reason)
        if apply_v0_block_reason in _DRAFT_QUALITY_BLOCK_REASONS:
            return _readiness(
                bucket=READINESS_SAFETY_CHECKS,
                label="Needs better draft",
                detail=detail,
                next_step=next_step,
                reasons=[apply_v0_block_reason],
                action=action,
                safety_blocked=True,
            )
        return _readiness(
            bucket=READINESS_NEEDS_SETUP,
            label="WordPress setup",
            detail=detail,
            next_step=next_step,
            reasons=[apply_v0_block_reason],
            action=action,
            needs_setup=True,
        )

    meta_quality_block_reason = _meta_description_quality_block_reason(action_type, payload, status)
    if meta_quality_block_reason:
        detail, next_step = _setup_detail(meta_quality_block_reason)
        return _readiness(
            bucket=READINESS_SAFETY_CHECKS,
            label="Needs better draft",
            detail=detail,
            next_step=next_step,
            reasons=[meta_quality_block_reason],
            action=action,
            safety_blocked=True,
        )

    if status == "APPROVED" and safe_policy:
        return _readiness(
            bucket=READINESS_CAN_PUBLISH,
            label="Ready for Publish",
            detail="Approved and eligible for a final preview before publishing.",
            next_step="Preview in Publish",
            reasons=[],
            action=action,
            ready_to_publish=True,
        )

    if status == "PROPOSED":
        return _readiness(
            bucket=READINESS_NEEDS_APPROVAL,
            label="Needs review",
            detail="Review the recommendation before it can enter the publish workflow.",
            next_step="Approve if correct",
            reasons=[],
            action=action,
            reviewable=True,
        )

    return _readiness(
        bucket=READINESS_MANUAL_WORK,
        label="Reviewed",
        detail="This recommendation is not waiting for a publishing action.",
        next_step="Open details",
        reasons=["not_in_review_queue"],
        action=action,
        manual_work=True,
    )


def readiness_matches(action: dict[str, Any], readiness: str | None) -> bool:
    normalized = normalize_readiness_filter(readiness)
    if normalized is None:
        return True
    current = _dict(action.get("execution_readiness")) or classify_recommendation_readiness(action)
    return current.get("bucket") == normalized
