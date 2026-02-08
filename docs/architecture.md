# Architecture du systeme 1Click SEO

## Vue d'ensemble
Plateforme SaaS multi-tenant d'automatisation SEO avec approche progressive par sprints. Architecture full-stack moderne avec sÃ©paration backend/frontend et isolation complÃ¨te des projets utilisateur.

**Statut actuel:** Sprint 5 termine - Application production-ready avec auth, multi-tenant, crawl jobs N-pages et dashboard.

---

## ðŸ—ï¸ Architecture Globale

```
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚                    Frontend (Next.js)                        â”‚
â”‚  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”  â”‚
â”‚  â”‚  Landing â”‚  â”‚   Auth   â”‚  â”‚ Onboardingâ”‚  â”‚ Dashboardâ”‚  â”‚
â”‚  â”‚   Page   â”‚  â”‚Pages (JWT)â”‚  â”‚ Bootstrap â”‚  â”‚ 4 Tabs   â”‚  â”‚
â”‚  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜  â”‚
â”‚         â”‚              â”‚              â”‚              â”‚       â”‚
â”‚         â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”´â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”´â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜       â”‚
â”‚                           â”‚                                   â”‚
â”‚                    localStorage Auth                          â”‚
â”‚                    (token, user, project_id)                  â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                            â”‚ HTTP REST API
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”´â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚              Backend (FastAPI + Python 3.12)                 â”‚
â”‚  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”   â”‚
â”‚  â”‚              API Routes (JWT Protected)               â”‚   â”‚
â”‚  â”‚  /auth  /projects  /pages  /actions  /audit  /gsc  /crawl-jobs   â”‚   â”‚
â”‚  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜   â”‚
â”‚                            â”‚                                  â”‚
â”‚  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”´â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”   â”‚
â”‚  â”‚                  Services Layer                       â”‚   â”‚
â”‚  â”‚  â€¢ auth.py (JWT + bcrypt)                            â”‚   â”‚
â”‚  â”‚  â€¢ projects.py (multi-tenant CRUD)                   â”‚   â”‚
â”‚  â”‚  â€¢ pages.py (ingestion + DuplicateUrlError)          â”‚   â”‚
â”‚  â”‚  â€¢ extractors/html_seo.py (30+ features)             â”‚   â”‚
â”‚  â”‚  â€¢ audit_engine.py (14+ rules)                       â”‚   â”‚
â”‚  â”‚  â€¢ audit_rules.py (issue detection)                  â”‚   â”‚
â”‚  â”‚  â€¢ priority_scorer.py (ROI scoring)                  â”‚   â”‚
â”‚  â”‚  â€¢ actions.py (workflow PROPOSED/APPROVED/REJECTED/APPLIED) â”‚   â”‚
â”‚  â”‚  â€¢ gsc.py (metrics storage)                          â”‚   â”‚
â”‚  â”‚  â€¢ utils.py (URL normalization)                      â”‚   â”‚
â”‚  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜   â”‚
â”‚                            â”‚                                  â”‚
â”‚  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”´â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”   â”‚
â”‚  â”‚                  Models Layer                         â”‚   â”‚
â”‚  â”‚  â€¢ page.py (Page + debug fields)                     â”‚   â”‚
â”‚  â”‚  â€¢ schemas.py (Pydantic validators)                  â”‚   â”‚
â”‚  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜   â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                             â”‚
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”´â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚                MongoDB 7 (Docker)                          â”‚
â”‚  Collections:                                              â”‚
â”‚  â€¢ users (auth, ownership)                                 â”‚
â”‚  â€¢ projects (multi-tenant, base_url, owner_user_id)       â”‚
â”‚  â€¢ pages (html, url, normalized, project_id)              â”‚
â”‚  â€¢ page_features (extracted SEO signals)                  â”‚
â”‚  â€¢ page_audits (score, issues, score_breakdown)           â”‚
â”‚  â€¢ actions (type, payload, priority_score)                â”‚
â”‚  â€¢ gsc_metrics_latest (current metrics)                   â”‚
â”‚  â€¢ gsc_metrics_history (time series)                      â”‚
â”‚                                                            â”‚
â”‚  Indexes (multi-tenant safe):                             â”‚
â”‚  â€¢ ux_pages_project_id_url (compound unique)              â”‚
â”‚  â€¢ ix_pages_project_id_created_at_desc                    â”‚
â”‚  â€¢ ix_actions_project_status_updated_at_desc       â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
```

---

## ðŸ“¦ Collections MongoDB (etat actuel Sprint 5)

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
  "owner_user_id": ObjectId (ref users),
  "created_at": ISODate,
  "updated_at": ISODate
}
```

> Clarification nomenclature: ce document decrit l'etat actuel (Sprint 5). Le plan Sprints 6-9 peut introduire un naming cible `_latest/_history` pour certaines collections, avec migration retro-compatible.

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

### page_audits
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
  "actions": [...],  // voir actions
  "engine_version": "1.0",
  "created_at": ISODate
}
```

### actions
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
**Index:** `ix_actions_project_status_updated_at_desc` (compound for sorted queries)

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

## ðŸ”„ Pipeline SEO (Sprint 0-5)

