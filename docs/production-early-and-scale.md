# Early Production and Scale Plan

This document describes the current first-production runtime and the path from a
controlled launch to a more resilient SaaS architecture.

## Current Production Shape

SmartGEO currently runs as a small self-hosted production stack:

- Caddy reverse proxy on the VPS for HTTPS and routing;
- Next.js frontend container serving `geo4seo.com`;
- FastAPI backend container serving `api.geo4seo.com`;
- Redis as an internal Docker container;
- MongoDB on Mongo Atlas;
- Azure/OpenAI, Google APIs, SMTP and Sentry as managed external services.

Only Caddy is public. MongoDB, Redis, backend and any future local model service
must remain private.

The backend process currently starts the API, crawl worker, scheduler, GSC sync
worker and measurement worker together. This keeps launch operations simple and
is acceptable while traffic and crawl concurrency are controlled.

## What Is Implemented

Backend:

- FastAPI API;
- JWT auth, email verification, password reset and Google ID-token login;
- project isolation and onboarding quick scan;
- crawl jobs with queueing, cancellation and URL/error views;
- layered fetching with `httpx`, `curl_cffi` and Playwright fallback;
- snapshot quality, page-type inference and audit generation;
- recommendation generation with business context, readiness buckets and safety
  gates;
- GSC OAuth, sync worker and page-level metric ingestion;
- CMS connections for WordPress, Shopify and PrestaShop;
- WordPress Companion support for safe meta-description write paths;
- dry-run, final preview, apply, schedule, rollback and execution timeline;
- post-publish measurement jobs;
- Redis-backed rate limiting and crawl circuit-breaker state;
- Sentry backend errors, logs, tracing and release attribution.

Frontend:

- public landing, auth, onboarding, contact and dashboard;
- project switcher;
- Summary, Recommendations, Performance, AI Visibility, Site Issues, Pages,
  Site Scan, Connections and Publish tabs;
- recommendation grouping, search, pagination and review actions;
- CMS connection and preview flows;
- Sentry browser errors, tracing and replay-on-error.

External tools:

- WordPress Companion for supported WordPress-side rendering/write support;
- browser collector extension for pages that need authenticated or real-browser
  capture.

## Launch Limits

Current limits to communicate accurately:

- WordPress is the most mature execution path.
- CMS writes are action-specific, provider-specific and gate-controlled.
- Product Schema, alt text and broad content changes are not autopublish.
- Protected sites can still return WAF, captcha or access-denied snapshots.
- Without GSC, SmartGEO should not present numeric click uplift or revenue
  estimates.
- Frontend auth is still localStorage-based.
- Backend workers are not yet separated from the API process.

## Conservative Runtime Defaults

Recommended early-production posture:

```env
ENV=production
WEB_CONCURRENCY=1
CRAWL_WORKER_ENABLED=1
GSC_SYNC_WORKER_ENABLED=1
MEASUREMENT_WORKER_ENABLED=1
AUTH_ENFORCE_EMAIL_VERIFICATION=1
LLM_PROVIDER=azure_openai
EMBEDDING_PROVIDER=none
CRAWL_FETCH_TIMEOUT_SECONDS=12
CRAWL_ROBOTS_TIMEOUT_SECONDS=3
CRAWL_POLITENESS_DELAY_MS=250
CRAWL_HTTP_MAX_CONNECTIONS=20
CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS=8
MAX_PROMPT_TEST_PAGES=20
CMS_WP_RATE_LIMIT_RPM=30
SENTRY_TRACES_SAMPLE_RATE=0.05
SENTRY_PROFILES_SAMPLE_RATE=0
```

This favors uptime, bounded crawl load and predictable LLM cost. Increase limits
only after measuring real usage.

## Recommendation Quality in Production

The production recommendation posture stays conservative:

- unreliable snapshots produce diagnostics, not content changes;
- GSC powers measured impact when available;
- no-GSC mode stays qualitative;
- structured data must match visible or trusted data;
- title and meta suggestions must preserve important page tokens;
- AI/GEO recommendations must avoid guaranteed-result language;
- robots, WAF and AI bot policy recommendations remain manual-only.

See `docs/recommendation-engine.md`.

## Scale Roadmap

### Phase A: Runtime Separation

Split the backend into:

1. API process;
2. crawl worker;
3. schedule runner;
4. GSC sync worker;
5. measurement worker.

This isolates API availability from crawl spikes and lets worker memory scale
independently.

### Phase B: Queue and Workload Controls

Add stronger operational controls:

- queue depth metrics;
- per-project crawl limits;
- per-host concurrency controls;
- LLM call budgets by run and customer tier;
- worker heartbeat dashboards;
- backpressure when Redis or Mongo is degraded.

### Phase C: Observability and Alerting

Track:

- API latency and 5xx rate;
- frontend crash rate;
- container restart loops;
- memory, CPU and disk;
- crawl duration and failure reasons;
- recommendation suppression reasons;
- publish preview/apply/rollback failures;
- Azure/OpenAI and Mongo Atlas usage.

### Phase D: Dashboard Performance

Continue reducing expensive dashboard recomputation:

- avoid dynamic scoring for grouped previews;
- cache stable summary slices where safe;
- paginate large groups;
- keep expensive diagnostic detail in drawers or on-demand endpoints.

### Phase E: CMS Execution Coverage

Expand execution only with explicit capability reporting:

- WordPress and WooCommerce paths first;
- Shopify and PrestaShop paths where resource mapping is reliable;
- Companion-backed WordPress extensions when public rendering is verified.

Do not imply universal auto-apply until provider, action and resource support is
proven.

### Phase F: Auth Hardening

Move toward:

- secure HTTP-only session cookies;
- session revocation;
- tenant-level audit logs;
- stricter OAuth state handling;
- account deletion/export workflows.

## Pre-Scale Checklist

Before increasing access:

1. public health checks remain stable under crawl load;
2. onboarding works for multiple domains;
3. dashboard loads large projects without client crashes;
4. deep crawls complete without host restarts;
5. GSC sync works end to end;
6. CMS connect -> sync -> mapping -> preview works on a supported provider;
7. dry-run -> publish -> rollback works on a supported meta-description action;
8. Sentry shows no repeated frontend/backend crash loops;
9. Redis rate limiting is active;
10. Mongo Atlas backup and restore procedure is known.

## Risks to Monitor

- crawl/NLP memory pressure;
- protected hosts producing high WAF/captcha rates;
- stale actions from older engine contracts;
- dashboard counts drifting from latest completed scan semantics;
- CMS capability overstatement;
- frontend/backend contract drift;
- production secrets leaking into logs or Git;
- LLM cost spikes from unbounded runs.

## Current Best Positioning

SmartGEO is an early-production SEO/GEO operations platform with:

- reliable crawl and audit foundations;
- conservative recommendation safety gates;
- business-context recommendations;
- measured Search Console opportunities where data exists;
- a controlled WordPress execution path.

It is not yet a uniform auto-apply platform for every CMS and every action type.
