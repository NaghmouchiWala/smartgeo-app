# Next Steps

Last updated: 2026-06-02

This file tracks current product and engineering priorities. Historical planning
notes are archived under `docs/internal/`.

## Current Focus

The priority is a controlled first launch of `geo4seo.com`, not broader
automation.

Keep the launch posture simple:

- production stable and observable;
- recommendations truthful and safety-gated;
- publish narrow and manually reviewed;
- payments contact-led;
- customer-facing claims realistic.

## P0: Production Stability

- Monitor Sentry during real sessions and fix new frontend/backend crashes.
- Keep Docker health checks and public health endpoints green.
- Reduce expensive dashboard endpoints on large projects.
- Keep Redis, Mongo Atlas and Caddy logs readable and bounded.
- Document and test rollback after each production deploy.

Recent status:

- grouped Recommendation previews are optimized for large projects;
- a dashboard crash from an unsafe score formatter was fixed;
- `stats/overview` can still take several seconds on large projects and remains
  the next dashboard performance target.

## P0: Launch Safety

- Keep broad autopublish disabled.
- Keep Product Schema, alt text and broad content actions manual-only.
- Allow only supported `UPDATE_META_DESCRIPTION` flows through final preview.
- Publish only a small manually reviewed sample during launch QA.
- Verify public HTML after publish and rollback.

## P0: User Journey QA

Run the full private launch journey:

1. sign up with a fresh account;
2. verify email;
3. log in and create a project;
4. run a limited crawl;
5. open Summary, Recommendations, Site Scan, Pages and Connections;
6. submit contact sales and request demo;
7. test forgot password;
8. connect GSC when the production Google OAuth config is ready;
9. connect one WordPress site with Companion;
10. publish and rollback one safe meta description.

## P1: Recommendation Quality

- Keep `Needs review` limited to drafts that pass safety gates.
- Improve meta-description generation through better verified source facts, not
  relaxed gates.
- Keep Tdiscount as a QA site only; no Tdiscount-specific business rules.
- Add more QA sites in French and English ecommerce.
- Continue exposing why a recommendation is in `Safety hold`, `Manual tasks` or
  `WordPress setup`.

## P1: Dashboard Performance

- Optimize `stats/overview` for large projects.
- Avoid recomputing dynamic recommendation scores for summary cards when stored
  scores are sufficient.
- Keep heavy details lazy-loaded in drawers.
- Measure frontend rendering time when groups contain many cards.

## P1: Operational Readiness

- Confirm uptime monitors for frontend and backend health URLs.
- Confirm Mongo Atlas backup retention and restore procedure.
- Add budget alerts for Azure/OpenAI and Mongo Atlas.
- Keep source-map upload gated by GitHub environment secrets.
- Keep production env files on the VPS, not in GitHub.

## P2: Product Readiness

- Add basic privacy policy, terms and support/contact copy before broader access.
- Finalize Free, Starter, Growth, Pro and Agency packaging.
- Keep paid plan CTAs contact-led until billing and limits are implemented.
- Add a simple feedback path for wrong or unhelpful recommendations.

## P2: Scale Preparation

- Split API, crawl worker, scheduler, GSC sync and measurement worker when real
  load justifies it.
- Add queue-depth and worker-heartbeat monitoring.
- Define customer-tier crawl and LLM budgets.
- Expand CMS write support only after provider/action/resource capability is
  proven and rollback is available.
