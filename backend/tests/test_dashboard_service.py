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


def test_get_project_overview_stats_uses_small_prioritized_slices(monkeypatch):
    class _FakeActionsCollection:
        def count_documents(self, query):
            status = query.get("status")
            if status == dashboard_svc.STATUS_PROPOSED:
                return 12
            if status == dashboard_svc.STATUS_APPROVED:
                return 4
            if status == dashboard_svc.STATUS_APPLIED:
                return 3
            return 20

        def aggregate(self, pipeline):
            return [{"_id": "UPDATE_TITLE", "count": 6}]

    calls: list[tuple[str | None, int]] = []

    def _fake_prioritized(*, project_id, status=None, limit=0, offset=0, db=None, **kwargs):
        calls.append((status, limit))
        items = [
            {
                "id": "action-1",
                "url": "https://example.com/a",
                "type": "UPDATE_TITLE",
                "priority_score": 82,
            }
        ]
        return items[:limit], len(items), {"scan_scope": "latest_completed", "latest_completed_job_id": "job-1"}

    monkeypatch.setattr(dashboard_svc, "_actions_col", lambda db=None: _FakeActionsCollection())
    monkeypatch.setattr(dashboard_svc, "_gsc_latest_col", lambda db=None: _FakeCursorCollection([]))
    monkeypatch.setattr(dashboard_svc, "_audits_col", lambda db=None: _FakeCursorCollection([]))
    monkeypatch.setattr(dashboard_svc, "_aggregate_daily_gsc_history", lambda **kwargs: {day: {"clicks": 0, "impressions": 0} for day in kwargs["day_keys"]})
    monkeypatch.setattr(dashboard_svc, "list_actions_with_priority", _fake_prioritized)
    monkeypatch.setattr(dashboard_svc, "get_overview_measured_impact_state", lambda **kwargs: None)
    monkeypatch.setattr(dashboard_svc, "get_overview_search_visibility_state", lambda **kwargs: None)

    payload = dashboard_svc.get_project_overview_stats(project_id="507f1f77bcf86cd799439011")

    assert payload["kpis"]["pending_actions"] == 12
    # P1 optimization: single call with limit=25 (was two calls: limit=5 + limit=25).
    # Top-5 items are sliced for the quick-win widget; all 25 compute avg_priority.
    assert calls == [(dashboard_svc.STATUS_PROPOSED, 25)]


class _FakeCursorCollection:
    def __init__(self, docs):
        self._docs = list(docs)

    def find(self, *args, **kwargs):
        return list(self._docs)


class _FakeAggregateCollection:
    def __init__(self) -> None:
        self.pipeline = None

    def aggregate(self, pipeline):
        self.pipeline = pipeline
        return [
            {
                "items": [],
                "total": [{"count": 0}],
                "summary": [{"healthy": 0, "needs_attention": 0, "urgent": 0}],
            }
        ]


def test_get_project_pages_snapshot_tokenizes_search_for_slug_like_titles(monkeypatch):
    fake_pages = _FakeAggregateCollection()
    monkeypatch.setattr(dashboard_svc, "_pages_col", lambda db=None: fake_pages)

    dashboard_svc.get_project_pages_snapshot(
        project_id="507f1f77bcf86cd799439011",
        search="new products",
    )

    assert fake_pages.pipeline is not None
    search_stage = next(stage["$match"] for stage in fake_pages.pipeline if "$match" in stage and "$and" in stage["$match"])
    assert search_stage == {
        "$and": [
            {
                "$or": [
                    {"url": {"$regex": "new", "$options": "i"}},
                    {"title": {"$regex": "new", "$options": "i"}},
                ]
            },
            {
                "$or": [
                    {"url": {"$regex": "products", "$options": "i"}},
                    {"title": {"$regex": "products", "$options": "i"}},
                ]
            },
        ]
    }
