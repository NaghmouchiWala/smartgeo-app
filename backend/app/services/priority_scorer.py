"""
Priority Score Engine — Sprint 4

Computes a ROI-oriented priority score (0-100) for SEO actions.
Higher score = fix this first for maximum business impact.

import warnings is used to mark the legacy v1 functions as deprecated.

FORMULA:
    PRIORITY_SCORE = normalize_0_100(
        (log(clicks+1) + 0.5×log(impressions+1)) × opportunity_factor × severity × ease
    )

DESIGN DECISIONS:
    - CTR is ignored (too noisy, varies by query intent).
    - Impressions are used as demand/opportunity signal.
    - Position factor peaks at 4-15 (quick wins zone), not at position 1.
    - Score is capped to 0-100 for UI consistency.

CONSTANTS (configurable per site profile):
    _OPPORTUNITY_PEAK: Position where opportunity is highest. Default 8.0.
                       - E-commerce generic: 8
                       - Local SEO: lower (3-5)
                       - Long-tail content: higher (10-15)
    _OPPORTUNITY_SIGMA: Spread of the Gaussian curve. Default 6.0.
    _RAW_SCORE_CAP: Raw score that maps to 100. Default 15.0.
                    - Small blog: ~5
                    - Medium e-commerce: ~15
                    - High-traffic site: ~30-50
"""
from __future__ import annotations

import math
from typing import Any


SEVERITY_LOW = "LOW"
SEVERITY_MEDIUM = "MEDIUM"
SEVERITY_HIGH = "HIGH"

# --- Configurable constants ---
# See module docstring for guidance on tuning.

_OPPORTUNITY_PEAK = 8.0   # Position with highest ROI opportunity
_OPPORTUNITY_SIGMA = 6.0  # Gaussian spread (wider = more positions considered)
_RAW_SCORE_CAP = 15.0     # Raw score that normalizes to 100
_ALT_PLACEHOLDER_MEDIA_MARKERS = {
    "avatar",
    "badge",
    "blank",
    "default",
    "favicon",
    "icon",
    "loader",
    "loading",
    "logo",
    "payment",
    "placeholder",
    "sprite",
    "spinner",
}


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _opportunity_factor(position: float | int | None) -> float:
    """
    ROI-oriented position factor.
    - Positions 4-15 are the "quick wins" zone (highest factor).
    - Position 1-3: already good, marginal gain → lower factor.
    - Position >20: harder to move, diminishing factor.
    - None/missing: fallback 0.2 so pages aren't excluded.

    Uses a Gaussian-like curve peaking around position 8.
    """
    if position is None:
        return 0.2  # fallback for partial GSC data
    try:
        p = float(position)
    except (TypeError, ValueError):
        return 0.2
    if p <= 0:
        return 0.2
    if p > 50:
        p = 50.0
    # Gaussian centered on _OPPORTUNITY_PEAK
    factor = math.exp(-((p - _OPPORTUNITY_PEAK) ** 2) / (2 * _OPPORTUNITY_SIGMA ** 2))
    return round(max(0.05, factor), 4)


def _severity_weight(severity: str | None) -> float:
    """
    Simple, explainable mapping.
    """
    if severity == SEVERITY_HIGH:
        return 1.0
    if severity == SEVERITY_MEDIUM:
        return 0.6
    if severity == SEVERITY_LOW:
        return 0.3
    return 0.4  # unknown defaults to a modest weight


def _ease_weight(ease_of_fix: str | None) -> float:
    """
    Encourage quick wins. Values are strings like: EASY, MEDIUM, HARD.
    """
    if not ease_of_fix:
        return 0.8
    e = ease_of_fix.upper()
    if e == "EASY":
        return 1.0
    if e == "MEDIUM":
        return 0.7
    if e == "HARD":
        return 0.4
    return 0.8


