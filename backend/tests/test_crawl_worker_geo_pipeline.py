from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest
from bson import ObjectId

from app.services.crawl_fetcher import FetchResult
from app.services.crawl_queue import URL_STATE_ACTIONED, enqueue_url
from app.services.crawl_worker import JobRuntime, _url_worker_loop
from app.services.mongo import get_db


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _fake_nlp_payload() -> dict[str, object]:
    return {
        "entities": [],
        "entity_type_counts": {},
        "topics": ["seo"],
        "intent": "informational",
        "word_count": 42,
        "sentence_count": 3,
        "avg_sentence_length": 14.0,
        "language": "en",
        "clean_text": (
            "seo guide with references and practical steps for technical optimization, "
            "content structure, entity coverage, trust signals, and ai-friendly answers"
        ),
    }


@pytest.mark.anyio
async def test_crawl_worker_produces_nlp_and_geo_signals(monkeypatch, test_env):
    _ = test_env
    db = get_db()

    project_id = str(ObjectId())
    job_id = str(ObjectId())
    user_id = str(ObjectId())
    now = _utc_now()

    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "created_by_user_id": user_id,
            "status": "RUNNING",
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {
                "discovered_total": 0,
                "queued_total": 0,
                "fetched_ok": 0,
                "failed": 0,
                "skipped": 0,
                "extracted_done": 0,
                "audits_done": 0,
                "actions_created": 0,
                "sitemap_discovered": 0,
                "crawl_discovered": 0,
                "noise_rejected_count": 0,
                "missing_from_sitemap_count": 0,
                "not_crawlable_from_sitemap_count": 0,
                "consecutive_fail": 0,
            },
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "test-worker",
            "lease_expires_at": now,
            "heartbeat_at": now,
        }
    )

    params_policy = {"mode": "allowlist", "allow_params": ["page", "p", "paged"], "pagination_max": 10}
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com",
        source="CRAWL",
        depth=0,
        params_policy=params_policy,
    )

    class FakeFetcher:
        async def fetch_page(self, **kwargs):
            html = """
            <html>
              <head><title>SEO Guide</title><meta name="description" content="A practical SEO guide with references." /></head>
              <body>
                <h1>SEO guide</h1><h2>How to optimize</h2><h3>Checklist</h3>
                <p>According to studies, CTR improved by 25% in 2025.</p>
                <ul><li>Title</li><li>Meta</li></ul>
                <table><tr><td>Metric</td><td>Value</td></tr></table>
              </body>
            </html>
            """
            return FetchResult(
                state="FETCHED",
                url_fetched=str(kwargs["url"]),
                status_code=200,
                content_type="text/html; charset=utf-8",
                content_length=len(html.encode("utf-8")),
                html=html,
            )

    async def _fake_prompt_tests(**kwargs):
        return {
            "prompts_tested": 0,
            "presence_score": 0.0,
            "facts_reused_score": 0.0,
            "attribution_score": 0.0,
            "geo_visibility_score": 0.0,
            "results": [],
            "mock": True,
        }

    monkeypatch.setattr("app.services.crawl_worker.run_prompt_tests", _fake_prompt_tests)
    monkeypatch.setattr(
        "app.services.crawl_worker.extract_nlp_signals",
        lambda *args, **kwargs: {
            **_fake_nlp_payload(),
            "intent": "guide",
            "word_count": 460,
            "topics": [{"topic": "seo", "count": 10}],
            "clean_text_excerpt": "Grounded excerpt for FAQ generation. SEO guidance improves structure and answer quality.",
        },
    )
    monkeypatch.setattr("app.services.crawl_worker.compute_embedding", lambda *args, **kwargs: [0.1, 0.2, 0.3])
    monkeypatch.setattr(
        "app.services.crawl_worker.run_audit",
        lambda payload, **kwargs: {
            "page_id": payload["page_id"],
            "url": payload["url"],
            "score": 90,
            "issues_count": 0,
            "issues": [],
            "actions": [],
        },
    )

    runtime = JobRuntime()
    await _url_worker_loop(
        worker_id="test-worker",
        job_id=job_id,
        project_id=project_id,
        fetcher=FakeFetcher(),
        allowed_hosts={"example.com"},
        allow_subdomains=False,
        respect_robots=True,
        params_policy=params_policy,
        max_depth=1,
        max_urls_total=5,
        sitemap_only=True,
        crawl_discovery_budget=0,
        concurrency=1,
        runtime=runtime,
        runtime_lock=asyncio.Lock(),
        stop_event=asyncio.Event(),
        base_host="example.com",
    )

    url_doc = db["crawl_job_urls"].find_one({"job_id": job_id})
    assert url_doc is not None
    assert url_doc["state"] == URL_STATE_ACTIONED

    assert db["nlp_signals_latest"].count_documents({"project_id": project_id}) == 1
    assert db["geo_signals_latest"].count_documents({"project_id": project_id}) == 1


