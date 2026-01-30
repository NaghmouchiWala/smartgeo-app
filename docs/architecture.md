# Architecture du système SEO Master

## Vue d'ensemble
Plateforme SaaS multi-tenant d'automatisation SEO avec approche progressive par sprints. Architecture full-stack moderne avec séparation backend/frontend et isolation complète des projets utilisateur.

**Statut actuel:** Sprint 4 terminé — Application production-ready avec auth, multi-tenant, dashboard complet.

---

## 🏗️ Architecture Globale

```
┌─────────────────────────────────────────────────────────────┐
│                    Frontend (Next.js)                        │
│  ┌──────────┐  ┌──────────┐  ┌───────────┐  ┌──────────┐  │
│  │  Landing │  │   Auth   │  │ Onboarding│  │ Dashboard│  │
│  │   Page   │  │Pages (JWT)│  │ Bootstrap │  │ 4 Tabs   │  │
│  └──────────┘  └──────────┘  └───────────┘  └──────────┘  │
│         │              │              │              │       │
│         └──────────────┴──────────────┴──────────────┘       │
│                           │                                   │
│                    localStorage Auth                          │
│                    (token, user, project_id)                  │
└───────────────────────────┬─────────────────────────────────┘
                            │ HTTP REST API
┌───────────────────────────┴─────────────────────────────────┐
│              Backend (FastAPI + Python 3.12)                 │
│  ┌──────────────────────────────────────────────────────┐   │
│  │              API Routes (JWT Protected)               │   │
│  │  /auth  /projects  /pages  /actions  /audits  /gsc   │   │
│  └─────────────────────────┬────────────────────────────┘   │
│                            │                                  │
│  ┌─────────────────────────┴────────────────────────────┐   │
│  │                  Services Layer                       │   │
│  │  • auth.py (JWT + bcrypt)                            │   │
│  │  • projects.py (multi-tenant CRUD)                   │   │
│  │  • pages.py (ingestion + DuplicateUrlError)          │   │
│  │  • extractors/html_seo.py (30+ features)             │   │
│  │  • audit_engine.py (14+ rules)                       │   │
│  │  • audit_rules.py (issue detection)                  │   │
│  │  • priority_scorer.py (ROI scoring)                  │   │
│  │  • actions.py (action proposals)                     │   │
│  │  • gsc.py (metrics storage)                          │   │
│  │  • utils.py (URL normalization)                      │   │
│  └─────────────────────────┬────────────────────────────┘   │
│                            │                                  │
│  ┌─────────────────────────┴────────────────────────────┐   │
│  │                  Models Layer                         │   │
│  │  • page.py (Page + debug fields)                     │   │
│  │  • schemas.py (Pydantic validators)                  │   │
│  └─────────────────────────┬────────────────────────────┘   │
└────────────────────────────┼──────────────────────────────┘
                             │
┌────────────────────────────┴──────────────────────────────┐
│                MongoDB 7 (Docker)                          │
│  Collections:                                              │
│  • users (auth, ownership)                                 │
│  • projects (multi-tenant, base_url, owner_id)            │
│  • pages (html, url, normalized, project_id)              │
│  • page_features (extracted SEO signals)                  │
│  • audits (score, issues, score_breakdown)                │
│  • action_proposals (type, payload, priority_score)       │
│  • gsc_metrics_latest (current metrics)                   │
│  • gsc_metrics_history (time series)                      │
│                                                            │
│  Indexes (multi-tenant safe):                             │
│  • ux_pages_project_id_url (compound unique)              │
│  • ix_pages_project_id_created_at_desc                    │
│  • ix_action_proposals_project_id_status_updated_at       │
└────────────────────────────────────────────────────────────┘
```

---

## 📦 Collections MongoDB (Sprint 0-4)

### users
```json
{
  "_id": ObjectId,
  "email": "user@example.com",
  "name": "John Doe",
  "hashed_password": "bcrypt_hash",
  "created_at": ISODate,
  "updated_at": ISODate
}
```

### projects
```json
{
  "_id": ObjectId,
  "name": "My E-commerce Site",
  "base_url": "https://example.com",
  "owner_id": ObjectId (ref users),
  "created_at": ISODate,
  "updated_at": ISODate
}
```

### pages
```json
{
  "_id": ObjectId,
  "project_id": ObjectId (ref projects),
  "url": "https://example.com/page",          // normalized
  "url_requested": "https://example.com/page", // raw input
  "url_fetched": "https://example.com/page",   // after redirects
  "html": "<!DOCTYPE html>...",
  "content_type": "text/html",
  "content_length": 12345,
  "created_at": ISODate,
  "updated_at": ISODate
}
```
**Index:** `ux_pages_project_id_url` (unique compound)

