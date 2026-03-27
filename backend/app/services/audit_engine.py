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
from app.services.utils import utc_now


ENGINE_VERSION = "1.1"

# ---------------------------------------------------------------------------
# Indexability Status — Logic Gate
# ---------------------------------------------------------------------------
INDEXABILITY_BLOCKED = "BLOCKED"
INDEXABILITY_AT_RISK = "AT_RISK"
INDEXABILITY_INDEXABLE = "INDEXABLE"
_PAYLOAD_DRIVEN_ACTIONS = {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION", "SET_CANONICAL", "ADD_H1"}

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
    if action_type not in _PAYLOAD_DRIVEN_ACTIONS:
        return True

    payload = action.get("payload")
    if not isinstance(payload, dict):
        return False

    proposed = payload.get("proposed")
    if not proposed:
        return False

    current = payload.get("current")
    if isinstance(current, str) and isinstance(proposed, str):
        return current.strip() != proposed.strip()

    return True


def run_audit(features: dict[str, Any]) -> dict[str, Any]:
    """
    Orchestrates the audit:
      - evaluate rules
      - compute score (+ breakdown)
      - determine indexability status (Logic Gate)
      - return normalized payload (no DB here)
    """
    issues_obj, actions_obj = evaluate_rules(features)

    issues = [i.to_dict() for i in issues_obj]
    actions = [a.to_dict() for a in actions_obj]

    # Enrich payloads deterministically (no AI)
    enriched_actions: list[dict[str, Any]] = []
    suppress_actions = should_suppress_action_recommendations(features.get("url"))
    for a in actions:
        if a_type := a.get("type"):
            a["payload"] = build_action_payload(a_type, features) or a.get("payload") or {}
        if suppress_actions:
            continue
        if _has_meaningful_action_payload(a):
            enriched_actions.append(a)

    score, score_breakdown, indexability_status, blocking_issues = compute_score(issues)

    return {
        "page_id": features.get("page_id"),
        "url": features.get("url"),
        "score": score,
        "score_breakdown": score_breakdown,
        "indexability_status": indexability_status,
        "blocking_issues": blocking_issues,
        "issues": issues,
        "actions": enriched_actions,
        "engine_version": ENGINE_VERSION,
        "created_at": utc_now(),
    }
