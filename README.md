# SmartGEO

AI-assisted SEO and GEO automation platform for auditing websites, prioritizing improvements, generating actions, and applying approved changes through CMS integrations.

This repository contains:

- a `FastAPI` backend in `backend/`
- a `Next.js` frontend in `frontend/`
- local infrastructure via `docker-compose.yml` for `MongoDB` and `Redis`

The codebase has moved far beyond the original Sprint 4/5 scope. This README reflects the current repo state as of April 2026.

## What the product does

SmartGEO helps a user:

- create projects and onboard websites
- run site scans and crawl jobs
- extract technical SEO signals from pages
- generate audits and prioritized recommendations
- score pages for GEO / AI visibility
- inspect crawl health, page quality, and recommendation progress
- connect external systems like GSC and CMS providers
- preview, schedule, execute, and roll back approved actions

## Current capabilities

### Backend

- JWT auth (`signup`, `login`, `me`)
- multi-tenant project isolation
- onboarding quick scan flow
- hybrid crawl pipeline:
  - HTTP fetch with `httpx`
  - TLS impersonation fallback with `curl_cffi`
  - JS rendering fallback with `Playwright`
- crawl queue, worker, job heartbeat, cancel flow, and job drawer APIs
- SEO feature extraction and rule-based audits
- priority scoring v2
- GEO pipeline:
  - NLP signals
  - embeddings
  - prompt testing
  - GEO scoring
  - GEO action generation
- Google auth + Search Console integration
- CMS integration:
  - WordPress
  - WooCommerce capabilities via WordPress detection
  - Shopify
  - PrestaShop
- execution workflow:
  - impact estimate
  - execute now
  - schedule
  - rollback
- Redis-backed rate limiting and crawl circuit breaker with local fallbacks

### Frontend

- landing, login, signup, onboarding
- project-aware dashboard shell
- dashboard tabs:
  - Summary
  - Recommendations
  - Performance
  - AI Visibility
  - Site Issues
  - Pages
  - Site Scan
  - Connections
  - Publish
- crawl job tables, drawers, URL/error tabs, scan forms
- action review and execution dialogs
- CMS connection, mappings, and preview UI

## Current April 2026 state

This README is the product and local-development overview. For deployment-specific details, use:

- `docs/deployment.md` for the current deployment shape
- `docs/fly-backend-deployment.md` for the Fly.io backend profile
- `docs/architecture.md` for the deeper system map
- `docs/NEXT_STEPS.md` for scoped follow-ups and maturity notes

Current operational shape:

- local development runs MongoDB and Redis from `docker-compose.yml`, with backend and frontend started on the host
- early hosted production can run backend on Render or a similar Python host, frontend on Vercel, and MongoDB/Redis as managed services
- a Fly.io backend profile is now present through `fly.toml`, `backend/Dockerfile`, `backend/requirements.fly.txt`, and `docs/fly-backend-deployment.md`
- local/full backend development is documented for Python 3.12; the current Fly backend image uses Python 3.11 slim and should be kept under version-parity review
- the Fly profile intentionally runs with `LLM_PROVIDER=none` and `EMBEDDING_PROVIDER=none` unless heavier AI dependencies are added back
- email verification can be disabled for the current demo/early deployment with `AUTH_ENFORCE_EMAIL_VERIFICATION=0` and `NEXT_PUBLIC_AUTH_ENFORCE_EMAIL_VERIFICATION=0`

Demo data:

- `backend/scripts/seed_demo_account.py` seeds the current demo workspace
- the demo account is intentionally verified by the seed script for easier demo access
- the current seeded demo brand/domain is `Amazonn Store` / `https://www.amazonn-demo.com`
- do not commit real `.env.production` files or production secrets; use platform secrets for Render, Fly, Vercel, MongoDB Atlas, Redis, Google OAuth, and email providers

## Architecture at a glance

### Backend

Main entrypoint:

- `backend/app/main.py`

Important API modules:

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

Important services:

- crawl
  - `backend/app/services/crawl_fetcher.py`
  - `backend/app/services/_curl_fetcher.py`
  - `backend/app/services/_playwright_fetcher.py`
  - `backend/app/services/crawl_worker.py`
  - `backend/app/services/crawl_jobs.py`
  - `backend/app/services/crawl_queue.py`
  - `backend/app/services/crawl_circuit_breaker.py`
