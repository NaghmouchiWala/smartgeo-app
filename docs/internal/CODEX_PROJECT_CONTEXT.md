# Codex Project Context

Last reviewed: 2026-05-12.

This file is a working memory note for Codex inside the repository. Read it before
making product, architecture, backend, frontend, or review decisions in SmartGEO.
Keep it updated when the product contract, architecture, execution model, or
dashboard semantics change.

## Product North Star

SmartGEO is a SaaS for SEO and GEO operations. It crawls websites, evaluates
snapshot quality, extracts SEO and content signals, finds opportunities, explains
the business value behind recommendations, and supports controlled publishing to
CMS integrations where the write path is safe.

The product is intentionally conservative. It is better to hide or downgrade a
doubtful recommendation than to show a recommendation that could damage search
visibility, customer trust, or CMS content.

SmartGEO should not be positioned as universal auto-apply across all CMSs. The
accurate positioning is controlled execution for supported CMS and action
combinations, with manual review for ambiguous or unsupported paths.

## Current Source Of Truth

Read these first when context is needed:

- `README.md`
- `docs/architecture.md`
- `docs/recommendation-engine.md`
- `docs/NEXT_STEPS.md`
- `docs/internal/qa-validation.md`
- `backend/app/main.py`
- `frontend/components/dashboard-content.tsx`

Historical planning docs can explain why choices were made, but current product
truth must come from the current code, current docs, tests, and runtime evidence.

## Repository Shape

- `backend/`: FastAPI API, crawl worker, audit/recommendation engine, GEO,
  integrations, execution engine, scheduler, GSC sync worker and measurement
  worker.
- `frontend/`: Next.js App Router dashboard and marketing/auth/onboarding UI.
- `docs/`: architecture, recommendation contract, deployment, QA and next steps.
- `wordpress-companion/`: narrow WordPress plugin for SmartGEO-supported FAQ and
  SEO publishing paths.
- `extension/`: browser collector for pages blocked from server-side crawling.
- `docker-compose.yml`: local MongoDB and Redis, with Mongo as a single-node
  replica set.
- `fly.toml`: backend deployment profile.

## Core Backend Runtime

Entry point: `backend/app/main.py`.

Startup does all of the following in one process:

- loads environment from `backend/.env`
- ensures Mongo indexes
- cleans zombie executions
- marks zombie crawl jobs failed
- initializes Redis rate limiting when available
- starts the crawl worker in an isolated thread/event loop
- starts the schedule runner
- starts the GSC sync worker
- starts the measurement worker

This single-process API + worker + scheduler + sync + measurement shape is
acceptable for local and early deployment. At scale, split API, crawl worker,
scheduler, GSC sync and measurement into separate processes.

Important routers:

- `backend/app/api/auth.py`: signup, login, JWT, email verification, password
  reset, Google ID token auth.
- `backend/app/api/projects.py`: project CRUD, recommendation config,
  bootstrap.
- `backend/app/api/onboarding.py`: quick scan and onboarding status.
- `backend/app/api/crawl_jobs.py`: create/list/get/cancel crawl jobs, URL and
  error views.
- `backend/app/api/pages.py`, `features.py`, `audit.py`: page ingest,
  extraction, audit and history endpoints.
- `backend/app/api/actions.py`, `dashboard.py`: recommendations, prioritization,
  grouping, counts and dashboard snapshots.
- `backend/app/api/geo.py`: AI visibility overview, pages and opportunities.
- `backend/app/api/google_auth.py`, `gsc.py`: Google OAuth, property connect,
  sync and metrics.
- `backend/app/api/cms.py`: CMS connect/status/sync/mappings/preview/companion.
- `backend/app/api/executions.py`: dry-run, apply, schedule, rollback and
  timeline.
- `backend/app/api/collector.py`: browser collector tokens, tasks and HTML ingest.

## Core Product Pipeline

Main flow:

```text
project onboarding
-> crawl job or quick scan
-> fetch / browser collector fallback
-> page latest upsert
-> HTML feature extraction
-> snapshot quality evaluation
-> page type inference
-> audit issue generation
-> action payload generation
-> recommendation gate
-> business context enrichment
-> template fingerprint/group-key enrichment
-> dynamic confidence enrichment
-> CMS write-policy enrichment
-> prioritization and dashboard grouping
-> approval
-> optional dry-run / apply / schedule / rollback
-> post-apply recrawl
-> measurement verdict
-> confidence update
```

Key backend files:

