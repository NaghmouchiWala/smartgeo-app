from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any


CORE_SIGNAL_FIELDS = (
    "title",
    "h1",
    "canonical",
    "html_lang",
    "viewport",
)

STRUCTURAL_ACTION_TYPES = {
    "UPDATE_TITLE",
    "ADD_H1",
    "SET_CANONICAL",
    "SET_HTML_LANG",
    "SET_VIEWPORT",
    "ADD_STRUCTURED_DATA",
}

ERROR_SNAPSHOT_HTTP_CODES = {
    "HTTP_401",
    "HTTP_403",
    "HTTP_429",
    "HTTP_500",
    "HTTP_502",
    "HTTP_503",
    "HTTP_504",
    "BLOCKED_BY_WAF",
    "SITE_PROTECTED",
}

ERROR_SNAPSHOT_PATTERNS = (
    re.compile(r"\b(?:bad gateway|error code 50[0234]|502\s*:?\s*bad gateway)\b", re.IGNORECASE),
    re.compile(r"\b(?:cf-ray|attention required|checking your browser)\b", re.IGNORECASE),
    re.compile(r"\b(?:access denied|forbidden|request blocked|blocked by waf|site protected)\b", re.IGNORECASE),
    re.compile(r"\b(?:captcha|verify you are human|unusual traffic)\b", re.IGNORECASE),
    re.compile(r"\b(?:maintenance mode|temporarily unavailable|service unavailable)\b", re.IGNORECASE),
)

CLOUDFLARE_CHALLENGE_PATTERNS = (
    re.compile(r"\bcloudflare\b.{0,160}\b(?:challenge|captcha|blocked|ray id|security check)\b", re.IGNORECASE | re.DOTALL),
    re.compile(r"\b(?:challenge|captcha|blocked|ray id|security check)\b.{0,160}\bcloudflare\b", re.IGNORECASE | re.DOTALL),
)

UNRELIABLE_DEFAULT = {
    "reliable": False,
    "score": 0,
    "reasons": ["missing_snapshot"],
    "fetch_backend": None,
    "render_required": False,
    "thin_html": True,
    "gibberish_score": 1.0,
    "core_signal_count": 0,
    "html_sha256": None,
    "error_snapshot": False,
}


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return default