- SEO and scoring
  - `backend/app/services/extractors/html_seo.py`
  - `backend/app/services/audit_engine.py`
  - `backend/app/services/audit_rules.py`
  - `backend/app/services/priority_scorer.py`
- GEO and NLP
  - `backend/app/services/nlp_analyzer.py`
  - `backend/app/services/embedding_service.py`
  - `backend/app/services/prompt_tester.py`
  - `backend/app/services/geo_analyzer.py`
  - `backend/app/services/geo_action_generator.py`
  - `backend/app/services/geo_store.py`
- CMS and deployments
  - `backend/app/services/cms_factory.py`
  - `backend/app/services/cms_wordpress.py`
  - `backend/app/services/cms_shopify.py`
  - `backend/app/services/cms_prestashop.py`
  - `backend/app/services/cms_preview.py`
  - `backend/app/services/execution_engine.py`
  - `backend/app/services/schedule_runner.py`

### Frontend

Main dashboard composition:

- `frontend/components/dashboard-content.tsx`

Key dashboard tabs:

- `frontend/components/dashboard-overview-tab.tsx`
- `frontend/components/dashboard-actions-tab.tsx`
- `frontend/components/dashboard-audit-tab.tsx`
- `frontend/components/dashboard-insights-tab.tsx`
- `frontend/components/dashboard-pages-tab.tsx`
- `frontend/components/dashboard-crawl-tab.tsx`
- `frontend/components/geo-overview-tab.tsx`
- `frontend/components/dashboard-connections-tab.tsx`
- `frontend/components/dashboard-deploy-tab.tsx`

### Data stores

- MongoDB 7 for product data, history, queues, jobs, audits, actions, GEO signals, CMS connections, and executions
- Redis for rate limiting and crawl circuit breaker state

## Repository layout

```text
seo-optimizer/
|- backend/
|  |- app/
|  |- tests/
|  |- requirements.txt
|  `- .env.example
|- frontend/
|  |- app/
|  |- components/
|  |- lib/
|  `- package.json
|- docs/
|- docker/
|- docker-compose.yml
`- README.md
```

## Prerequisites

- Python 3.12+
- Node.js 20+ recommended
- `pnpm`
- Docker Desktop
- Git

Optional but recommended for full local parity:

- Ollama
- Playwright browser binaries
- spaCy French model `fr_core_news_md`

## Local setup

### 1. Clone

```bash
git clone <your-repo-url>
cd seo-optimizer
```

### 2. Start infrastructure

```bash
docker compose up -d
```

This starts:

- `seo_mongo` on `127.0.0.1:27017`
- `seo_redis` on `127.0.0.1:6379`

### 3. Backend setup

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
python -m spacy download fr_core_news_md
```

Copy the example env if needed:

```bash
copy .env.example .env
```

Then run the API:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 4. Frontend setup

```bash
cd frontend
pnpm install
pnpm dev
```

Frontend runs at:

- `http://localhost:3000`

Backend runs at:

- `http://127.0.0.1:8000`

Health check:

- `GET http://127.0.0.1:8000/health`

## Environment configuration

The example config lives in:

- `backend/.env.example`

Important variables:

### Core

- `ENV`
- `MONGO_URI`
- `MONGO_DB`
- `JWT_SECRET_KEY`
- `FRONTEND_BASE_URL`

### Redis

- `REDIS_URL`

Recommended on Windows:

```env
REDIS_URL=redis://127.0.0.1:6379/0
```

Using `127.0.0.1` avoids the `localhost` IPv6/IPv4 ambiguity that can cause Redis timeouts with Docker Desktop.

### Crawl

- `CRAWL_FETCH_TIMEOUT_SECONDS`
- `CRAWL_ROBOTS_TIMEOUT_SECONDS`
- `CRAWL_POLITENESS_DELAY_MS`
- `CRAWL_HTTP_MAX_CONNECTIONS`
- `CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS`
- `CRAWL_MAX_HTML_BYTES`
- `CRAWL_MAX_SITEMAP_BYTES`
- `CRAWL_CIRCUIT_BREAKER_ENABLED`
- `CRAWL_CIRCUIT_BREAKER_THRESHOLD`
- `CRAWL_CIRCUIT_BREAKER_TIMEOUT_SECONDS`
- `CRAWL_CIRCUIT_REDIS_TIMEOUT_SECONDS`
- `CRAWL_NLP_STAGE_TIMEOUT_SECONDS`

### LLM / GEO