- crawling: `backend/app/services/crawl_jobs.py`,
  `backend/app/services/crawl_queue.py`, `backend/app/services/crawl_worker.py`,
  `backend/app/services/crawl_fetcher.py`, `_curl_fetcher.py`,
  `_playwright_fetcher.py`.
- extraction and audit: `backend/app/services/extractors/html_seo.py`,
  `snapshot_quality.py`, `page_type_inference.py`, `audit_rules.py`,
  `audit_engine.py`.
- recommendations: `action_payloads.py`, `recommendation_gate.py`,
  `business_context.py`, `template_detection.py`, `confidence_engine.py`,
  `action_quality.py`, `actions.py`,
  `priority_scorer.py`.
- GEO: `nlp_analyzer.py`, `embedding_service.py`, `prompt_tester.py`,
  `geo_analyzer.py`, `geo_store.py`, `geo_action_generator.py`,
  `geo_llm_actions.py`.
- CMS and execution: `cms_connections.py`, `cms_factory.py`,
  `cms_write_policy.py`, `cms_preview.py`, `cms_wordpress.py`,
  `cms_shopify.py`, `cms_prestashop.py`, `execution_engine.py`,
  `schedule_runner.py`, `measurement_worker.py`.

## Recommendation Contract

The recommendation engine is not a raw issue list. It must produce fewer,
stronger, evidence-backed business opportunities.

Visible recommendations should answer:

- what was detected
- what evidence supports it
- why it matters for SEO, GEO or commerce
- what action is proposed
- what confidence, risk and automation level apply
- what KPI should be monitored after implementation

Important safeguards:

- unreliable snapshots must not produce publishable structural SEO/GEO actions
- site-wide crawl blockers suppress page-level content actions from that crawl
- utility/account/cart/checkout/search/auth-like pages suppress unsafe content
  actions
- page type reliability matters for structural and GEO actions
- payloads must be safe; gibberish, missing required proposed values, unsafe
  JSON-LD and destructive title changes must be suppressed
- title/meta changes must preserve important product/category tokens
- structured data must not invent price, stock, rating, review, GTIN, SKU or
  brand
- no numeric click uplift or revenue estimate without GSC data
- robots/WAF and AI crawler policy recommendations stay manual-only
- old actions become stale through `ENGINE_VERSION` and `needs_reaudit`

Current engine contract seen in the code: `ENGINE_VERSION = "3.0"`.

Actions can remain stored even when suppressed. Any customer-facing endpoint or
UI must respect `quality_gate.visible`, `payload_safe`, `publish_eligible`,
`automation_level`, `manual_only`, and `needs_reaudit`.

## Business Context

V1 enriches the existing `actions` collection. There is no separate
recommendations collection.

Important business fields:

- `business_context`
- `business_fingerprint`
- `business_value_score`
- `automation_level`
- `risk_level`
- `template_fingerprint`
- `template_group_key`
- `confidence_level`

Dashboard grouping should use business outcomes, not raw technical action type
as the primary product story. Raw types like `UPDATE_TITLE` and
`UPDATE_META_DESCRIPTION` are secondary technical detail.

Typical outcomes:

- crawl/indexing blocker
- SEO clicks
- product/category growth
- structured data quality
- internal linking
- AI citation/readiness
- template/site-wide impact

Confidence levels are:

- `REVIEW_READY`
- `AUTO_DRAFT`
- `AUTO_PUBLISH_ELIGIBLE`
- `DIAGNOSTIC`

`AUTO_PUBLISH_ELIGIBLE` means eligible for project-configured autopilot
consideration only. It must never bypass write policy, quality gates, stale
engine checks, CMS mapping, payload safety, rollback/re-audit constraints or
project autopilot settings.

## Crawl Jobs

Deep crawl is queue-based. The backend enforces one active crawl job per project.

Important semantics:

- `QUEUED`, `RUNNING`, `DONE`, `FAILED`, `CANCELLED`
- cancellation is cooperative for running jobs
- URL queue rows are deduplicated by `(job_id, url_key)`
- sitemap media/noise should be rejected before it consumes crawl budget
- `HYBRID` combines sitemap and real crawl discovery
- `REAL_CRAWL_FIRST` spends discovery budget on real link traversal first, then
  fills from sitemap candidates
- quick scans use smaller limits and skip expensive GEO/prompt-test stages
- blocked pages may transition to browser collector flow

Stats such as unreliable snapshots, error snapshots, sitemap/crawl source mix
and action suppression reasons are product-facing and must remain consistent
with Recommendations and Site Issues.

