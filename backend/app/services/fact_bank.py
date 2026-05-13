from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse


FactBank = dict[str, Any]


def _clean_text(value: Any, *, max_len: int = 240) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    text = re.sub(r"\s+", " ", text)
    if len(text) > max_len:
        return text[: max_len - 1].rstrip() + "..."
    return text


def _confidence_from_score(score: Any, *, default: str = "medium") -> str:
    try:
        value = float(score or 0)
    except (TypeError, ValueError):
        return default
    if value >= 0.8:
        return "high"
    if value >= 0.45:
        return "medium"
    return "low"


def _add_fact(
    facts: dict[str, dict[str, str]],
    field: str,
    value: Any,
    *,
    source: str,
    confidence: str,
    max_len: int = 240,
) -> None:
    cleaned = _clean_text(value, max_len=max_len)
    if not cleaned:
        return
    facts[field] = {"value": cleaned, "source": source, "confidence": confidence}


def _jsonld_types(features: dict[str, Any]) -> list[str]:
    raw = features.get("jsonld_types")
    if not isinstance(raw, list):
        return []
    result: list[str] = []
    for item in raw:
        text = _clean_text(item, max_len=80)
        if text and text not in result:
            result.append(text)
    return result[:12]


def _category_from_url(url: str | None) -> str | None:
    try:
        parts = [part for part in urlparse(str(url or "")).path.strip("/").split("/") if part]
    except Exception:
        return None
    generic = {
        "categorie",
        "categorie-produit",
        "category",
        "product",
        "products",
        "produit",
        "shop",
        "store",
    }
    for part in parts:
        lower = part.lower()
        if lower in generic or lower.isdigit() or len(lower) > 40:
            continue
        if lower.count("-") > 5:
            continue
        return re.sub(r"[-_]+", " ", part).strip().title()
    return None


def build_fact_bank(features: dict[str, Any] | None) -> FactBank:
    """Build a conservative, explainable fact bank from persisted page features.

    The V0 bank only records facts that can be tied to explicit crawl signals.
    Ambiguous commercial fields are blocked instead of inferred.
    """
    source = features if isinstance(features, dict) else {}
    facts: dict[str, dict[str, Any]] = {}
    blocked_facts: list[dict[str, str]] = []

    page_type = source.get("page_type")
    page_type_confidence = _confidence_from_score(source.get("page_type_confidence"))
    _add_fact(
        facts,
        "page_type",
        page_type,
        source=str(source.get("page_type_source") or "page_type_inference"),
        confidence=page_type_confidence,
        max_len=80,
    )
    _add_fact(facts, "canonical_url", source.get("canonical") or source.get("url"), source="canonical", confidence="high")
    _add_fact(facts, "title", source.get("title"), source="html_title", confidence="high")
    _add_fact(facts, "meta_description", source.get("meta_description"), source="meta_description", confidence="high")
    _add_fact(facts, "h1", source.get("h1"), source="h1", confidence="high")

    jsonld_types = _jsonld_types(source)
    if jsonld_types:
        facts["schema_types"] = {"value": jsonld_types, "source": "jsonld", "confidence": "high"}

    if page_type == "product":
        _add_fact(facts, "product_name", source.get("h1") or source.get("title"), source="h1", confidence="high")
    if page_type == "category":
        _add_fact(
            facts,
            "category",
            source.get("h1") or _category_from_url(source.get("url")),
            source="h1_or_url",
            confidence="medium",
        )
    elif _category_from_url(source.get("url")):
        _add_fact(facts, "category", _category_from_url(source.get("url")), source="url_path", confidence="low")

    _add_fact(facts, "brand", source.get("brand"), source="structured_or_cms_field", confidence="high")

    snapshot_quality = source.get("snapshot_quality") if isinstance(source.get("snapshot_quality"), dict) else {}
    if snapshot_quality:
        facts["snapshot_quality"] = {
            "value": "trusted" if snapshot_quality.get("reliable") else "untrusted",
            "source": "snapshot_quality",
            "confidence": "high",
        }

    for field in ("price", "stock", "delivery", "promo"):
        if not source.get(field):
            blocked_facts.append({"field": field, "reason": "not_visible_or_conflicting"})

    return {"facts": facts, "blocked_facts": blocked_facts, "version": "fact_bank_v0"}


def strong_fact_values(fact_bank: FactBank, *, exclude_low_confidence: bool = True) -> dict[str, Any]:
    facts = fact_bank.get("facts") if isinstance(fact_bank, dict) else {}
    if not isinstance(facts, dict):
        return {}
    values: dict[str, Any] = {}
    for key, fact in facts.items():
        if not isinstance(fact, dict):
            continue
        if exclude_low_confidence and fact.get("confidence") == "low":
            continue
        values[key] = fact.get("value")
    return values
