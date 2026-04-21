from __future__ import annotations

from app.services.actions import (
    _PRIORITY_SCORE_WINDOW_MAX,
    enrich_actions_with_write_policy,
    list_actions_with_priority,
)


def test_enrich_actions_with_write_policy_skips_recompute_when_present(monkeypatch):
    items = [
        {
            "id": "action-1",
            "page_id": "page-1",
            "write_policy": {"mode": "auto_safe", "safe": True},
            "needs_reaudit": False,
        }
    ]

    def _unexpected(*args, **kwargs):  # noqa: ANN002, ANN003
        raise AssertionError("resolve_action_write_policy should not be called")

    monkeypatch.setattr("app.services.actions.resolve_action_write_policy", _unexpected)

    enriched = enrich_actions_with_write_policy(
        project_id="507f1f77bcf86cd799439011",
        items=items,
    )

    assert enriched is items


def test_list_actions_with_priority_bounds_scoring_work(monkeypatch):
    class _FakeCursor:
        def __init__(self, docs):
            self._docs = list(docs)

        def sort(self, field, direction):
            reverse = direction == -1
            self._docs.sort(key=lambda item: item.get(field), reverse=reverse)
            return self

        def limit(self, value):
            self._docs = self._docs[:value]
            return self

        def skip(self, value):
            self._docs = self._docs[value:]
            return self

        def __iter__(self):
            return iter(self._docs)

    class _FakeCollection:
        def __init__(self, docs):
            self.docs = list(docs)

        def count_documents(self, query):
            return len(self.docs)

        def find(self, query, projection=None):
            if query.get("_id", {}).get("$in"):
                wanted = set(query["_id"]["$in"])
                docs = [doc for doc in self.docs if doc["_id"] in wanted]
            else:
                docs = list(self.docs)
            if projection == {"_id": 1}:
                docs = [{"_id": doc["_id"], "updated_at": doc["updated_at"]} for doc in docs]
            return _FakeCursor(docs)

        def aggregate(self, pipeline):
            limit = pipeline[-2]["$limit"]
            direction = pipeline[-3]["$sort"]["_sort_clicks"]
            reverse = direction == -1
            docs = sorted(self.docs, key=lambda item: item.get("clicks", 0), reverse=reverse)
            return [{"_id": doc["_id"]} for doc in docs[:limit]]

    class _EmptyCollection:
        def find(self, *args, **kwargs):
            return []

    docs = [
        {
            "_id": index,
            "project_id": "507f1f77bcf86cd799439011",
            "page_id": f"page-{index}",
            "url": f"https://example.com/page-{index}",
            "type": "UPDATE_TITLE",
            "status": "PROPOSED",
            "payload": {"current": "Old", "proposed": "New"},
            "updated_at": index,
            "created_at": index,
            "clicks": index,
        }
        for index in range(_PRIORITY_SCORE_WINDOW_MAX + 250)
    ]

    monkeypatch.setattr("app.services.actions._col", lambda db=None: _FakeCollection(docs))
    monkeypatch.setattr(
        "app.services.actions._database",
        lambda db=None: {
            "cms_page_mappings": _EmptyCollection(),
            "geo_signals_latest": _EmptyCollection(),
            "nlp_signals_latest": _EmptyCollection(),
        },
    )
    monkeypatch.setattr("app.services.actions.get_cms_connection", lambda *args, **kwargs: {})
    monkeypatch.setattr("app.services.gsc.get_gsc_metrics_bulk", lambda *args, **kwargs: {})

    scored = {"count": 0}

    def _score_stub(*args, **kwargs):  # noqa: ANN002, ANN003
        scored["count"] += 1
        return {"score": 42.0, "raw_score": 42.0, "components": {}}

    monkeypatch.setattr("app.services.priority_scorer.calculate_priority_score_v2", _score_stub)

    items, total, listing_context = list_actions_with_priority(
        project_id="507f1f77bcf86cd799439011",
        status="PROPOSED",
        limit=20,
        offset=0,
        sort_by="priority_score",
    )

    assert total == _PRIORITY_SCORE_WINDOW_MAX + 250
    assert len(items) == 20
    assert listing_context["scan_scope"] == "all_current"
    assert scored["count"] <= _PRIORITY_SCORE_WINDOW_MAX * 2
