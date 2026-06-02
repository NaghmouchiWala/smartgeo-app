# SmartGEO

SmartGEO is a SaaS platform for SEO and GEO operations. It crawls websites, validates page snapshots, detects SEO/GEO opportunities, explains the business value behind each recommendation, and supports controlled execution through CMS integrations where the write path is safe.

The product is intentionally conservative: it is better to hide a doubtful recommendation than to publish a change that can damage search visibility.

## Repository

```text
seo-optimizer/
|- backend/                 FastAPI API, crawl worker, audit and recommendation engine
|- frontend/                Next.js dashboard
|- docs/                    Architecture, deployment, QA and product notes
|- wordpress-companion/     WordPress companion plugin for supported write paths
|- extension/               Browser collector for hard-to-crawl pages
|- docker-compose.yml       Local MongoDB and Redis
|- docker-compose.prod.yml  First-production VPS profile
`- README.md
```

## Current Product Scope

SmartGEO currently supports:

- project onboarding and quick scans
- crawl jobs with queueing, cancellation, URL/error views and source-mix statistics
- layered fetching with `httpx`, `curl_cffi` and Playwright fallback
- snapshot-quality evaluation before audits and recommendations
- page-type inference with JSON-LD specificity and utility-page suppression
- SEO audits, Site Issues and safety-gated action generation
- business-context recommendations with evidence, impact, confidence, risk and follow-up KPI
- template-level grouping for repeated recommendation patterns
- post-publish measurement jobs and confidence signals for controlled automation
- GSC connection and metrics ingestion for measured SEO opportunities
- GEO/AI visibility analysis and conservative GEO recommendations
- CMS connections for WordPress, Shopify and PrestaShop
- WordPress Companion support for controlled SEO meta description writes on supported SEO plugins
- dry-run, final preview, apply, schedule, rollback and execution timeline for supported CMS paths
- execution-readiness queues that separate reviewable, publishable, setup-needed, manual-only and safety-held recommendations
- crawl-quality diagnostics for blocked, WAF-protected or unreliable sites
- demo data seeding for product walkthroughs
- contact-led pricing and sales form delivery for first launch

## Recommendation Philosophy

The recommendation engine has moved from "issue list" to "business opportunity" output.

Every visible recommendation should answer:

- what was detected
- what evidence supports it
- why it matters for SEO, GEO or commerce
- what action is proposed
- what risk and automation level apply
- which KPI should be monitored after implementation

Important safeguards:

- unreliable snapshots do not produce publishable SEO/GEO actions
- page-level content recommendations are suppressed when a crawl produces a site-wide crawl/access blocker
- structured-data payloads must be based on visible or trusted data
- Product Schema remains review-only until a dedicated schema write path exists
- title/meta suggestions must preserve important product/category tokens
- no numeric click uplift is shown without GSC data
- robots/WAF and AI crawler policy recommendations are always manual-only
- old actions are invalidated through `ENGINE_VERSION` when the engine contract changes
- `AUTO_PUBLISH_ELIGIBLE` is only eligibility; project autopilot settings and publish safety gates still control execution
- approval is not publishing; approved changes still require final preview and safety checks

For details, see `docs/recommendation-engine.md` and `docs/CURRENT_STATE.md`.

## Architecture Overview

### Backend

Entry point:

- `backend/app/main.py`

Core API modules:

- `backend/app/api/auth.py`
- `backend/app/api/projects.py`
- `backend/app/api/onboarding.py`
- `backend/app/api/crawl_jobs.py`
- `backend/app/api/dashboard.py`
- `backend/app/api/actions.py`
- `backend/app/api/geo.py`
- `backend/app/api/gsc.py`
- `backend/app/api/google_auth.py`
- `backend/app/api/cms.py`
- `backend/app/api/executions.py`
- `backend/app/api/collector.py`

Core services:

- crawling: `crawl_worker.py`, `crawl_jobs.py`, `crawl_queue.py`, `crawl_fetcher.py`
- extraction and audits: `extractors/html_seo.py`, `audit_engine.py`, `audit_rules.py`
- safety: `snapshot_quality.py`, `recommendation_gate.py`, `url_policy.py`
- recommendations: `actions.py`, `business_context.py`, `action_payloads.py`, `recommendation_gate.py`, `template_detection.py`, `confidence_engine.py`, `priority_scorer.py`
- GEO: `nlp_analyzer.py`, `embedding_service.py`, `prompt_tester.py`, `geo_analyzer.py`, `geo_action_generator.py`
- CMS/execution: `cms_factory.py`, `cms_wordpress.py`, `cms_shopify.py`, `cms_prestashop.py`, `execution_engine.py`, `schedule_runner.py`, `measurement_worker.py`

### Frontend

Main dashboard composition:

- `frontend/components/dashboard-content.tsx`

Key dashboard sections:

- Summary
- Recommendations
- Performance
- AI Visibility
- Site Issues
- Pages
- Site Scan
- Connections
- Publish

### Data stores

- MongoDB stores users, projects, pages, features, audit history, actions, crawl jobs, GSC metrics, GEO signals, CMS connections and executions.
- Redis backs rate limiting and crawl circuit-breaker state.

## Local Development

### Prerequisites

- Python 3.12+
- Node.js 20+
- `pnpm`
- Docker Desktop
- Playwright browser binaries for full crawl fallback support

Optional:

- Ollama for local prompt testing
- spaCy models for richer NLP analysis

### Start infrastructure

```powershell
docker compose up -d
```

This starts local MongoDB and Redis. The local MongoDB profile is configured as a single-node replica set.

### Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
python -m spacy download fr_core_news_md
copy .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Recommended local values:

```env
ENV=development
MONGO_URI=mongodb://root:rootpassword@localhost:27017/?authSource=admin&replicaSet=rs0
MONGO_DB=seo_optimizer
REDIS_URL=redis://127.0.0.1:6379/0
FRONTEND_BASE_URL=http://localhost:3000
ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
AUTH_ENFORCE_EMAIL_VERIFICATION=0
```

Use `127.0.0.1` for Redis on Windows to avoid Docker Desktop IPv6 resolution issues.

### Frontend

```powershell
cd frontend
pnpm install
pnpm dev
```

The frontend runs on `http://localhost:3000`. The backend runs on `http://127.0.0.1:8000`.

