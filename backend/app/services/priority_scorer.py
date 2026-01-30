"""
Priority Score Engine — Sprint 4

Computes a ROI-oriented priority score (0-100) for SEO actions.
Higher score = fix this first for maximum business impact.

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
    except Exception:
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
    Full breakdown for UI/debug, including final score.
    """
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
