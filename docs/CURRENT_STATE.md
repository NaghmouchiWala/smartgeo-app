# SmartGEO Current State

Last updated: 2026-05-25

This document is the short handoff state before the VPS/domain production work.

## Product Position

SmartGEO is ready to move from local product hardening toward a controlled first launch. The product should be presented as a conservative SEO/GEO automation platform: it audits, prioritizes, explains, and only executes changes when the publish path is safe.

The first launch should not promise broad autopublish. The safe launch promise is:

- free audit and dashboard access;
- clear SEO/GEO recommendations;
- WordPress/Companion setup for supported sites;
- controlled review and preview flow for supported meta description changes;
- manual-only handling for complex recommendations;
- contact-sales flow for paid plans and larger usage.

## Current Recommendation Model

Recommendations are now classified by execution readiness rather than shown as a flat list.

Main queues:

- `Needs review`: recommendations that can be reviewed by the user before entering final publish preview.
- `Ready for Publish`: approved recommendations that have passed final CMS preview and safety checks.
- `WordPress setup`: recommendations blocked by missing CMS mapping, media target, plugin support, or write target.
- `Manual tasks`: useful recommendations that are not part of automated Publish yet.
- `Safety hold`: recommendations blocked by weak draft quality, unsafe claims, stale evidence, entity conflicts, or missing facts.

Important rule: user approval is not the same as publishing. Approval only moves a safe recommendation toward the final preview flow.

## Publish Safety State

Apply/Publish V0 is deliberately narrow.

Allowed for controlled testing:

- `UPDATE_META_DESCRIPTION` through WordPress Companion when the write policy is safe.
- Dry-run and final preview before any CMS write.
- Rollback on supported meta description publishes.

Not allowed yet:

- Product Schema publish.
- Alt text publish at scale.
- Meta title publish at scale.
- Autopublish for broad batches.
- Any publish path without CMS mapping, safe write policy, payload safety, and rollback support.

Product Schema remains review-only. It can expose previews and field coverage, but it must not become `schema_write_ready` or publishable until a dedicated schema write-path design exists.

## Meta Description Generation State

Meta description generation was hardened through V2/V3a/V3b:

- gated by Apply V0;
- bounded LLM calls;
- no provider fallback mixed into default dry-runs;
- deterministic/extractive candidates are considered before LLM rewrite;
- best candidate is selected by quality score, not by source order;
- weak or repetitive drafts stay in `Safety hold`;
- sensitive personal-care and health-like contexts are blocked until a stricter vertical policy exists.

The latest controlled refresh changed a small number of DB drafts only. It did not write to WordPress.

Current operational stance:

- manually review any `Needs review` meta before approval;
- publish only 1 to 3 carefully selected metas during launch QA;
- verify public HTML after publish;
- keep rollback ready.

## Companion State

The WordPress Companion is active for the current test site and supports the safe meta description target through Yoast SEO.

Current safe scope:

- read current SEO meta value;
- preview update payload;
- write meta description only after explicit publish;
- store rollback value;
- rollback supported changes.

Out of scope for Companion V0:

- Product Schema writing;
- broad content edits;
- internal linking automation;
- unsupported SEO plugins;
- blind writes without current-value verification.

## Auth, Contact, Pricing

Auth has been expanded for production readiness:

- email verification can be enforced in production;
- local development can keep enforcement disabled for testing;
- password reset flow exists;
- Google OAuth still requires the real production domain before final setup.

Contact and sales flows:

- contact form sends real email through the configured mailbox;
- pricing CTAs route to contact sales until payments are implemented;
- current commercial framing uses Free, Starter, Growth, Pro, and Agency.

Pricing/payment remains contact-led for launch. Do not present self-serve billing until payment infrastructure and subscription limits are finalized.

## Known Caveats Before Launch

- The worktree currently contains many related product changes that should be reviewed and committed in logical batches.
- Frontend tests pass but still print existing React `act(...)` warnings in some dashboard tests.
- Full autopublish should remain disabled.
- Search Console measurement is separate from publishability; missing GSC data must not block safe publishing, but it does block measured impact claims.
- OpenAI/Azure improves rewrite quality, but it does not replace fact gates.
- Tdiscount is a QA site, not a product-specific rule source. Any generation rule must remain generic across French and English ecommerce sites.
- Sentry backend and frontend observability are configured through environment variables. Keep PII disabled for launch, keep normal session replay off, and enable debug/error routes only during private verification.

## Recommended Launch Sequence

1. Freeze and commit current product slices in logical commits.
2. Prepare VPS deployment with HTTPS, reverse proxy, env vars, logs, and backups.
3. Configure production auth, email verification, password reset, CORS, and Google OAuth redirect URLs.
4. Configure Sentry DSNs and verify one backend plus one frontend test error on a private deployment.
5. Deploy backend and frontend.
6. Smoke test signup, verification, login, password reset, contact sales, audit creation, dashboard, and recommendations.
7. Install and connect Companion on one controlled WordPress/WooCommerce site.
8. Test one meta description publish and rollback.
9. Keep broader publish and LLM generation behind manual review.
