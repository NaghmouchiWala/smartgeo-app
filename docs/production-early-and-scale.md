# Early Production and Scale Plan

Updated for the current repository state in April 2026.

This document describes a realistic early-production profile for SmartGEO and the path to scale it further.

## 1. What is already implemented in the codebase

### Backend

- FastAPI API with JWT auth and multi-tenant project isolation
- onboarding quick scan
- crawl jobs with queue, worker, cancel flow, error tracking, and URL discovery views
- layered fetch pipeline: `httpx`, `curl_cffi`, Playwright fallback
- SEO extraction, audits, action payload generation, and priority scoring
- GEO stack: NLP signals, embeddings, prompt testing, GEO scoring, GEO action generation
- Google Search Console OAuth, property connect, sync, and status endpoints
- CMS connections for WordPress, Shopify, and PrestaShop
- execution engine with dry-run, apply, schedule, rollback, and timeline

### Frontend

- landing page plus auth, onboarding, dashboard, and contact page
- dashboard sections for AI Visibility, Site Scan, Connections, and Publish
- project switcher and project-scoped dashboard data loading
- GSC and CMS connection UI
- execution dialogs for dry-run, apply, schedule, rollback, and history

### Integrations outside the web app

- browser collector extension for difficult-to-fetch pages
- WordPress Companion for FAQ rendering and matching JSON-LD on supported WordPress resources

## 2. What is still limited in early production

- low-memory hosts can struggle when crawl, parsing, embeddings, and prompt testing overlap
- some ecommerce or protected domains still return `403`, WAF challenges, or anti-bot responses
- not every CMS/action combination is executable yet
- WordPress is the most mature CMS path today
- some GEO actions are still recommendation-first instead of auto-apply
- frontend auth is still `localStorage`-based rather than cookie/session hardened

Important product accuracy notes:

- `ADD_FAQ_SCHEMA` is recommendation-capable across sites, but auto-apply is currently WordPress Companion-first
- `ADD_ALT_TEXT` execution is WordPress and WooCommerce-first, not universal
- the Publish tab is real, but support is intentionally narrower than a full universal deploy system

## 3. Recommended stable preset for small hosted deployments

Use a conservative profile first:

```env
ENV=production
WEB_CONCURRENCY=1
CRAWL_WORKER_ENABLED=1
LLM_PROVIDER=none
EMBEDDING_PROVIDER=none
CRAWL_FETCH_TIMEOUT_SECONDS=12
CRAWL_ROBOTS_TIMEOUT_SECONDS=3
CRAWL_POLITENESS_DELAY_MS=250
CRAWL_HTTP_MAX_CONNECTIONS=20
CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS=8
CRAWL_HTTP_RETRY_STATUSES=403,429,503
MAX_PROMPT_TEST_PAGES=20
CMS_WP_RATE_LIMIT_RPM=30
```

Goal:

- maximize uptime
- avoid memory spikes
- keep the crawl worker responsive
- preserve the product demo and validation flow

## 4. Suggested early-production hosting shape

A practical setup is:

- frontend on Vercel or equivalent
- backend on a Python host such as Render, Railway, Fly.io, or a VM
- managed MongoDB
- managed Redis

Recommended operational split as load grows:

1. API process
2. crawl worker process
3. schedule runner process

Today the repo starts worker and scheduler from the API process. That is acceptable for early deployments, but it is not the long-term scale shape.

## 5. Scale roadmap

### Phase A: infra hardening

- move to instances with at least 2 GB RAM
- separate API, crawl worker, and scheduler
- keep dedicated Redis
- upgrade Mongo tier for connection count and performance
- add structured monitoring for latency, memory, queue depth, and execution failures

### Phase B: crawl throughput

- keep strict crawl budgets by plan
- improve observability for fetch source, error class, and protected-host behavior
- tune concurrency per customer tier instead of globally
- isolate the heaviest domains and retry patterns

### Phase C: full GEO quality

- re-enable embeddings with a real model:
  - `EMBEDDING_PROVIDER=auto`
  - `EMBEDDING_MODEL=all-MiniLM-L6-v2` or another validated model
- keep LLM fallback paths for environments where inference is unavailable
- preinstall NLP and browser dependencies instead of downloading at runtime

### Phase D: product completeness

- replace remaining derived or partial dashboard values with fully sourced live data where needed
- extend execution coverage beyond the current WordPress-first strengths
- add richer capability reporting per CMS and per action type
- harden auth toward cookie/session-based production security

## 6. Pre-scale validation checklist

Before increasing traffic or opening wider access, validate:

1. `GET /health` returns stable Mongo and Redis status
2. onboarding works on multiple domains
3. crawl jobs complete without host restarts
4. Google OAuth works end to end
5. CMS connect -> sync -> mappings -> preview works on supported providers
6. dry-run -> apply or schedule -> rollback works on a real supported CMS path
7. logs show no repeated 429 loops, repeated OOM behavior, or fatal retry storms

## 7. Risks to monitor

- OOM when crawl, NLP, embeddings, and prompt testing overlap
- high 403 and WAF rates on protected domains
- URL normalization mismatches between crawl output and GSC data
- product messaging drifting beyond actual execution support
- frontend/backend contract drift in dashboard tabs

## 8. Summary

Current best description of the platform:

- solid early-production foundation
- strongest on WordPress execution paths
- real crawl, GEO, connection, and execution workflows already present
- not yet a fully uniform multi-CMS execution platform

Recommended next move:

- split runtime responsibilities
- add monitoring
- scale memory and infra
- extend execution support with the same conservative product accuracy reflected in `docs/NEXT_STEPS.md`
