from __future__ import annotations

from app.services.audit_engine import run_audit
from app.services.recommendation_gate import apply_recommendation_gate
from app.services.snapshot_quality import evaluate_snapshot_quality


def test_snapshot_quality_marks_render_required_as_unreliable():
    quality = evaluate_snapshot_quality(
        {
            "url": "https://tdiscount.tn/produit/example/",
            "title": None,
            "h1": None,
            "canonical": None,
            "html_lang": None,
            "viewport": None,
            "word_count": 450,
            "jsonld_items_count": 0,
        },
        html="<html><body>loading</body></html>",
        fetch_backend="httpx",
        error_code="JS_RENDER_REQUIRED",
    )

    assert quality["reliable"] is False
    assert quality["render_required"] is True
    assert "render_required" in quality["reasons"]


def test_snapshot_quality_treats_render_budget_exhausted_as_render_required():
    quality = evaluate_snapshot_quality(
        {
            "url": "https://example.com/spa/",
            "word_count": 0,
            "title": "",
            "h1": "",
        },
        html="<html><body><div id='app'></div></body></html>",
        fetch_backend="httpx",
        error_code="JS_RENDER_BUDGET_EXHAUSTED",
    )

    assert quality["reliable"] is False
    assert quality["render_required"] is True
    assert "render_required" in quality["reasons"]


def test_snapshot_quality_marks_core_signals_present_as_reliable():
    quality = evaluate_snapshot_quality(
        {
            "title": "Apple AirPods 3 Blanc | Tdiscount",
            "h1": "Apple AirPods 3 Blanc",
            "canonical": "https://tdiscount.tn/produit/apple-airpods-3-blanc/",
            "html_lang": "fr-FR",
            "viewport": "width=device-width, initial-scale=1",
            "jsonld_types": ["Product"],
            "jsonld_items_count": 1,
            "word_count": 340,
        },
        html="<html><head><title>Apple AirPods 3 Blanc | Tdiscount</title></head><body><h1>Apple AirPods 3 Blanc</h1></body></html>",
        fetch_backend="playwright",
    )

    assert quality["reliable"] is True
    assert quality["core_signal_count"] >= 5


def test_snapshot_quality_allows_normal_cloudflare_cdn_reference():
    quality = evaluate_snapshot_quality(
        {
            "title": "BIOBALANCE HELLO CLEAN | Marketplace Tdiscount",
            "h1": "BIOBALANCE HELLO CLEAN",
            "canonical": "https://tdiscount.tn/produit/example/",
            "html_lang": "fr-FR",
            "viewport": "width=device-width, initial-scale=1",
            "jsonld_types": ["Product"],
            "jsonld_items_count": 1,
            "word_count": 340,
        },
        html=(
            "<html><head><link rel='dns-prefetch' href='//cdnjs.cloudflare.com'>"
            "<title>BIOBALANCE HELLO CLEAN | Marketplace Tdiscount</title></head>"
            "<body><h1>BIOBALANCE HELLO CLEAN</h1><p>Produit disponible en Tunisie.</p></body></html>"
        ),
        fetch_backend="playwright",
    )

    assert quality["reliable"] is True
    assert quality["error_snapshot"] is False


def test_snapshot_quality_marks_cloudflare_challenge_as_error_snapshot():
    quality = evaluate_snapshot_quality(
        {
            "title": "Attention Required! | Cloudflare",
            "h1": "Checking your browser before accessing example.com",
            "canonical": "https://example.com/",
            "html_lang": "en",
            "viewport": "width=device-width, initial-scale=1",
            "jsonld_items_count": 0,
            "word_count": 120,
        },
        html="<html><body>Cloudflare security check challenge Ray ID captcha</body></html>",
        fetch_backend="playwright",
    )

    assert quality["reliable"] is False
    assert quality["error_snapshot"] is True
    assert "error_snapshot" in quality["reasons"]


def test_snapshot_quality_marks_502_error_page_as_unreliable_even_with_core_signals():
    quality = evaluate_snapshot_quality(
        {
            "title": "mytek.tn | 502: Bad gateway",
            "h1": "Bad gateway Error code 502",
            "canonical": "https://www.mytek.tn/mode-beaute-sante/soins-homme/tondeuse.html",
            "html_lang": "en",
            "viewport": "width=device-width, initial-scale=1",
            "jsonld_items_count": 0,
            "word_count": 120,
        },
        html="<html><head><title>mytek.tn | 502: Bad gateway</title></head><body><h1>Bad gateway Error code 502</h1></body></html>",
        fetch_backend="playwright",
    )

    assert quality["reliable"] is False
    assert quality["error_snapshot"] is True
    assert "error_snapshot" in quality["reasons"]