@pytest.mark.anyio
async def test_crawl_worker_prompt_test_limit_is_strict(monkeypatch, test_env):
    _ = test_env
    db = get_db()

    project_id = str(ObjectId())
    job_id = str(ObjectId())
    user_id = str(ObjectId())
    now = _utc_now()

    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "created_by_user_id": user_id,
            "status": "RUNNING",
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {
                "discovered_total": 0,
                "queued_total": 0,
                "fetched_ok": 0,
                "failed": 0,
                "skipped": 0,
                "extracted_done": 0,
                "audits_done": 0,
                "actions_created": 0,
                "sitemap_discovered": 0,
                "crawl_discovered": 0,
                "noise_rejected_count": 0,
                "missing_from_sitemap_count": 0,
                "not_crawlable_from_sitemap_count": 0,
                "consecutive_fail": 0,
            },
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "test-worker",
            "lease_expires_at": now,
            "heartbeat_at": now,
        }
    )

    params_policy = {"mode": "allowlist", "allow_params": ["page", "p", "paged"], "pagination_max": 10}
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/page-1",
        source="CRAWL",
        depth=0,
        params_policy=params_policy,
    )
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com/page-2",
        source="CRAWL",
        depth=0,
        params_policy=params_policy,
    )

    class FakeFetcher:
        async def fetch_page(self, **kwargs):
            html = f"""
            <html>
              <head><title>{kwargs['url']}</title></head>
              <body>
                <h1>SEO guide</h1>
                <p>According to studies, CTR improved by 25% in 2025.</p>
              </body>
            </html>
            """
            return FetchResult(
                state="FETCHED",
                url_fetched=str(kwargs["url"]),
                status_code=200,
                content_type="text/html; charset=utf-8",
                content_length=len(html.encode("utf-8")),
                html=html,
            )

    call_counter = {"count": 0}

    async def _fake_prompt_tests(**kwargs):
        call_counter["count"] += 1
        await asyncio.sleep(0.05)
        return {
            "prompts_tested": 1,
            "presence_score": 0.4,
            "facts_reused_score": 0.3,
            "attribution_score": 0.2,
            "geo_visibility_score": 0.32,
            "results": [],
            "mock": False,
        }

    monkeypatch.setattr("app.services.crawl_worker.MAX_PROMPT_TEST_PAGES", 1)
    monkeypatch.setattr("app.services.crawl_worker.run_prompt_tests", _fake_prompt_tests)
    monkeypatch.setattr("app.services.crawl_worker.extract_nlp_signals", lambda *args, **kwargs: _fake_nlp_payload())
    monkeypatch.setattr("app.services.crawl_worker.compute_embedding", lambda *args, **kwargs: [0.1, 0.2, 0.3])
    monkeypatch.setattr(
        "app.services.crawl_worker.run_audit",
        lambda payload, **kwargs: {
            "page_id": payload["page_id"],
            "url": payload["url"],
            "score": 90,
            "issues_count": 0,
            "issues": [],
            "actions": [],
        },
    )

    runtime = JobRuntime()
    runtime_lock = asyncio.Lock()
    stop_event = asyncio.Event()

    await asyncio.gather(
        _url_worker_loop(
            worker_id="test-worker-1",
            job_id=job_id,
            project_id=project_id,
            fetcher=FakeFetcher(),
            allowed_hosts={"example.com"},
            allow_subdomains=False,
            respect_robots=True,
            params_policy=params_policy,
            max_depth=1,
            max_urls_total=5,
            sitemap_only=True,
            crawl_discovery_budget=0,
            concurrency=2,
            runtime=runtime,
            runtime_lock=runtime_lock,
            stop_event=stop_event,
            base_host="example.com",
        ),
        _url_worker_loop(
            worker_id="test-worker-2",
            job_id=job_id,
            project_id=project_id,
            fetcher=FakeFetcher(),
            allowed_hosts={"example.com"},
            allow_subdomains=False,
            respect_robots=True,
            params_policy=params_policy,
            max_depth=1,
            max_urls_total=5,
            sitemap_only=True,
            crawl_discovery_budget=0,
            concurrency=2,
            runtime=runtime,
            runtime_lock=runtime_lock,
            stop_event=stop_event,
            base_host="example.com",
        ),
    )

    assert call_counter["count"] == 1

    geo_docs = list(db["geo_signals_latest"].find({"project_id": project_id}))
    assert len(geo_docs) == 2
    skipped_count = sum(1 for doc in geo_docs if doc.get("prompt_test", {}).get("skipped") is True)
    assert skipped_count == 1


