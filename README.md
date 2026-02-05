# 1 Click SEO - AI-First SEO Automation

Projet de Fin d''Études (PFE)  Plateforme d''automatisation SEO multi-tenant pour sites web.

##  Objectif

Plateforme SaaS intelligente permettant :
- **L''audit automatisé** de pages web avec détection d''issues SEO
- **L''extraction de 30+ signaux SEO** (meta tags, headings, structured data, etc.)
- **La priorisation ROI-oriented** des optimisations (scoring basé sur GSC + severity)
- **La génération d''action proposals** prêtes à être validées et appliquées
- **Multi-tenant** : isolation complète des projets par utilisateur

**Statut actuel:** Sprint 4 terminé — Application full-stack sécurisée et prête pour le déploiement.

---

##  Fonctionnalités implémentées (Sprint 0-4)

###  Authentication & Projects
- Système d''authentification JWT (signup, login, protected routes)
- Gestion multi-tenant des projets
- Onboarding avec bootstrap automatique

###  Audit Engine
- Extraction de 30+ features SEO (title, meta, headings, images, JSON-LD, etc.)
- Moteur d''audit basé sur règles (14+ règles implémentées)
- Scoring de pages (0-100) avec pénalités par severity
- Génération automatique d''action proposals (UPDATE_TITLE, ADD_H1, ADD_ALT_TEXT, etc.)

###  Priority Scoring
- Scoring ROI-oriented basé sur GSC metrics (clicks, impressions, position)
- Fallback intelligent pour pages sans données GSC (severity-only scoring)
- Opportunity factor (positions 4-15 = quick wins zone)

###  Dashboard Full-Stack
- **Overview:** KPIs, priority distribution, actions by type, top prioritized actions
- **Actions:** Liste des actions proposées/approved avec filtres
- **Audit:** Résumé des issues par severity
- **Insights:** (à venir - Sprint 5)
- Charts interactifs avec Recharts

###  GSC Metrics Storage
- API d'ingestion manuelle de métriques GSC (POST /gsc/pages/{id}/metrics)
- Storage avec pattern latest + history
- Bulk fetching pour éviter N+1 queries
- Métriques: clicks, impressions, CTR, position moyenne
- **Note:** OAuth2 + auto-sync Google Search Console → Sprint 5

###  URL Normalization
- Normalisation centralisée et conservative
- Gestion des cas edge (IPv6, default ports, explicit http://)
- Tracking des URLs (requested, fetched, normalized)
- Enhanced DuplicateUrlError avec existing_id

---

##  Stack Technique

**Backend:**
- Python 3.12, FastAPI, Motor (async MongoDB driver)
- JWT authentication avec bcrypt
- httpx pour fetching, BeautifulSoup pour parsing

**Frontend:**
- Next.js 16 (App Router), React, TypeScript
- TailwindCSS + shadcn/ui components
- Recharts pour data visualization

**Database:**
- MongoDB 7 avec indexes multi-tenant
- Collections: users, projects, pages, page_features, audits, action_proposals

**Infrastructure:**
- Docker (MongoDB container)
- Volumes persistants pour data

---

##  Installation & Setup

### Prerequisites
- Python 3.12+
- Node.js 18+ & pnpm
- Docker Desktop (pour MongoDB)
- Git

### 1. Clone & Install

``````bash
git clone https://github.com/Galylio-ai/Automatisation-SEO-.git
cd seo-optimizer

# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate  # Windows
pip install -r requirements.txt

# Frontend
cd ../frontend
pnpm install
``````

### 2. Start MongoDB

``````bash
docker-compose up -d
``````

### 3. Run Backend

``````bash
cd backend
.venv\Scripts\activate
# Local dev
# - ENV=development
# Production
# - ENV=production (recommended)
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
``````

### 4. Run Frontend

``````bash
cd frontend
pnpm dev
``````

Application disponible sur **http://localhost:3000**

---

##  Documentation

- [Architecture du système](docs/architecture.md) - Vue d''ensemble technique
- [Guide de déploiement](docs/deployment.md) - Configuration production et sécurité
- [Stratégie de rétention](docs/data_retention.md) - HTML + history (Sprint 4)
- [Authentication Guide](frontend/AUTHENTICATION_GUIDE.md) - Implémentation auth
- [Implementation Summary](frontend/IMPLEMENTATION_SUMMARY.md) - Sprint 4 recap

---

##  Roadmap

###  Sprint 0-1: Foundation
- Architecture backend + MongoDB
- Ingestion pages + indexes

###  Sprint 2-3: Audit Engine
- Feature extraction
- Rule-based audit system
- Scoring engine

###  Sprint 4: Multi-Tenant & Dashboard (CURRENT)
- Auth system (JWT)
- Projects + Bootstrap
- Dashboard full-stack
- GSC integration
- Priority scoring avec fallback

###  Sprint 5: Discovery & Scale
- Sitemap.xml ingestion
- BFS crawl pour découverte de pages
- Batch processing pour 100k+ pages
- Rate limiting & async jobs

###  Sprint 6: AI-Powered Recommendations
- LLM integration pour génération de copy
- Embeddings pour semantic similarity
- A/B testing suggestions

---

##  Auteurs

Mohamed Wassim Azaiez
Étudiant ingénieur – Data Science & Business Intelligence
ESPRIT – Année universitaire 2025–2026

---

##  License

Propriétaire  Galylio.ai