Health check:

```text
GET http://127.0.0.1:8000/health
```

## Crawl Modes

Deep crawl supports two discovery modes:

- `HYBRID`: combines sitemap and link discovery with a reserved discovery budget.
- `REAL_CRAWL_FIRST`: starts from the seed URL and spends the discovery budget on real link traversal before filling from sitemap candidates.

Media and non-HTML sitemap entries are rejected before they consume crawl budget. Crawl jobs expose statistics such as sitemap queued, crawl queued, noise rejected, unreliable snapshots and error snapshots.

## Business Recommendations

The current V1 enriches existing `actions` with `business_context` instead of creating a separate recommendation collection.

Business outcomes include:

- crawl and indexing blockers
- SEO click opportunities
- product/category growth
- structured-data quality
- internal linking
- AI citation readiness
- template or site-wide impact

Without GSC, SmartGEO does not invent numeric ROI. It can still produce qualitative recommendations based on crawl evidence, schema quality, internal linking, content structure and crawl access.

Template grouping is a dashboard view, not a separate source of truth. The underlying records remain actions with stable business fingerprints, template fingerprints and quality gates.

## Workers and Measurement

The local and early-production backend currently starts these background loops in the same process:

- crawl worker for queued crawl jobs
- schedule runner for delayed CMS executions
- GSC sync worker for connected Search Console projects
- measurement worker for post-publish re-audit/GSC verdicts

This is acceptable for local development and controlled pilots. At scale, split these workers into dedicated processes.

## CMS and Execution

Execution support is deliberately capability-based.

Current maturity:

- WordPress is the strongest execution path.
- WooCommerce is handled as WordPress capability detection where applicable.
- Shopify and PrestaShop have dedicated clients, but not every action is executable on every provider.
- The WordPress Companion supports FAQ rendering, JSON-LD, and SEO-only meta description fields for supported WordPress resources.
- WooCommerce category meta description publishing currently requires Yoast SEO plus Companion `0.3.2+` so stored taxonomy SEO fields are also rendered on public category pages.
- Several GEO content recommendations remain review/manual workflows.

Do not describe SmartGEO as universal multi-CMS auto-apply. The correct positioning is controlled execution on supported CMS/action combinations.

## Testing

Backend:

```powershell
cd backend
.venv\Scripts\activate
python -m pytest -q
```

Frontend:

```powershell
cd frontend
pnpm exec tsc --noEmit
pnpm run lint
pnpm exec vitest run
```

Useful focused suites:

```powershell
cd backend
python -m pytest tests/test_business_context.py tests/test_actions_service.py tests/test_snapshot_quality.py -q
```

## Deployment

Supported deployment profiles are documented in:

- `docs/deployment.md`
- `docs/prod-runbook.md`
- `docs/prod-launch-checklist.md`
- `docs/production-early-and-scale.md`

Current practical shapes:

- local: backend and frontend on host, MongoDB/Redis through Docker Compose
- first production: frontend, backend and Redis in Docker Compose on a VPS behind Caddy
- external managed services: Mongo Atlas, Azure/OpenAI, Google APIs, SMTP and Sentry
- archived alternatives: older Fly/Vercel notes live under `docs/archive/`

Production secrets are kept on the VPS and in external platform secret managers.
Do not commit `.env`, `.env.production`, `.env.prod` or real credentials.

## Ownership And Licensing

SmartGEO / geo4seo is a proprietary product by Galylio.

- Author: Mohamed Wassim Azaiez
- Company: Galylio
- Copyright: (c) 2026 Galylio. All rights reserved.

The root `LICENSE` and `NOTICE.md` files define the repository-level ownership
position. The SaaS backend, frontend, infrastructure, recommendation engine,
execution engine, product logic and documentation are proprietary unless a file
explicitly states otherwise.

The WordPress Companion under `wordpress-companion/` is a separate
GPL-2.0-or-later component for WordPress compatibility. That GPL license applies
only to the companion plugin files and does not change the proprietary status of
the rest of the SmartGEO platform.

Security reporting is documented in `SECURITY.md`. Internal legal/product notes
are in `docs/LEGAL_NOTES.md`.

## Documentation Map

- `docs/architecture.md`: system map and data flow
- `docs/recommendation-engine.md`: current recommendation quality contract
- `docs/deployment.md`: local, hosted and container deployment notes
- `docs/prod-runbook.md`: production deploy, smoke test and rollback commands
- `docs/prod-launch-checklist.md`: launch readiness checklist
- `docs/production-early-and-scale.md`: scale plan and operational maturity
- `docs/data_retention.md`: data retention and storage guidance
- `docs/LEGAL_NOTES.md`: ownership, product-claim and legal-readiness notes
- `docs/NEXT_STEPS.md`: current follow-ups
- `docs/internal/qa-validation.md`: internal QA protocol and historical QA baseline
- `docs/archive/fly-backend-deployment.md`: archived Fly.io profile

## Source of Truth

If documentation and implementation disagree, trust this order:

1. running code in `backend/` and `frontend/`
2. tests in `backend/tests/` and `frontend/__tests__/`
3. `README.md` and current files under `docs/`
4. historical prompts or older planning notes
