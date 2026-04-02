# SmartGEO Architecture

Updated for the current repository state in April 2026.

## Overview

SmartGEO is a multi-tenant SEO and GEO automation platform built around:

- a FastAPI backend in `backend/`
- a Next.js frontend in `frontend/`
- MongoDB for product data and execution history
- Redis for rate limiting and crawl resilience
- optional external integrations such as Google Search Console and CMS providers

The product flow is no longer limited to the old Sprint 4/5 scope. The running code now covers onboarding, crawl jobs, SEO extraction, audits, GEO signals, CMS connections, and controlled execution workflows.

## System Layout

### Frontend

Main frontend entrypoints:

- `frontend/app/layout.tsx`
- `frontend/app/page.tsx`
- `frontend/app/dashboard/page.tsx`
- `frontend/components/dashboard-content.tsx`

The frontend is mostly client-side and stores session state in `localStorage`:

- `seo_token`
- `seo_user`
- `seo_project_id`

Key product routes:

- `/`
- `/login`
- `/signup`
- `/onboarding`
- `/dashboard`
- `/contact`

The dashboard shell orchestrates these sections:

- Summary
- Recommendations
- Site Issues
- Performance
- AI Visibility
- Pages
- Site Scan
- Connections
- Publish

### Backend

Main backend entrypoint:

- `backend/app/main.py`

At startup the backend:

- loads environment variables
- ensures Mongo indexes
- cleans zombie executions
- cleans stale crawl jobs
- initializes Redis if available
- starts the crawl worker in an isolated thread
- starts the schedule runner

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

### Data and Infra

- MongoDB 7 stores users, projects, pages, features, audits, actions, crawl jobs, GEO signals, connections, and execution history.
- Redis backs rate limiting and the crawl circuit breaker, with local fallbacks when unavailable.
- Local infrastructure lives in `docker-compose.yml`.
- An internal-network variant for infra-only deployments lives in `docker-compose.prod.yml`.

## Product Flows

### 1. Auth and project isolation

Auth is JWT-based:

- `POST /auth/signup`
- `POST /auth/login`
- `GET /auth/me`

Project ownership is enforced server-side. Most product data flows are scoped by `project_id`, and access is checked through project ownership before returning data.

Relevant files:

- `backend/app/services/auth.py`
- `backend/app/services/projects.py`
- `backend/app/api/deps.py`

### 2. Onboarding and quick scan

The onboarding flow creates a project, stores the selected `project_id` on the frontend, then starts a quick scan:

- `POST /projects`
- `POST /projects/{project_id}/quick-scan`
- `GET /projects/{project_id}/onboarding-status`

Quick scan is intentionally optimized for fast UX. It does not run the full heavy GEO pipeline on every page.

Relevant files:

- `frontend/app/onboarding/page.tsx`
- `backend/app/api/onboarding.py`
- `backend/app/services/onboarding.py`

### 3. Crawl pipeline

Deep crawl runs through a queue and worker model:

- job creation and status in `backend/app/api/crawl_jobs.py`
- job orchestration in `backend/app/services/crawl_jobs.py`
- queue persistence in `backend/app/services/crawl_queue.py`
- worker loop in `backend/app/services/crawl_worker.py`

Fetch strategy is layered:

1. `httpx`
2. `curl_cffi` fallback
3. Playwright JS-render fallback

Relevant files:

- `backend/app/services/crawl_fetcher.py`
- `backend/app/services/_curl_fetcher.py`
- `backend/app/services/_playwright_fetcher.py`
- `backend/app/services/crawl_circuit_breaker.py`

### 4. SEO extraction, audits, and recommendations

For crawled pages, the platform can:

- persist page snapshots
- extract technical SEO signals
- compute audit issues and scores
- generate action payloads
- score and prioritize recommendations

Relevant files:

- `backend/app/services/pages.py`
- `backend/app/services/extractors/html_seo.py`
- `backend/app/services/audit_rules.py`
- `backend/app/services/audit_engine.py`
- `backend/app/services/action_payloads.py`
- `backend/app/services/actions.py`
- `backend/app/services/priority_scorer.py`

### 5. GEO and NLP pipeline

The GEO stack extends the classic SEO flow with:

- NLP analysis
- embeddings
- prompt testing
- GEO scoring
- GEO action generation

Relevant files:

