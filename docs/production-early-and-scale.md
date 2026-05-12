# Early Production and Scale Plan

This document describes the current early-production profile and the path to a more robust SaaS runtime.

## Current Production Shape

The practical production shape today is:

- frontend on Vercel
- backend on Render, Fly.io, Railway or a VM
- MongoDB as a managed service
- Redis as a managed service
- API, crawl worker, scheduler, GSC sync worker and measurement worker started from the same backend process

This is acceptable for controlled pilots and demos. It is not the final scale architecture.

## What Is Implemented

Backend:

- FastAPI API
- JWT auth and project isolation
- onboarding quick scan
- crawl jobs with queue, worker, cancellation and URL/error views
- layered fetching with `httpx`, `curl_cffi` and Playwright fallback
- snapshot-quality evaluation
- page-type inference
- audit and recommendation generation
- business-context recommendation enrichment
- GSC OAuth and sync
- automatic GSC sync worker with locks, jitter and backoff
- CMS connections for WordPress, Shopify and PrestaShop
- dry-run, apply, schedule, rollback and timeline
- measurement jobs for post-publish verdicts
- confidence signals for template/action/CMS-level automation eligibility
- Redis-backed rate limiting and crawl circuit breaker

Frontend:

- landing, auth, onboarding and dashboard
- project switcher
- Summary, Recommendations, Performance, AI Visibility, Site Issues, Pages, Site Scan, Connections and Publish tabs
- grouped business recommendations
- crawl job drawer and URL/error views
- CMS connection and preview flows
- execution dialogs and timeline views

External:

- browser collector extension
- WordPress Companion for supported FAQ rendering and JSON-LD injection

## Early Production Limits

Current limits to communicate accurately:

- WordPress is the strongest CMS execution path.
- CMS write support is action-specific and provider-specific.
- Some GEO/content recommendations remain review/manual workflows.
- Protected sites can return WAF, captcha or error snapshots.
- Low-memory hosts can struggle when crawl, parsing, embeddings and prompt testing overlap.
- Without GSC, SmartGEO should not present numeric click uplift or revenue estimates.
- Frontend auth is still localStorage-based.

## Recommended Stable Preset

Use a conservative environment first:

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
CRAWL_HTTP_RETRY_STATUSES=403,429,503
MAX_PROMPT_TEST_PAGES=20
CMS_WP_RATE_LIMIT_RPM=30
GSC_SYNC_WORKER_ENABLED=1
MEASUREMENT_WORKER_ENABLED=1
```

Purpose:

- stable API
- predictable memory use
- crawl worker remains responsive
- demo and QA flows remain available

## Recommendation Quality in Production

The production recommendation posture should stay conservative:

- unreliable crawl snapshots become diagnostics, not content changes
- GSC powers measured CTR opportunities
- no-GSC mode stays qualitative
- structured data must match visible/trusted data
- title/meta suggestions must preserve important page tokens
- AI/GEO recommendations must avoid guaranteed-result language
- robots/WAF/AI bot policy remains manual-only

See `docs/recommendation-engine.md`.

## Scale Roadmap

### Phase A: Runtime separation

Split the backend into:

1. API process
2. crawl worker process
3. schedule runner process
4. GSC sync worker process
5. measurement worker process

Benefits:

- API availability is not tied to crawl spikes
- worker memory can be scaled independently
- scheduler failures are isolated
- GSC and measurement failures do not affect crawl or API health

### Phase B: Observability

Track:

- API latency
- memory and CPU
- queue depth
- crawl duration
- fetch backend distribution
- unreliable/error snapshot ratio
- suppressed recommendation reasons
- execution failures
- scheduled job backlog

### Phase C: Crawl throughput

Improve:

- per-host concurrency controls
- crawl budget by customer tier
- retry policy by error class
- protected-host diagnostics
- sitemap/media noise reporting
- URL normalization and duplicate detection

### Phase D: Measured business value

Strengthen:

- GSC opportunity engines
- internal linking graph quality
- template-level grouping
- before/after baselines
- post-publish KPI monitoring

### Phase E: CMS execution coverage

Expand only with explicit capability reporting:

- WordPress and WooCommerce paths
- Shopify native paths
- PrestaShop native paths
- Companion-backed WordPress extensions where appropriate

Do not imply universal CMS auto-apply until provider/action/resource support is proven.

### Phase F: Auth hardening

Move toward:

- secure HTTP-only session cookies
- stronger session revocation
- production-grade account recovery
- stricter OAuth state handling
- tenant-level audit logs

Auth hardening is outside the current recommendation-quality scope, but it remains important before broad public launch.

## Pre-Scale Checklist

Before increasing traffic:

1. health check remains stable under crawl load
2. onboarding works for multiple domains
3. deep crawls complete without host restarts
4. crawl diagnostics are clear for blocked hosts
5. GSC sync works end to end
6. CMS connect -> sync -> mappings -> preview works on a supported provider
7. dry-run -> apply/schedule -> rollback works on a supported action path
8. logs show no repeated retry storms
9. Redis is available and rate limiting is active
10. MongoDB tier supports expected connection and write volume

## Risks to Monitor

- OOM during concurrent crawl and NLP work
- protected hosts producing high WAF/captcha rates
- stale actions from older engine versions
- dashboard counts drifting from latest completed scan semantics
- CMS capability overstatement
- frontend/backend contract drift
- production secrets leaking into git

## Current Best Positioning

SmartGEO is an early-production SEO/GEO operations platform with:

- reliable crawl and audit foundations
- conservative recommendation safety gates
- business-context recommendations
- strong WordPress execution path
- growing multi-CMS support

It is not yet a uniform auto-apply platform for every CMS and every action type.