def _extract_action_severity(action: dict[str, Any] | None) -> str | None:
    if not action:
        return None
    source_rule = action.get("source_rule")
    if isinstance(source_rule, dict):
        raw = source_rule.get("severity")
        if isinstance(raw, str):
            normalized = raw.strip().upper()
            if normalized in {SEVERITY_LOW, SEVERITY_MEDIUM, SEVERITY_HIGH}:
                return normalized

    action_type = str(action.get("type") or "")
    if action_type in {"UPDATE_TITLE", "ADD_H1", "SET_CANONICAL", "ADD_FAQ_SCHEMA", "ADD_STRUCTURED_DATA"}:
        return SEVERITY_HIGH
    if action_type in {"UPDATE_META_DESCRIPTION", "ADD_CITATION_SOURCES", "UPDATE_CONTENT_FRESHNESS"}:
        return SEVERITY_MEDIUM
    return SEVERITY_LOW


def _gsc_opportunity_component(gsc_metrics: dict[str, Any] | None) -> float:
    if not gsc_metrics:
        return 0.35

    position = gsc_metrics.get("position")
    impressions = gsc_metrics.get("impressions")
    clicks = gsc_metrics.get("clicks")

    try:
        pos = float(position) if position is not None else None
    except (TypeError, ValueError):
        pos = None

    if pos is None:
        position_factor = 0.5
    elif pos <= 3:
        position_factor = 0.2
    elif pos <= 10:
        position_factor = 0.8
    elif pos <= 20:
        position_factor = 1.0
    elif pos <= 40:
        position_factor = 0.6
    else:
        position_factor = 0.3

    try:
        imp = max(0.0, float(impressions or 0.0))
    except (TypeError, ValueError):
        imp = 0.0
    try:
        clk = max(0.0, float(clicks or 0.0))
    except (TypeError, ValueError):
        clk = 0.0

    impressions_factor = _clamp01(math.log(imp + 1.0) / 8.0)
    clicks_factor = _clamp01(math.log(clk + 1.0) / 6.0)
    return _clamp01((position_factor * 0.6) + (impressions_factor * 0.25) + (clicks_factor * 0.15))


def _geo_improvement_component(
    action: dict[str, Any] | None,
    geo_signals: dict[str, Any] | None,
) -> float:
    if geo_signals and "geo_total_score" in geo_signals:
        try:
            geo_total = float(geo_signals.get("geo_total_score", 0.0))
            return _clamp01((100.0 - geo_total) / 100.0)
        except (TypeError, ValueError):
            pass

    context = (action or {}).get("geo_score_context") if action else None
    if isinstance(context, dict):
        raw_score = context.get("score_value")
        try:
            score_value = float(raw_score)
            if score_value > 1.0:
                score_value = score_value / 100.0
            return _clamp01(1.0 - score_value)
        except (TypeError, ValueError):
            pass

    return 0.4


def _freshness_component(
    action: dict[str, Any] | None,
    geo_signals: dict[str, Any] | None,
) -> float:
    if geo_signals and geo_signals.get("freshness_score") is not None:
        try:
            freshness = float(geo_signals.get("freshness_score", 0.0))
            return _clamp01(1.0 - freshness)
        except (TypeError, ValueError):
            pass

    action_type = str((action or {}).get("type") or "")
    if action_type == "UPDATE_CONTENT_FRESHNESS":
        return 1.0
    return 0.3


def _intent_component(nlp_signals: dict[str, Any] | None) -> float:
    intent = str((nlp_signals or {}).get("intent") or "").lower()
    if intent in {"faq", "guide", "blog"}:
        return 1.0
    if intent in {"support", "other"}:
        return 0.8
    if intent == "category":
        return 0.7
    if intent == "product":
        return 0.6
    return 0.7


def _page_type_fit_component(action: dict[str, Any] | None) -> float:
    page_type = str((action or {}).get("page_type") or "").lower()
    if page_type in {"product", "category", "article", "guide", "support", "landing"}:
        return 1.0
    if page_type == "other":
        return 0.7
    if page_type == "utility":
        return 0.2
    return 0.5


def _confidence_component(action: dict[str, Any] | None) -> float:
    confidence = str((action or {}).get("recommendation_confidence") or "").upper()
    if confidence == "HIGH":
        return 1.0
    if confidence == "MEDIUM":
        return 0.7
    if confidence == "LOW":
        return 0.35
    return 0.5


