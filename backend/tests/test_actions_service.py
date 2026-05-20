from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from app.services.actions import (
    _PRIORITY_SCORE_WINDOW_MAX,
    _action_group_key,
    _build_prioritized_query,
    _business_outcome_group_expression,
    _resolve_latest_completed_job,
    _merge_business_outcome_filter,
    _merge_template_group_filter,
    _preserve_stored_business_baseline,
    _template_group_expression,
    _template_group_label,
    build_prioritized_action_groups_payload,
    enrich_actions_with_write_policy,
    list_actions_with_priority,
    suppress_source_job_content_actions_for_crawl_blocker,
)
from app.services.mongo import get_db


def test_preserve_stored_business_baseline_keeps_creation_snapshot():
    stored = {
        "baseline": {
            "captured_at": "2026-04-01T00:00:00+00:00",
            "clicks_28d": None,
        }
    }
    refreshed = {
        "baseline": {
            "captured_at": "2026-05-01T00:00:00+00:00",
            "clicks_28d": 42,
        },
        "impact": {"score_0_100": 80},
    }

    merged = _preserve_stored_business_baseline(stored_context=stored, refreshed_context=refreshed)

    assert merged is not None
    assert merged["baseline"] == stored["baseline"]
    assert merged["impact"]["score_0_100"] == 80


def test_preserve_stored_business_baseline_refreshes_when_business_identity_changes():
    stored = {
        "category": "commerce_snippet_quality",
        "outcome": "product_category_growth",
        "grouping_scope": "template",
        "business_fingerprint": "old-fingerprint",
        "baseline": {
            "captured_at": "2026-04-01T00:00:00+00:00",
            "clicks_28d": None,
        },
    }
    refreshed = {
        "category": "ctr_opportunity",
        "outcome": "seo_clicks",
        "grouping_scope": "url",
        "business_fingerprint": "new-fingerprint",
        "baseline": {
            "captured_at": "2026-05-01T00:00:00+00:00",
            "clicks_28d": 42,
        },
        "impact": {"score_0_100": 80},
    }

    merged = _preserve_stored_business_baseline(stored_context=stored, refreshed_context=refreshed)

    assert merged is not None
    assert merged["baseline"] == refreshed["baseline"]


def test_latest_completed_scan_ignores_post_apply_recrawl(test_env):
    db = get_db()
    project_id = str(ObjectId())
    full_scan_id = ObjectId()
    post_apply_scan_id = ObjectId()
    db["crawl_jobs"].insert_many(
        [
            {
                "_id": full_scan_id,
                "project_id": project_id,
                "status": "DONE",
                "source": "site_scan",
                "stats": {"actions_created": 500},
                "finished_at": datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc),
                "updated_at": datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc),
                "config": {"max_urls_total": 500, "max_depth": 3},
            },
            {
                "_id": post_apply_scan_id,
                "project_id": project_id,
                "status": "DONE",
                "source": "post_apply_recrawl",
                "stats": {"actions_created": 27},
                "finished_at": datetime(2026, 5, 2, 10, 0, tzinfo=timezone.utc),
                "updated_at": datetime(2026, 5, 2, 10, 0, tzinfo=timezone.utc),
                "config": {"max_urls_total": 1, "max_depth": 1},
            },
        ]
    )

    latest = _resolve_latest_completed_job(project_id=project_id, db=db)

    assert latest is not None
    assert latest["id"] == str(full_scan_id)


def test_business_outcome_grouping_uses_business_context_as_source_of_truth():
    expression = _business_outcome_group_expression()

    assert expression["$cond"]["then"] == {"$ifNull": ["$business_context.outcome", ""]}
    assert {"$ne": [{"$ifNull": ["$business_context.outcome", ""]}, ""]} in expression["$cond"]["if"]["$and"]
    assert {"$ne": [{"$ifNull": ["$business_context.outcome", ""]}, "template_impact"]} in expression["$cond"]["if"]["$and"]
    branches = expression["$cond"]["else"]["$switch"]["branches"]
    assert any(branch["then"] == "product_category_growth" for branch in branches)
    assert any(branch["then"] == "image_accessibility" for branch in branches)
    assert any(branch["then"] == "internal_linking" for branch in branches)
    assert any(branch["then"] == "technical_foundation" for branch in branches)
    assert expression["$cond"]["else"]["$switch"]["default"] == "template_impact"