@pytest.mark.anyio
async def test_crawl_worker_disables_remaining_prompt_tests_after_repeated_timeouts(monkeypatch, test_env):
    _ = test_env
    db = get_db()

    project_id = str(ObjectId())
    job_id = str(ObjectId())
    user_id = str(ObjectId())
    now = _utc_now()

    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "created_by_user_id": user_id,
            "status": "RUNNING",
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {
                "discovered_total": 0,
                "queued_total": 0,
                "fetched_ok": 0,
                "failed": 0,
                "skipped": 0,
                "extracted_done": 0,
                "audits_done": 0,
                "actions_created": 0,
                "sitemap_discovered": 0,
                "crawl_discovered": 0,
                "noise_rejected_count": 0,
                "missing_from_sitemap_count": 0,
                "not_crawlable_from_sitemap_count": 0,
                "consecutive_fail": 0,
            },
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "test-worker",
            "lease_expires_at": now,
            "heartbeat_at": now,
        }
    )

    params_policy = {"mode": "allowlist", "allow_params": ["page", "p", "paged"], "pagination_max": 10}
    for suffix in ("page-1", "page-2", "page-3"):
        enqueue_url(
            job_id=job_id,
            project_id=project_id,
            raw_url=f"https://example.com/{suffix}",
            source="CRAWL",
            depth=0,
            params_policy=params_policy,
        )

    class FakeFetcher:
        async def fetch_page(self, **kwargs):
            html = f"""
            <html>
              <head><title>{kwargs['url']}</title></head>
              <body>
                <h1>SEO guide</h1>
                <p>According to studies, CTR improved by 25% in 2025.</p>
              </body>
            </html>
            """
            return FetchResult(
                state="FETCHED",
                url_fetched=str(kwargs["url"]),
                status_code=200,
                content_type="text/html; charset=utf-8",
                content_length=len(html.encode("utf-8")),
                html=html,
            )

    async def _slow_prompt_tests(**kwargs):
        await asyncio.sleep(0.05)
        return {
            "prompts_tested": 1,
            "presence_score": 0.4,
            "facts_reused_score": 0.3,
            "attribution_score": 0.2,
            "geo_visibility_score": 0.32,
            "results": [],
            "mock": False,
        }

    monkeypatch.setattr("app.services.crawl_worker.MAX_PROMPT_TEST_PAGES", 10)
    monkeypatch.setattr("app.services.crawl_worker.PROMPT_TEST_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr("app.services.crawl_worker.PROMPT_TEST_TIMEOUT_FAIL_LIMIT", 2)
    monkeypatch.setattr("app.services.crawl_worker.run_prompt_tests", _slow_prompt_tests)
    monkeypatch.setattr("app.services.crawl_worker.extract_nlp_signals", lambda *args, **kwargs: _fake_nlp_payload())
    monkeypatch.setattr("app.services.crawl_worker.compute_embedding", lambda *args, **kwargs: [0.1, 0.2, 0.3])
    def _fake_run_audit(payload, **kwargs):
        assert payload["project_id"] == project_id
        return {
            "page_id": payload["page_id"],
            "url": payload["url"],
            "score": 90,
            "issues_count": 0,
            "issues": [],
            "actions": [],
        }

    monkeypatch.setattr("app.services.crawl_worker.run_audit", _fake_run_audit)

    runtime = JobRuntime()
    runtime_lock = asyncio.Lock()
    stop_event = asyncio.Event()

    await asyncio.gather(
        _url_worker_loop(
            worker_id="test-worker-1",
            job_id=job_id,
            project_id=project_id,
            fetcher=FakeFetcher(),
            allowed_hosts={"example.com"},
            allow_subdomains=False,
            respect_robots=True,
            params_policy=params_policy,
            max_depth=1,
            max_urls_total=10,
            sitemap_only=True,
            crawl_discovery_budget=0,
            concurrency=2,
            runtime=runtime,
            runtime_lock=runtime_lock,
            stop_event=stop_event,
            base_host="example.com",
        ),
        _url_worker_loop(
            worker_id="test-worker-2",
            job_id=job_id,
            project_id=project_id,
            fetcher=FakeFetcher(),
            allowed_hosts={"example.com"},
            allow_subdomains=False,
            respect_robots=True,
            params_policy=params_policy,
            max_depth=1,
            max_urls_total=10,
            sitemap_only=True,
            crawl_discovery_budget=0,
            concurrency=2,
            runtime=runtime,
            runtime_lock=runtime_lock,
            stop_event=stop_event,
            base_host="example.com",
        ),
    )

    assert runtime.prompt_test_disabled is True

    geo_docs = list(db["geo_signals_latest"].find({"project_id": project_id}))
    assert len(geo_docs) == 3
    disabled_count = sum(
        1
        for doc in geo_docs
        if doc.get("prompt_test", {}).get("skip_reason") == "PROMPT_TEST_DISABLED"
    )
    timeout_count = sum(
        1
        for doc in geo_docs
        if doc.get("prompt_test", {}).get("error_code") == "PROMPT_TEST_TIMEOUT"
    )
    assert timeout_count == 2
    assert disabled_count == 1


@pytest.mark.anyio
async def test_crawl_worker_generates_geo_actions_bridge(monkeypatch, test_env):
    _ = test_env
    db = get_db()

    project_id = str(ObjectId())
    job_id = str(ObjectId())
    user_id = str(ObjectId())
    now = _utc_now()

    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "created_by_user_id": user_id,
            "status": "RUNNING",
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {
                "discovered_total": 0,
                "queued_total": 0,
                "fetched_ok": 0,
                "failed": 0,
                "skipped": 0,
                "extracted_done": 0,
                "audits_done": 0,
                "actions_created": 0,
                "sitemap_discovered": 0,
                "crawl_discovered": 0,
                "noise_rejected_count": 0,
                "missing_from_sitemap_count": 0,
                "not_crawlable_from_sitemap_count": 0,
                "consecutive_fail": 0,
            },
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "test-worker",
            "lease_expires_at": now,
            "heartbeat_at": now,
        }
    )

    params_policy = {"mode": "allowlist", "allow_params": ["page", "p", "paged"], "pagination_max": 10}
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com",
        source="CRAWL",
        depth=0,
        params_policy=params_policy,
    )

    class FakeFetcher:
        async def fetch_page(self, **kwargs):
            html = """
            <html>
              <head><title>Guide</title></head>
              <body>
                <h1>Guide</h1>
                <p>This is a comprehensive guide covering many topics about search engine
                optimisation and generative engine optimisation for modern websites that
                need to rank well in both traditional and AI-powered search results.</p>
              </body>
            </html>
            """
            return FetchResult(
                state="FETCHED",
                url_fetched=str(kwargs["url"]),
                status_code=200,
                content_type="text/html; charset=utf-8",
                content_length=len(html.encode("utf-8")),
                html=html,
            )

    async def _fake_prompt_tests(**kwargs):
        return {
            "prompts_tested": 0,
            "presence_score": 0.0,
            "facts_reused_score": 0.0,
            "attribution_score": 0.0,
            "geo_visibility_score": 0.0,
            "results": [],
            "mock": True,
        }

    monkeypatch.setattr("app.services.crawl_worker.run_prompt_tests", _fake_prompt_tests)
    monkeypatch.setattr("app.services.crawl_worker.extract_nlp_signals", lambda *args, **kwargs: _fake_nlp_payload())
    monkeypatch.setattr("app.services.crawl_worker.compute_embedding", lambda *args, **kwargs: [0.1, 0.2, 0.3])
    monkeypatch.setattr(
        "app.services.crawl_worker.compute_geo_signals",
        lambda *args, **kwargs: {
            "answer_first_score": 0.1,
            "citation_readiness_score": 0.2,
            "entity_coverage_score": 0.2,
            "freshness_score": 0.2,
            "structure_score": 0.2,
            "geo_total_score": 22,
        },
    )
    monkeypatch.setattr(
        "app.services.crawl_worker.generate_geo_actions",
        lambda **kwargs: [],
    )
    monkeypatch.setattr(
        "app.services.crawl_worker.get_faq_action_candidate",
        lambda **kwargs: {
            "type": "ADD_FAQ_SCHEMA",
            "target": {"scope": "page"},
            "rationale": "Low GEO score should generate a deterministic geo action in the bridge test.",
            "source": "geo_analyzer",
            "source_rule": {
                "id": "geo_faq_schema",
                "severity": "HIGH",
                "ease_of_fix": "MEDIUM",
                "score_key": "answer_first_score",
                "threshold": 0.30,
            },
            "geo_score_context": {
                "score_key": "answer_first_score",
                "score_value": 0.1,
                "threshold": 0.30,
                "geo_total": 22,
            },
            "debug_context": {"intent": "guide", "word_count": 460},
        },
    )
    async def _fake_faq_recommendation(**kwargs):
        _ = kwargs
        return {
            "payload": {
                "manual_only": True,
                "support_mode": "manual_only",
                "summary": "3 FAQ candidates generated from page content. Manual review required.",
                "faq_candidates": [
                    {
                        "question": "What improves answer quality?",
                        "answer": "Clear structure and grounding improve answer quality for AI systems.",
                        "evidence_excerpt": "SEO guidance improves structure and answer quality.",
                    },
                    {
                        "question": "Why add FAQ schema?",
                        "answer": "FAQ schema can help AI systems extract answers more reliably from the page.",
                        "evidence_excerpt": "Grounded excerpt for FAQ generation.",
                    },
                    {
                        "question": "What should be reviewed manually?",
                        "answer": "FAQ drafts should be checked before adding schema markup to a client site.",
                        "evidence_excerpt": "Grounded excerpt for FAQ generation.",
                    },
                ],
                "jsonld": {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": []},
            },
            "debug_context": {"generation_model": "qwen3:8b"},
        }
    monkeypatch.setattr(
        "app.services.crawl_worker.generate_faq_schema_recommendation",
        _fake_faq_recommendation,
    )
    monkeypatch.setattr(
        "app.services.crawl_worker.run_audit",
        lambda payload, **kwargs: {
            "page_id": payload["page_id"],
            "url": payload["url"],
            "score": 90,
            "issues_count": 0,
            "issues": [],
            "actions": [],
        },
    )

    runtime = JobRuntime()
    await _url_worker_loop(
        worker_id="test-worker",
        job_id=job_id,
        project_id=project_id,
        fetcher=FakeFetcher(),
        allowed_hosts={"example.com"},
        allow_subdomains=False,
        respect_robots=True,
        params_policy=params_policy,
        max_depth=1,
        max_urls_total=5,
        sitemap_only=True,
        crawl_discovery_budget=0,
        concurrency=1,
        runtime=runtime,
        runtime_lock=asyncio.Lock(),
        stop_event=asyncio.Event(),
        base_host="example.com",
    )

    geo_action = db["actions"].find_one({"project_id": project_id, "source": "geo_analyzer"})
    assert geo_action is not None
    assert geo_action.get("geo_score_context", {}).get("geo_total") == 22
    assert geo_action["payload"]["support_mode"] == "manual_only"
    assert len(geo_action["payload"]["faq_candidates"]) == 3


@pytest.mark.anyio
async def test_crawl_worker_uses_project_config_for_geo_filters(monkeypatch, test_env):
    _ = test_env
    db = get_db()

    project_id = str(ObjectId())
    job_id = str(ObjectId())
    user_id = str(ObjectId())
    now = _utc_now()

    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "created_by_user_id": user_id,
            "status": "RUNNING",
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {
                "discovered_total": 0,
                "queued_total": 0,
                "fetched_ok": 0,
                "failed": 0,
                "skipped": 0,
                "extracted_done": 0,
                "audits_done": 0,
                "actions_created": 0,
                "sitemap_discovered": 0,
                "crawl_discovered": 0,
                "noise_rejected_count": 0,
                "missing_from_sitemap_count": 0,
                "not_crawlable_from_sitemap_count": 0,
                "consecutive_fail": 0,
            },
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "test-worker",
            "lease_expires_at": now,
            "heartbeat_at": now,
        }
    )

    params_policy = {"mode": "allowlist", "allow_params": ["page", "p", "paged"], "pagination_max": 10}
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com",
        source="CRAWL",
        depth=0,
        params_policy=params_policy,
    )

    class FakeFetcher:
        async def fetch_page(self, **kwargs):
            html = """
            <html>
              <head><title>Guide</title></head>
              <body>
                <h1>Guide</h1>
                <p>This page contains enough grounded content for FAQ and GEO checks.</p>
              </body>
            </html>
            """
            return FetchResult(
                state="FETCHED",
                url_fetched=str(kwargs["url"]),
                status_code=200,
                content_type="text/html; charset=utf-8",
                content_length=len(html.encode("utf-8")),
                html=html,
            )

    async def _fake_prompt_tests(**kwargs):
        return {
            "prompts_tested": 0,
            "presence_score": 0.0,
            "facts_reused_score": 0.0,
            "attribution_score": 0.0,
            "geo_visibility_score": 0.0,
            "results": [],
            "mock": True,
        }

    monkeypatch.setattr("app.services.crawl_worker.run_prompt_tests", _fake_prompt_tests)
    monkeypatch.setattr("app.services.crawl_worker.extract_nlp_signals", lambda *args, **kwargs: _fake_nlp_payload())
    monkeypatch.setattr("app.services.crawl_worker.compute_embedding", lambda *args, **kwargs: [0.1, 0.2, 0.3])
    monkeypatch.setattr(
        "app.services.crawl_worker.compute_geo_signals",
        lambda *args, **kwargs: {
            "answer_first_score": 0.1,
            "citation_readiness_score": 0.2,
            "entity_coverage_score": 0.2,
            "freshness_score": 0.2,
            "structure_score": 0.2,
            "geo_total_score": 22,
        },
    )
    monkeypatch.setattr("app.services.crawl_worker.generate_geo_actions", lambda **kwargs: [])
    monkeypatch.setattr(
        "app.services.crawl_worker.get_faq_action_candidate",
        lambda **kwargs: {
            "type": "ADD_FAQ_SCHEMA",
            "target": {"scope": "page"},
            "rationale": "FAQ candidate should be filtered by project config.",
            "source": "geo_analyzer",
            "source_rule": {
                "id": "geo_faq_schema",
                "severity": "HIGH",
                "ease_of_fix": "MEDIUM",
                "score_key": "answer_first_score",
                "threshold": 0.30,
            },
        },
    )
    monkeypatch.setattr(
        "app.services.crawl_worker.run_audit",
        lambda payload, **kwargs: {
            "page_id": payload["page_id"],
            "url": payload["url"],
            "score": 90,
            "issues_count": 0,
            "issues": [],
            "actions": [],
        },
    )

    runtime = JobRuntime()
    await _url_worker_loop(
        worker_id="test-worker",
        job_id=job_id,
        project_id=project_id,
        project_config={"disabled_action_types": ["ADD_FAQ_SCHEMA"]},
        fetcher=FakeFetcher(),
        allowed_hosts={"example.com"},
        allow_subdomains=False,
        respect_robots=True,
        params_policy=params_policy,
        max_depth=1,
        max_urls_total=5,
        sitemap_only=True,
        crawl_discovery_budget=0,
        concurrency=1,
        runtime=runtime,
        runtime_lock=asyncio.Lock(),
        stop_event=asyncio.Event(),
        base_host="example.com",
    )

    assert db["actions"].count_documents({"project_id": project_id, "source": "geo_analyzer"}) == 0
    url_doc = db["crawl_job_urls"].find_one({"job_id": job_id})
    assert url_doc is not None
    assert url_doc["state"] == URL_STATE_ACTIONED