def _write_policy_component(action: dict[str, Any] | None) -> float:
    write_policy = (action or {}).get("write_policy")
    if not isinstance(write_policy, dict):
        return 0.6
    mode = str(write_policy.get("mode") or "").lower()
    if mode == "auto_safe":
        return 1.0
    if mode == "companion_enhanced":
        return 0.85
    if mode == "manual_review":
        return 0.45
    return 0.6


def _quality_gate_component(action: dict[str, Any] | None) -> float:
    quality_gate = (action or {}).get("quality_gate")
    if not isinstance(quality_gate, dict):
        return 1.0
    if quality_gate.get("visible") is False:
        return 0.0
    score = 1.0
    if quality_gate.get("snapshot_reliable") is False:
        score *= 0.35
    if quality_gate.get("payload_safe") is False:
        score *= 0.2
    if quality_gate.get("publish_eligible") is False:
        score *= 0.7
    return _clamp01(score)


def _title_value_component(action: dict[str, Any] | None) -> float:
    if str((action or {}).get("type") or "") != "UPDATE_TITLE":
        return 0.5
    raw_value = (action or {}).get("title_value_score")
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return 0.5
    return _clamp01(value / 100.0)


def _action_value_component(action: dict[str, Any] | None, gsc_metrics: dict[str, Any] | None) -> float:
    action_type = str((action or {}).get("type") or "")
    page_type = str((action or {}).get("page_type") or "").lower()
    try:
        has_gsc = bool(gsc_metrics and float(gsc_metrics.get("impressions") or 0) > 0)
    except (TypeError, ValueError):
        has_gsc = False

    if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"} and page_type in {"product", "category"}:
        return 1.0 if has_gsc else 0.85
    if action_type == "ADD_ALT_TEXT" and page_type in {"product", "category"}:
        return 0.7
    if action_type in {"PRODUCT_SCHEMA_QUALITY", "ADD_STRUCTURED_DATA"} and page_type == "product":
        return 0.75
    if action_type in {"ADD_H1", "SET_CANONICAL"}:
        return 0.65
    if action_type in {"SET_HTML_LANG", "SET_VIEWPORT"}:
        return 0.18
    if action_type in {"ADD_TLDR_SUMMARY", "ADD_TABLE_OF_CONTENTS", "ADD_DEFINITION_LIST"}:
        return 0.35 if not has_gsc else 0.55
    if action_type in {"ADD_CITATION_SOURCES", "ADD_STATISTICS", "ADD_AUTHOR_EXPERTISE", "UPDATE_CONTENT_FRESHNESS"}:
        return 0.45 if not has_gsc else 0.65
    return 0.5


def _has_measurable_gsc(gsc_metrics: dict[str, Any] | None) -> bool:
    if not gsc_metrics:
        return False
    try:
        return float(gsc_metrics.get("impressions") or 0) > 0
    except (TypeError, ValueError):
        return False


def _generic_unmeasured_multiplier(action: dict[str, Any] | None, gsc_metrics: dict[str, Any] | None) -> float:
    """
    Keep generic GEO/content cleanup visible, but stop unmeasured generic items
    from outranking commerce recommendations with concrete page value.
    """
    if _has_measurable_gsc(gsc_metrics):
        return 1.0

    action_type = str((action or {}).get("type") or "")
    if action_type in {"ADD_TLDR_SUMMARY", "ADD_TABLE_OF_CONTENTS", "ADD_DEFINITION_LIST"}:
        return 0.72
    if action_type in {"ADD_CITATION_SOURCES", "ADD_STATISTICS", "ADD_AUTHOR_EXPERTISE"}:
        return 0.88
    return 1.0