def test_business_outcome_filter_includes_derived_product_category_actions():
    query = {"project_id": "project-1"}

    _merge_business_outcome_filter(query, "product_category_growth")

    assert query["$and"] == [
        {
            "$or": [
                {"business_context.outcome": "product_category_growth"},
                {"business_context.category": "commerce_snippet_quality"},
                {
                    "type": {"$in": ["UPDATE_TITLE", "UPDATE_META_DESCRIPTION"]},
                    "$or": [
                        {"page_type": {"$in": ["product", "category"]}},
                        {
                            "url": {
                                "$regex": r"/(?:produit|product|products|categorie-produit|category|categories|collection|collections|shop)(?:/|$)",
                                "$options": "i",
                            }
                        },
                    ],
                },
            ]
        }
    ]


def test_prioritized_query_preserves_group_filters_when_search_is_present():
    query, _latest = _build_prioritized_query(
        project_id="project-1",
        status="ALL",
        search="iphone",
        action_type=None,
        business_outcome="product_category_growth",
        template_group_key=None,
        scan_scope="all_current",
        db={},
    )

    and_clauses = query["$and"]
    assert any(
        isinstance(clause, dict)
        and {"business_context.outcome": "product_category_growth"} in clause.get("$or", [])
        for clause in and_clauses
    )
    assert any(
        isinstance(clause, dict)
        and {"url": {"$regex": "iphone", "$options": "i"}} in clause.get("$or", [])
        for clause in and_clauses
    )


def test_business_outcome_filter_includes_derived_image_alt_actions():
    query = {"project_id": "project-1"}

    _merge_business_outcome_filter(query, "image_accessibility")

    assert query["$and"] == [
        {
            "$or": [
                {"business_context.outcome": "image_accessibility"},
                {"type": "ADD_ALT_TEXT"},
            ]
        }
    ]


def test_business_outcome_filter_includes_derived_technical_foundation_actions():
    query = {"project_id": "project-1"}

    _merge_business_outcome_filter(query, "technical_foundation")

    assert query["$and"] == [
        {
            "$or": [
                {"business_context.outcome": "technical_foundation"},
                {"type": {"$in": ["SET_HTML_LANG", "SET_VIEWPORT", "SET_CANONICAL", "ADD_H1"]}},
            ]
        }
    ]


def test_template_impact_filter_excludes_derived_technical_foundation_actions():
    query = {"project_id": "project-1"}

    _merge_business_outcome_filter(query, "template_impact")

    assert query["$and"] == [
        {
            "$or": [
                {
                    "business_context.outcome": "template_impact",
                    "type": {"$nin": ["SET_HTML_LANG", "SET_VIEWPORT", "SET_CANONICAL", "ADD_H1"]},
                },
                {"business_context.outcome": {"$exists": False}},
            ]
        }
    ]


def test_business_outcome_preview_key_derives_legacy_technical_foundation_actions():
    assert (
        _action_group_key(
            {"type": "SET_HTML_LANG", "business_context": {"outcome": "template_impact"}},
            "business_outcome",
        )
        == "technical_foundation"
    )


def test_business_outcome_preview_key_derives_legacy_ai_and_schema_actions():
    assert (
        _action_group_key(
            {"type": "ADD_TLDR_SUMMARY", "page_type": "article", "business_context": {"outcome": "unknown"}},
            "business_outcome",
        )
        == "ai_citation_readiness"
    )
    assert (
        _action_group_key(
            {"type": "ADD_TABLE_OF_CONTENTS", "page_type": "guide", "business_context": {}},
            "business_outcome",
        )
        == "ai_citation_readiness"
    )
    assert (
        _action_group_key(
            {"type": "PRODUCT_SCHEMA_QUALITY", "page_type": "product"},
            "business_outcome",
        )
        == "structured_data_quality"
    )


def test_ai_citation_filter_includes_all_derived_readiness_actions():
    query = {"project_id": "project-1"}

    _merge_business_outcome_filter(query, "ai_citation_readiness")

    derived_types = query["$and"][0]["$or"][1]["type"]["$in"]
    assert "ADD_TLDR_SUMMARY" in derived_types
    assert "ADD_TABLE_OF_CONTENTS" in derived_types
    assert "ADD_DEFINITION_LIST" in derived_types
    assert "IMPROVE_ENTITY_COVERAGE" in derived_types


