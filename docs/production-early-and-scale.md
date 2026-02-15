# Production Early (Free Tier) -> Scale Plan

This document summarizes the current platform state in early production mode (Render free tier + Vercel), known limits, and the concrete path to scale on stronger infrastructure.

---

## 1) What is already implemented

### Backend
- FastAPI deployed on Render.
- MongoDB Atlas connected on `seo_optimizer_prod`.
- Redis Render connected (rate limiting + job coordination).
- Sprint 6/7 endpoints active:
  - Crawl jobs + onboarding quick-scan.
  - GEO (`/geo/overview`, `/geo/pages`, `/geo/opportunities`, page detail).
  - Connections:
    - Google Search Console OAuth + status/properties/connect/sync/disconnect.
    - WordPress CMS read-only + mappings + preview.
- Embeddings robustness hardened:
  - hash fallback when provider is disabled or model unavailable.
  - runtime guard on `model.encode(...)`.

### Frontend
- Landing page and dashboard deployable on Vercel.
- New dashboard sections: AI Visibility, Site Scan, Connections, Deploy.
- Connections UI wired to backend (GSC + WordPress CMS).
- `Contact Sales` and `Request Demo` pages added.
- Dashboard wording simplified (business-facing, less technical).

---

## 2) Current limits (early mode / free tier)

- Render free tier has **512 MB RAM** -> heavy crawls may trigger restart.
- Some ecommerce sites return `403`/WAF challenges (Cloudflare, bot protection).
- Full NLP/GEO stack (spaCy + sentence-transformers + LLM) is too expensive on low memory.
- Crawl performance is intentionally throttled for stability.
- Some dashboard views still rely on projected or mock-like data.
- Deploy tab is mainly product simulation (no real CMS auto-apply yet).

---

## 3) Recommended stable preset for free tier

Keep these backend variables on Render:

- `WEB_CONCURRENCY=1`
- `CRAWL_WORKER_ENABLED=1`
- `LLM_PROVIDER=none`
- `EMBEDDING_PROVIDER=none`
- `CRAWL_FETCH_TIMEOUT_SECONDS=12`
- `CRAWL_ROBOTS_TIMEOUT_SECONDS=3`
- `CRAWL_POLITENESS_DELAY_MS=250`
- `CRAWL_HTTP_MAX_CONNECTIONS=20`
- `CRAWL_HTTP_MAX_KEEPALIVE_CONNECTIONS=8`
- `CRAWL_HTTP_RETRY_STATUSES=403,429,503`
- `MAX_PROMPT_TEST_PAGES=20`
- `CMS_WP_RATE_LIMIT_RPM=30`

Goal: maximize uptime and avoid OOM/restarts.

---

## 4) Scale roadmap (stronger server)

### Phase A - Infrastructure
- Move backend to instance >= 2 GB RAM.
- Split API and crawl worker into separate services.
- Keep dedicated Redis.
- Upgrade Mongo Atlas tier (connections + performance).
- Add monitoring (latency, memory, errors, job backlog).

### Phase B - Crawl execution
- Keep strict scan budgets (max URLs, depth, discovery budget).
- Improve crawl observability:
  - memory logs per step,
  - fetch error logs by domain/source.
- Tune concurrency by customer plan (free/pro/enterprise).

### Phase C - Full NLP/GEO
- Re-enable:
  - `EMBEDDING_PROVIDER=auto`
  - final embedding model.
- Pre-install NLP models (no runtime download).
- Keep fallback paths to prevent runtime crashes.

### Phase D - Product
- Replace remaining mock/projected values with real data (GSC/DB).
- Add GA4 integration if revenue/conversion tracking is priority.
- Implement real CMS deploy flow (apply + rollback + audit trail) in dedicated sprint.

---

## 5) Pre-scale checklist

1. `GET /health` returns `mongo=ok` and `redis=ok`.
2. Full onboarding tested on multiple domains.
3. Manual crawl tested without instance restart.
4. Google OAuth tested end-to-end (authorize -> callback -> sync).
5. WordPress CMS tested (connect -> sync -> mappings -> preview).
6. Logs checked: no repeated 429 loops, no OOM, no fatal repeating errors.

---

## 6) Risks to monitor

- OOM when crawl + parsing + NLP run together on low memory.
- High 403 rate on protected domains.
- URL normalization mismatches between crawl output and GSC data.
- UX regressions when frontend expects data not fully wired in backend.

---

## 7) Execution summary

- **Now**: stable early production mode, optimized for demos and validation.
- **Next**: split API/worker + increase RAM + re-enable full NLP/GEO + remove remaining mocks.
- **Expected outcome**: robust and scalable SaaS foundation for multi-tenant usage.
