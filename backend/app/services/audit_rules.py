# backend/app/services/audit_rules.py
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any, Optional


# ---- Public "enums" (strings for API stability) ----
SEVERITY_LOW = "LOW"
SEVERITY_MEDIUM = "MEDIUM"
SEVERITY_HIGH = "HIGH"

# Action types (standardized, stable)
ACTION_UPDATE_TITLE = "UPDATE_TITLE"
ACTION_UPDATE_META_DESCRIPTION = "UPDATE_META_DESCRIPTION"
ACTION_ADD_ALT_TEXT = "ADD_ALT_TEXT"
ACTION_SET_CANONICAL = "SET_CANONICAL"
ACTION_SET_HTML_LANG = "SET_HTML_LANG"
ACTION_SET_VIEWPORT = "SET_VIEWPORT"
ACTION_ADD_H1 = "ADD_H1"


@dataclass
class Issue:
    code: str
    severity: str
    message: str
    evidence: dict[str, Any] = field(default_factory=dict)
    fix_hint: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ActionProposal:
    """
    Proposed change (NOT applied). This will later be mapped to CMS connector.
    """
    type: str
    target: dict[str, Any]                 # e.g. {"page_id": "...", "url": "..."}
    payload: dict[str, Any] = field(default_factory=dict)  # e.g. {"title": "..."}
    rationale: Optional[str] = None        # why this is proposed

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _ratio(n: int, d: int) -> float:
    if d <= 0:
        return 0.0
    return n / d


