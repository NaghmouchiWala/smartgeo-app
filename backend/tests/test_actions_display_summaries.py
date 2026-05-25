from __future__ import annotations

from app.services.actions import _with_current_display_summaries


def test_meta_description_value_summary_uses_current_payload_length():
    action = {
        "type": "UPDATE_META_DESCRIPTION",
        "value_summary": "Improve the meta description so search snippets are clearer and more compelling. Proposed length: 67 chars.",
        "payload": {
            "current": None,
            "proposed": (
                "Retrouvez Appareil Photo Reflex Canon EOS 4000D + EF-S 18-55mm DC chez Tdiscount "
                "avec les details du produit et sa categorie photo video."
            ),
        },
    }

    updated = _with_current_display_summaries(action)

    assert updated["value_summary"].endswith(
        f"Proposed length: {len(action['payload']['proposed'])} chars."
    )
    assert "67 chars" not in updated["value_summary"]
