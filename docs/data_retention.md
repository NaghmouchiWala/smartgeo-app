# Data Retention and Storage

This document describes how SmartGEO stores crawl, audit, recommendation and execution data today, and what should be reviewed as crawl volume grows.

## Main Storage Pattern

SmartGEO uses MongoDB with a `latest + history` pattern.

Latest collections support fast dashboard reads. History collections preserve snapshots for auditability and regression analysis.

Examples:

- `page_features` + `page_features_history`
- `page_audits` + `page_audits_history`
- `gsc_metrics_latest` + `gsc_metrics_history`
- `geo_signals_latest` + `geo_signals_history`
- `nlp_signals_latest` + `nlp_signals_history`
- `measurement_jobs` for post-publish checkpoints and verdicts
- `confidence_signals` for project/template/action/CMS automation signals

## HTML Storage

Current behavior:

- raw HTML is stored on the latest page record where needed
- feature and audit history do not store full HTML
- list endpoints exclude heavy HTML fields
- content size is bounded by crawler settings

Why:

- dashboard list views stay lightweight
- history remains useful without becoming a full HTML archive
- crawl volume can grow without multiplying raw HTML storage across every historical snapshot

## Crawl Jobs

Important collections:

- `crawl_jobs`
- `crawl_job_urls`

Stored information includes:

- job configuration
- queue state
- source mix
- fetch/audit progress
- URL errors and skips
- sitemap/crawl discovery source
- unreliable and error snapshot counts
- recommendation suppression counters

These records are useful for debugging and should not be deleted too aggressively during early QA.

## Actions and Recommendations

Important collection:

- `actions`

Actions store:

- raw action type
- payload
- status
- source job/audit references
- quality gate
- write policy
- priority score
- business context
- business fingerprint
- business value score
- automation level
- risk level
- template fingerprint and template group key
- dynamic confidence level/reason when available

Suppressed actions may remain stored for debugging, but client-facing APIs hide them by default.

Retention note:

- stale or superseded actions are useful for debugging engine changes
- old low-value actions should not remain publishable after `ENGINE_VERSION` changes

## Measurement and Confidence Data

`measurement_jobs` stores post-publish checks tied to applied actions. It should be retained long enough to explain why confidence moved up or down and to support customer-facing before/after analysis.

`confidence_signals` stores aggregate counters by project, CMS type, action type and template fingerprint. This data is small but product-critical: it is the memory that lets SmartGEO graduate from review to draft or auto-publish eligibility without bypassing safety gates.

## GSC Data

GSC history is stored by page/date to avoid duplicate records on repeated sync.

Retention guidance:

- keep enough history to compare before/after recommendation impact
- keep at least 90 days for useful SEO trend context
- longer retention can be valuable for seasonality if storage cost is acceptable

## Execution History

Important collection:

- `action_executions`

Execution history should be retained longer than ordinary crawl debug data because it supports:

- rollback
- audit trail
- customer support
- post-publish validation
- compliance review for CMS writes

Do not apply short TTLs to execution history without a deliberate product decision.

## Recommended Retention Policy

Early production:

- keep latest collections indefinitely
- keep crawl job URL/debug history for 30-90 days
- keep feature/audit history for 90 days
- keep GSC history for at least 90 days
- keep execution history indefinitely or until an explicit customer data-retention policy exists
- keep measurement jobs at least as long as action execution history needed for customer support
- keep confidence signals while the project exists, unless a customer reset/delete policy explicitly clears them

Scale profile:

- cap feature/audit history per page
- add TTL indexes to crawl debug collections
- archive large crawl artifacts externally if needed
- move raw HTML archives to object storage if full historical HTML becomes necessary

## Future Storage Options

If crawl volume grows significantly:

1. Store raw HTML in object storage and keep only URL, hash, metadata and pointer in MongoDB.
2. Add TTL indexes for crawl debug data.
3. Cap history snapshots per page.
4. Aggregate old dashboard metrics into lower-resolution monthly summaries.
5. Separate customer-facing history from internal debug traces.

## Privacy and Secrets

Do not store plaintext third-party credentials.

Use:

- token encryption for CMS and OAuth tokens
- platform secret managers for deployment secrets
- explicit cleanup paths for user/project deletion later

Files to review:

- `backend/app/services/token_encryption.py`
- `backend/app/services/indexes.py`
- `backend/app/services/actions.py`
- `backend/app/services/crawl_queue.py`
