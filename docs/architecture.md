Architecture du système SEO Optimizer

Vue d’ensemble

Plateforme modulaire visant à automatiser l’analyse SEO et la génération de recommandations pour sites e-commerce, avec une approche progressive par sprints.

Composants principaux
Backend (API)

Exposition d’endpoints REST (ingestion, restitution)

Gestion du stockage et des index

Déclenchement des traitements (extraction / analyse) via endpoints ou jobs (selon sprint)

Couche Data (MongoDB)

pages : stockage HTML brut + métadonnées (Sprint 1)

page_features : signaux SEO extraits depuis le HTML (Sprint 2)

issues : anomalies SEO détectées par règles (Sprint 3)

runs : traçabilité des exécutions (quand extraction/analyse devient batch)

Pipeline SEO (progressive)

Ingestion (manuel via API, import, futur crawler)

Extraction SEO (title/meta/h1/liens/images/JSON-LD…)

Analyse par règles + scoring + priorisation

Restitution (API + dashboard)

Intelligence Artificielle (sprints futurs)

NLP / embeddings pour analyse sémantique

Génération contrôlée de recommandations / contenu

Modèles existants (pas d’entraînement from scratch)

Frontend (sprints futurs)

Dashboard (visualisation, priorités, issues)

Validation humaine avant application

Infrastructure

Docker (MongoDB, puis services)

Architecture modulaire, CMS-agnostique

Connecteurs CMS (futur)
