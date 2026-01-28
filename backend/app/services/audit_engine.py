# backend/app/services/audit_engine.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.audit_rules import (
    evaluate_rules,
    SEVERITY_LOW,
    SEVERITY_MEDIUM,
    SEVERITY_HIGH,
)
from app.services.action_payloads import build_action_payload


ENGINE_VERSION = "1.0"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _severity_penalty(severity: str) -> int:
    """
    Penalties are intentionally simple and explainable.
    """
    if severity == SEVERITY_HIGH:
        return 15
    if severity == SEVERITY_MEDIUM:
        return 7
    if severity == SEVERITY_LOW:
        return 3
    return 0


def compute_score(issues: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    """
    Start at 100, subtract penalties based on issue severity.
    Apply simple caps per severity to keep score stable on noisy pages.
    Clamp between 0 and 100.
    Returns (score, score_breakdown).
    """
    # Caps: max number of issues counted per severity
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
    if score < 0:
        score = 0
    if score > 100:
        score = 100

    score_breakdown = {
        "base": 100,
        "counted_by_severity": dict(counted),
        "caps_by_severity": dict(caps),
        "penalty_total": penalty_total,
        "clamped": score,
    }

    return score, score_breakdown


def run_audit(features: dict[str, Any]) -> dict[str, Any]:
    """
    Orchestrates the audit:
      - evaluate rules
      - compute score (+ breakdown)
      - return normalized payload (no DB here)
    """
    issues_obj, actions_obj = evaluate_rules(features)

    issues = [i.to_dict() for i in issues_obj]
    actions = [a.to_dict() for a in actions_obj]

    # Enrich payloads deterministically (no AI)
    for a in actions:
        a_type = a.get("type")
        if a_type:
            a["payload"] = build_action_payload(a_type, features) or a.get("payload") or {}

    score, score_breakdown = compute_score(issues)

    return {
        "page_id": features.get("page_id"),
        "url": features.get("url"),
        "score": score,
        "score_breakdown": score_breakdown,
        "issues": issues,
        "actions": actions,
        "engine_version": ENGINE_VERSION,
        "created_at": _utc_now(),
    }
