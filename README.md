# SEO Optimizer

Projet de Fin d’Études (PFE) — Plateforme d’automatisation SEO pour sites e-commerce.

## Objectif global
Ce projet vise à concevoir une plateforme intelligente permettant :
- l’ingestion de pages e-commerce,
- l’extraction et l’analyse automatisée de signaux SEO,
- la priorisation des optimisations,
- et la génération de recommandations actionnables.

Le développement est réalisé de manière **progressive**, selon une approche par **sprints**, afin de garantir la robustesse, la scalabilité et l’explicabilité du système.

---

## État actuel du projet
**Sprint 0 & Sprint 1 — Terminés**

Le repository couvre actuellement :
- la mise en place de l’architecture backend,
- l’ingestion et le stockage fiable de pages HTML brutes,
- l’exposition d’API REST stables,
- la gestion des index, de la validation et des conflits.

Aucune analyse SEO ni logique d’intelligence artificielle n’est encore implémentée à ce stade.
Ces fonctionnalités seront introduites dans les sprints suivants.

---

## Stack technique

### Stack actuelle
- Backend : Python 3.12 / FastAPI
- Base de données : MongoDB 7 (Docker, volume persistant)
- Infrastructure : Docker

### Stack prévue (sprints futurs)
- Analyse SEO : règles heuristiques + NLP
- IA : embeddings, scoring, génération de recommandations
- Frontend : React / Next.js

---

## Architecture
L’architecture globale du système est décrite dans le document suivant :

- [Architecture du système](docs/architecture.md)

Ce document présente les différentes briques du système et leur rôle dans la pipeline globale d’optimisation SEO.
