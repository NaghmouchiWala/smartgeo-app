from __future__ import annotations

from difflib import unified_diff
from typing import Any


def _action_to_field(action_type: str) -> str | None:
    mapping = {
        "UPDATE_TITLE": "title",
        "UPDATE_META_DESCRIPTION": "meta_description",
        "ADD_H1": "content",
        "SET_CANONICAL": "canonical_url",
        "UPDATE_ROBOTS": "robots",
        # ADD_ALT_TEXT is intentionally excluded here. Its manual-only / media-target
        # preview is rendered in the action drawer, not as a generic CMS content diff.
    }
    return mapping.get(action_type)


def _extract_field_value(cms_current: dict[str, Any], field: str) -> str:
    if field == "title":
        title = cms_current.get("title", "")
        if isinstance(title, dict):
            return str(title.get("rendered") or "")
        return str(title or "")
    if field == "content":
        content = cms_current.get("content", "")
        if isinstance(content, dict):
            return str(content.get("rendered") or "")
        return str(content or "")
    if field == "meta_description":
        # Check SEO plugin meta fields first (Yoast, then Rank Math),
        # falling back to excerpt. This must stay in sync with
        # _extract_current_field_value() in execution_engine.py.
        meta = cms_current.get("meta")
        if isinstance(meta, dict):
            yoast = meta.get("_yoast_wpseo_metadesc")
            rankmath = meta.get("rank_math_description")
            if yoast:
                return str(yoast)
            if rankmath:
                return str(rankmath)
        excerpt = cms_current.get("excerpt", "")
        if isinstance(excerpt, dict):
            return str(excerpt.get("rendered") or "")
        return str(excerpt or "")
    value = cms_current.get(field, "")
    return str(value or "")


def generate_preview(
    *,
    cms_current: dict[str, Any],
    approved_actions: list[dict[str, Any]],
) -> dict[str, Any]:
    changes: list[dict[str, Any]] = []
    for action in approved_actions:
        if action.get("status") != "APPROVED":
            continue
        action_type = str(action.get("type") or "")
        field = _action_to_field(action_type)
        if not field:
            continue

        payload = action.get("payload") or {}
        proposed_value = payload.get("proposed")
        if proposed_value is None:
            proposed_value = payload.get("value")
        proposed = str(proposed_value or "")
        current = _extract_field_value(cms_current, field)
        if current == proposed:
            continue

        diff_lines = list(
            unified_diff(
                current.splitlines(),
                proposed.splitlines(),
                fromfile="current",
                tofile="proposed",
                lineterm="",
            )
        )
        changes.append(
            {
                "field": field,
                "current": current,
                "proposed": proposed,
                "diff": diff_lines,
                "action_id": str(action.get("id") or action.get("_id") or ""),
                "action_type": action_type,
            }
        )

    return {
        "changes": changes,
        "total_changes": len(changes),
        "safe_to_apply": all(bool(change.get("diff")) for change in changes),
    }