### 1. Ingestion
**Endpoints:**
- `POST /projects/{id}/bootstrap` â€” Fetch homepage + audit automatique
- `POST /pages` â€” Ingestion manuelle d'URL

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

**RÃ¨gles implÃ©mentÃ©es (14+):**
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
- Caps per severity pour stabilitÃ©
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
- DÃ©terministe (pas d'AI pour l'instant)
- BasÃ© sur features extraites
- Includes current/proposed values

### 5. Priority Scoring
**Service:** `priority_scorer.py`

**Formule (avec GSC data):**
```
priority = normalize_0_100(
  (log(clicks+1) + 0.5Ã—log(impressions+1)) Ã— opportunity Ã— severity Ã— ease
)
```

**Fallback (sans GSC):**
- HIGH severity â†’ 42.5 (range 35-50)
- MEDIUM severity â†’ 27.5 (range 20-35)
- LOW severity â†’ 15.0 (range 10-20)
- ModulÃ© par ease_of_fix

**Opportunity factor:**
- Peaks at position 4-15 (quick wins zone)
- Gaussian curve centered on position 8

---

## ðŸ” Authentication & Multi-Tenant (Sprint 4-5)

### JWT Flow
1. **Signup:** POST /auth/signup â†’ bcrypt password + store user
2. **Login:** POST /auth/login â†’ validate + JWT token (exp: 7 days)
3. **Protected routes:** Middleware validates JWT + extracts user_id
4. **Frontend:** localStorage (`seo_token`, `seo_user`, `seo_project_id`)

### Multi-Tenant Isolation
- Tous les endpoints filtrent par `project_id`
- Indexes incluent `project_id` pour performance
- Owner check: `project.owner_user_id == current_user.id`

---

## ðŸŽ¨ Frontend (Sprint 4-5)

**Stack:** Next.js 16 (App Router), React, TypeScript, TailwindCSS, shadcn/ui

**Pages:**
- `/` â€” Landing page avec hero, FAQ, pricing, how it works
- `/login` â€” Connexion JWT
- `/signup` â€” Inscription
- `/onboarding` â€” CrÃ©ation projet + bootstrap automatique
- `/dashboard` â€” tabs Overview, Actions, Audit, Insights, Crawl, Pages

**Dashboard Tabs:**
1. **Overview:** KPIs, priority distribution chart, actions by type, top 10 actions
2. **Actions:** Liste filtrÃ©e (status), bulk operations, action drawer
3. **Audit:** Issues par severity, breakdown par type
4. **Insights:** Opportunites et signaux GSC agreges
5. **Crawl:** Create/list/detail/cancel des crawl jobs + progression
6. **Pages:** Vue pages (etat en cours d'enrichissement)

---

## ðŸ› ï¸ URL Normalization

**StratÃ©gie:** Conservative (prÃ©serve les diffÃ©rences significatives)

**RÃ¨gles:**
- Lowercase scheme + host
- Remove default ports (`:80` pour http, `:443` pour https)
- Remove trailing dot in hostname
- Handle IPv6 brackets `[::1]`
- Preserve explicit `http://`
- Preserve query params, path case, userinfo

**Semantic contract:**
- `url` â†’ normalized (index key)
- `url_requested` â†’ raw user input
- `url_fetched` â†’ raw after HTTP redirects

---

## Sprints Futurs

### Sprint 6: NLP + GEO foundation
- Signaux NLP (entites, topics, intent)
- GEO metrics (answer-first, entities coverage, sourceability)
- Prompt test harness offline
- Priorisation GEO + SEO combinee

### Sprint 7: External Connections (GSC OAuth + CMS Read)
- Connexion OAuth Google Search Console
- Connexions CMS en lecture (WordPress, Shopify, Prestashop)
- Sync incremental des donnees de performance
- Preview diff avant application

### Sprint 8: Apply controle + rollback
- Execution des actions APPROVED via connecteurs CMS
- Journal d'execution + statuts
- Rollback best-effort avec snapshot

### Sprint 9: Scale / Ops / Billing
- Quotas usage par plan
- SLO/observabilite
- Alerting et garde-fous couts

---

## ðŸ“Š Performance & Scalability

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

## ðŸ”’ Security

**Implemented (Sprint 4-5):**
- âœ… Bcrypt password hashing (cost=12)
- âœ… JWT with expiration (7 days)
- âœ… Multi-tenant isolation (all queries filtered)
- âœ… Input validation (Pydantic)
- âœ… ObjectId validation

**Future:**
- OAuth Google Search Console
- Token encryption + rotation
- CMS apply/rollback audit log
- Policy cookies HttpOnly (session mode)

---

## ðŸ“ˆ Monitoring & Observability

**Current:**
- Python logging to stdout
- MongoDB query logs

**Future (Sprint 6+):**
- Sentry pour error tracking
- Prometheus + Grafana metrics
- OpenTelemetry tracing
- Uptime monitoring

---

## ðŸš€ Deployment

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

## ðŸ“š Documentation

- [README.md](../README.md) â€” Installation & features overview
- [Authentication Guide](../frontend/AUTHENTICATION_GUIDE.md) â€” JWT implementation
- [Implementation Summary](../frontend/IMPLEMENTATION_SUMMARY.md) â€” Sprint 4 recap

---

**Derniere mise a jour:** Fevrier 2026 (Sprint 5)

