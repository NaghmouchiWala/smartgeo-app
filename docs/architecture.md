# Architecture du système SEO Optimizer

## Vue d’ensemble
Plateforme modulaire visant à automatiser l’analyse SEO et la génération de recommandations pour sites e-commerce, avec une approche progressive par sprints.

---

## Backend (API)
- Exposition d’endpoints REST (ingestion, restitution)
- Gestion du stockage et des index
- Déclenchement des traitements (extraction / analyse) via endpoints ou jobs (selon sprint)

---

## Couche Data (MongoDB)
- **pages** : stockage HTML brut + métadonnées *(Sprint 1)*
- **page_features** : signaux SEO extraits depuis le HTML *(Sprint 2)*
- **issues** : anomalies SEO détectées par règles *(Sprint 3)*
- **runs** : traçabilité des exécutions (lorsque l’extraction/analyse devient batch)

---

## Pipeline SEO (progressive)
1. Ingestion (manuel via API, import, futur crawler)
2. Extraction SEO (title, meta, h1, liens, images, JSON-LD…)
3. Analyse par règles + scoring + priorisation
4. Restitution (API + dashboard)

---

## Intelligence Artificielle (sprints futurs)
- NLP / embeddings pour analyse sémantique
- Génération contrôlée de recommandations et de contenu
- Modèles existants (pas d’entraînement from scratch)

---

## Frontend (sprints futurs)
- Dashboard de visualisation
- Suivi des analyses et des priorités
- Validation humaine des recommandations

---

## Infrastructure
- Conteneurisation via Docker
- Architecture modulaire et CMS-agnostique
- Possibilité d’intégration avec différents CMS via connecteurs