def _alt_text_actionability_multiplier(action: dict[str, Any] | None) -> float:
    if str((action or {}).get("type") or "") != "ADD_ALT_TEXT":
        return 1.0
    payload = (action or {}).get("payload")
    if not isinstance(payload, dict):
        return 0.7
    raw_items = payload.get("targets") if isinstance(payload.get("targets"), list) and payload.get("targets") else payload.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        return 0.65

    usable = 0
    decorative = 0
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        src = str(item.get("img_src") or "").lower()
        filename = src.rsplit("/", 1)[-1].split("?", 1)[0]
        if any(marker in filename for marker in _ALT_PLACEHOLDER_MEDIA_MARKERS):
            decorative += 1
            continue
        suggestion = str(item.get("suggested_alt") or item.get("proposed_alt") or "").strip()
        if len(suggestion) >= 4:
            usable += 1

    total = max(1, usable + decorative)
    if decorative and usable == 0:
        return 0.35
    if decorative / total >= 0.5:
        return 0.55
    if usable <= 0:
        return 0.65
    return 1.0


def calculate_priority_score_v2(
    *,
    action: dict[str, Any],
    gsc_metrics: dict[str, Any] | None = None,
    geo_signals: dict[str, Any] | None = None,
    nlp_signals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Smart Priority v2 combines severity + GSC + GEO + freshness + intent.

    score_raw = (
        severity_component * 0.22
        + gsc_opportunity_component * 0.20
        + geo_improvement_component * 0.20
        + freshness_component * 0.08
        + intent_component * 0.08
        + confidence_component * 0.12
        + page_type_fit_component * 0.05
        + write_policy_component * 0.05
        + title_value_component * 0.05
    )
    """
    severity = _extract_action_severity(action)
    severity_component = _severity_weight(severity)
    gsc_component = _gsc_opportunity_component(gsc_metrics)
    geo_component = _geo_improvement_component(action, geo_signals)
    freshness_component = _freshness_component(action, geo_signals)
    intent_component = _intent_component(nlp_signals)
    confidence_component = _confidence_component(action)
    page_type_fit_component = _page_type_fit_component(action)
    write_policy_component = _write_policy_component(action)
    title_value_component = _title_value_component(action)
    quality_gate_component = _quality_gate_component(action)
    action_value_component = _action_value_component(action, gsc_metrics)
    generic_unmeasured_multiplier = _generic_unmeasured_multiplier(action, gsc_metrics)
    alt_text_actionability_multiplier = _alt_text_actionability_multiplier(action)

    raw = (
        (severity_component * 0.13)
        + (gsc_component * 0.18)
        + (geo_component * 0.13)
        + (freshness_component * 0.06)
        + (intent_component * 0.06)
        + (confidence_component * 0.10)
        + (page_type_fit_component * 0.04)
        + (write_policy_component * 0.05)
        + (title_value_component * 0.04)
        + (quality_gate_component * 0.06)
        + (action_value_component * 0.15)
    )
    raw *= generic_unmeasured_multiplier
    raw *= alt_text_actionability_multiplier
    raw = _clamp01(raw)
    score = round(raw * 100.0, 2)
    return {
        "score": score,
        "raw_score": round(raw, 4),
        "components": {
            "severity_component": round(severity_component, 4),
            "gsc_opportunity_component": round(gsc_component, 4),
            "geo_improvement_component": round(geo_component, 4),
            "freshness_component": round(freshness_component, 4),
            "intent_component": round(intent_component, 4),
            "recommendation_confidence_component": round(confidence_component, 4),
            "page_type_fit_component": round(page_type_fit_component, 4),
            "write_policy_component": round(write_policy_component, 4),
            "title_value_component": round(title_value_component, 4),
            "quality_gate_component": round(quality_gate_component, 4),
            "action_value_component": round(action_value_component, 4),
            "generic_unmeasured_multiplier": round(generic_unmeasured_multiplier, 4),
            "alt_text_actionability_multiplier": round(alt_text_actionability_multiplier, 4),
        },
    }


def calculate_priority_score(
    *,
    clicks: float | int | None,
    impressions: float | int | None,
    ctr: float | None,  # NOTE: ignored by design (too noisy for prioritization)
    position: float | int | None,
    severity: str | None,
    ease_of_fix: str | None,
) -> dict[str, Any]:
    """
    .. deprecated:: Sprint 8.5
       Use :func:`calculate_priority_score_v2` which adds GEO, freshness
       and intent components.

    PRIORITY_SCORE (0-100) = normalized(
        (log(clicks+1) + 0.5*log(impressions+1)) × opportunity_factor × severity × ease
    )

    - clicks: proven value (from GSC).
    - impressions: demand/opportunity signal (weights 0.5× clicks).
    - ctr: **ignored by design** — CTR is too noisy and varies by query intent.
    - position: ROI opportunity factor (peaks at 4-15).
    - severity: issue criticality.
    - ease_of_fix: quick wins favored.

    FALLBACK: When no GSC data exists, uses severity-only baseline scoring:
    - HIGH: 35-50 (prioritize critical issues even without traffic data)
    - MEDIUM: 20-35
    - LOW: 10-20

    Returns dict with 'score' (0-100) and 'raw_score' for debugging.
    Adjust _RAW_SCORE_CAP if scoring feels off for your traffic profile.
    """
    import warnings
    warnings.warn(
        "calculate_priority_score is deprecated; use calculate_priority_score_v2",
        DeprecationWarning,
        stacklevel=2,
    )
    _ = ctr  # explicitly unused

    c = 0.0 if clicks is None else max(0.0, float(clicks))
    imp = 0.0 if impressions is None else max(0.0, float(impressions))

    opp_factor = _opportunity_factor(position)
    sev_w = _severity_weight(severity)
    ease_w = _ease_weight(ease_of_fix)

    # Traffic component: clicks (proven) + impressions (potential)
    traffic_component = math.log(c + 1.0) + 0.5 * math.log(imp + 1.0)

    # NO GSC DATA FALLBACK: Use severity-only baseline
    # This ensures new pages (no GSC) still get meaningful priority scores
    if c == 0.0 and imp == 0.0:
        # Baseline scores by severity (independent of traffic)
        if severity == SEVERITY_HIGH:
            base_score = 42.5  # Range 35-50
        elif severity == SEVERITY_MEDIUM:
            base_score = 27.5  # Range 20-35
        elif severity == SEVERITY_LOW:
            base_score = 15.0  # Range 10-20
        else:
            base_score = 10.0  # Unknown severity

        # Apply ease factor to modulate within range
        score = base_score * ease_w
        score = round(min(100.0, max(0.0, score)), 2)
        
        return {"score": score, "raw_score": round(score / 10.0, 4)}

    # NORMAL PATH: GSC data exists, use full formula
    raw_score = traffic_component * opp_factor * sev_w * ease_w

    # Normalize to 0-100 using configurable cap
    score = min(100.0, (raw_score / _RAW_SCORE_CAP) * 100.0)
    score = round(max(0.0, score), 2)

    return {"score": score, "raw_score": round(raw_score, 4)}


def explain_priority(
    *,
    clicks: float | int | None,
    impressions: float | int | None,
    position: float | int | None,
    severity: str | None,
    ease_of_fix: str | None,
) -> dict[str, Any]:
    """
    .. deprecated:: Sprint 8.5
       Use :func:`calculate_priority_score_v2` which includes full breakdown.

    Full breakdown for UI/debug, including final score.
    """
    import warnings
    warnings.warn(
        "explain_priority is deprecated; use calculate_priority_score_v2",
        DeprecationWarning,
        stacklevel=2,
    )
    result = calculate_priority_score(
        clicks=clicks,
        impressions=impressions,
        ctr=None,
        position=position,
        severity=severity,
        ease_of_fix=ease_of_fix,
    )
    return {
        "score": result["score"],
        "raw_score": result["raw_score"],
        "clicks": clicks,
        "impressions": impressions,
        "position": position,
        "opportunity_factor": _opportunity_factor(position),
        "severity": severity,
        "severity_weight": _severity_weight(severity),
        "ease_of_fix": ease_of_fix,
        "ease_weight": _ease_weight(ease_of_fix),
    }
