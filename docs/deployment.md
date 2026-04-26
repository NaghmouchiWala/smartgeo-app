# SmartGEO Deployment Guide

Updated for the current repository state in April 2026.

This document covers the deployment shape that actually exists in the repo today:

- local development with MongoDB and Redis from Docker Compose
- backend and frontend started separately
- optional early hosted deployment on platforms such as Render and Vercel
- Fly.io backend deployment with the frontend kept on Vercel
- an infra-only Docker profile for internal-network deployments

## 1. What the repository ships today

The repo includes:

- `docker-compose.yml` for local MongoDB + Redis
- `docker-compose.prod.yml` for infra-only MongoDB + Redis on an internal Docker network
- `backend/Dockerfile` for the Fly.io backend deployment profile
- `backend/requirements.fly.txt` for the lighter Fly backend image
- no first-party frontend container image in the repo

In practice, the common working modes are:

1. local development: Docker for Mongo + Redis, backend on the host, frontend on the host
2. hosted early production: backend on a Python host, frontend on Vercel or equivalent, managed Mongo/Redis
3. custom container deployment: reuse or adapt the backend Dockerfile and add your own frontend/service definitions around the existing infra files
4. Fly.io backend: backend container on Fly.io, frontend still on Vercel, managed Mongo/Redis

## 2. Local development deployment

### Start infrastructure

From the repository root:

```powershell
docker compose up -d
```

This starts:

- MongoDB on `127.0.0.1:27017`
- Redis on `127.0.0.1:6379`

The local Mongo setup initializes a single-node replica set `rs0`.

### Backend setup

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

Recommended local backend values:

```env
MONGO_URI=mongodb://root:rootpassword@localhost:27017/?authSource=admin&replicaSet=rs0
MONGO_DB=seo_optimizer
REDIS_URL=redis://127.0.0.1:6379/0
FRONTEND_BASE_URL=http://localhost:3000
ENV=development
```

`127.0.0.1` is preferred over `localhost` for Redis on Windows to avoid IPv6 and Docker Desktop resolution issues.

### Frontend setup

```powershell
cd frontend
pnpm install
pnpm dev
```

Optional frontend env:

```env
NEXT_PUBLIC_LANDING_ONLY=false
RESEND_API_KEY=
CONTACT_TO_EMAIL=
CONTACT_FROM_EMAIL=onboarding@resend.dev
```

The frontend runs on `http://localhost:3000`.

## 3. Backend environment checklist

Important backend variables:

### Required

- `MONGO_URI`
- `MONGO_DB`
- `JWT_SECRET_KEY`
- `ENV`
- `FRONTEND_BASE_URL`

### Strongly recommended

- `REDIS_URL`
- `ALLOWED_ORIGINS`
- `TOKEN_ENCRYPTION_KEY`

### Google OAuth

- `GOOGLE_CLIENT_ID`
- `GOOGLE_CLIENT_SECRET`
- `GOOGLE_REDIRECT_URI`

### Crawl tuning

- `CRAWL_FETCH_TIMEOUT_SECONDS`
- `CRAWL_ROBOTS_TIMEOUT_SECONDS`
- `CRAWL_POLITENESS_DELAY_MS`
- `CRAWL_HTTP_MAX_CONNECTIONS`
- `CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS`
- `CRAWL_HTTP_RETRY_STATUSES`
- `CRAWL_CIRCUIT_BREAKER_ENABLED`

### GEO and AI

- `LLM_PROVIDER`
- `OLLAMA_BASE_URL`
- `OLLAMA_MODEL`
- `SPACY_MODEL`
- `EMBEDDING_PROVIDER`
- `EMBEDDING_MODEL`
- `MAX_PROMPT_TEST_PAGES`

### CMS limits

- `CMS_WP_RATE_LIMIT_RPM`

## 4. Frontend environment checklist

Important frontend variables:

- `NEXT_PUBLIC_LANDING_ONLY`
- `RESEND_API_KEY`
- `CONTACT_TO_EMAIL`
- `CONTACT_FROM_EMAIL`
- `NEXT_PUBLIC_API_BASE_URL` when the backend is not on `http://127.0.0.1:8000`

## 5. Startup behavior to account for

When the backend boots, it does more than start HTTP routes. It can also:

- ensure indexes
- clean zombie executions
- fail stale crawl jobs
- initialize Redis
- start the crawl worker
- start the schedule runner

This matters in deployment because:

- a valid queued crawl job may start shortly after boot
- scheduled executions may resume after restart
- Redis being down does not fully stop the app, but it reduces protections and resilience

Health check:

```text
GET /health
```

Expected success shape:

- `status=ok`
- `mongo=ok`
- `redis=ok` or a known degraded state

## 6. Infra-only Docker profile

`docker-compose.prod.yml` intentionally starts only:

- MongoDB
- Redis

Both run on an internal Docker network.

Use this profile when:

- you already run backend and frontend elsewhere
- you want infra containers isolated from the host
- you are composing additional services in another stack

The repo includes a backend Dockerfile for the Fly.io profile. If you want a full containerized deployment from this repository, you still need to supply your own frontend container/service definition and adapt the backend service shape to your target platform.

## 7. Early hosted deployment profile

A practical early-production profile is:

- backend on Render or another Python host
- frontend on Vercel
- managed MongoDB
- managed Redis

Recommended early-production defaults:

```env
ENV=production
ALLOWED_ORIGINS=https://your-frontend-domain
FRONTEND_BASE_URL=https://your-frontend-domain
LLM_PROVIDER=none
EMBEDDING_PROVIDER=none
CRAWL_WORKER_ENABLED=1
CRAWL_FETCH_TIMEOUT_SECONDS=12
CRAWL_ROBOTS_TIMEOUT_SECONDS=3
CRAWL_POLITENESS_DELAY_MS=250
CRAWL_HTTP_MAX_CONNECTIONS=20
CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS=8
MAX_PROMPT_TEST_PAGES=20
CMS_WP_RATE_LIMIT_RPM=30
```

This profile prioritizes uptime and predictable memory usage over maximum crawl depth or model quality.

## 8. Production caveats

Current repo reality:

- the frontend auth model still uses `localStorage`, not secure cookies
- CMS execution support exists, but it is CMS-specific and not uniform across all action types
- WordPress support is currently the most mature execution path
- some GEO flows are still recommendation-first rather than auto-apply

Do not market the current platform as universal multi-CMS auto-apply.

## 9. Smoke test checklist

After deployment, validate at least:

1. `GET /health`
2. signup -> login -> create project
3. onboarding quick scan
4. crawl job creation and status polling
5. dashboard load for the selected project
6. Google OAuth round trip if enabled
7. CMS connect -> sync -> mappings -> preview
8. dry-run -> apply or schedule -> rollback on a supported CMS path

## 10. Related docs

- `README.md`
- `docs/architecture.md`
- `docs/production-early-and-scale.md`
- `docs/NEXT_STEPS.md`
- `docs/fly-backend-deployment.md`
