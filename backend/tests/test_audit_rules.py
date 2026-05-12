# backend/tests/test_audit_rules.py
"""
V2 audit rules test suite.
Covers severity recalibrations, removed rules, and new detection rules.
"""
from __future__ import annotations

from app.services.audit_rules import evaluate_rules, SEVERITY_FATAL, SEVERITY_HIGH, SEVERITY_MEDIUM, SEVERITY_LOW
from app.services.audit_engine import run_audit, INDEXABILITY_BLOCKED, INDEXABILITY_AT_RISK, INDEXABILITY_INDEXABLE


def _base_features(**overrides) -> dict:
    """Minimal healthy features doc — all rules should pass."""
    base = {
        "page_id": "abc123",
        "url": "https://example.com/page",
        "title": "A Good Page Title Here",
        "title_length": 24,
        "meta_description": "A well-crafted meta description for this specific page content.",
        "meta_description_length": 62,
        "canonical": "https://example.com/page",
        "canonical_normalized": "https://example.com/page",
        "page_url_normalized": "https://example.com/page",
        "robots_meta": None,
        "h1": "Main Heading",
        "h1_count": 1,
        "h2_count": 2,
        "h3_count": 0,
        "word_count": 500,
        "links_internal": 10,
        "links_external": 2,
        "links_javascript_only": 0,
        "links_images_missing_alt": 0,
        "images_total": 5,
        "images_missing_alt": 0,
        "html_lang": "en",
        "viewport": "width=device-width, initial-scale=1",
        "og_tags_count": 3,
        "twitter_tags_count": 2,
        "jsonld_types": [],
        "jsonld_contexts": [],
        "jsonld_items_count": 0,
        "jsonld_objects": [],
        "charset": "utf-8",
        "title_missing": False,
        "meta_description_missing": False,
        "multiple_h1": False,
        "errors": [],
    }
    base.update(overrides)
    return base


# ---- Severity Recalibrations ----

def test_viewport_missing_is_high():
    features = _base_features(viewport=None)
    issues, _ = evaluate_rules(features)
    viewport_issues = [i for i in issues if i.code == "VIEWPORT_MISSING"]
    assert len(viewport_issues) == 1
    assert viewport_issues[0].severity == SEVERITY_HIGH


def test_title_too_long_is_low():
    features = _base_features(title="A" * 70, title_length=70)
    issues, _ = evaluate_rules(features)
    title_issues = [i for i in issues if i.code == "TITLE_TOO_LONG"]
    assert len(title_issues) == 1
    assert title_issues[0].severity == SEVERITY_LOW


def test_title_too_short_is_low():
    features = _base_features(title="Hi", title_length=2)
    issues, _ = evaluate_rules(features)
    title_issues = [i for i in issues if i.code == "TITLE_TOO_SHORT"]
    assert len(title_issues) == 1
    assert title_issues[0].severity == SEVERITY_LOW


def test_multiple_h1_no_issue():
    """MULTIPLE_H1 rule has been removed — multiple H1 is valid HTML5."""
    features = _base_features(h1_count=3, multiple_h1=True)
    issues, _ = evaluate_rules(features)
    codes = [i.code for i in issues]
    assert "MULTIPLE_H1" not in codes


def test_main_heading_missing_is_medium():
    """H1_MISSING renamed to MAIN_HEADING_MISSING and downgraded to MEDIUM."""
    features = _base_features(h1=None, h1_count=0)
    issues, _ = evaluate_rules(features)
    heading_issues = [i for i in issues if i.code == "MAIN_HEADING_MISSING"]
    assert len(heading_issues) == 1
    assert heading_issues[0].severity == SEVERITY_MEDIUM


def test_canonical_missing_is_medium():
    """CANONICAL_MISSING stays MEDIUM (no duplication context available yet)."""
    features = _base_features(canonical=None, canonical_normalized=None)
    issues, _ = evaluate_rules(features)
    canonical_issues = [i for i in issues if i.code == "CANONICAL_MISSING"]
    assert len(canonical_issues) == 1
    assert canonical_issues[0].severity == SEVERITY_MEDIUM


# ---- New Rules ----

def test_indexing_signal_conflict_is_fatal():
    """canonical != page URL AND noindex = contradictory signals."""
    features = _base_features(
        canonical="https://example.com/other-page",
        canonical_normalized="https://example.com/other-page",
        robots_meta="noindex, nofollow",
    )
    issues, _ = evaluate_rules(features)
    conflict_issues = [i for i in issues if i.code == "INDEXING_SIGNAL_CONFLICT"]
    assert len(conflict_issues) == 1
    assert conflict_issues[0].severity == SEVERITY_FATAL


def test_indexing_signal_conflict_not_triggered_when_self_canonical():
    """Self-referencing canonical + noindex is NOT a conflict; it's just noindex."""
    features = _base_features(robots_meta="noindex")
    issues, _ = evaluate_rules(features)
    codes = [i.code for i in issues]
    assert "INDEXING_SIGNAL_CONFLICT" not in codes
    assert "ROBOTS_NOINDEX" in codes


