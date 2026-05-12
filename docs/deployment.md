# SmartGEO Deployment Guide

This guide covers the deployment profiles currently supported by the repository.

## Supported Profiles

### Local development

- MongoDB and Redis through `docker-compose.yml`
- backend on the host with Uvicorn
- frontend on the host with Next.js dev server

### Early hosted production

- frontend on Vercel or equivalent
- backend on Render, Fly.io, Railway or a VM
- managed MongoDB
- managed Redis

### Fly.io backend profile

- frontend remains on Vercel
- backend runs as a Fly.io container
- managed MongoDB and Redis remain external

See `docs/fly-backend-deployment.md`.

## Repository Files

Deployment-related files:

- `docker-compose.yml`
- `docker-compose.prod.yml`
- `backend/Dockerfile`
- `backend/requirements.fly.txt`
- `.dockerignore`
- `fly.toml`

The repository does not currently ship a first-party frontend container image. The intended frontend deployment target is Vercel.

## Local Development

Start infrastructure:

```powershell
docker compose up -d
```

Backend:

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

Frontend:

```powershell
cd frontend
pnpm install
pnpm dev
```

Health check:

```text
GET http://127.0.0.1:8000/health
```

## Backend Environment

Required:

- `ENV`
- `MONGO_URI`
- `MONGO_DB`
- `JWT_SECRET_KEY`
- `FRONTEND_BASE_URL`

Strongly recommended:

- `REDIS_URL`
- `ALLOWED_ORIGINS`
- `TOKEN_ENCRYPTION_KEY`

Auth and email:

- `AUTH_ENFORCE_EMAIL_VERIFICATION`
- `RESEND_API_KEY`
- `EMAIL_FROM`
- `GOOGLE_OAUTH_CLIENT_ID`
- `GOOGLE_CLIENT_ID`
- `GOOGLE_CLIENT_SECRET`
- `GOOGLE_REDIRECT_URI`

Crawl:

- `CRAWL_FETCH_TIMEOUT_SECONDS`
- `CRAWL_ROBOTS_TIMEOUT_SECONDS`
- `CRAWL_POLITENESS_DELAY_MS`
- `CRAWL_HTTP_MAX_CONNECTIONS`
- `CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS`
- `CRAWL_HTTP_RETRY_STATUSES`
- `CRAWL_CIRCUIT_BREAKER_ENABLED`

GEO and AI:

- `LLM_PROVIDER`
- `OLLAMA_BASE_URL`
- `OLLAMA_MODEL`
- `SPACY_MODEL`
- `EMBEDDING_PROVIDER`
- `EMBEDDING_MODEL`
- `MAX_PROMPT_TEST_PAGES`

CMS:

- `CMS_WP_RATE_LIMIT_RPM`
- `GSC_SYNC_WORKER_ENABLED`
- `GSC_SYNC_WORKER_POLL_SECONDS`
- `GSC_SYNC_WORKER_INTERVAL_HOURS`
- `MEASUREMENT_WORKER_ENABLED`
- `MEASUREMENT_WORKER_POLL_SECONDS`

## Frontend Environment

Common variables:

- `NEXT_PUBLIC_API_BASE_URL`
- `NEXT_PUBLIC_GOOGLE_OAUTH_CLIENT_ID`
- `NEXT_PUBLIC_AUTH_ENFORCE_EMAIL_VERIFICATION`
- `NEXT_PUBLIC_LANDING_ONLY`

Contact form variables, if enabled:

- `RESEND_API_KEY`
- `CONTACT_TO_EMAIL`
- `CONTACT_FROM_EMAIL`

## Production Defaults

For a small early-production backend:

```env
ENV=production
WEB_CONCURRENCY=1
CRAWL_WORKER_ENABLED=1
LLM_PROVIDER=none
EMBEDDING_PROVIDER=none
AUTH_ENFORCE_EMAIL_VERIFICATION=0
CRAWL_FETCH_TIMEOUT_SECONDS=12
CRAWL_ROBOTS_TIMEOUT_SECONDS=3
CRAWL_POLITENESS_DELAY_MS=250
CRAWL_HTTP_MAX_CONNECTIONS=20
CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS=8
MAX_PROMPT_TEST_PAGES=20
CMS_WP_RATE_LIMIT_RPM=30
```

This profile favors uptime and predictable memory use. Full local development can enable Playwright, spaCy, Ollama and embeddings; small hosted deployments should enable them only when the host has enough memory and cold-start budget.

## Startup Behavior

At backend startup, the app can:

- ensure MongoDB indexes
- clean zombie executions
- fail stale crawl jobs
- initialize Redis
- start the crawl worker
- start the schedule runner
- start the GSC sync worker
- start the measurement worker

Operational implication:

- queued crawl jobs may start shortly after boot
- scheduled executions may resume after restart
- connected GSC projects may sync automatically after startup
- post-publish measurement jobs may resume after restart
- Redis failure degrades protection but does not necessarily stop the API

## CORS and Frontend URL

For production:

```env
ALLOWED_ORIGINS=https://your-frontend-domain
FRONTEND_BASE_URL=https://your-frontend-domain
```

For local:

```env
ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
FRONTEND_BASE_URL=http://localhost:3000
```

## Secrets

Do not commit:

- `.env`
- `.env.production`
- API keys
- MongoDB Atlas credentials
- Redis credentials
- Google OAuth secrets
- CMS credentials
- Resend keys

Use platform secret managers for Render, Fly.io, Vercel, MongoDB Atlas and Redis.

## Smoke Test Checklist

After deployment:

1. `GET /health`
2. signup or login
3. project creation
4. onboarding quick scan
5. deep crawl creation and status polling
6. dashboard load for selected project
7. Recommendations grouped by business outcome
8. GSC connect if enabled
9. CMS connect -> sync -> mapping -> preview on a supported provider
10. dry-run -> apply or schedule -> rollback on a supported CMS/action path

## Known Caveats

- frontend auth currently uses `localStorage`
- WordPress is the most mature execution path
- Shopify and PrestaShop integrations exist but are not universal write paths for every action
- GEO recommendations are conservative and should not promise AI placement
- API, crawl worker, scheduler, GSC sync and measurement still run in one backend process in the default profile

## Related Docs

- `README.md`
- `docs/architecture.md`
- `docs/recommendation-engine.md`
- `docs/qa-validation.md`
- `docs/fly-backend-deployment.md`
- `docs/production-early-and-scale.md`