## GEO / AI Visibility

The GEO layer is a readiness and crawlability layer, not a guarantee of AI
Overview inclusion or AI citations.

Use language like:

- readiness
- answer-first structure
- entity coverage
- citation readiness
- crawl/access policy

Avoid language that guarantees placement in AI search results.

Quick scans do not feed the full GEO dashboard. Deep crawl can compute NLP,
embeddings, prompt tests, GEO signals and GEO actions. GEO actions still become
normal actions and must pass the same visibility, safety and publish gates.

## GSC / Search Visibility

GSC is the measured-opportunity source:

- clicks
- impressions
- CTR
- average position
- page-level search performance

Without GSC, SmartGEO can show qualitative crawl/content recommendations but
must not invent numeric uplift or revenue. GSC sync and search visibility states
are supporting inputs for prioritization, dashboard summaries and business
context.

## CMS And Execution

Execution is capability-based:

- WordPress is the strongest path today.
- WooCommerce is handled through WordPress capability detection where relevant.
- Shopify and PrestaShop clients exist, but unsupported write paths fall back to
  manual review.
- WordPress Companion enables safer FAQ and SEO-specific paths where installed,
  compatible and capability flags are present.

Execution flow:

```text
approve action
-> dry-run or impact estimate
-> apply now or schedule
-> claim execution atomically
-> verify action is APPROVED and not stale
-> resolve CMS mapping and write policy
-> apply through CMS client or companion
-> store execution timeline
-> mark action APPLIED when confirmed
-> schedule post-apply recrawl
-> rollback only when current CMS state still matches after-snapshot
```

Publish blockers:

- action not `APPROVED`
- `needs_reaudit`
- stale `ENGINE_VERSION`
- `quality_gate.visible=false`
- `payload_safe=false`
- `publish_eligible=false`
- manual-only or unsupported write policy
- missing CMS mapping
- active `SCHEDULED` or `APPLYING` execution for the same action
- rollback conflict unless explicit force behavior is implemented and intended

If a remote CMS apply may have succeeded but local confirmation fails, the
execution can require reconciliation. Do not hide that state from the UI.

## Frontend Architecture

Frontend is Next.js App Router with React 19, Tailwind v4, shadcn/Radix and
lucide icons.

Main app routes:

- `/`: marketing homepage
- `/login`
- `/signup`
- `/forgot-password`
- `/verify-email`
- `/onboarding`
- `/dashboard`
- `/contact`
- `/fr/*`: localized public/auth/onboarding pages

Dashboard entry:

- `frontend/app/dashboard/page.tsx`
- `frontend/components/dashboard-content.tsx`

`DashboardContent` controls:

- auth guard
- active project from localStorage
- project switcher
- active dashboard tab from `?tab=`
- global refresh trigger
- batch approve/reject
- action drawer state

Auth/project state is currently stored in localStorage:

- `seo_token`
- `seo_user`
- `seo_project_id`

This is acceptable for demo/early product, not the final production auth model.

## Dashboard Tabs

Dashboard sections:

- Summary: overview KPIs and top opportunities.
- Recommendations: prioritized actions; defaults to latest completed scan;
  grouped mode by business outcome; batch approve/reject.
- Performance: traffic/search visibility trends.
- AI Visibility: GEO summary, page scores, opportunities, detail drawers.
- Site Issues: audit issues and structural SEO health.
- Pages: paginated page snapshot, search and sort by URL/title/metrics.
- Site Scan: crawl jobs, active status, cancellation, URLs and errors.
- Connections: GSC and CMS connection flows, mappings, companion.
- Publish: approved publishable actions, dry-run/apply/schedule, timeline and
  rollback.

Important frontend contracts:

- `frontend/lib/api-client.ts`: bearer token, short GET cache, timeout,
  auto-logout on 401.
- `frontend/lib/action-types.ts`: dashboard action and business context types.
- `frontend/lib/crawl-api.ts`, `crawl-types.ts`: crawl job API and UI types.
- `frontend/lib/geo-api.ts`, `geo-types.ts`: GEO API normalization.
- `frontend/lib/connections-api.ts`, `connections-types.ts`: GSC/CMS APIs.
- `frontend/lib/executions-api.ts`: execution API wrappers.

## Data Model

Mongo is central. Indexes live in `backend/app/services/indexes.py`.

Core collections:

- `users`
- `verification_codes`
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
- `search_visibility_snapshots`
- `impact_summaries`
- `serper_usage`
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
- collector-related session/task data