def test_canonical_not_self_referential_is_low():
    features = _base_features(
        canonical="https://example.com/main-page",
        canonical_normalized="https://example.com/main-page",
    )
    issues, _ = evaluate_rules(features)
    canon_issues = [i for i in issues if i.code == "CANONICAL_NOT_SELF_REFERENTIAL"]
    assert len(canon_issues) == 1
    assert canon_issues[0].severity == SEVERITY_LOW


def test_jsonld_product_missing_required_props():
    features = _base_features(
        jsonld_objects=[{"@type": "Product", "description": "A widget"}],
        jsonld_types=["Product"],
    )
    issues, _ = evaluate_rules(features)
    jsonld_issues = [i for i in issues if i.code == "JSONLD_MISSING_REQUIRED_PROPS"]
    assert len(jsonld_issues) == 1
    assert jsonld_issues[0].severity == SEVERITY_HIGH
    assert "name" in jsonld_issues[0].evidence["missing_properties"]
    assert "image" in jsonld_issues[0].evidence["missing_properties"]


def test_jsonld_product_all_required_present():
    features = _base_features(
        jsonld_objects=[{"@type": "Product", "name": "Widget", "image": "https://img.com/w.jpg"}],
        jsonld_types=["Product"],
    )
    issues, _ = evaluate_rules(features)
    jsonld_issues = [i for i in issues if i.code == "JSONLD_MISSING_REQUIRED_PROPS"]
    assert len(jsonld_issues) == 0


def test_jsonld_article_missing_headline():
    features = _base_features(
        jsonld_objects=[{"@type": "Article", "author": "John"}],
        jsonld_types=["Article"],
    )
    issues, _ = evaluate_rules(features)
    jsonld_issues = [i for i in issues if i.code == "JSONLD_MISSING_REQUIRED_PROPS"]
    assert len(jsonld_issues) == 1
    assert "headline" in jsonld_issues[0].evidence["missing_properties"]


def test_link_image_missing_alt_is_medium():
    features = _base_features(links_images_missing_alt=3)
    issues, _ = evaluate_rules(features)
    link_img_issues = [i for i in issues if i.code == "LINK_IMAGE_MISSING_ALT"]
    assert len(link_img_issues) == 1
    assert link_img_issues[0].severity == SEVERITY_MEDIUM


# ---- Logic Gate (indexability_status) ----

def test_indexability_blocked_on_fatal():
    features = _base_features(
        canonical="https://example.com/other",
        canonical_normalized="https://example.com/other",
        robots_meta="noindex",
    )
    result = run_audit(features)
    assert result["indexability_status"] == INDEXABILITY_BLOCKED
    assert len(result["blocking_issues"]) >= 1


def test_indexability_at_risk_on_high():
    features = _base_features(viewport=None)  # HIGH issue
    result = run_audit(features)
    assert result["indexability_status"] == INDEXABILITY_AT_RISK


def test_indexability_indexable_on_clean():
    features = _base_features()
    result = run_audit(features)
    assert result["indexability_status"] == INDEXABILITY_INDEXABLE


def test_fatal_does_not_affect_optimization_score():
    """A FATAL issue should NOT reduce the optimization score — only indexability_status."""
    # Clean features except for the FATAL conflict
    features = _base_features(
        canonical="https://example.com/other",
        canonical_normalized="https://example.com/other",
        robots_meta="noindex",
    )
    result = run_audit(features)
    assert result["indexability_status"] == INDEXABILITY_BLOCKED
    # Score should be less than 100 due to HIGH (ROBOTS_NOINDEX) but NOT from FATAL directly
    # The FATAL itself should not subtract from score
    assert result["score"] < 100  # HIGH penalties apply
    assert result["score"] > 0    # But not zeroed by FATAL


def test_engine_version_is_3_0():
    features = _base_features()
    result = run_audit(features)
    assert result["engine_version"] == "3.0"


def test_run_audit_reports_suppressed_actions_total():
    result = run_audit(
        _base_features(
            url="https://exampleshop.com/liste-de-souhait",
            title="Identifiant",
            title_length=len("Identifiant"),
            meta_description=None,
            meta_description_length=0,
            html_lang="fr",
        )
    )
    assert result["action_candidates_total"] >= 1
    assert result["action_surfaced_total"] == 0
    assert result["action_suppressed_total"] == result["action_candidates_total"]


def test_run_audit_splits_config_and_payload_filtered_action_totals():
    result = run_audit(
        _base_features(
            title="Example Domain",
            title_length=len("Example Domain"),
            meta_description=None,
            meta_description_length=0,
        ),
        project_config={"disabled_action_types": ["UPDATE_META_DESCRIPTION"]},
    )
    assert result["action_candidates_total"] >= 2
    assert result["action_surfaced_total"] == 0
    assert result["action_suppressed_total"] == 0
    assert result["action_filtered_by_config_total"] == 1
    assert result["action_suppressed_by_gate_total"] == 1
    assert result["action_filtered_by_payload_total"] == 0


def test_clean_page_scores_100():
    features = _base_features()
    result = run_audit(features)
    assert result["score"] == 100
    assert result["indexability_status"] == INDEXABILITY_INDEXABLE
    assert len(result["blocking_issues"]) == 0
