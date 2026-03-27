from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from app.services import dashboard as dashboard_svc


class _FakeHistoryCollection:
    def __init__(self) -> None:
        self.pipeline = None

    def aggregate(self, pipeline):
        self.pipeline = pipeline
        return [
            {
                "week_start": datetime(2026, 2, 3, tzinfo=UTC),
                "clicks": 120.0,
                "impressions": 2400.0,
            },
            {
                "week_start": datetime(2026, 2, 10, tzinfo=UTC),
                "clicks": 90.0,
                "impressions": 1800.0,
            },
        ]


def test_aggregate_weekly_gsc_history_uses_mongo_pipeline(monkeypatch):
    fake = _FakeHistoryCollection()
    monkeypatch.setattr(dashboard_svc, "_gsc_history_col", lambda db=None: fake)

    week_starts = [
        date(2026, 1, 20),
        date(2026, 1, 27),
        date(2026, 2, 3),
        date(2026, 2, 10),
    ]

    weekly_map = dashboard_svc._aggregate_weekly_gsc_history(
        project_id="507f1f77bcf86cd799439011",
        week_starts=week_starts,
    )

    assert fake.pipeline is not None
    # The optimization must bound the aggregation to the 4-week window.
    date_match_stage = fake.pipeline[2]["$match"]["parsed_date"]
    assert date_match_stage["$gte"] == datetime(2026, 1, 20, 0, 0, tzinfo=UTC)
    assert date_match_stage["$lt"] == datetime(2026, 2, 17, 0, 0, tzinfo=UTC)

    assert weekly_map[date(2026, 2, 3)]["clicks"] == 120
    assert weekly_map[date(2026, 2, 3)]["impressions"] == 2400
    assert weekly_map[date(2026, 2, 10)]["clicks"] == 90
    assert weekly_map[date(2026, 2, 10)]["impressions"] == 1800
    # Weeks missing in aggregation should remain zero-filled.
    assert weekly_map[date(2026, 1, 20)]["clicks"] == 0
    assert weekly_map[date(2026, 1, 27)]["impressions"] == 0


def test_normalize_issue_severity_supports_fatal():
    assert dashboard_svc._normalize_issue_severity("FATAL") == "fatal"
    assert dashboard_svc._severity_rank("fatal") > dashboard_svc._severity_rank("critical")
