from __future__ import annotations

import importlib
from datetime import timedelta


def test_extract_queries_prefers_h1_and_strips_brand_suffix(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    queries = svc._extract_queries_for_page(  # noqa: SLF001
        title="Best Storage Solutions for Small Apartments 2026 | NovaHome",
        h1="Small Space Storage Ideas - NovaHome",
    )

    assert queries[0] == "Small Space Storage Ideas"
    assert queries[1] == "Best Storage Solutions for Small Apartments 2026"


def test_extract_queries_handles_french_brand_separators(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    queries = svc._extract_queries_for_page(  # noqa: SLF001
        title="Guide rangement:NovaHome",
        h1="Guide rangement — NovaHome",
    )

    assert queries == ["Guide rangement"]


class _FakeCollection:
    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}

    def insert_one(self, doc: dict) -> None:
        self.docs[str(doc["project_id"])] = dict(doc)

    def find_one(self, query: dict) -> dict | None:
        return self.docs.get(str(query.get("project_id")))

    def find_one_and_update(self, query: dict, update: dict, return_document=None):  # noqa: ARG002
        doc = dict(self.docs.get(str(query.get("project_id"))) or {})
        doc.update(update.get("$set", {}))
        self.docs[str(query.get("project_id"))] = doc
        return doc


class _FakeDb:
    def __init__(self) -> None:
        self.collections = {"search_visibility_snapshots": _FakeCollection()}

    def __getitem__(self, name: str) -> _FakeCollection:
        return self.collections[name]


def test_generating_snapshot_times_out_to_failed(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc
    from app.services.utils import utc_now

    importlib.reload(svc)

    db = _FakeDb()
    project_id = "507f1f77bcf86cd799439011"
    db["search_visibility_snapshots"].insert_one(
        {
            "project_id": project_id,
            "provider": "serper",
            "status": "generating",
            "updated_at": utc_now() - timedelta(minutes=30),
            "created_at": utc_now() - timedelta(minutes=30),
        }
    )
    monkeypatch.setattr(svc, "get_google_status", lambda project_id, db=None: {"status": "NOT_CONNECTED", "gsc_property_url": None})

    payload = svc.get_search_visibility_summary(project_id=project_id, db=db)

    assert payload["status"] == "failed"
    assert "timed out" in str(payload["error"]).lower()
