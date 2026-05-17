# backend/app/services/audit_engine.py
from __future__ import annotations

from typing import Any

from app.services.audit_rules import (
    evaluate_rules,
    SEVERITY_LOW,
    SEVERITY_MEDIUM,
    SEVERITY_HIGH,
    SEVERITY_FATAL,
)
from app.services.action_payloads import build_action_payload
from app.services.action_policy import should_suppress_action_recommendations
from app.services.action_quality import build_action_quality_contract
from app.services.business_context import enrich_action_with_business_context, generate_business_opportunity_actions
from app.services.page_type_inference import infer_page_type_details
from app.services.recommendation_gate import apply_recommendation_gate
from app.services.snapshot_quality import snapshot_quality_from_features
from app.services.utils import utc_now


ENGINE_VERSION = "3.0"

# ---------------------------------------------------------------------------
# Indexability Status — Logic Gate
# ---------------------------------------------------------------------------
INDEXABILITY_BLOCKED = "BLOCKED"
INDEXABILITY_AT_RISK = "AT_RISK"
INDEXABILITY_INDEXABLE = "INDEXABLE"
_PAYLOAD_DRIVEN_ACTIONS = {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION", "SET_CANONICAL", "ADD_H1", "ADD_ALT_TEXT"}
_UNRELIABLE_SNAPSHOT_ISSUE_CODES = {
    "TITLE_MISSING",
    "TITLE_TOO_SHORT",
    "TITLE_TOO_LONG",
    "META_DESCRIPTION_MISSING",
    "META_DESCRIPTION_TOO_SHORT",
    "META_DESCRIPTION_TOO_LONG",
    "CANONICAL_MISSING",
    "CANONICAL_NOT_SELF_REFERENTIAL",
    "MAIN_HEADING_MISSING",
    "LINK_IMAGE_MISSING_ALT",
    "IMAGES_MISSING_ALT",
    "HTML_LANG_MISSING",
    "VIEWPORT_MISSING",
    "JSONLD_MISSING_REQUIRED_PROPS",
}

def _severity_penalty(severity: str) -> int:
    """
    Penalties for the optimization score.
    FATAL issues are excluded from the score — they affect indexability_status only.
    """
    if severity == SEVERITY_HIGH:
        return 15
    if severity == SEVERITY_MEDIUM:
        return 7
    if severity == SEVERITY_LOW:
        return 3
    return 0


def _compute_indexability_status(issues: list[dict[str, Any]]) -> tuple[str, list[dict]]:
    """
    Determine indexability status from fatal/blocking issues.
    Returns (status, blocking_issues_list).
    """
    blocking: list[dict] = []
    has_high = False

    for issue in issues:
        sev = issue.get("severity")
        if sev == SEVERITY_FATAL:
            blocking.append(issue)
        elif sev == SEVERITY_HIGH:
            has_high = True

    if blocking:
        return INDEXABILITY_BLOCKED, blocking
    if has_high:
        return INDEXABILITY_AT_RISK, []
    return INDEXABILITY_INDEXABLE, []


def compute_score(issues: list[dict[str, Any]]) -> tuple[int, dict[str, Any], str, list[dict]]:
    """
    Start at 100, subtract penalties based on issue severity.
    FATAL issues are excluded from score calculation — they only affect indexability_status.
    Apply simple caps per severity to keep score stable on noisy pages.
    Clamp between 0 and 100.

    Returns (score, score_breakdown, indexability_status, blocking_issues).
    """
    # Caps: max number of issues counted per severity (FATAL excluded from score)
    caps = {
        SEVERITY_HIGH: 4,     # up to 4 * 15 = 60
        SEVERITY_MEDIUM: 8,   # up to 8 * 7  = 56
        SEVERITY_LOW: 12,     # up to 12 * 3 = 36
    }

    counted = {
        SEVERITY_HIGH: 0,
        SEVERITY_MEDIUM: 0,
        SEVERITY_LOW: 0,
    }

    penalty_total = 0
    score = 100

    for issue in issues:
        sev = issue.get("severity")

        # FATAL issues don't contribute to optimization score
        if sev == SEVERITY_FATAL:
            continue

        # ignore unknown severities
        if sev not in counted:
            continue

        # enforce cap
        if counted[sev] >= caps[sev]:
            continue

        counted[sev] += 1
        p = _severity_penalty(sev)
        penalty_total += p
        score -= p

    # clamp
    score = max(0, min(score, 100))

    # Compute indexability gate separately
    indexability_status, blocking_issues = _compute_indexability_status(issues)

    score_breakdown = {
        "base": 100,
        "counted_by_severity": dict(counted),
        "caps_by_severity": dict(caps),
        "penalty_total": penalty_total,
        "clamped": score,
    }

    return score, score_breakdown, indexability_status, blocking_issues


def _has_meaningful_action_payload(action: dict[str, Any]) -> bool:
    action_type = action.get("type")
    payload = action.get("payload")
    if not isinstance(payload, dict):
        return False

    if action_type == "ADD_ALT_TEXT":
        items = payload.get("items")
        support_mode = str(payload.get("support_mode") or "").strip().lower()
        if not isinstance(items, list) or not items:
            return False
        if support_mode == "auto_supported":
            targets = payload.get("targets")
            return isinstance(targets, list) and bool(targets)
        return support_mode == "manual_only" or bool(payload.get("manual_only"))

    if action_type not in _PAYLOAD_DRIVEN_ACTIONS:
        return True

    proposed = payload.get("proposed")
    if not proposed:
        return False

    current = payload.get("current")
    if isinstance(current, str) and isinstance(proposed, str):
        return current.strip() != proposed.strip()

    return True


def _split_visible_issues(
    *,
    issues: list[dict[str, Any]],
    snapshot_quality: dict[str, Any],
) -> tuple[bool, str | None, list[dict[str, Any]], list[dict[str, Any]]]:
    snapshot_reliable = bool(snapshot_quality.get("reliable"))
    error_snapshot = bool(snapshot_quality.get("error_snapshot"))
    if snapshot_reliable and not error_snapshot:
        return True, None, issues, []

    reason = "error_snapshot" if error_snapshot else "unreliable_snapshot"
    visible: list[dict[str, Any]] = []
    suppressed: list[dict[str, Any]] = []
    for issue in issues:
        code = str(issue.get("code") or "")
        if error_snapshot or code in _UNRELIABLE_SNAPSHOT_ISSUE_CODES:
            suppressed.append({**issue, "suppression_reason": reason})
        else:
            visible.append(issue)
    return False, reason, visible, suppressed


def run_audit(
    features: dict[str, Any],
    *,
    nlp_signals: dict[str, Any] | None = None,
    cms_mapping: dict[str, Any] | None = None,
    project_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Orchestrates the audit:
      - evaluate rules
      - compute score (+ breakdown)
      - determine indexability status (Logic Gate)
      - return normalized payload (no DB here)
    """
    page_type_details = infer_page_type_details(features=features, cms_mapping=cms_mapping, nlp_signals=nlp_signals)
    audit_features = dict(features)
    audit_features["snapshot_quality"] = snapshot_quality_from_features(audit_features)
    audit_features["page_type"] = page_type_details["page_type"]
    audit_features["page_type_source"] = page_type_details["source"]
    audit_features["page_type_confirmed"] = page_type_details["confirmed"]
    if nlp_signals:
        audit_features.setdefault("intent", nlp_signals.get("intent"))

    issues_obj, actions_obj = evaluate_rules(audit_features)

    raw_issues = [i.to_dict() for i in issues_obj]
    auditable, audit_suppression_reason, visible_issues, suppressed_issues = _split_visible_issues(
        issues=raw_issues,
        snapshot_quality=audit_features["snapshot_quality"],
    )
    issues = visible_issues
    actions = [a.to_dict() for a in actions_obj]
    action_candidates_total = len(actions)
    action_filtered_by_config_total = 0
    action_filtered_by_payload_total = 0
    action_suppressed_total = 0
    action_suppressed_by_gate_total = 0
    suppressed_actions: list[dict[str, Any]] = []
    enabled_action_types = {str(value).strip() for value in (project_config or {}).get("enabled_action_types") or [] if str(value).strip()}
    disabled_action_types = {str(value).strip() for value in (project_config or {}).get("disabled_action_types") or [] if str(value).strip()}

    # Enrich payloads deterministically (no AI)
    enriched_actions: list[dict[str, Any]] = []
    suppress_actions = (
        should_suppress_action_recommendations(audit_features.get("url"))
        or page_type_details["page_type"] == "utility"
    )
    for a in actions:
        action_type = str(a.get("type") or "").strip()
        if enabled_action_types and action_type and action_type not in enabled_action_types:
            action_filtered_by_config_total += 1
            continue
        if action_type and action_type in disabled_action_types:
            action_filtered_by_config_total += 1
            continue
        if a_type := a.get("type"):
            a["payload"] = build_action_payload(
                a_type,
                audit_features,
                nlp_signals=nlp_signals,
                cms_mapping=cms_mapping,
                project_config=project_config,
            ) or a.get("payload") or {}
            a.update(
                build_action_quality_contract(
                    action=a,
                    page_type_details=page_type_details,
                    engine_version=ENGINE_VERSION,
                    features=audit_features,
                )
            )
            a = apply_recommendation_gate(
                action=a,
                features=audit_features,
                page_type_details=page_type_details,
            )
            project_id = str(audit_features.get("project_id") or "").strip()
            if project_id:
                a = enrich_action_with_business_context(
                    action=a,
                    project_id=project_id,
                    features=audit_features,
                )
        if suppress_actions:
            action_suppressed_total += 1
            continue
        quality_gate = a.get("quality_gate") if isinstance(a.get("quality_gate"), dict) else {}
        if quality_gate.get("visible") is False:
            action_suppressed_by_gate_total += 1
            suppressed_actions.append(a)
            continue
        if _has_meaningful_action_payload(a):
            enriched_actions.append(a)
        else:
            action_filtered_by_payload_total += 1

    project_id = str(audit_features.get("project_id") or "").strip()
    if project_id:
        for business_action in generate_business_opportunity_actions(features=audit_features, project_id=project_id):
            enriched_actions.append(business_action)

    score, score_breakdown, indexability_status, blocking_issues = compute_score(visible_issues)

    return {
        "page_id": features.get("page_id"),
        "url": features.get("url"),
        "page_type": page_type_details["page_type"],
        "page_type_source": page_type_details["source"],
        "page_type_confirmed": page_type_details["confirmed"],
        "score": score,
        "score_breakdown": score_breakdown,
        "indexability_status": indexability_status,
        "blocking_issues": blocking_issues,
        "issues": issues,
        "visible_issues": visible_issues,
        "suppressed_issues": suppressed_issues,
        "raw_issues": raw_issues,
        "auditable": auditable,
        "audit_suppression_reason": audit_suppression_reason,
        "actions": enriched_actions,
        "suppressed_actions": suppressed_actions,
        "action_candidates_total": action_candidates_total,
        "action_surfaced_total": len(enriched_actions),
        "action_suppressed_total": action_suppressed_total,
        "action_suppressed_by_gate_total": action_suppressed_by_gate_total,
        "action_filtered_by_config_total": action_filtered_by_config_total,
        "action_filtered_by_payload_total": action_filtered_by_payload_total,
        "engine_version": ENGINE_VERSION,
        "created_at": utc_now(),
    }