Patterns:

- `latest + history` for features, audits, GSC, NLP and GEO signals.
- `project_id` is the tenant boundary in most collections.
- `projects.owner_user_id` owns tenant access.
- unique pages by `(project_id, url)`.
- unique current actions by `(project_id, page_id, type)`.
- one active crawl per project through partial unique index.
- dry-run executions have TTL.

## Security And Guardrails

Key safeguards:

- JWT authentication
- optional email verification
- project ownership checks
- page access checks for page-id endpoints
- ObjectId validation
- SSRF protection and URL policy
- token encryption for third-party credentials
- Redis-backed rate limiting, fail-open in development and fail-closed in
  production
- request IDs
- crawl circuit breaker
- recommendation quality gates
- publish-safety gates

When reviewing or changing behavior, preserve multi-tenant filtering and avoid
adding endpoints that trust raw `page_id`, `project_id` or CMS credentials
without access checks.

## Peripheral Components

Browser extension:

- files: `extension/background.js`, `extension/popup.js`,
  `extension/manifest.json`
- backend: `backend/app/api/collector.py`,
  `backend/app/services/collector_service.py`
- purpose: capture browser-rendered HTML for pages blocked by server-side
  crawler/WAF/CDN and ingest it with a collector key.

WordPress Companion:

- files: `wordpress-companion/smartgeo-companion.php`,
  `wordpress-companion/README.md`
- purpose: narrow SmartGEO companion, not a universal automation bridge.
- current role: FAQ rendering and JSON-LD, plus compatible SEO publishing paths
  where supported by plugin version/capabilities.

## Test Strategy

Backend tests live in `backend/tests`. They use a unique Mongo test DB per
session and disable the crawl worker by default through test env.

Important backend test areas:

- multitenant security
- crawl jobs and queue behavior
- crawl worker GEO pipeline
- snapshot quality
- page type inference
- audit rules and action payloads
- actions service and prioritization
- dashboard service/API
- GSC sync
- CMS API/write policy/providers
- execution engine and schedule runner
- production safety

Frontend tests live in `frontend/__tests__` and use Vitest/jsdom/happy-dom.
Important areas:

- Recommendations list/grouped behavior and pagination
- action drawer
- Pages pagination/search/sort
- Dashboard overview
- Publish gating
- execute actions dialog
- execution timeline cancel/rollback
- GEO overview
- action selection hook

## Known Local Environment Notes

This checkout runs on Windows/OneDrive. Expect:

- `rg.exe` may fail with `Access is denied`; use PowerShell `Select-String`,
  `Get-ChildItem`, `Get-Content`, or `git ls-files`.
- Git may need:
  `git -c safe.directory='C:/Users/Wassim/OneDrive - ESPRIT/Documents/seo-optimizer' ...`
- `pnpm`, Next, Vitest and Playwright can hit OneDrive/EPERM quirks.
- backend virtualenv or Python packages may be broken independently of the code.
- avoid treating local tool failures as product regressions without evidence.

## Current Watchlist

Use this section as a short list of things to double-check before claiming
behavior is correct.

- The worktree may contain broad uncommitted changes. Always inspect current
  diffs before assuming a committed baseline.
- Recommendations default to `scan_scope=latest_completed`; older historical
  actions are not the default customer dataset.
- Grouped Recommendations are business-outcome based and not a substitute for
  list pagination when every action must be inspected.
- Site Issues must not contradict Recommendation suppression for unreliable
  snapshots.
- Publish must not overstate "ready" when actions are manual-only, stale,
  scheduled, running, unsafe, or unsupported.
- Frontend crawl URL state types may lag backend queue states; verify before
  relying on exhaustive TypeScript unions.
- Some GSC sync responses can be accepted/in-progress rather than complete
  metrics payloads; keep frontend types and UI tolerant.

## How Codex Should Work In This Repo

Before code changes:

1. Read this file.
2. Read the relevant current docs and the actual code paths.
3. Check `git status --short` and avoid overwriting user changes.
4. Identify the exact product invariant involved.
5. Use tests that match the changed surface; do not rely on broad claims.

For reviews:

- lead with concrete findings only
- cite file/line evidence
- rank correctness and publish-safety above polish
- distinguish environment noise from patch-caused failures
- respect product decisions already encoded in docs/tests

For implementation:

- keep changes narrow
- preserve tenant boundaries
- preserve conservative recommendation gates
- update docs when behavior changes
- update this file when the project contract or architecture changes
