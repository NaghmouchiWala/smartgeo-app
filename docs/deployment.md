# SmartGEO Deployment Guide

This guide covers the deployment profiles currently supported by the repository.

Before opening production to users, also complete
[`docs/prod-launch-checklist.md`](prod-launch-checklist.md). Use
[`docs/prod-runbook.md`](prod-runbook.md) for deploy, smoke test and rollback
commands.

## Supported Profiles

### Local development

- MongoDB and Redis through `docker-compose.yml`
- backend on the host with Uvicorn
- frontend on the host with Next.js dev server

### Archived hosted alternatives

Older hosted alternatives used Vercel, Render, Fly.io or Railway. They are not
the current production profile. Keep them as reference only when evaluating a
future migration or preview environment.

### First VPS production

- backend and frontend can run on a VPS behind a reverse proxy such as Nginx or Caddy
- HTTPS should be enabled before exposing auth or CMS connection flows
- Redis can run on the VPS as an internal container
- MongoDB should stay on Mongo Atlas for the first launch
- process management should use a service manager such as systemd, Docker Compose or PM2 depending on the final packaging choice

For the first `geo4seo.com` launch, use the Docker Compose profile in
`docker-compose.prod.yml`:

- Caddy is the only public entrypoint on ports 80/443.
- The frontend runs internally on port 3000 and serves `geo4seo.com`.
- The backend runs internally on port 8080 and serves `api.geo4seo.com`.
- Redis runs as an internal container.
- Backend, frontend and Redis have Docker healthchecks.
- Compose applies bounded Docker JSON log files for the app containers.
- The backend image includes Playwright Chromium for JS-rendered pages.
- The backend image includes spaCy French and English models for production NLP signals.
- MongoDB stays external on Mongo Atlas through `MONGO_URI`.
- Azure/OpenAI, SMTP, Sentry and Google APIs stay external managed services.

Run from the repository root on the VPS after copying the production env files:

```bash
cp .env.deploy.example .env.deploy
# edit .env.deploy, backend/.env.prod and frontend/.env.production before launch
docker compose --env-file .env.deploy -f docker-compose.prod.yml config
docker compose --env-file .env.deploy -f docker-compose.prod.yml up -d --build
```

Environment ownership for this profile:

- `.env.deploy`: Docker Compose and frontend build-time public values.
- `backend/.env.prod`: backend secrets and backend runtime configuration.
- `frontend/.env.production`: frontend runtime configuration, including the server-side contact form SMTP values.

Do not put backend secrets such as `MONGO_URI`, `JWT_SECRET_KEY`,
`GOOGLE_CLIENT_SECRET` or `AZURE_OPENAI_API_KEY` in `.env.deploy`.
Do put public build-time frontend values such as
`NEXT_PUBLIC_GOOGLE_OAUTH_CLIENT_ID` in `.env.deploy`, because Next.js bakes
`NEXT_PUBLIC_*` values into the production build.

### Fly.io backend profile

- frontend remains on Vercel
- backend runs as a Fly.io container
- managed MongoDB and Redis remain external

This profile is archived because the current first-production deployment is the
VPS Docker Compose profile. See `docs/archive/fly-backend-deployment.md` if the
Fly.io path is needed again.

## Repository Files

Deployment-related files:

- `docker-compose.yml`
- `docker-compose.prod.yml`
- `backend/Dockerfile`
- `frontend/Dockerfile`
- `backend/requirements.fly.txt`
- `.dockerignore`
- `fly.toml`

The repository ships a frontend container image for the first VPS profile.
Vercel remains a possible future frontend deployment target.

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

The production frontend container also exposes:

```text
GET /api/health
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
- `SENTRY_DSN`
- `SENTRY_ENVIRONMENT`
- `SENTRY_TRACES_SAMPLE_RATE`
- `SENTRY_PROFILES_SAMPLE_RATE`
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USER`
- `SMTP_PASSWORD`
- `EMAIL_FROM`
- `CONTACT_TO_EMAIL`
- `CONTACT_TRUST_PROXY_HEADERS`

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
- `SPACY_MODEL_FR`
- `SPACY_MODEL_EN`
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
- `NEXT_PUBLIC_SENTRY_DSN`
- `NEXT_PUBLIC_SENTRY_ENVIRONMENT`
- `NEXT_PUBLIC_SENTRY_TRACES_SAMPLE_RATE`
- `NEXT_PUBLIC_SENTRY_REPLAYS_SESSION_SAMPLE_RATE`
- `NEXT_PUBLIC_SENTRY_REPLAYS_ON_ERROR_SAMPLE_RATE`

Build-only Sentry variables:

- `SENTRY_ORG`
- `SENTRY_FRONTEND_PROJECT`
- `SENTRY_UPLOAD_SOURCE_MAPS`

CI/deploy-only Sentry secret:

- `SENTRY_AUTH_TOKEN` in the GitHub `Production` environment only when source
  map upload is enabled. Do not store it in `frontend/.env.production`.

Contact form variables, if enabled:

- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_SECURE`
- `SMTP_USER`
- `SMTP_PASSWORD`
- `CONTACT_TO_EMAIL`
- `CONTACT_FROM_EMAIL`
- `CONTACT_TRUST_PROXY_HEADERS`

## Production Defaults

For a small early-production backend:

```env
ENV=production
SENTRY_ENVIRONMENT=production
SENTRY_SEND_DEFAULT_PII=false
SENTRY_ENABLE_LOGS=true
SENTRY_TRACES_SAMPLE_RATE=0.05
SENTRY_PROFILES_SAMPLE_RATE=0
SENTRY_DEBUG_ROUTE_ENABLED=0
WEB_CONCURRENCY=1
CRAWL_WORKER_ENABLED=1
LLM_PROVIDER=azure_openai
EMBEDDING_PROVIDER=none
AUTH_ENFORCE_EMAIL_VERIFICATION=1
CRAWL_FETCH_TIMEOUT_SECONDS=12
CRAWL_ROBOTS_TIMEOUT_SECONDS=3
CRAWL_POLITENESS_DELAY_MS=250
CRAWL_HTTP_MAX_CONNECTIONS=20
CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS=8
MAX_PROMPT_TEST_PAGES=20
CMS_WP_RATE_LIMIT_RPM=30
```

This profile favors uptime and predictable memory use. Azure/OpenAI can be enabled for bounded draft refresh jobs, while local Ollama should remain a development fallback unless explicitly enabled. The VPS backend image includes Playwright Chromium because browser rendering is part of crawl quality, and spaCy FR/EN models because NLP signals feed page classification, recommendations and meta-description fact packs. Full local development can also enable local Ollama and embeddings; small hosted deployments should enable those heavier extras only when the host has enough memory and cold-start budget.

Sentry should be enabled in production by setting `SENTRY_DSN` in the server secret manager. Keep `SENTRY_SEND_DEFAULT_PII=false`. Structured logs can stay enabled because the Sentry log filter strips sensitive attribute names and production debug logs are dropped. The debug endpoint must stay disabled unless testing a private deployment:

```env
SENTRY_DSN=https://...
SENTRY_ENABLE_LOGS=true
SENTRY_DEBUG_ROUTE_ENABLED=0
```

Frontend Sentry is configured through `@sentry/nextjs` with browser error monitoring,
navigation tracing and replay-on-error. Normal session replay is disabled by default
for the first launch:

```env
NEXT_PUBLIC_SENTRY_DSN=https://...
NEXT_PUBLIC_SENTRY_ENVIRONMENT=production
NEXT_PUBLIC_SENTRY_TRACES_SAMPLE_RATE=0.05
NEXT_PUBLIC_SENTRY_REPLAYS_SESSION_SAMPLE_RATE=0
NEXT_PUBLIC_SENTRY_REPLAYS_ON_ERROR_SAMPLE_RATE=1.0
SENTRY_ORG=wassim-fj
SENTRY_FRONTEND_PROJECT=javascript-nextjs
SENTRY_UPLOAD_SOURCE_MAPS=0
```

The deployment workflow injects the current Git commit into `SENTRY_RELEASE` and
`NEXT_PUBLIC_SENTRY_RELEASE` on the VPS before rebuilding. Set
`SENTRY_UPLOAD_SOURCE_MAPS=1` only for production deploys after adding
`SENTRY_AUTH_TOKEN` as a GitHub `Production` environment secret. Keep it disabled
for local builds to avoid accidental uploads from a developer machine.

If the contact form is served behind a reverse proxy that overwrites forwarded
IP headers, set `CONTACT_TRUST_PROXY_HEADERS=true`. Keep it false when the app
is directly reachable; proxy-level rate limiting is still recommended for launch.

For local development, email verification can stay disabled to avoid blocking repeated test accounts:

```env
AUTH_ENFORCE_EMAIL_VERIFICATION=0
NEXT_PUBLIC_AUTH_ENFORCE_EMAIL_VERIFICATION=0
```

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
2. signup with production email verification enabled
3. login after verification
4. password reset request and reset confirmation
5. contact sales form delivery
6. project creation
7. onboarding quick scan
8. deep crawl creation and status polling
9. dashboard load for selected project
10. Recommendations grouped by execution readiness
11. GSC connect if enabled
12. WordPress Companion connect -> sync -> mapping -> preview on a supported provider
13. publish one approved meta description only after final preview
14. verify public HTML after publish
15. rollback the same change and verify public HTML again

## Known Caveats

- frontend auth currently uses `localStorage`
- WordPress is the most mature execution path
- Shopify and PrestaShop integrations exist but are not universal write paths for every action
- GEO recommendations are conservative and should not promise AI placement
- API, crawl worker, scheduler, GSC sync and measurement still run in one backend process in the default profile
- Product Schema is review-only and must not be presented as publish-ready
- first-launch pricing is contact-led; self-serve payment is not ready yet
- meta description generation is bounded and review-gated; it is not bulk autopublish

## Related Docs

- `README.md`
- `docs/architecture.md`
- `docs/recommendation-engine.md`
- `docs/CURRENT_STATE.md`
- `docs/internal/qa-validation.md`
- `docs/archive/fly-backend-deployment.md`
- `docs/production-early-and-scale.md`
