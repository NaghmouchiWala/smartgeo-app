# SmartGEO Current State

Last updated: 2026-06-02

This document is the short operational state for the current private production
launch. It should stay concise; detailed implementation notes belong in the
architecture, deployment and recommendation-engine docs.

## Product Position

SmartGEO is in controlled early production on `geo4seo.com`.

The product promise for launch is deliberately narrow:

- audit and explain SEO/GEO issues;
- prioritize recommendations by evidence, risk and business value;
- keep weak or unsafe recommendations out of review queues;
- support controlled WordPress meta-description publishing where the Companion
  and write policy prove the path is safe;
- keep complex actions manual until their write paths are designed, tested and
  reversible.

SmartGEO should not be presented as a broad autopublish tool. The right
positioning is controlled SEO/GEO operations with automation added gradually.

## Production Runtime

Current public deployment:

- `geo4seo.com`: Next.js frontend behind Caddy.
- `api.geo4seo.com`: FastAPI backend behind Caddy.
- VPS: Docker Compose under `/opt/smartgeo`.
- Caddy is the only public HTTP entrypoint on ports 80 and 443.
- Redis runs as an internal container.
- MongoDB stays external on Mongo Atlas.
- Azure/OpenAI, Google APIs, SMTP and Sentry are external managed services.

The backend, crawl worker, scheduler, GSC sync worker and measurement worker
still run inside the same backend process. This is acceptable for controlled
launch and should be split when crawl volume or sync volume increases.

## Observability

Sentry is configured for both backend and frontend:

- backend errors, logs and performance through the FastAPI SDK;
- frontend browser errors, tracing and replay-on-error through the Next.js SDK;
- production releases are set from the deployed Git commit;
- source map upload is intentionally gated by `SENTRY_UPLOAD_SOURCE_MAPS`.

Recent production debugging confirmed the value of Sentry:

- a dashboard crash caused by an unsafe `.toFixed()` call was detected in the
  frontend project and fixed;
- backend logs exposed slow recommendation and overview queries without a server
  overload.

Docker health checks are active for frontend, backend and Redis. Public health
checks are:

- `https://geo4seo.com/api/health`
- `https://api.geo4seo.com/health`

## Recommendation Model

Recommendations are classified by execution readiness rather than shown as a
flat list.

Main queues:

- `Needs review`: recommendations safe enough for human review.
- `Ready for Publish`: approved recommendations that pass final preview and
  publish safety.
- `WordPress setup`: blocked by CMS mapping, plugin support or write target.
- `Manual tasks`: useful but not currently automated.
- `Safety hold`: blocked by weak drafts, unsafe claims, stale evidence, entity
  conflicts, repetitive templates or missing facts.

User approval is not publishing. Approval only allows a recommendation to enter
the final preview and safety-check flow.

## Publish Safety

Apply/Publish V0 remains intentionally narrow.

Allowed for controlled QA:

- `UPDATE_META_DESCRIPTION` through WordPress Companion when the write policy is
  safe;
- dry-run and final preview before any CMS write;
- rollback on supported meta-description publishes.

Still out of scope:

- Product Schema publishing;
- broad meta-title publishing;
- broad alt-text publishing;
- autopublish for batches;
- writes without CMS mapping, current-value verification and rollback support.

Product Schema can be shown as a useful recommendation, but it must remain
manual/review-only until a dedicated schema write path exists.

## Meta Description Generation

Meta-description generation is hardened but conservative:

- Apply V0 remains the final safety gate;
- deterministic and extractive candidates are considered before LLM rewrites;
- LLM calls are bounded and diagnostic;
- weak, generic or repetitive drafts stay in `Safety hold`;
- sensitive contexts stay blocked until a stricter vertical policy exists.

OpenAI/Azure can improve writing quality, but it does not replace fact gates.
Tdiscount remains a QA site, not a rule source. Generation rules must remain
generic across French and English ecommerce sites.

## Companion State

The WordPress Companion is the safe WordPress-side support layer for current
publish testing.

Current safe scope:

- read current SEO meta values;
- preview update payloads;
- write meta descriptions only after explicit publish;
- store rollback values;
- rollback supported changes.

Out of scope for Companion V0:

- Product Schema writing;
- broad content edits;
- unsupported SEO plugins;
- blind writes without current-value verification.

## Auth, Contact And Pricing

Production auth supports:

- signup and login;
- email verification when enforcement is enabled;
- password reset;
- Google OAuth with production-domain configuration.

Contact and sales flows send real email through configured SMTP. Pricing is
currently contact-led: Free, Starter, Growth, Pro and Agency can be marketed,
but self-serve payments and subscription limits are not live yet.

## Known Caveats

- Frontend auth still uses localStorage tokens. Move to hardened sessions before
  a broad public launch.
- API, crawl worker and sync loops still share one backend process.
- Dashboard performance has improved, especially grouped Recommendations, but
  project overview stats can still take several seconds on large projects.
- Some frontend tests still print existing React `act(...)` warnings while
  passing.
- Missing Search Console rows should block measured impact claims, not safe
  publishability.
- Autopublish must remain disabled for launch.

## Current Launch Priorities

1. Keep production stable and observable.
2. Smoke test the full user journey: signup, verification, login, project
   creation, crawl, dashboard, recommendations, contact sales and password
   reset.
3. Monitor Sentry and Docker logs during real user sessions.
4. Improve dashboard overview performance without weakening recommendation
   gates.
5. Publish only a small number of manually reviewed meta descriptions and verify
   public HTML plus rollback.
6. Prepare basic legal/support pages before wider onboarding.
