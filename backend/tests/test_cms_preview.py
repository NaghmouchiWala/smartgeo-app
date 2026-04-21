from __future__ import annotations

from app.services.cms_preview import generate_preview


def test_generate_preview_only_includes_approved_actions():
    cms_current = {
        "title": {"rendered": "Old Title"},
        "content": {"rendered": "Old Content"},
        "excerpt": {"rendered": "Old Meta"},
    }
    approved_actions = [
        {
            "id": "a1",
            "type": "UPDATE_TITLE",
            "status": "APPROVED",
            "payload": {"proposed": "New Title"},
        },
        {
            "id": "a2",
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"proposed": "Meta Proposed But Not Approved"},
        },
    ]

    preview = generate_preview(cms_current=cms_current, approved_actions=approved_actions)

    assert preview["total_changes"] == 1
    assert len(preview["changes"]) == 1
    assert preview["changes"][0]["field"] == "title"
    assert preview["changes"][0]["proposed"] == "New Title"
    assert preview["safe_to_apply"] is True


def test_generate_preview_returns_empty_when_no_effective_changes():
    cms_current = {"title": {"rendered": "Same Title"}}
    approved_actions = [
        {
            "id": "a1",
            "type": "UPDATE_TITLE",
            "status": "APPROVED",
            "payload": {"proposed": "Same Title"},
        }
    ]

    preview = generate_preview(cms_current=cms_current, approved_actions=approved_actions)
    assert preview["changes"] == []
    assert preview["total_changes"] == 0
    assert preview["safe_to_apply"] is True


def test_generate_preview_includes_structured_data_changes():
    cms_current = {
        "structured_data": {
            "@context": "https://schema.org",
            "@type": "WebPage",
        }
    }
    approved_actions = [
        {
            "id": "a1",
            "type": "ADD_STRUCTURED_DATA",
            "status": "APPROVED",
            "payload": {
                "jsonld": {
                    "@context": "https://schema.org",
                    "@type": "Product",
                    "name": "Widget Pro",
                    "url": "https://example.com/product/widget-pro",
                }
            },
        }
    ]

    preview = generate_preview(cms_current=cms_current, approved_actions=approved_actions)
    assert preview["total_changes"] == 1
    assert preview["changes"][0]["field"] == "structured_data"
    assert preview["changes"][0]["current"] == '{"@context": "https://schema.org", "@type": "WebPage"}'
    assert preview["changes"][0]["proposed"] == (
        '{"@context": "https://schema.org", "@type": "Product", '
        '"name": "Widget Pro", "url": "https://example.com/product/widget-pro"}'
    )