def test_template_grouping_prefers_stable_template_group_key():
    expression = _template_group_expression()
    assert "$concat" in expression
    assert expression["$concat"][-1] == {"$ifNull": ["$type", "UNKNOWN"]}

    query = {"project_id": "project-1"}
    _merge_template_group_filter(query, "product__/products/{slug}::seo_clicks::ctr_opportunity::UPDATE_TITLE")
    clauses = query["$and"][0]["$or"]
    assert {"template_group_key": "product__/products/{slug}::seo_clicks::ctr_opportunity::UPDATE_TITLE"} in clauses
    assert {"business_context.template_group_key": "product__/products/{slug}::seo_clicks::ctr_opportunity::UPDATE_TITLE"} in clauses
    assert any(
        {"template_fingerprint": "product__/products/{slug}"} in clause.get("$or", [])
        for clause in clauses
        if isinstance(clause, dict)
    )
    assert _template_group_label("product__/products/{slug}::seo_clicks::ctr_opportunity::UPDATE_TITLE") == "Product pages \u2014 Title optimization"
    assert (
        _template_group_label("category__/{slug}/informatique/{slug}/{slug}::product_category_growth::commerce_snippet_quality::UPDATE_META_DESCRIPTION")
        == "Category pages / Informatique"
    )


def test_enrich_actions_with_write_policy_skips_recompute_when_present(monkeypatch):
    items = [
            {
                "id": "action-1",
                "page_id": "page-1",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "PROPOSED",
                "payload": {"proposed": "A specific meta description draft for this important page."},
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

    assert enriched is not items
    assert enriched[0]["write_policy"] == {"mode": "auto_safe", "safe": True}
    assert enriched[0]["execution_readiness"]["bucket"] == "NEEDS_APPROVAL"


def test_suppress_source_job_content_actions_for_crawl_blocker_hides_only_non_diagnostic_actions():
    class _Result:
        modified_count = 1

    class _FakeCollection:
        def __init__(self):
            self.query = None
            self.update = None

        def update_many(self, query, update):
            self.query = query
            self.update = update
            return _Result()

    collection = _FakeCollection()

    modified = suppress_source_job_content_actions_for_crawl_blocker(
        project_id="project-1",
        source_job_id="job-1",
        db={"actions": collection},
    )

    assert modified == 1
    assert collection.query["project_id"] == "project-1"
    assert collection.query["source_job_id"] == "job-1"
    assert collection.query["type"] == {"$ne": "CRAWL_ACCESS_BLOCKER"}
    assert collection.update["$set"]["quality_gate.visible"] is False
    assert collection.update["$set"]["quality_gate.suppression_reason"] == "sitewide_unreliable_crawl"
    assert collection.update["$set"]["publish_eligible"] is False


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

        def find_one(self, *args, **kwargs):
            return None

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
            "page_features": _EmptyCollection(),
            "cms_page_mappings": _EmptyCollection(),
            "geo_signals_latest": _EmptyCollection(),
            "nlp_signals_latest": _EmptyCollection(),
            "confidence_signals": _EmptyCollection(),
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


def test_build_prioritized_action_groups_payload_uses_exact_counts_and_bounded_items(monkeypatch):
    class _FakeCursor:
        def __init__(self, docs):
            self._docs = list(docs)

        def sort(self, *_args, **_kwargs):
            return self

        def limit(self, value):
            self._docs = self._docs[:value]
            return self

        def __iter__(self):
            return iter(self._docs)

    docs = [
        {
            "_id": "a1",
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"proposed": "A specific buyer-facing meta description for this page."},
            "write_policy": {"mode": "auto_safe", "safe": True},
            "needs_reaudit": False,
        },
        {"_id": "a2", "type": "UPDATE_TITLE", "status": "APPROVED"},
        {
            "_id": "a3",
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
            "payload": {"proposed": "A specific buyer-facing meta description for this page."},
            "write_policy": {"mode": "auto_safe", "safe": True},
            "needs_reaudit": False,
        },
    ]

    class _FakeCollection:
        def count_documents(self, _query):
            return len(docs)

        def aggregate(self, _pipeline):
            return [
                {"_id": "UPDATE_META_DESCRIPTION", "total": 2, "proposed_count": 2},
                {"_id": "UPDATE_TITLE", "total": 1, "proposed_count": 0},
            ]

        def find(self, query, _projection=None):
            filtered = [
                doc
                for doc in docs
                if doc["type"] == query.get("type") and doc["status"] == query.get("status")
            ]
            return _FakeCursor(filtered)

    action_type_calls: list[str | None] = []

    def _fake_list_actions_with_priority(**kwargs):
        action_type = kwargs["action_type"]
        action_type_calls.append(action_type)
        if action_type is None:
            return (
                [
                    {
                        "id": "UPDATE_META_DESCRIPTION-preview",
                        "type": "UPDATE_META_DESCRIPTION",
                        "status": "PROPOSED",
                        "priority_score": 75,
                        "updated_at": "2026-04-18T00:00:00Z",
                    },
                    {
                        "id": "UPDATE_TITLE-preview",
                        "type": "UPDATE_TITLE",
                        "status": "PROPOSED",
                        "priority_score": 65,
                        "updated_at": "2026-04-18T00:00:00Z",
                    },
                ],
                2,
                {"scan_scope": "latest_completed"},
            )
        return (
            [
                {
                    "id": f"{action_type}-preview",
                    "type": action_type,
                    "status": "PROPOSED",
                    "priority_score": 75 if action_type == "UPDATE_TITLE" else 65,
                    "updated_at": "2026-04-18T00:00:00Z",
                }
            ],
            1,
            {"scan_scope": "latest_completed"},
        )

    monkeypatch.setattr("app.services.actions._col", lambda db=None: _FakeCollection())
    monkeypatch.setattr(
        "app.services.actions._build_prioritized_query",
        lambda **_kwargs: ({}, {"id": "job-1", "finished_at": "2026-04-18T00:00:00Z"}),
    )
    monkeypatch.setattr("app.services.actions.list_actions_with_priority", _fake_list_actions_with_priority)
    monkeypatch.setattr(
        "app.services.actions.count_actions_by_status",
        lambda *args, **kwargs: {"ALL": 3, "PROPOSED": 2, "APPROVED": 1, "REJECTED": 0, "APPLIED": 0},
    )

    payload = build_prioritized_action_groups_payload(
        project_id="project-1",
        status="ALL",
        scan_scope="latest_completed",
        items_per_group=50,
        include_status_counts=True,
    )

    assert payload["total"] == 3
    assert payload["group_count"] == 2
    assert payload["groups"][0]["type"] == "UPDATE_META_DESCRIPTION"
    assert payload["groups"][0]["total"] == 2
    assert payload["groups"][0]["proposed_action_ids"] == ["a1", "a3"]
    assert payload["groups"][0]["items_truncated"] is True
    assert payload["status_counts"]["PROPOSED"] == 2
    assert action_type_calls == [None]


def test_build_prioritized_action_groups_payload_filters_previews_by_action_type(monkeypatch):
    class _FakeCursor:
        def __init__(self, docs):
            self._docs = list(docs)

        def sort(self, *_args, **_kwargs):
            return self

        def limit(self, value):
            self._docs = self._docs[:value]
            return self

        def __iter__(self):
            return iter(self._docs)

    class _FakeCollection:
        def count_documents(self, query):
            assert query["type"] == "PRODUCT_SCHEMA_QUALITY"
            return 1

        def aggregate(self, pipeline):
            assert pipeline[0]["$match"]["type"] == "PRODUCT_SCHEMA_QUALITY"
            return [{"_id": "structured_data_quality", "total": 1, "proposed_count": 1}]

        def find(self, query, _projection=None):
            assert query["type"] == "PRODUCT_SCHEMA_QUALITY"
            return _FakeCursor(
                [
                    {
                        "_id": "schema-1",
                        "type": "PRODUCT_SCHEMA_QUALITY",
                        "status": "PROPOSED",
                        "payload": {"schema_preview": {"preview_only": True}},
                        "write_policy": {"mode": "manual_review", "safe": False},
                        "needs_reaudit": False,
                    }
                ]
            )

    build_query_calls: list[str | None] = []
    priority_calls: list[dict] = []

    def _fake_build_prioritized_query(**kwargs):
        build_query_calls.append(kwargs["action_type"])
        return (
            {"project_id": kwargs["project_id"], "type": kwargs["action_type"]},
            {"id": "job-1", "finished_at": "2026-04-18T00:00:00Z"},
        )

    def _fake_list_actions_with_priority(**kwargs):
        priority_calls.append(kwargs)
        assert kwargs["action_type"] == "PRODUCT_SCHEMA_QUALITY"
        return (
            [
                {
                    "id": "schema-1",
                    "type": "PRODUCT_SCHEMA_QUALITY",
                    "status": "PROPOSED",
                    "business_context": {"outcome": "structured_data_quality"},
                    "priority_score": 95,
                    "updated_at": "2026-04-18T00:00:00Z",
                }
            ],
            1,
            {"scan_scope": "latest_completed"},
        )

    monkeypatch.setattr("app.services.actions._col", lambda db=None: _FakeCollection())
    monkeypatch.setattr("app.services.actions._build_prioritized_query", _fake_build_prioritized_query)
    monkeypatch.setattr("app.services.actions.list_actions_with_priority", _fake_list_actions_with_priority)

    payload = build_prioritized_action_groups_payload(
        project_id="project-1",
        status="ALL",
        action_type="PRODUCT_SCHEMA_QUALITY",
        scan_scope="latest_completed",
        group_by="business_outcome",
    )

    assert build_query_calls == ["PRODUCT_SCHEMA_QUALITY"]
    assert len(priority_calls) == 1
    assert payload["total"] == 1
    assert payload["group_by"] == "business_outcome"
    assert payload["groups"][0]["type"] == "structured_data_quality"
    assert payload["groups"][0]["items"][0]["type"] == "PRODUCT_SCHEMA_QUALITY"
    assert payload["groups"][0]["reviewable_count"] == 0
    assert payload["groups"][0]["proposed_action_ids"] == []


def test_build_prioritized_action_groups_payload_groups_legacy_actions_under_template_impact(monkeypatch):
    class _FakeCursor:
        def __init__(self, docs):
            self._docs = list(docs)

        def sort(self, *_args, **_kwargs):
            return self

        def limit(self, value):
            self._docs = self._docs[:value]
            return self

        def __iter__(self):
            return iter(self._docs)

    class _FakeCollection:
        def count_documents(self, _query):
            return 1

        def aggregate(self, _pipeline):
            return [{"_id": "template_impact", "total": 1, "proposed_count": 1}]

        def find(self, query, _projection=None):
            assert query["$and"][0]["$or"][0] == {
                "business_context.outcome": "template_impact",
                "type": {"$nin": ["SET_HTML_LANG", "SET_VIEWPORT", "SET_CANONICAL", "ADD_H1"]},
            }
            return _FakeCursor(
                [
                    {
                        "_id": "legacy-action",
                        "type": "UPDATE_META_DESCRIPTION",
                        "status": "PROPOSED",
                        "payload": {"proposed": "A specific buyer-facing meta description for this page."},
                        "write_policy": {"mode": "auto_safe", "safe": True},
                        "needs_reaudit": False,
                    }
                ]
            )

    seen: list[str | None] = []

    def _fake_list_actions_with_priority(**kwargs):
        seen.append(kwargs["business_outcome"])
        return (
            [
                {
                    "id": "legacy-action",
                    "type": "UPDATE_META_DESCRIPTION",
                    "status": "PROPOSED",
                    "business_context": {"outcome": "template_impact"},
                    "business_value_score": 40,
                    "priority_score": 50,
                }
            ],
            1,
            {"scan_scope": "latest_completed"},
        )

    monkeypatch.setattr("app.services.actions._col", lambda db=None: _FakeCollection())
    monkeypatch.setattr(
        "app.services.actions._build_prioritized_query",
        lambda **_kwargs: ({}, {"id": "job-1", "finished_at": "2026-04-18T00:00:00Z"}),
    )
    monkeypatch.setattr("app.services.actions.list_actions_with_priority", _fake_list_actions_with_priority)

    payload = build_prioritized_action_groups_payload(
        project_id="project-1",
        status="ALL",
        scan_scope="latest_completed",
        group_by="business_outcome",
    )

    assert seen == [None]
    assert payload["group_by"] == "business_outcome"
    assert payload["groups"][0]["group_label"] == "Review page quality fixes"
    assert payload["groups"][0]["proposed_action_ids"] == ["legacy-action"]