def test_unreliable_snapshot_suppresses_false_missing_structural_actions():
    features = {
        "url": "https://tdiscount.tn/produit/audio/apple-airpods-3-blanc/",
        "title": None,
        "h1": None,
        "canonical": None,
        "html_lang": None,
        "viewport": None,
        "word_count": 500,
        "jsonld_types": [],
        "jsonld_items_count": 0,
        "snapshot_quality": {
            "reliable": False,
            "score": 10,
            "reasons": ["render_required"],
            "render_required": True,
            "thin_html": True,
            "gibberish_score": 0.0,
            "core_signal_count": 0,
        },
    }

    result = run_audit(features)
    action_types = {action["type"] for action in result["actions"]}

    assert not {"UPDATE_TITLE", "ADD_H1", "SET_CANONICAL", "SET_HTML_LANG", "SET_VIEWPORT"} & action_types
    assert result["action_suppressed_by_gate_total"] >= 1
    assert result["auditable"] is False
    assert result["visible_issues"] == []
    assert result["suppressed_issues"]


def test_unreliable_snapshot_hides_any_client_visible_action():
    action = {
        "type": "ADD_ALT_TEXT",
        "payload": {
            "manual_only": True,
            "items": [{"img_src": "https://example.com/thumb.jpg", "suggested_alt": None}],
        },
    }
    gated = apply_recommendation_gate(
        action=action,
        features={
            "url": "https://example.com/page",
            "snapshot_quality": {
                "reliable": False,
                "score": 0,
                "reasons": ["error_snapshot"],
                "error_snapshot": True,
            },
        },
        page_type_details={"page_type": "article", "source": "jsonld", "confirmed": True},
    )

    assert gated["quality_gate"]["visible"] is False
    assert gated["quality_gate"]["suppression_reason"] == "unreliable_snapshot"
    assert gated["quality_gate"]["publish_eligible"] is False


def test_unreliable_page_type_hides_structural_and_geo_actions():
    features = {
        "url": "https://example.com/ref=nav_logo",
        "title": "Example Store",
        "h1": None,
        "canonical": "https://example.com/",
        "html_lang": "en",
        "viewport": "width=device-width, initial-scale=1",
        "snapshot_quality": {"reliable": True, "score": 100, "reasons": []},
    }

    structural = apply_recommendation_gate(
        action={"type": "ADD_H1", "payload": {"proposed": "Example Store"}},
        features=features,
        page_type_details={"page_type": "guide", "source": "nlp_intent", "confirmed": False},
    )
    geo = apply_recommendation_gate(
        action={"type": "ADD_STATISTICS", "payload": {"proposed": "Add sourced metrics."}},
        features=features,
        page_type_details={"page_type": "support", "source": "title", "confirmed": False},
    )

    assert structural["quality_gate"]["visible"] is False
    assert structural["quality_gate"]["suppression_reason"] == "unreliable_page_type"
    assert geo["quality_gate"]["visible"] is False
    assert geo["quality_gate"]["suppression_reason"] == "unreliable_page_type"


def test_manual_alt_text_is_visible_but_not_publish_eligible():
    gated = apply_recommendation_gate(
        action={
            "type": "ADD_ALT_TEXT",
            "payload": {
                "manual_only": True,
                "items": [{"img_src": "https://example.com/thumb.jpg", "suggested_alt": None}],
            },
        },
        features={
            "url": "https://example.com/products/widget",
            "snapshot_quality": {"reliable": True, "score": 100, "reasons": []},
        },
        page_type_details={"page_type": "product", "source": "url", "confirmed": False},
    )

    assert gated["quality_gate"]["visible"] is True
    assert gated["quality_gate"]["publish_eligible"] is False


def test_generic_geo_instruction_is_hidden_until_concrete_patch_exists():
    gated = apply_recommendation_gate(
        action={
            "type": "ADD_STATISTICS",
            "payload": {"current": "No clear percentages detected.", "proposed": "Add 2-3 sourced quantitative metrics."},
        },
        features={
            "url": "https://example.com/blog/post",
            "snapshot_quality": {"reliable": True, "score": 100, "reasons": []},
        },
        page_type_details={"page_type": "article", "source": "jsonld", "confirmed": True},
    )

    assert gated["quality_gate"]["visible"] is False
    assert gated["quality_gate"]["suppression_reason"] == "generic_content_instruction"