def _has_value(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return value is not None


def core_signal_count(features: dict[str, Any]) -> int:
    count = sum(1 for field in CORE_SIGNAL_FIELDS if _has_value(features.get(field)))
    if _as_int(features.get("jsonld_items_count")) > 0 or bool(features.get("jsonld_types")):
        count += 1
    return count


def text_gibberish_score(text: str | None) -> float:
    value = str(text or "")
    if not value:
        return 0.0

    sample = value[:20_000]
    if not sample:
        return 0.0

    bad = 0
    printable = 0
    replacement = sample.count("\ufffd")
    for char in sample:
        if char in "\t\r\n":
            printable += 1
            continue
        category = unicodedata.category(char)
        if category.startswith("C"):
            bad += 1
            continue
        printable += 1

    total = max(len(sample), 1)
    control_ratio = bad / total
    replacement_ratio = replacement / total
    printable_ratio = printable / total

    repeated_noise = 0.0
    if re.search(r"(?:[^\w\s]{4,}|[A-Za-z0-9+/]{80,}={0,2})", sample):
        repeated_noise = 0.15

    return round(min(1.0, (control_ratio * 2.5) + (replacement_ratio * 4.0) + repeated_noise + max(0.0, 0.85 - printable_ratio)), 4)


def is_error_snapshot(
    *,
    features: dict[str, Any],
    html: str | None = None,
    error_code: str | None = None,
) -> bool:
    code = str(error_code or features.get("error_code") or "").strip().upper()
    if code in ERROR_SNAPSHOT_HTTP_CODES:
        return True

    text_parts = [
        features.get("title"),
        features.get("h1"),
        features.get("meta_description"),
        features.get("clean_text_excerpt"),
        html[:20_000] if html else None,
    ]
    combined = " ".join(str(part or "") for part in text_parts)
    if not combined.strip():
        return False
    return any(pattern.search(combined) for pattern in ERROR_SNAPSHOT_PATTERNS) or any(
        pattern.search(combined) for pattern in CLOUDFLARE_CHALLENGE_PATTERNS
    )


def evaluate_snapshot_quality(
    features: dict[str, Any] | None,
    *,
    html: str | None = None,
    fetch_backend: str | None = None,
    error_code: str | None = None,
    html_sha256: str | None = None,
) -> dict[str, Any]:
    if not isinstance(features, dict):
        return dict(UNRELIABLE_DEFAULT)

    reasons: list[str] = []
    score = 100

    backend = fetch_backend or features.get("fetch_backend")
    render_required = bool(features.get("render_required")) or str(error_code or features.get("error_code") or "") in {
        "JS_RENDER_BUDGET_EXHAUSTED",
        "JS_RENDER_REQUIRED",
        "RENDER_BUDGET_EXHAUSTED",
        "RENDER_REQUIRED",
    }
    if render_required:
        reasons.append("render_required")
        score -= 70

    html_text = html if html is not None else str(features.get("raw_html") or "")
    error_snapshot = is_error_snapshot(features=features, html=html_text, error_code=error_code)
    if error_snapshot:
        reasons.append("error_snapshot")
        score -= 95

    byte_len = len(html_text.encode("utf-8", errors="ignore")) if html_text else _as_int(features.get("content_length"))
    signals = core_signal_count(features)
    word_count = _as_int(features.get("word_count"))
    thin_html = bool(features.get("thin_html")) or (
        byte_len > 0 and byte_len < 1_200 and signals == 0
    ) or (
        signals == 0 and word_count >= 80
    )
    if thin_html:
        reasons.append("thin_html_or_core_signals_absent")
        score -= 45

    text_for_quality = " ".join(
        str(features.get(key) or "")
        for key in ("title", "h1", "meta_description", "clean_text_excerpt")
    )
    if html_text:
        text_for_quality = f"{text_for_quality} {html_text[:20_000]}"
    gibberish = max(
        text_gibberish_score(text_for_quality),
        float(features.get("gibberish_score") or 0.0),
    )
    if gibberish >= 0.25:
        reasons.append("gibberish_or_binary_like_text")
        score -= 40

    if signals <= 1 and word_count >= 300:
        reasons.append("substantial_text_without_core_seo_signals")
        score -= 25

    if signals >= 3 and not render_required and gibberish < 0.25:
        score += 5

    score = max(0, min(100, score))
    reliable = score >= 65 and not render_required and not thin_html and gibberish < 0.25 and not error_snapshot
    if not reliable and not reasons:
        reasons.append("low_snapshot_quality_score")

    return {
        "reliable": reliable,
        "score": score,
        "reasons": reasons,
        "fetch_backend": backend,
        "render_required": render_required,
        "thin_html": thin_html,
        "gibberish_score": round(gibberish, 4),
        "core_signal_count": signals,
        "html_sha256": html_sha256 or features.get("html_sha256") or (hashlib.sha256(html_text.encode("utf-8", errors="ignore")).hexdigest() if html_text else None),
        "error_snapshot": error_snapshot,
    }


def snapshot_quality_from_features(features: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(features, dict):
        return dict(UNRELIABLE_DEFAULT)
    quality = features.get("snapshot_quality")
    if isinstance(quality, dict) and "reliable" in quality:
        error_snapshot = bool(quality.get("error_snapshot")) or is_error_snapshot(features=features)
        if error_snapshot:
            reasons = list(quality.get("reasons") or [])
            if "error_snapshot" not in reasons:
                reasons.append("error_snapshot")
            return {
                **quality,
                "reliable": False,
                "score": min(_as_int(quality.get("score")), 0),
                "reasons": reasons,
                "error_snapshot": True,
            }
        return quality
    return evaluate_snapshot_quality(features)


def is_snapshot_reliable(features: dict[str, Any] | None) -> bool:
    quality = snapshot_quality_from_features(features)
    return bool(quality.get("reliable"))
