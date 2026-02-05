# Stratégie de rétention des données (Sprint 4)

Objectif : éviter les surprises (stockage, perf, coûts) quand la découverte/crawl (Sprint 5) augmente fortement le volume.

## Ce qui est stocké aujourd’hui

### `pages`
- **`html`** : HTML brut (un seul document par URL normalisée et par projet).
- Taille limitée côté bootstrap : **2MB max** (`MAX_HTML_BYTES`).
- Les listes (`GET /pages`) excluent `html` pour éviter des payloads lourds.

### “Latest + History”

Le projet utilise un pattern “latest + history” (avec transactions MongoDB en production) :

- `page_features` (latest) + `page_features_history` (snapshots)
- `page_audits` (latest) + `page_audits_history` (snapshots)
- `gsc_metrics_latest` (latest) + `gsc_metrics_history` (history upsert par date)

Notes :
- `features` est **idempotent** (fingerprint) → évite d’écrire l’history si rien n’a changé.
- `gsc` history est un **upsert** par `(page_id, date)` → évite les doublons sur re-run.

## Décision Sprint 4 (base “prod-grade”)

- Conserver **l’HTML brut uniquement dans `pages`** (latest).
- Les collections history (`*_history`) restent **sans HTML**, et sont append-only (snapshots métier).

## Recommandations Sprint 5 (quand le crawl arrive)

Deux options simples (au choix) :

1) **Cap history par page** (ex: garder les 20 derniers snapshots/page)  
2) **TTL** sur history (ex: 30/90 jours selon besoin)

Option “scale” :
- Externaliser l’HTML (S3 / MinIO) et garder seulement un pointeur + hash en DB.