- `backend/app/services/nlp_analyzer.py`
- `backend/app/services/embedding_service.py`
- `backend/app/services/prompt_tester.py`
- `backend/app/services/geo_analyzer.py`
- `backend/app/services/geo_store.py`
- `backend/app/services/geo_action_generator.py`
- `backend/app/services/geo_llm_actions.py`

### 6. Connections and execution

External connection surfaces:

- Google Search Console OAuth and sync
- CMS connections for WordPress, Shopify, and PrestaShop
- CMS page mappings and previews

Execution workflow:

- dry-run
- impact estimate
- apply now
- schedule
- rollback
- timeline/history

Relevant files:

- `backend/app/api/google_auth.py`
- `backend/app/services/google_oauth.py`
- `backend/app/services/gsc_sync.py`
- `backend/app/api/cms.py`
- `backend/app/services/cms_factory.py`
- `backend/app/services/cms_wordpress.py`
- `backend/app/services/cms_shopify.py`
- `backend/app/services/cms_prestashop.py`
- `backend/app/services/cms_preview.py`
- `backend/app/api/executions.py`
- `backend/app/services/execution_engine.py`
- `backend/app/services/schedule_runner.py`

## Data Model

The most important collections are defined and indexed from:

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

The codebase uses a `latest + history` approach for several domains so the dashboard can read the latest state while execution and audit flows preserve history.

## Frontend Structure

The dashboard does not rely on a heavy global client data layer. Instead it uses:

- `frontend/lib/api-client.ts` for authenticated fetches
- thin typed API helpers in `frontend/lib/*.ts`
- per-tab `useEffect` and local component state

Important frontend modules:

- `frontend/lib/auth.ts`
- `frontend/lib/api-client.ts`
- `frontend/lib/crawl-api.ts`
- `frontend/lib/geo-api.ts`
- `frontend/lib/connections-api.ts`
- `frontend/lib/executions-api.ts`

Important dashboard components:

- `frontend/components/dashboard-sidebar.tsx`
- `frontend/components/dashboard-overview-tab.tsx`
- `frontend/components/dashboard-actions-tab.tsx`
- `frontend/components/dashboard-audit-tab.tsx`
- `frontend/components/dashboard-insights-tab.tsx`
- `frontend/components/dashboard-pages-tab.tsx`
- `frontend/components/dashboard-crawl-tab.tsx`
- `frontend/components/geo-overview-tab.tsx`
- `frontend/components/dashboard-connections-tab.tsx`
- `frontend/components/dashboard-deploy-tab.tsx`

## Integrations Outside the Core Web App

### Browser collector extension

The repository includes a browser-side collector to capture HTML in cases where server-side crawling is blocked by WAF or anti-bot layers.

Relevant files:

- `extension/background.js`
- `extension/popup.js`
- `backend/app/api/collector.py`
- `backend/app/services/collector_service.py`

### WordPress Companion

The WordPress companion plugin is used for SmartGEO-managed FAQ rendering and matching JSON-LD injection on supported WordPress resources.

Relevant files:

- `wordpress-companion/smartgeo-companion.php`
- `wordpress-companion/README.md`

## Security and Guardrails

Implemented safeguards include:

- JWT authentication
- project ownership checks
- ObjectId validation
- SSRF protection
- Redis-backed rate limiting with fallbacks
- crawl circuit breaker
- token encryption for third-party credentials
- request IDs for tracing

Relevant files:

- `backend/app/middleware/rate_limit.py`
- `backend/app/middleware/request_id.py`
- `backend/app/services/ssrf.py`
- `backend/app/services/token_encryption.py`
- `backend/app/services/url_policy.py`

## Current Maturity Notes

The codebase is beyond the old sprint-only documentation, but execution support is still uneven across CMS and action types.

Current reality:

- `ADD_FAQ_SCHEMA` recommendation is multi-site, but auto-apply is currently WordPress Companion-first.
- `ADD_ALT_TEXT` execution exists for WordPress and WooCommerce-like media flows, but it is not universal across all CMSs.
- Several GEO content actions still behave as recommendation-first workflows.
- The frontend auth model is still `localStorage`-based, not cookie/session hardened.

For the latest product maturity snapshot, see:

- `docs/NEXT_STEPS.md`
- `README.md`

## Source of Truth

When docs and code disagree, trust this order:

1. running code in `backend/` and `frontend/`
2. backend tests in `backend/tests/`
3. `README.md`
4. secondary docs in `docs/`