def evaluate_rules(features: dict[str, Any]) -> tuple[list[Issue], list[ActionProposal]]:
    """
    Input: extracted features document (dict from DB)
    Output:
      - issues[]: list of Issue
      - actions[]: list of ActionProposal (proposed, pending validation)
    """
    issues: list[Issue] = []
    actions: list[ActionProposal] = []

    page_id = features.get("page_id")
    url = features.get("url")

    target = {"page_id": page_id, "url": url}

    title = features.get("title")
    title_len = int(features.get("title_length") or 0)

    meta_desc = features.get("meta_description")
    meta_desc_len = int(features.get("meta_description_length") or 0)

    canonical = features.get("canonical")
    robots_meta = (features.get("robots_meta") or "").lower()

    h1_count = int(features.get("h1_count") or 0)

    images_total = int(features.get("images_total") or 0)
    images_missing_alt = int(features.get("images_missing_alt") or 0)
    missing_alt_ratio = _ratio(images_missing_alt, images_total)

    html_lang = features.get("html_lang")
    viewport = features.get("viewport")

    # ---- RULES ----

    # Title
    if not title:
        issues.append(Issue(
            code="TITLE_MISSING",
            severity=SEVERITY_HIGH,
            message="Missing <title> tag.",
            evidence={"title": title},
            fix_hint="Add a concise, descriptive title (roughly 30–60 chars).",
        ))
        actions.append(ActionProposal(
            type=ACTION_UPDATE_TITLE,
            target=target,
            payload={},  # suggestion later (can be filled by NLP/LLM)
            rationale="Page has no title; titles are critical for SEO and CTR.",
        ))
    else:
        if title_len < 15:
            issues.append(Issue(
                code="TITLE_TOO_SHORT",
                severity=SEVERITY_MEDIUM,
                message="Title is too short.",
                evidence={"title_length": title_len, "title": title},
                fix_hint="Expand title to be more descriptive (roughly 30–60 chars).",
            ))
            actions.append(ActionProposal(
                type=ACTION_UPDATE_TITLE,
                target=target,
                payload={},
                rationale="Short titles may underperform; propose improving relevance.",
            ))
        elif title_len > 60:
            issues.append(Issue(
                code="TITLE_TOO_LONG",
                severity=SEVERITY_MEDIUM,
                message="Title is too long (may be truncated in SERP).",
                evidence={"title_length": title_len, "title": title},
                fix_hint="Shorten title to ~60 chars while keeping main keywords.",
            ))
            actions.append(ActionProposal(
                type=ACTION_UPDATE_TITLE,
                target=target,
                payload={},
                rationale="Long titles may truncate; propose shortening.",
            ))

    # Meta description
    if not meta_desc:
        issues.append(Issue(
            code="META_DESCRIPTION_MISSING",
            severity=SEVERITY_MEDIUM,
            message="Missing meta description.",
            evidence={"meta_description": meta_desc},
            fix_hint="Add a unique meta description (roughly 70–160 chars).",
        ))
        actions.append(ActionProposal(
            type=ACTION_UPDATE_META_DESCRIPTION,
            target=target,
            payload={},
            rationale="Meta description impacts CTR; propose adding one.",
        ))
    else:
        if meta_desc_len < 50:
            issues.append(Issue(
                code="META_DESCRIPTION_TOO_SHORT",
                severity=SEVERITY_LOW,
                message="Meta description is too short.",
                evidence={"meta_description_length": meta_desc_len, "meta_description": meta_desc},
                fix_hint="Expand description to ~70–160 chars with a clear value proposition.",
            ))
            actions.append(ActionProposal(
                type=ACTION_UPDATE_META_DESCRIPTION,
                target=target,
                payload={},
                rationale="Short descriptions may reduce CTR; propose improvement.",
            ))
        elif meta_desc_len > 160:
            issues.append(Issue(
                code="META_DESCRIPTION_TOO_LONG",
                severity=SEVERITY_LOW,
                message="Meta description is too long (may be truncated).",
                evidence={"meta_description_length": meta_desc_len, "meta_description": meta_desc},
                fix_hint="Shorten description to ~70–160 chars.",
            ))
            actions.append(ActionProposal(
                type=ACTION_UPDATE_META_DESCRIPTION,
                target=target,
                payload={},
                rationale="Long descriptions may truncate; propose shortening.",
            ))

    # Canonical
    if not canonical:
        issues.append(Issue(
            code="CANONICAL_MISSING",
            severity=SEVERITY_MEDIUM,
            message="Missing canonical URL.",
            evidence={"canonical": canonical},
            fix_hint="Set a canonical URL to reduce duplication risk.",
        ))
        actions.append(ActionProposal(
            type=ACTION_SET_CANONICAL,
            target=target,
            payload={},  # later: { "canonical": url }
            rationale="Canonical helps consolidate signals and avoid duplicates.",
        ))

    # Robots
    if "noindex" in robots_meta:
        issues.append(Issue(
            code="ROBOTS_NOINDEX",
            severity=SEVERITY_HIGH,
            message="Page is set to noindex.",
            evidence={"robots_meta": features.get("robots_meta")},
            fix_hint="Remove 'noindex' if the page should be indexed.",
        ))
        # We don't propose auto-actions for robots yet (higher risk)

    # Headings
    if h1_count == 0:
        issues.append(Issue(
            code="H1_MISSING",
            severity=SEVERITY_HIGH,
            message="Missing H1 heading.",
            evidence={"h1_count": h1_count},
            fix_hint="Add a single H1 that matches the page intent.",
        ))
        actions.append(ActionProposal(
            type=ACTION_ADD_H1,
            target=target,
            payload={},
            rationale="Missing H1 hurts on-page structure; propose adding one relevant H1.",
        ))
    elif h1_count > 1:
        issues.append(Issue(
            code="MULTIPLE_H1",
            severity=SEVERITY_LOW,
            message="Multiple H1 headings found.",
            evidence={"h1_count": h1_count},
            fix_hint="Keep one primary H1 to clarify page structure.",
        ))

    # Images alt
    if images_total > 0:
        if missing_alt_ratio >= 0.5 and images_missing_alt >= 3:
            issues.append(Issue(
                code="IMAGES_MISSING_ALT_HIGH",
                severity=SEVERITY_MEDIUM,
                message="Many images are missing alt attributes.",
                evidence={
                    "images_total": images_total,
                    "images_missing_alt": images_missing_alt,
                    "missing_alt_ratio": round(missing_alt_ratio, 3),
                },
                fix_hint="Add descriptive alt text to important images (accessibility + SEO).",
            ))
            actions.append(ActionProposal(
                type=ACTION_ADD_ALT_TEXT,
                target=target,
                payload={},  # later: list of image selectors/src to update
                rationale="Alt text improves accessibility and image SEO.",
            ))
        elif images_missing_alt > 0:
            issues.append(Issue(
                code="IMAGES_MISSING_ALT",
                severity=SEVERITY_LOW,
                message="Some images are missing alt attributes.",
                evidence={
                    "images_total": images_total,
                    "images_missing_alt": images_missing_alt,
                    "missing_alt_ratio": round(missing_alt_ratio, 3),
                },
                fix_hint="Add alt text where relevant, especially for product/hero images.",
            ))

    # html lang
    if not html_lang:
        issues.append(Issue(
            code="HTML_LANG_MISSING",
            severity=SEVERITY_LOW,
            message="Missing <html lang=\"...\"> attribute.",
            evidence={"html_lang": html_lang},
            fix_hint="Set the correct language (e.g., en, fr, ar).",
        ))
        actions.append(ActionProposal(
            type=ACTION_SET_HTML_LANG,
            target=target,
            payload={},  # later: {"lang": "en"}
            rationale="Language helps accessibility and correct SERP localization.",
        ))

    # viewport
    if not viewport:
        issues.append(Issue(
            code="VIEWPORT_MISSING",
            severity=SEVERITY_LOW,
            message="Missing meta viewport (mobile friendliness).",
            evidence={"viewport": viewport},
            fix_hint="Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.",
        ))
        actions.append(ActionProposal(
            type=ACTION_SET_VIEWPORT,
            target=target,
            payload={},
            rationale="Viewport impacts mobile experience and SEO signals.",
        ))

    return issues, actions