### page_features
```json
{
  "_id": ObjectId,
  "page_id": ObjectId (ref pages),
  "url": "https://example.com/page",
  "title": "Page Title",
  "title_length": 25,
  "meta_description": "...",
  "h1": "Main Heading",
  "h1_count": 1,
  "images_total": 10,
  "images_missing_alt": 2,
  "word_count": 850,
  "canonical": "https://example.com/page",
  "jsonld_types": ["Product", "Organization"],
  ...  // 30+ features
}
```

### audits
```json
{
  "_id": ObjectId,
  "page_id": ObjectId (ref pages),
  "url": "https://example.com/page",
  "score": 82,
  "score_breakdown": {
    "base": 100,
    "counted_by_severity": {"HIGH": 1, "MEDIUM": 0, "LOW": 1},
    "penalty_total": 18
  },
  "issues": [
    {
      "code": "ADD_H1",
      "severity": "HIGH",
      "message": "Missing H1 heading",
      "evidence": {...},
      "fix_hint": "Add a single H1..."
    }
  ],
  "actions": [...],  // voir action_proposals
  "engine_version": "1.0",
  "created_at": ISODate
}
```

### action_proposals
```json
{
  "_id": ObjectId,
  "project_id": ObjectId (ref projects),
  "page_id": ObjectId (ref pages),
  "url": "https://example.com/page",
  "type": "UPDATE_TITLE",
  "status": "PROPOSED",  // PROPOSED | APPROVED | REJECTED | APPLIED
  "payload": {
    "current": "Old Title",
    "proposed": "Better Title with Keywords"
  },
  "rationale": "Title is too short...",
  "priority_score": 42.5,  // ROI-oriented (0-100)
  "priority_raw": 4.25,
  "gsc_metrics": {
    "clicks": 150,
    "impressions": 2500,
    "position": 8.5
  },
  "created_at": ISODate,
  "updated_at": ISODate
}
```
**Index:** `ix_action_proposals_project_id_status_updated_at` (compound for sorted queries)

### gsc_metrics_latest
```json
{
  "_id": ObjectId,
  "page_id": ObjectId (ref pages),
  "url": "https://example.com/page",
  "clicks": 150,
  "impressions": 2500,
  "ctr": 0.06,
  "position": 8.5,
  "metrics_date": ISODate("2026-01-30"),
  "updated_at": ISODate
}
```

---

## 🔄 Pipeline SEO (Sprint 0-4)

### 1. Ingestion
**Endpoints:**
- `POST /projects/{id}/bootstrap` — Fetch homepage + audit automatique
- `POST /pages` — Ingestion manuelle d'URL

**Process:**
1. Fetch HTML avec httpx (User-Agent custom)
2. Normalize URL (lowercase, remove default ports, handle IPv6)
3. Store avec `(project_id, url)` unique constraint
4. Track `url_requested`, `url_fetched`, `url` (normalized)

### 2. Feature Extraction
**Service:** `extractors/html_seo.py`

**Signaux extraits (30+):**
- Meta: title, description, charset, viewport, canonical, robots
- Headings: h1, h2, h3 counts + content
- Images: total count, missing alt ratio
- Links: internal/external counts
- JSON-LD: types, contexts, items count
- OG/Twitter tags counts
- Word count (de-noised)

### 3. Audit Engine
**Service:** `audit_engine.py` + `audit_rules.py`

**Règles implémentées (14+):**
- Title: missing, too short (<15), too long (>60)
- Meta description: missing, too short (<50), too long (>160)
- H1: missing, multiple
- Canonical: missing
- Images: missing alt (ratio-based severity)
- HTML lang: missing
- Viewport: missing
- Robots: noindex detection

**Scoring:**
- Base: 100
- Penalties: HIGH=-15, MEDIUM=-7, LOW=-3
- Caps per severity pour stabilité
- Clamp [0, 100]

### 4. Action Generation
**Service:** `action_payloads.py`

**Action types:**
- UPDATE_TITLE
- UPDATE_META_DESCRIPTION
- ADD_H1
- ADD_ALT_TEXT
- SET_CANONICAL
- SET_HTML_LANG
- SET_VIEWPORT

**Payload enrichment:**
- Déterministe (pas d'AI pour l'instant)
- Basé sur features extraites
- Includes current/proposed values

### 5. Priority Scoring
**Service:** `priority_scorer.py`

**Formule (avec GSC data):**
```
priority = normalize_0_100(
  (log(clicks+1) + 0.5×log(impressions+1)) × opportunity × severity × ease
)
```

