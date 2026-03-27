# backend/app/services/audit_rules.py
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any, Optional


# ---- Public "enums" (strings for API stability) ----
SEVERITY_LOW = "LOW"
SEVERITY_MEDIUM = "MEDIUM"
SEVERITY_HIGH = "HIGH"
SEVERITY_FATAL = "FATAL"

# Action types (standardized, stable)
ACTION_UPDATE_TITLE = "UPDATE_TITLE"
ACTION_UPDATE_META_DESCRIPTION = "UPDATE_META_DESCRIPTION"
ACTION_ADD_ALT_TEXT = "ADD_ALT_TEXT"
ACTION_SET_CANONICAL = "SET_CANONICAL"
ACTION_SET_HTML_LANG = "SET_HTML_LANG"
ACTION_SET_VIEWPORT = "SET_VIEWPORT"
ACTION_ADD_H1 = "ADD_H1"

# ---------------------------------------------------------------------------
# JSON-LD required properties per @type (Google Rich Results requirements)
# Keys = Schema.org @type, Values = set of required property names
# ---------------------------------------------------------------------------
JSONLD_REQUIRED_PROPS: dict[str, set[str]] = {
    "Product": {"name", "image"},
    "Article": {"headline"},
    "NewsArticle": {"headline"},
    "BlogPosting": {"headline"},
    "FAQPage": {"mainEntity"},
    "JobPosting": {"title", "description", "hiringOrganization"},
    "Recipe": {"name", "image"},
    "Event": {"name", "startDate", "location"},
    "LocalBusiness": {"name", "address"},
    "HowTo": {"name", "step"},
    "VideoObject": {"name", "uploadDate", "thumbnailUrl"},
}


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
    return 0.0 if d <= 0 else n / d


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
    canonical_normalized = features.get("canonical_normalized")
    page_url_normalized = features.get("page_url_normalized")
    robots_meta = (features.get("robots_meta") or "").lower()

    h1_count = int(features.get("h1_count") or 0)

    images_total = int(features.get("images_total") or 0)
    images_missing_alt = int(features.get("images_missing_alt") or 0)
    links_images_missing_alt = int(features.get("links_images_missing_alt") or 0)

    html_lang = features.get("html_lang")
    viewport = features.get("viewport")

    jsonld_objects: list[dict] = features.get("jsonld_objects") or []

    # ---- RULES ----

    # ================================================================
    # INDEXABILITY GATE — Fatal / blocking rules first
    # ================================================================

    # Indexing Signal Conflict: canonical pointing elsewhere + noindex = contradictory
    has_noindex = "noindex" in robots_meta
    has_cross_canonical = (
        canonical_normalized is not None
        and page_url_normalized is not None
        and canonical_normalized != page_url_normalized
    )
    if has_noindex and has_cross_canonical:
        issues.append(Issue(
            code="INDEXING_SIGNAL_CONFLICT",
            severity=SEVERITY_FATAL,
            message="Contradictory indexing signals: page has noindex AND a canonical pointing to a different URL.",
            evidence={
                "robots_meta": features.get("robots_meta"),
                "canonical": canonical,
                "canonical_normalized": canonical_normalized,
                "page_url_normalized": page_url_normalized,
            },
            fix_hint=(
                "This sends conflicting signals to Google. If the page should be indexed, "
                "remove noindex. If it should not, remove the cross-canonical. "
                "Verify this is not an intentional consolidation strategy."
            ),
        ))

    # Robots noindex
    if has_noindex:
        issues.append(Issue(
            code="ROBOTS_NOINDEX",
            severity=SEVERITY_HIGH,
            message="Page is set to noindex — it will be excluded from search results.",
            evidence={"robots_meta": features.get("robots_meta")},
            fix_hint="Remove 'noindex' if the page should be indexed.",
        ))
        # We don't propose auto-actions for robots yet (higher risk)

    # ================================================================
    # CORE SEO RULES — Optimization layer
    # ================================================================

    # Title
    if not title:
        issues.append(Issue(
            code="TITLE_MISSING",
            severity=SEVERITY_HIGH,
            message="Missing <title> tag. Google will auto-generate a title from page content.",
            evidence={"title": title},
            fix_hint="Add a concise, descriptive title (roughly 30–60 chars).",
        ))
        actions.append(ActionProposal(
            type=ACTION_UPDATE_TITLE,
            target=target,
            payload={},
            rationale="Page has no title; titles are critical for SEO and CTR.",
        ))
    elif title_len < 15:
        issues.append(Issue(
            code="TITLE_TOO_SHORT",
            severity=SEVERITY_LOW,
            message="Title is very short — may underperform in search results.",
            evidence={"title_length": title_len, "title": title},
            fix_hint="Expand title to be more descriptive (roughly 30–60 chars).",
        ))
        actions.append(ActionProposal(
            type=ACTION_UPDATE_TITLE,
            target=target,
            payload={},
            rationale="Short titles may reduce CTR; propose improving relevance.",
        ))
    elif title_len > 60:
        issues.append(Issue(
            code="TITLE_TOO_LONG",
            severity=SEVERITY_LOW,
            message="Title may be truncated in SERP (CTR impact, not a ranking penalty).",
            evidence={"title_length": title_len, "title": title},
            fix_hint="Shorten title to ~60 chars to control how it appears in search results.",
        ))
        actions.append(ActionProposal(
            type=ACTION_UPDATE_TITLE,
            target=target,
            payload={},
            rationale="Long titles may truncate in SERP; propose shortening for CTR.",
        ))

    # Meta description
    if not meta_desc:
        issues.append(Issue(
            code="META_DESCRIPTION_MISSING",
            severity=SEVERITY_MEDIUM,
            message="Missing meta description. Google will generate a snippet from page content.",
            evidence={"meta_description": meta_desc},
            fix_hint="Add a unique meta description (roughly 70–160 chars).",
        ))
        actions.append(ActionProposal(
            type=ACTION_UPDATE_META_DESCRIPTION,
            target=target,
            payload={},
            rationale="Meta description impacts CTR; propose adding one.",
        ))
    elif meta_desc_len < 50:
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
            message="Meta description is too long (may be truncated in SERP).",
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
            message="Missing canonical URL. Risk of duplicate content diluting SEO signals.",
            evidence={"canonical": canonical},
            fix_hint="Set a self-referencing canonical URL to consolidate signals and avoid duplicates.",
        ))
        actions.append(ActionProposal(
            type=ACTION_SET_CANONICAL,
            target=target,
            payload={},
            rationale="Canonical helps consolidate signals and avoid duplicates.",
        ))
    elif canonical_normalized and page_url_normalized and canonical_normalized != page_url_normalized:
        # Canonical points to a different URL — not necessarily wrong, but worth noting
        if not has_noindex:  # Skip if already flagged as INDEXING_SIGNAL_CONFLICT
            issues.append(Issue(
                code="CANONICAL_NOT_SELF_REFERENTIAL",
                severity=SEVERITY_LOW,
                message="Canonical URL points to a different page. Verify this is an intentional consolidation.",
                evidence={
                    "canonical": canonical,
                    "canonical_normalized": canonical_normalized,
                    "page_url_normalized": page_url_normalized,
                },
                fix_hint=(
                    "If this page is the primary version, set a self-referencing canonical. "
                    "If this is a variant (print view, sorted list, etc.), the current setup may be correct."
                ),
            ))

    # ================================================================
    # HEADINGS — Structural clarity
    # ================================================================

    if h1_count == 0:
        issues.append(Issue(
            code="MAIN_HEADING_MISSING",
            severity=SEVERITY_MEDIUM,
            message="No main heading (H1) found. A clear primary heading helps users and search engines.",
            evidence={"h1_count": h1_count},
            fix_hint="Add a descriptive H1 that matches the page's primary topic.",
        ))
        actions.append(ActionProposal(
            type=ACTION_ADD_H1,
            target=target,
            payload={},
            rationale="A clear main heading improves page structure and accessibility.",
        ))
    # NOTE: MULTIPLE_H1 rule removed — valid in HTML5, confirmed by Google.

    # ================================================================
    # IMAGES — Contextual alt text rules (no arbitrary ratio)
    # ================================================================

    # Priority: link-images without alt lose anchor text signal
    if links_images_missing_alt > 0:
        issues.append(Issue(
            code="LINK_IMAGE_MISSING_ALT",
            severity=SEVERITY_MEDIUM,
            message="Image(s) used as link without descriptive alt text — anchor text signal lost.",
            evidence={
                "links_images_missing_alt": links_images_missing_alt,
            },
            fix_hint="Add descriptive alt text to images inside links; alt serves as anchor text for SEO.",
        ))
        actions.append(ActionProposal(
            type=ACTION_ADD_ALT_TEXT,
            target=target,
            payload={},
            rationale="Alt text on link-images serves as anchor text; missing alt loses crawl signal.",
        ))

    # Content images missing alt (decorative alt="" is intentionally excluded)
    if images_missing_alt > 0:
        issues.append(Issue(
            code="IMAGES_MISSING_ALT",
            severity=SEVERITY_LOW,
            message=f"{images_missing_alt} image(s) have no alt attribute (not counting decorative alt=\"\").",
            evidence={
                "images_total": images_total,
                "images_missing_alt": images_missing_alt,
            },
            fix_hint="Add descriptive alt text to content images. Decorative images should use alt=\"\".",
        ))

    # html lang
    if not html_lang:
        issues.append(Issue(
            code="HTML_LANG_MISSING",
            severity=SEVERITY_LOW,
            message="Missing <html lang=\"...\"> attribute.",
            evidence={"html_lang": html_lang},
            fix_hint="Set the correct language (e.g., en, fr, ar). Helps accessibility, not ranking.",
        ))
        actions.append(ActionProposal(
            type=ACTION_SET_HTML_LANG,
            target=target,
            payload={},
            rationale="Language attribute helps accessibility and correct SERP localization.",
        ))

    # ================================================================
    # VIEWPORT — Mobile-First Indexing (HIGH since July 2024)
    # ================================================================

    if not viewport:
        issues.append(Issue(
            code="VIEWPORT_MISSING",
            severity=SEVERITY_HIGH,
            message="Missing meta viewport. Critical for Mobile-First Indexing (universal since July 2024).",
            evidence={"viewport": viewport},
            fix_hint="Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.",
        ))
        actions.append(ActionProposal(
            type=ACTION_SET_VIEWPORT,
            target=target,
            payload={},
            rationale="Viewport is essential for mobile rendering; Mobile-First Indexing is universal.",
        ))

    # ================================================================
    # JSON-LD — Required property validation
    # ================================================================

    if jsonld_objects:
        for obj in jsonld_objects:
            obj_type = obj.get("@type")
            if isinstance(obj_type, list):
                types_to_check = [t for t in obj_type if isinstance(t, str)]
            elif isinstance(obj_type, str):
                types_to_check = [obj_type]
            else:
                continue

            for t in types_to_check:
                required = JSONLD_REQUIRED_PROPS.get(t)
                if required is None:
                    continue
                missing_props = required - set(obj.keys())
                if missing_props:
                    issues.append(Issue(
                        code="JSONLD_MISSING_REQUIRED_PROPS",
                        severity=SEVERITY_HIGH,
                        message=f"JSON-LD @type '{t}' is missing required properties for Google Rich Results.",
                        evidence={
                            "type": t,
                            "missing_properties": sorted(missing_props),
                            "present_properties": sorted(k for k in obj.keys() if not k.startswith("@")),
                        },
                        fix_hint=f"Add the following properties to your {t} structured data: {', '.join(sorted(missing_props))}.",
                    ))

    return issues, actions
