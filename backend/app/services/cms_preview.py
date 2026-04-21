from __future__ import annotations

import json
from difflib import unified_diff
from typing import Any


def _action_to_field(action_type: str) -> str | None:
    mapping = {
        "UPDATE_TITLE": "title",
        "UPDATE_META_DESCRIPTION": "meta_description",
        "ADD_H1": "content",
        "ADD_STRUCTURED_DATA": "structured_data",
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
    if field == "structured_data":
        value = cms_current.get("structured_data")
        if value is None:
            value = cms_current.get("jsonld")
        if isinstance(value, dict):
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        return str(value or "")
    value = cms_current.get(field, "")
    return str(value or "")


def generate_preview(
    *,
    cms_current: dict[str, Any],
    approved_actions: list[dict[str, Any]],
    companion_seo_current: dict[str, Any] | None = None,
) -> dict[str, Any]:
    changes: list[dict[str, Any]] = []
    warnings: list[str] = []
    safe_to_apply = True
    for action in approved_actions:
        if action.get("status") != "APPROVED":
            continue
        action_type = str(action.get("type") or "")
        field = _action_to_field(action_type)
        if not field:
            continue

        payload = action.get("payload") or {}
        write_policy = action.get("write_policy") if isinstance(action.get("write_policy"), dict) else {}
        if str(write_policy.get("mode") or "") == "manual_review" or not bool(write_policy.get("safe", True)):
            safe_to_apply = False
            warning = str(write_policy.get("warning") or "").strip()
            if warning:
                warnings.append(warning)
        proposed_value = payload.get("proposed")
        if proposed_value is None:
            proposed_value = payload.get("jsonld") if action_type == "ADD_STRUCTURED_DATA" else payload.get("value")
        if action_type == "ADD_STRUCTURED_DATA" and isinstance(proposed_value, dict):
            proposed = json.dumps(proposed_value, ensure_ascii=False, sort_keys=True)
        else:
            proposed = str(proposed_value or "")
        write_target = str(write_policy.get("write_target") or "")
        preview_field = field
        if write_target == "companion_seo_title":
            current = str((companion_seo_current or {}).get("seo_title") or "")
            preview_field = "seo_title"
        elif write_target == "companion_seo_meta_description":
            current = str((companion_seo_current or {}).get("meta_description") or "")
            preview_field = "meta_description"
        else:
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
                "field": preview_field,
                "current": current,
                "proposed": proposed,
                "diff": diff_lines,
                "action_id": str(action.get("id") or action.get("_id") or ""),
                "action_type": action_type,
                "mode": write_policy.get("mode"),
                "write_target": write_policy.get("write_target"),
                "warning": write_policy.get("warning"),
                "provider": write_policy.get("provider"),
                "applies_to_visible_content": bool(write_policy.get("applies_to_visible_content")),
            }
        )

    return {
        "changes": changes,
        "total_changes": len(changes),
        "safe_to_apply": safe_to_apply and all(bool(change.get("diff")) for change in changes),
        "warnings": warnings,
    }
