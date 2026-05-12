# SmartGEO Architecture

This document describes the current architecture of SmartGEO as implemented in the repository.

## System Overview

SmartGEO is a multi-tenant SEO/GEO platform with four main layers:

1. Frontend dashboard in `frontend/`
2. FastAPI backend in `backend/`
3. MongoDB and Redis infrastructure
4. External integrations: Google Search Console, CMS providers, browser collector and WordPress Companion

The core product flow is:

```text
project onboarding
-> crawl job / quick scan
-> page snapshot and feature extraction
-> snapshot quality and page type validation
-> audit issues and action candidates
-> recommendation gate
-> business_context enrichment
-> dashboard review
-> optional CMS preview / dry-run / apply / schedule / rollback
```

## Frontend

Entry points:

- `frontend/app/layout.tsx`
- `frontend/app/page.tsx`
- `frontend/app/dashboard/page.tsx`
- `frontend/components/dashboard-content.tsx`

Important product routes:

- `/`
- `/login`
- `/signup`
- `/onboarding`
- `/dashboard`
- `/contact`

The current frontend stores auth and project session state in `localStorage`:

- `seo_token`
- `seo_user`
- `seo_project_id`

This is acceptable for the current demo/early product profile, but production auth hardening should move toward secure cookie/session handling later.

Dashboard sections:

- Summary
- Recommendations
- Performance
- AI Visibility
- Site Issues
- Pages
- Site Scan
- Connections
- Publish

Important frontend modules:

- `frontend/lib/api-client.ts`
- `frontend/lib/auth.ts`
- `frontend/lib/action-types.ts`
- `frontend/lib/crawl-api.ts`
- `frontend/lib/crawl-types.ts`
- `frontend/lib/geo-api.ts`
- `frontend/lib/connections-api.ts`
- `frontend/lib/executions-api.ts`

## Backend

Backend entry point:

- `backend/app/main.py`

Startup responsibilities:

- load environment configuration
- ensure MongoDB indexes
- clean zombie executions
- mark stale crawl jobs as failed
- initialize Redis-backed rate limiting when available
- start the crawl worker
- start the schedule runner
- start the GSC sync worker
- start the measurement worker

Primary API modules:

- `backend/app/api/auth.py`
- `backend/app/api/projects.py`
- `backend/app/api/onboarding.py`
- `backend/app/api/pages.py`
- `backend/app/api/features.py`
- `backend/app/api/audit.py`
- `backend/app/api/actions.py`
- `backend/app/api/dashboard.py`
- `backend/app/api/crawl_jobs.py`
- `backend/app/api/geo.py`
- `backend/app/api/google_auth.py`
- `backend/app/api/gsc.py`
- `backend/app/api/cms.py`
- `backend/app/api/executions.py`
- `backend/app/api/collector.py`

## Crawl Pipeline

Deep crawl is queue-based.

Relevant files:

- `backend/app/services/crawl_jobs.py`
- `backend/app/services/crawl_queue.py`
- `backend/app/services/crawl_worker.py`
- `backend/app/services/crawl_fetcher.py`
- `backend/app/services/_curl_fetcher.py`
- `backend/app/services/_playwright_fetcher.py`
- `backend/app/services/crawl_circuit_breaker.py`

Fetch layers:

1. `httpx`
2. `curl_cffi` fallback for stricter TLS/anti-bot behavior
3. Playwright fallback when JavaScript rendering is required and available

Discovery modes:

- `HYBRID`: sitemap plus crawl discovery, with crawl discovery budget enforced.
- `REAL_CRAWL_FIRST`: starts from the seed URL, follows discovered links first, then fills remaining budget from sitemap candidates.

Crawl statistics include:

- `sitemap_queued`
- `crawl_queued`
- `sitemap_audited`
- `crawl_audited`
- `both_sources_audited`
- `sitemap_noise_rejected`
- `unreliable_snapshots`
- `error_snapshots`
- `action_suppressed_reasons`

Non-HTML sitemap noise such as images, PDFs, fonts, videos and archives is rejected before it consumes crawl budget.

## Snapshot Quality

Snapshot quality is evaluated before structural audit issues and recommendations are surfaced.

Relevant file:

- `backend/app/services/snapshot_quality.py`

Signals include:

- core SEO signal count
- thin HTML detection
- gibberish/binary-like text detection
- render-required state
- WAF/CDN/captcha/error-page patterns
- `html_sha256`
- fetch backend

If a snapshot is unreliable, SmartGEO suppresses structural SEO/GEO recommendations from that snapshot. Site-wide crawl failures are converted into a crawl/access diagnostic instead of content recommendations.

## Page Type Inference

Relevant file:

- `backend/app/services/page_type_inference.py`

The inference layer prefers specific types over generic ones:

- Product
- Article / BlogPosting / NewsArticle / TechnicalArticle
- FAQPage
- HowTo
- category and support patterns
- utility/account/cart/checkout/search/auth/vendor paths

Generic `WebPage` no longer outranks a specific JSON-LD type such as `Product`.

Persisted page type fields are used across audits, actions, pages and dashboard views:

- `page_type`
- `page_type_source`
- `page_type_confirmed`
- `page_type_confidence`

## Audit and Recommendation Pipeline

Relevant files:

