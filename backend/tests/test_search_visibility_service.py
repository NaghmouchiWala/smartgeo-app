from __future__ import annotations

import importlib
from datetime import timedelta
from types import SimpleNamespace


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


def test_match_result_for_page_normalizes_exact_url_before_host_fallback(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    position, matched_url = svc._match_result_for_page(  # noqa: SLF001
        page_url="https://www.example.com/guides/storage-tips/?ref=test",
        results=[
            {"position": 4, "link": "https://example.com/other-page"},
            {"position": 7, "link": "http://example.com/guides/storage-tips/#section"},
        ],
        project_host="example.com",
    )

    assert position == 7
    assert matched_url == "http://example.com/guides/storage-tips/#section"


def test_extract_ranking_domains_filters_parasites_and_own_domain(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    domains = svc._extract_ranking_domains_for_query(  # noqa: SLF001
        results=[
            {"position": 1, "link": "https://www.example.com/page-a"},
            {"position": 2, "link": "https://pinterest.com/pin/123"},
            {"position": 3, "link": "https://competitor-a.com/rangees"},
            {"position": 4, "link": "https://www.competitor-a.com/guide"},
            {"position": 5, "link": "https://competitor-b.com/ideas"},
        ],
        project_host="example.com",
    )

    assert domains == {
        "competitor-a.com": 3,
        "competitor-b.com": 5,
    }


def test_is_excluded_ranking_domain_handles_blocked_subdomains_but_not_prefix_lookalikes(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    assert svc._is_excluded_ranking_domain("m.facebook.com", project_host="example.com") is True  # noqa: SLF001
    assert svc._is_excluded_ranking_domain("notfacebook.com", project_host="example.com") is False  # noqa: SLF001


def test_build_ranking_domains_counts_unique_queries(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    ranking_domains = svc._build_ranking_domains(  # noqa: SLF001
        query_rankings=[
            {"query": "meuble rangement", "domains": {"competitor-a.com": 4, "competitor-b.com": 6}},
            {"query": "etagere bois", "domains": {"competitor-a.com": 2}},
            {"query": "etagere bois", "domains": {"competitor-a.com": 1}},
            {"query": "rangement salon", "domains": {"competitor-c.com": 3}},
        ],
        total_queries=4,
    )

    assert ranking_domains == [
        {
            "domain": "competitor-a.com",
            "appearances": 2,
            "total_queries": 4,
            "avg_position": 2.3,
            "sample_queries": ["meuble rangement", "etagere bois"],
        }
    ]


def test_extract_serp_feature_flags_reads_core_blocks(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    flags = svc._extract_serp_feature_flags(  # noqa: SLF001
        {
            "answerBox": {"title": "snippet"},
            "peopleAlsoAsk": [{"question": "q1"}],
            "relatedSearches": [{"query": "related"}],
        }
    )

    assert flags == {
        "featured_snippet": True,
        "people_also_ask": True,
        "related_searches": True,
    }


class _FakeCollection:
    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}

    def insert_one(self, doc: dict) -> None:
        self.docs[str(doc["project_id"])] = dict(doc)

    def find_one(self, query: dict) -> dict | None:
        return self.docs.get(str(query.get("project_id")))

    def find_one_and_update(self, query: dict, update: dict, return_document=None, upsert=False):  # noqa: ARG002
        doc = dict(self.docs.get(str(query.get("project_id"))) or {})
        if not doc and not upsert:
            return None
        doc.update(update.get("$set", {}))
        for key, value in update.get("$setOnInsert", {}).items():
            doc.setdefault(key, value)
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


def test_build_search_visibility_snapshot_keeps_partial_results_on_provider_error(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    fake_snapshot_collection = _FakeCollection()
    fake_usage_collection = SimpleNamespace(find_one_and_update=lambda *args, **kwargs: None, aggregate=lambda pipeline: [])
    fake_db = _FakeDb()
    fake_db.collections["serper_usage"] = fake_usage_collection

    monkeypatch.setattr(svc, "_project_base_host", lambda project_id, db=None: "example.com")
    monkeypatch.setattr(
        svc,
        "_select_page_candidates",
        lambda project_id, db=None: [
            {
                "page_id": "p1",
                "url": "https://example.com/page-a",
                "queries": ["query one", "query two"],
                "impressions": 0,
                "priority": (0, 0),
            }
        ],
    )
    monkeypatch.setattr(svc, "_snapshots_col", lambda db=None: fake_snapshot_collection)
    monkeypatch.setattr(svc, "_usage_col", lambda db=None: fake_usage_collection)
    monkeypatch.setattr(svc, "_record_usage", lambda project_id, count, db=None: None)

    class _FakeSerperClient:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return None

        def search(self, query: str, *, num: int = 10):
            if query == "query one":
                return {"organic": [{"position": 3, "link": "https://example.com/page-a"}]}
            raise RuntimeError("provider temporarily unavailable")

    monkeypatch.setattr(svc, "SerperClient", _FakeSerperClient)

    payload = svc.build_search_visibility_snapshot(project_id="507f1f77bcf86cd799439011", db=fake_db)

    assert payload["status"] == "ready"
    assert payload["summary"]["pages_in_top_20"] == 1
    assert "failed and were skipped" in str(payload["error"]).lower()
    assert payload["ranking_domains"] == []
    assert payload["serp_features"]["total_queries"] == 2
    assert len(fake_snapshot_collection.docs) == 1
    stored = next(iter(fake_snapshot_collection.docs.values()))
    assert stored["items"][1]["error"] == "provider_error"


def test_build_search_visibility_snapshot_collects_ranking_domains_and_serp_features(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    fake_snapshot_collection = _FakeCollection()
    fake_usage_collection = SimpleNamespace(find_one_and_update=lambda *args, **kwargs: None, aggregate=lambda pipeline: [])
    fake_db = _FakeDb()
    fake_db.collections["serper_usage"] = fake_usage_collection

    monkeypatch.setattr(svc, "_project_base_host", lambda project_id, db=None: "example.com")
    monkeypatch.setattr(
        svc,
        "_select_page_candidates",
        lambda project_id, db=None: [
            {
                "page_id": "p1",
                "url": "https://example.com/page-a",
                "queries": ["meuble rangement", "etagere bois"],
                "impressions": 0,
                "priority": (0, 0),
            }
        ],
    )
    monkeypatch.setattr(svc, "_snapshots_col", lambda db=None: fake_snapshot_collection)
    monkeypatch.setattr(svc, "_usage_col", lambda db=None: fake_usage_collection)
    monkeypatch.setattr(svc, "_record_usage", lambda project_id, count, db=None: None)

    class _FakeSerperClient:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return None

        def search(self, query: str, *, num: int = 10):
            if query == "meuble rangement":
                return {
                    "organic": [
                        {"position": 1, "link": "https://competitor-a.com/meuble"},
                        {"position": 2, "link": "https://example.com/page-a"},
                        {"position": 3, "link": "https://competitor-b.com/storage"},
                    ],
                    "answerBox": {"title": "snippet"},
                    "peopleAlsoAsk": [{"question": "q1"}],
                }
            return {
                "organic": [
                    {"position": 1, "link": "https://competitor-a.com/etagere"},
                    {"position": 2, "link": "https://competitor-c.com/etagere"},
                ],
                "relatedSearches": [{"query": "etagere murale"}],
            }

    monkeypatch.setattr(svc, "SerperClient", _FakeSerperClient)

    payload = svc.build_search_visibility_snapshot(project_id="507f1f77bcf86cd799439011", db=fake_db)

    assert payload["status"] == "ready"
    assert payload["ranking_domains"] == [
        {
            "domain": "competitor-a.com",
            "appearances": 2,
            "total_queries": 2,
            "avg_position": 1.0,
            "sample_queries": ["meuble rangement", "etagere bois"],
        }
    ]
    assert payload["serp_features"] == {
        "total_queries": 2,
        "featured_snippet_queries": 1,
        "people_also_ask_queries": 1,
        "related_searches_queries": 1,
    }


def test_get_search_visibility_summary_returns_demo_payload_when_demo_mode(monkeypatch):
    monkeypatch.setenv("SERPER_ENABLED", "true")
    monkeypatch.setenv("SERPER_API_KEY", "test-key")

    from app.services import search_visibility_service as svc

    importlib.reload(svc)

    monkeypatch.setattr(
        svc,
        "get_google_connection",
        lambda project_id, db=None: {"project_id": project_id, "demo_mode": True},
    )

    payload = svc.get_search_visibility_summary(project_id="507f1f77bcf86cd799439011")

    assert payload["status"] == "ready"
    assert payload["summary"]["pages_in_top_20"] == 4
    assert payload["summary"]["pages_in_top_3"] == 1
    assert payload["summary"]["best_position"] == 2
    assert payload["summary"]["queries_checked"] == 12
    assert len(payload["top_hits"]) == 3
    assert len(payload["ranking_domains"]) == 5
    assert payload["serp_features"]["featured_snippet_queries"] == 4