- `LLM_PROVIDER`
- `OLLAMA_BASE_URL`
- `OLLAMA_MODEL`
- `SPACY_MODEL`
- `EMBEDDING_MODEL`
- `MAX_PROMPT_TEST_PAGES`

### Google OAuth

- `GOOGLE_CLIENT_ID`
- `GOOGLE_CLIENT_SECRET`
- `GOOGLE_REDIRECT_URI`

### CMS security

- `TOKEN_ENCRYPTION_KEY`

## Optional local Ollama setup

If you want real local prompt testing instead of mock fallback:

1. Install and run Ollama
2. Pull a text model, for example:

```bash
ollama pull qwen3:8b
```

3. Configure:

```env
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen3:8b
```

If you do not want local LLM inference yet, keep:

```env
LLM_PROVIDER=none
```

## Running the app day to day

### First-time local flow

1. Start Docker
2. Start backend
3. Start frontend
4. Open `http://localhost:3000`
5. Create a user on `/signup`
6. Create a project in onboarding
7. Run a quick scan

### What happens on backend startup

At startup the app:

- ensures Mongo indexes
- cleans up zombie executions
- cleans up zombie crawl jobs with expired leases
- initializes Redis if available
- starts the crawl worker in an isolated thread
- starts the schedule runner

Note:

- a valid `QUEUED` crawl job may still be claimed immediately after startup
- that is expected behavior
- only stale `RUNNING` jobs are auto-failed during startup cleanup

## Crawl model

The platform currently supports:

- quick scans for fast UX and onboarding
- deeper crawl flows with fallback fetch layers

Current implementation details:

- quick scans intentionally skip the heavy NLP/GEO pipeline
- deep scans can run the full NLP, embedding, prompt-testing, and GEO scoring path
- Playwright is used only as a JS-render fallback, not for every page

## CMS integrations

### WordPress

- standard WordPress content support
- WooCommerce is treated as a WordPress capability, not a separate CMS type

### Shopify

- supported via dedicated backend client

### PrestaShop

- supported via dedicated backend client
- V1 is intentionally conservative

### Shared execution flow

For supported CMS resources, the product can:

- sync resource mappings
- preview proposed edits
- estimate impact
- execute now
- schedule execution
- roll back executed changes

## Tests

Backend tests live in:

- `backend/tests/`

Examples:

```bash
cd backend
.venv\Scripts\activate
python -m pytest -q
```

Focused examples:

```bash
python -m pytest tests/test_crawl_fetcher.py -q
python -m pytest tests/test_cms_api.py -q
python -m pytest tests/test_execution_engine.py -q
```

Frontend quality checks:

```bash
pnpm -C frontend lint
pnpm -C frontend build
```

## Useful local troubleshooting

### Redis timeout even though Docker says Redis is up

Prefer:

```env
REDIS_URL=redis://127.0.0.1:6379/0
```

instead of:

```env
REDIS_URL=redis://localhost:6379/0
```

On some Windows + Docker Desktop setups, `localhost` resolves to `::1` first and the async Redis client times out.

### Playwright fails on Windows with `NotImplementedError`

Make sure the app starts with the Windows selector event loop policy at the entrypoint. The codebase already includes the required fix in the backend startup path.

### A crawl starts immediately when the backend boots

That means there is still an active crawl job in Mongo.

- stale `RUNNING` jobs are cleaned up automatically
- valid `QUEUED` jobs are still claimable and will start

### Signup or dashboard requests hang

Recent fixes isolate the crawl worker from the main FastAPI event loop. If requests still hang:

1. check Mongo health
2. check Redis config
3. restart backend after env changes
4. inspect active crawl jobs in Mongo

## Documentation status

The codebase has evolved faster than some docs.

- `README.md` is now aligned with the current repo state
- some older files in `docs/` may still lag the implementation details

When in doubt, trust:

1. the running code
2. tests in `backend/tests/`
3. this README

## Tech stack

### Backend

- Python 3.12 for full local development
- Python 3.11 slim for the current Fly backend image
- FastAPI
- PyMongo
- redis-py asyncio
- BeautifulSoup + `lxml`
- `httpx`
- `curl_cffi`
- Playwright
- spaCy
- sentence-transformers
- Ollama client

### Frontend

- Next.js 16
- React 19
- TypeScript
- Tailwind CSS 4
- Radix UI primitives
- Recharts

## Ownership

Project context:

- engineering school final project / SaaS product foundation
- active local development
- repo contains both product code and internal iteration artifacts

## License

Proprietary. All rights reserved.
