# Guide de déploiement (Sprint 4)

Ce guide couvre la préparation “prod-grade” du backend FastAPI, de MongoDB (replica set 1-node pour transactions) et de Redis (rate limiting).

## Objectifs Sprint 4 (prod-first)

- MongoDB en **replica set** pour activer les **transactions** (atomicité “latest + history”).
- Redis disponible pour le **rate limiting** (endpoints coûteux).
- Variables d’environnement “production” (secrets, CORS strict, etc.).
- SSRF protection active en production sur le bootstrap (fetch URL).

---

## Checklist variables d’environnement (production)

Backend (`backend/.env`) :
- `ENV=production`
- `JWT_SECRET_KEY=<secret fort>` (min 32+ chars aléatoires)
- `ALLOWED_ORIGINS=https://ton-domaine.com` (liste séparée par des virgules)
- `MONGO_URI=mongodb://<user>:<pass>@<host>:27017/?authSource=admin&replicaSet=rs0`
- `MONGO_DB=<nom_db_prod>`
- `REDIS_URL=redis://redis:6379/0` (si backend en Docker) ou `redis://127.0.0.1:6379/0` (si backend sur l’host)

Notes :
- En `ENV=production`, le backend applique des contrôles plus stricts (ex: SSRF).
- Le header `X-Request-Id` est renvoyé même en cas d’erreur, ce qui aide énormément pour diagnostiquer.

---

## Infra Docker : Mongo + Redis

### Option A (recommandée Sprint 4) : backend sur la machine (host)

Utilise `docker-compose.yml` pour lancer Mongo + Redis avec ports bind en `127.0.0.1` (accessible uniquement en local).

1. Lancer l’infra :
   - `docker compose up -d`
2. Backend (`backend/.env`) :
   - `MONGO_URI=mongodb://root:rootpassword@localhost:27017/?authSource=admin&replicaSet=rs0`
   - `REDIS_URL=redis://localhost:6379/0`

### Option B (prod-like Docker) : infra interne + backend en container

`docker-compose.prod.yml` lance **uniquement l’infra** (Mongo + Redis) sur un réseau `internal: true` (donc **inaccessible depuis l’host**).

Tu as 2 choix cohérents :
- Ajouter un service `backend` dans `docker-compose.prod.yml` (nécessite un `Dockerfile` backend).
- Ou garder `docker-compose.prod.yml` “infra-only” et lancer le backend dans le même réseau Docker via un compose additionnel (à ajouter plus tard).

---

## MongoDB replica set (transactions)

Le projet utilise des transactions MongoDB pour écrire “latest + history” de manière atomique.

Pré-requis :
- MongoDB doit être en **replica set** (même en single-node).

En local :
- `docker-compose.yml` démarre MongoDB en replica set `rs0`.

Vérification :
- `GET /health` doit renvoyer `"mongo": "ok"`.

---

## Smoke check après déploiement

1. `GET /health` → `mongo=ok`, `redis=ok`
2. Flow complet :
   - signup → create project → bootstrap → extract → audit → actions prioritized
3. DevTools Network : vérifier `X-Request-Id` sur réponses `200`, `401/403`, `422` et `OPTIONS`.