**Fallback (sans GSC):**
- HIGH severity → 42.5 (range 35-50)
- MEDIUM severity → 27.5 (range 20-35)
- LOW severity → 15.0 (range 10-20)
- Modulé par ease_of_fix

**Opportunity factor:**
- Peaks at position 4-15 (quick wins zone)
- Gaussian curve centered on position 8

---

## 🔐 Authentication & Multi-Tenant (Sprint 4)

### JWT Flow
1. **Signup:** POST /auth/signup → bcrypt password + store user
2. **Login:** POST /auth/login → validate + JWT token (exp: 7 days)
3. **Protected routes:** Middleware validates JWT + extracts user_id
4. **Frontend:** localStorage (`seo_token`, `seo_user`, `seo_project_id`)

### Multi-Tenant Isolation
- Tous les endpoints filtrent par `project_id`
- Indexes incluent `project_id` pour performance
- Owner check: `project.owner_id == current_user.id`

---

## 🎨 Frontend (Sprint 4)

**Stack:** Next.js 16 (App Router), React, TypeScript, TailwindCSS, shadcn/ui

**Pages:**
- `/` — Landing page avec hero, FAQ, pricing, how it works
- `/login` — Connexion JWT
- `/signup` — Inscription
- `/onboarding` — Création projet + bootstrap automatique
- `/dashboard` — 4 tabs (Overview, Actions, Audit, Insights)

**Dashboard Tabs:**
1. **Overview:** KPIs, priority distribution chart, actions by type, top 10 actions
2. **Actions:** Liste filtrée (status), bulk operations, action drawer
3. **Audit:** Issues par severity, breakdown par type
4. **Insights:** (Sprint 5)

---

## 🛠️ URL Normalization

**Stratégie:** Conservative (préserve les différences significatives)

**Règles:**
- Lowercase scheme + host
- Remove default ports (`:80` pour http, `:443` pour https)
- Remove trailing dot in hostname
- Handle IPv6 brackets `[::1]`
- Preserve explicit `http://`
- Preserve query params, path case, userinfo

**Semantic contract:**
- `url` → normalized (index key)
- `url_requested` → raw user input
- `url_fetched` → raw after HTTP redirects

---

## 🔮 Sprints Futurs

### Sprint 5: Discovery & Scale
- Sitemap.xml parsing
- BFS crawl pour découverte
- Async job queue (Celery/ARQ)
- Batch processing 100k+ pages
- Rate limiting

### Sprint 6: AI-Powered Recommendations
- LLM integration (OpenAI/Anthropic) pour copy generation
- Embeddings pour semantic similarity
- A/B testing suggestions
- Automatic payload generation

### Sprint 7: CMS Connectors
- WordPress plugin
- Shopify app
- Direct apply actions (no manual export)

---

## 📊 Performance & Scalability

**Current capacity:**
- Single-page bootstrap: ~3-5s (fetch + extract + audit)
- Dashboard load: ~400ms (with cache)
- Concurrent users: 50+ (single FastAPI worker)

**Future optimizations:**
- Horizontal scaling (multiple workers)
- Redis cache pour features
- CDN pour frontend static assets
- Database read replicas

---

## 🔒 Security

**Implemented (Sprint 4):**
- ✅ Bcrypt password hashing (cost=12)
- ✅ JWT with expiration (7 days)
- ✅ Multi-tenant isolation (all queries filtered)
- ✅ Input validation (Pydantic)
- ✅ ObjectId validation

**Future:**
- Rate limiting per user
- CORS configuration
- HTTPS enforcement
- Secrets management (env vars)
- Audit logging

---

## 📈 Monitoring & Observability

**Current:**
- Python logging to stdout
- MongoDB query logs

**Future (Sprint 6+):**
- Sentry pour error tracking
- Prometheus + Grafana metrics
- OpenTelemetry tracing
- Uptime monitoring

---

## 🚀 Deployment

**Development:**
- MongoDB via Docker Compose
- Backend: uvicorn avec hot reload
- Frontend: Next.js dev server

**Production (future):**
- Backend: Gunicorn + uvicorn workers
- Frontend: Vercel ou self-hosted
- MongoDB: MongoDB Atlas
- Reverse proxy: Nginx
- SSL: Let's Encrypt

---

## 📚 Documentation

- [README.md](../README.md) — Installation & features overview
- [Authentication Guide](../frontend/AUTHENTICATION_GUIDE.md) — JWT implementation
- [Implementation Summary](../frontend/IMPLEMENTATION_SUMMARY.md) — Sprint 4 recap

---

**Dernière mise à jour:** Janvier 2026 (Sprint 4)