@pytest.mark.anyio
async def test_crawl_worker_embedding_timeout_fails_open(monkeypatch, test_env):
    _ = test_env
    db = get_db()

    project_id = str(ObjectId())
    job_id = str(ObjectId())
    user_id = str(ObjectId())
    now = _utc_now()

    db["crawl_jobs"].insert_one(
        {
            "_id": ObjectId(job_id),
            "project_id": project_id,
            "created_by_user_id": user_id,
            "status": "RUNNING",
            "strategy": "HYBRID",
            "seed_url": "https://example.com",
            "config": {},
            "stats": {
                "discovered_total": 0,
                "queued_total": 0,
                "fetched_ok": 0,
                "failed": 0,
                "skipped": 0,
                "extracted_done": 0,
                "audits_done": 0,
                "actions_created": 0,
                "sitemap_discovered": 0,
                "crawl_discovered": 0,
                "noise_rejected_count": 0,
                "missing_from_sitemap_count": 0,
                "not_crawlable_from_sitemap_count": 0,
                "consecutive_fail": 0,
            },
            "errors_sample": [],
            "missing_from_sitemap_sample": [],
            "not_crawlable_from_sitemap_sample": [],
            "created_at": now,
            "updated_at": now,
            "started_at": now,
            "finished_at": None,
            "cancel_requested_at": None,
            "locked_by": "test-worker",
            "lease_expires_at": now,
            "heartbeat_at": now,
        }
    )

    params_policy = {"mode": "allowlist", "allow_params": ["page", "p", "paged"], "pagination_max": 10}
    enqueue_url(
        job_id=job_id,
        project_id=project_id,
        raw_url="https://example.com",
        source="CRAWL",
        depth=0,
        params_policy=params_policy,
    )

    class FakeFetcher:
        async def fetch_page(self, **kwargs):
            html = """
            <html>
              <head><title>Guide</title></head>
              <body>
                <h1>Guide</h1>
                <p>Comprehensive SEO and GEO guidance for ecommerce and content-heavy websites.</p>
              </body>
            </html>
            """
            return FetchResult(
                state="FETCHED",
                url_fetched=str(kwargs["url"]),
                status_code=200,
                content_type="text/html; charset=utf-8",
                content_length=len(html.encode("utf-8")),
                html=html,
            )

    async def _fake_prompt_tests(**kwargs):
        return {
            "prompts_tested": 0,
            "presence_score": 0.0,
            "facts_reused_score": 0.0,
            "attribution_score": 0.0,
            "geo_visibility_score": 0.0,
            "results": [],
            "mock": True,
        }

    def _slow_embedding(*args, **kwargs):
        import time

        time.sleep(0.05)
        return [0.1, 0.2, 0.3]

    monkeypatch.setattr("app.services.crawl_worker.NLP_STAGE_TIMEOUT_SECONDS", 0.04)
    monkeypatch.setattr("app.services.crawl_worker.run_prompt_tests", _fake_prompt_tests)
    monkeypatch.setattr("app.services.crawl_worker.extract_nlp_signals", lambda *args, **kwargs: _fake_nlp_payload())
    monkeypatch.setattr("app.services.crawl_worker.compute_embedding", _slow_embedding)
    monkeypatch.setattr(
        "app.services.crawl_worker.compute_geo_signals",
        lambda *args, **kwargs: {
            "answer_first_score": 0.1,
            "citation_readiness_score": 0.2,
            "entity_coverage_score": 0.2,
            "freshness_score": 0.2,
            "structure_score": 0.2,
            "geo_total_score": 22,
        },
    )
    monkeypatch.setattr("app.services.crawl_worker.generate_geo_actions", lambda **kwargs: [])
    monkeypatch.setattr(
        "app.services.crawl_worker.run_audit",
        lambda payload, **kwargs: {
            "page_id": payload["page_id"],
            "url": payload["url"],
            "score": 90,
            "issues_count": 0,
            "issues": [],
            "actions": [],
        },
    )

    runtime = JobRuntime()
    await _url_worker_loop(
        worker_id="test-worker",
        job_id=job_id,
        project_id=project_id,
        fetcher=FakeFetcher(),
        allowed_hosts={"example.com"},
        allow_subdomains=False,
        respect_robots=True,
        params_policy=params_policy,
        max_depth=1,
        max_urls_total=5,
        sitemap_only=True,
        crawl_discovery_budget=0,
        concurrency=1,
        runtime=runtime,
        runtime_lock=asyncio.Lock(),
        stop_event=asyncio.Event(),
        base_host="example.com",
    )

    url_doc = db["crawl_job_urls"].find_one({"job_id": job_id})
    assert url_doc is not None
    assert url_doc["state"] == URL_STATE_ACTIONED

    nlp_doc = db["nlp_signals_latest"].find_one({"project_id": project_id})
    assert nlp_doc is not None
    assert nlp_doc["embedding_model"] == "fallback-hash-timeout"
    assert "clean_text_excerpt" in nlp_doc