- `backend/app/services/extractors/html_seo.py`
- `backend/app/services/audit_rules.py`
- `backend/app/services/audit_engine.py`
- `backend/app/services/recommendation_gate.py`
- `backend/app/services/action_payloads.py`
- `backend/app/services/actions.py`
- `backend/app/services/business_context.py`
- `backend/app/services/template_detection.py`
- `backend/app/services/confidence_engine.py`
- `backend/app/services/priority_scorer.py`

Pipeline stages:

1. HTML and metadata extraction
2. snapshot-quality evaluation
3. page-type inference
4. audit issue generation
5. action payload generation
6. quality gate
7. business-context enrichment
8. template fingerprint/group-key assignment
9. dynamic confidence enrichment
10. write-policy enrichment
11. prioritization and dashboard grouping

The action contract remains backward compatible, but actions now include business fields:

- `business_context`
- `business_fingerprint`
- `business_value_score`
- `automation_level`
- `risk_level`
- `template_fingerprint`
- `template_group_key`
- `confidence_level`

For the business recommendation contract, see `docs/recommendation-engine.md`.

## GEO and AI Visibility

Relevant files:

- `backend/app/services/nlp_analyzer.py`
- `backend/app/services/embedding_service.py`
- `backend/app/services/prompt_tester.py`
- `backend/app/services/geo_analyzer.py`
- `backend/app/services/geo_store.py`
- `backend/app/services/geo_action_generator.py`
- `backend/app/services/geo_llm_actions.py`

The GEO layer is intentionally grounded in crawlable, visible page evidence. It should not promise AI Overview or AI citation inclusion. The product language is "readiness", "clarity", "structure" and "crawl/access policy", not guaranteed AI placement.

## GSC and Search Visibility

Relevant files:

- `backend/app/api/google_auth.py`
- `backend/app/api/gsc.py`
- `backend/app/services/google_oauth.py`
- `backend/app/services/gsc_sync.py`
- `backend/app/services/gsc_sync_worker.py`
- `backend/app/services/search_visibility_service.py`

GSC is the primary source for measured business opportunity:

- clicks
- impressions
- CTR
- average position
- page-level search performance

Without GSC, SmartGEO can show qualitative crawl and content recommendations, but it must not invent numeric click uplift or revenue estimates.

## CMS and Execution

Relevant files:

- `backend/app/api/cms.py`
- `backend/app/api/executions.py`
- `backend/app/services/cms_factory.py`
- `backend/app/services/cms_wordpress.py`
- `backend/app/services/cms_shopify.py`
- `backend/app/services/cms_prestashop.py`
- `backend/app/services/cms_preview.py`
- `backend/app/services/cms_write_policy.py`
- `backend/app/services/execution_engine.py`
- `backend/app/services/schedule_runner.py`
- `backend/app/services/measurement_worker.py`

Execution workflow:

1. review recommendation
2. preview or dry-run
3. approve
4. apply now or schedule
5. track timeline
6. rollback where supported
7. post-apply re-audit
8. measurement verdict and confidence update

Write support is action-specific and CMS-specific. WordPress is the strongest execution path today. Shopify and PrestaShop are supported integrations, but not every action type is executable across every CMS.

## Data Model

Indexes are managed from:

- `backend/app/services/indexes.py`

Core collections:

- `users`
- `projects`
- `pages`
- `page_features`
- `page_features_history`
- `page_audits`
- `page_audits_history`
- `actions`
- `crawl_jobs`
- `crawl_job_urls`
- `gsc_metrics_latest`
- `gsc_metrics_history`
- `nlp_signals_latest`
- `nlp_signals_history`
- `geo_signals_latest`
- `geo_signals_history`
- `google_connections`
- `cms_connections`
- `cms_page_mappings`
- `action_executions`
- `measurement_jobs`
- `confidence_signals`

The platform uses a `latest + history` pattern for features, audits and GSC metrics. Dashboard reads favor latest-state collections; review, execution, measurement and regression flows can inspect history.

## External Companions

### Browser Collector

The browser collector helps capture HTML when server-side crawling is blocked by WAF, CDN or anti-bot systems.

Relevant files:

- `extension/background.js`
- `extension/popup.js`
- `backend/app/api/collector.py`
- `backend/app/services/collector_service.py`

### WordPress Companion

The WordPress Companion supports SmartGEO-managed FAQ rendering and matching JSON-LD on supported WordPress resources.

Relevant files:

- `wordpress-companion/smartgeo-companion.php`
- `wordpress-companion/README.md`

## Security and Guardrails

Implemented safeguards:

- JWT authentication
- project ownership checks
- ObjectId validation
- SSRF protection
- Redis-backed rate limiting with fallbacks
- crawl circuit breaker
- token encryption for third-party credentials
- request IDs for tracing
- recommendation quality gates
- publish-safety gates

Relevant files:

- `backend/app/middleware/rate_limit.py`
- `backend/app/middleware/request_id.py`
- `backend/app/services/ssrf.py`
- `backend/app/services/token_encryption.py`
- `backend/app/services/url_policy.py`
- `backend/app/services/recommendation_gate.py`

## Runtime Maturity

Current runtime shape:

- API, crawl worker, schedule runner, GSC sync worker and measurement worker start in one backend process.
- This is acceptable for local development and early deployments.
- At scale, split API, crawl worker, scheduler and measurement/GSC workers into separate processes.

Current product maturity:

- strongest CMS execution path: WordPress
- current recommendation engine: conservative and business-context aware
- current GEO positioning: readiness and crawlability, not guaranteed AI placement
- current auth model: localStorage token, not final production session hardening
