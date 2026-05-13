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

        def find(self, query):
            return []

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
    monkeypatch.setattr(
        dashboard_svc,
        "_summarize_approved_publishability",
        lambda **kwargs: {
            "ready_to_publish_actions": 0,
            "scheduled_actions": 0,
            "running_actions": 0,
            "blocked_reaudit_actions": 0,
            "blocked_quality_gate_actions": 0,
            "manual_review_actions": 0,
        },
    )
    monkeypatch.setattr(dashboard_svc, "get_overview_measured_impact_state", lambda **kwargs: None)
    monkeypatch.setattr(dashboard_svc, "get_overview_search_visibility_state", lambda **kwargs: None)

    payload = dashboard_svc.get_project_overview_stats(project_id="507f1f77bcf86cd799439011")

    assert payload["kpis"]["pending_actions"] == 12
    # P1 optimization: single call with limit=25 (was two calls: limit=5 + limit=25).
    # Top-5 items are sliced for the quick-win widget; all 25 compute avg_priority.
    assert calls == [(dashboard_svc.STATUS_PROPOSED, 25)]


def test_project_audit_summary_uses_visible_issues_and_counts_suppressed(monkeypatch):
    monkeypatch.setattr(
        dashboard_svc,
        "_audits_col",
        lambda db=None: _FakeCursorCollection(
            [
                {
                    "page_id": "page-1",
                    "score": 100,
                    "visible_issues": [],
                    "issues": [
                        {"code": "TITLE_MISSING", "message": "Missing title", "severity": "HIGH"},
                    ],
                    "suppressed_issues": [
                        {
                            "code": "TITLE_MISSING",
                            "message": "Missing title",
                            "severity": "HIGH",
                            "suppression_reason": "unreliable_snapshot",
                        }
                    ],
                    "auditable": False,
                    "indexability_status": "INDEXABLE",
                    "action_candidates_total": 1,
                    "action_surfaced_total": 0,
                    "action_suppressed_total": 1,
                }
            ]
        ),
    )

    summary = dashboard_svc.get_project_audit_summary(project_id="507f1f77bcf86cd799439011")

    assert summary["issue_details"] == []
    assert summary["issues_by_severity"][2]["count"] == 0
    assert summary["unreliable_audit_pages"] == 1
    assert summary["suppressed_issues_total"] == 1
    assert summary["suppressed_issues_by_reason"] == {"unreliable_snapshot": 1}
    assert summary["issue_visibility"] == {
        "listed_issues_total": 0,
        "hidden_issues_total": 1,
        "unreliable_pages": 1,
        "hidden_by_reason": [
            {
                "code": "unreliable_snapshot",
                "label": "Page evidence was not reliable enough",
                "count": 1,
            }
        ],
    }


def test_summarize_approved_publishability_excludes_manual_reaudit_and_active(monkeypatch):
    class _FakeActionsCollection:
        def find(self, query):
            assert query["status"] == dashboard_svc.STATUS_APPROVED
            return [
                {"_id": "ready-1", "project_id": "p1", "status": dashboard_svc.STATUS_APPROVED},
                {
                    "_id": "quality-1",
                    "project_id": "p1",
                    "status": dashboard_svc.STATUS_APPROVED,
                    "quality_gate": {"visible": False, "suppression_reason": "unsafe_payload"},
                },
                {"_id": "manual-1", "project_id": "p1", "status": dashboard_svc.STATUS_APPROVED},
                {"_id": "reaudit-1", "project_id": "p1", "status": dashboard_svc.STATUS_APPROVED},
                {"_id": "scheduled-1", "project_id": "p1", "status": dashboard_svc.STATUS_APPROVED},
                {"_id": "running-1", "project_id": "p1", "status": dashboard_svc.STATUS_APPROVED},
            ]

    class _FakeExecutionsCollection:
        def find(self, query, projection):
            return [
                {"action_id": "scheduled-1", "status": "SCHEDULED"},
                {"action_id": "running-1", "status": "APPLYING"},
            ]

    def _fake_enrich(*, project_id, items, db=None):
        policies = {
            "ready-1": {"mode": "auto_safe", "safe": True},
            "manual-1": {"mode": "manual_review", "safe": False},
            "quality-1": {"mode": "auto_safe", "safe": True},
            "reaudit-1": {"mode": "auto_safe", "safe": True},
            "scheduled-1": {"mode": "auto_safe", "safe": True},
            "running-1": {"mode": "auto_safe", "safe": True},
        }
        enriched = []
        for item in items:
            item_id = str(item["id"])
            enriched.append(
                {
                    "id": item_id,
                    "quality_gate": item.get("quality_gate"),
                    "write_policy": policies[item_id],
                    "needs_reaudit": item_id == "reaudit-1",
                    "engine_version": dashboard_svc.ENGINE_VERSION,
                }
            )
        return enriched

    monkeypatch.setattr(dashboard_svc, "_actions_col", lambda db=None: _FakeActionsCollection())
    monkeypatch.setattr(dashboard_svc, "_executions_col", lambda db=None: _FakeExecutionsCollection())
    monkeypatch.setattr(dashboard_svc, "enrich_actions_with_write_policy", _fake_enrich)

    summary = dashboard_svc._summarize_approved_publishability(
        project_id="507f1f77bcf86cd799439011",
        latest_scan_match={"project_id": "p1"},
    )

    assert summary == {
        "ready_to_publish_actions": 1,
        "scheduled_actions": 1,
        "running_actions": 1,
        "blocked_reaudit_actions": 1,
        "blocked_quality_gate_actions": 1,
        "manual_review_actions": 1,
    }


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
