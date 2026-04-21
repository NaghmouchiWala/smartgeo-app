from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.services.audits import build_audit_history_series


def test_build_audit_history_series_returns_oldest_to_newest_with_deltas():
    now = datetime.now(timezone.utc)
    items = [
        {
            "created_at": now,
            "score": 82,
            "issues": [{"code": "a"}],
            "actions": [{"type": "UPDATE_TITLE"}],
            "score_delta_from_previous": 7,
        },
        {
            "created_at": now - timedelta(days=1),
            "score": 75,
            "issues": [{"code": "a"}, {"code": "b"}],
            "actions": [{"type": "UPDATE_TITLE"}, {"type": "ADD_H1"}],
            "score_delta_from_previous": None,
        },
    ]

    series = build_audit_history_series(items)

    assert [entry["score"] for entry in series] == [75, 82]
    assert series[0]["score_delta_from_previous"] is None
    assert series[1]["score_delta_from_previous"] == 7
    assert series[0]["issues_count"] == 2
    assert series[1]["actions_count"] == 1
