from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse


_HEX_RE = re.compile(r"^[a-f0-9]{8,}$", re.IGNORECASE)
_SKU_RE = re.compile(r"^[a-z]{1,8}-?\d{2,}[a-z0-9-]*$", re.IGNORECASE)
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+){1,}$", re.IGNORECASE)
_DYNAMIC_QUERY_KEYS = {"id", "p", "page_id", "product_id", "variant", "sku"}
_DYNAMIC_PARENT_SEGMENTS = {
    "article",
    "articles",
    "blog",
    "category",
    "categories",
    "collection",
    "collections",
    "p",
    "page",
    "post",
    "posts",
    "product",
    "products",
}


def _normalize_page_type(page_type: str | None) -> str:
    normalized = str(page_type or "other").strip().lower()
    return normalized or "other"


def _is_dynamic_segment(segment: str) -> bool:
    value = segment.strip()
    if not value:
        return False
    if value.isdigit():
        return True
    if _HEX_RE.match(value):
        return True
    if _SKU_RE.match(value):
        return True
    if _SLUG_RE.match(value):
        return True
    return False


def detect_template_fingerprint(url: str | None, page_type: str | None = None) -> str:
    """Return a stable page-template identity from URL shape and inferred page type."""
    normalized_type = _normalize_page_type(page_type)
    try:
        parsed = urlparse(str(url or ""))
    except Exception:
        parsed = urlparse("")

    path = re.sub(r"/+", "/", parsed.path or "/").rstrip("/") or "/"
    segments = [segment for segment in path.split("/") if segment]
    pattern_segments = []
    for index, segment in enumerate(segments):
        previous = segments[index - 1].lower() if index > 0 else ""
        pattern_segments.append(
            "{slug}" if _is_dynamic_segment(segment) or previous in _DYNAMIC_PARENT_SEGMENTS else segment.lower()
        )
    pattern = "/" + "/".join(pattern_segments) if pattern_segments else "/"

    query_keys = sorted(
        key
        for key in (parsed.query or "").split("&")
        if key and key.split("=", 1)[0].lower() in _DYNAMIC_QUERY_KEYS
    )
    query_suffix = ""
    if query_keys:
        query_suffix = "?" + "&".join(sorted({key.split("=", 1)[0].lower() for key in query_keys}))
    return f"{normalized_type}__{pattern}{query_suffix}"


def build_template_group_key(
    *,
    action: dict[str, Any],
    business_context: dict[str, Any] | None = None,
    features: dict[str, Any] | None = None,
) -> str:
    action_type = str(action.get("type") or "").strip() or "UNKNOWN"
    context = business_context or {}
    page_type = (
        action.get("page_type")
        or (features or {}).get("page_type")
        or ((context.get("evidence") or {}).get("quality") or {}).get("page_type")
        or "other"
    )
    url = action.get("url") or (features or {}).get("url") or ((action.get("target") or {}).get("url"))
    template = str(context.get("template_fingerprint") or action.get("template_fingerprint") or "")
    if not template:
        template = detect_template_fingerprint(url, str(page_type or "other"))
    outcome = str(context.get("outcome") or "template_impact")
    category = str(context.get("category") or "technical_improvement")
    return f"{template}::{outcome}::{category}::{action_type}"
