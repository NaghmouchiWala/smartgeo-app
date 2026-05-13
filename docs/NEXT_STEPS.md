# Next Steps

This document tracks the current product and engineering follow-ups after the recommendation-quality and crawl-discovery work.

## Current Baseline

Completed enough for the current stage:

- snapshot-quality gate for unreliable, thin, gibberish and error snapshots
- page-type inference that prefers specific JSON-LD types over generic `WebPage`
- utility-page suppression for account/cart/checkout/search/auth-like pages
- recommendation quality gate with visible/publishable flags
- business-context recommendations on the existing `actions` collection
- business outcome grouping in Recommendations
- crawl source-mix stats and sitemap media filtering
- `REAL_CRAWL_FIRST` mode for QA and discovery-focused crawls
- site-wide crawl/access blocker when unreliable snapshots dominate a crawl
- suppression of page-level content actions from a crawl job that triggers a site-wide crawl blocker
- no-GSC mode with qualitative impact only
- `ENGINE_VERSION=3.0` for the current recommendation contract
- template fingerprints and template group keys for grouped recommendation review
- GSC sync worker and measurement worker foundations
- confidence signals with `REVIEW_READY`, `AUTO_DRAFT`, `AUTO_PUBLISH_ELIGIBLE` and `DIAGNOSTIC`

Validated in QA:

- blocked/unreliable crawl profile: TDiscount
- crawlable commerce profile: Books to Scrape
- 40 sampled commerce recommendations verified against live DOM on Books to Scrape

## P0: Product Correctness

These remain highest priority because they protect customers from bad recommendations.

### 1. Keep blocked crawls diagnostic-only

Requirement:

- when `CRAWL_ACCESS_BLOCKER` is created for a crawl job, no other content SEO/GEO action from that job should remain visible or publishable

Status:

- implemented and covered by backend tests

Follow-up:

- add a dashboard explanation that the crawl/access blocker intentionally hides page-level content recommendations until crawl reliability improves

### 2. Verify Site Issues use the same suppression contract

Requirement:

- structural issues from unreliable snapshots should be hidden, marked unauditable, or explained as crawl quality problems

Follow-up:

- QA the Site Issues tab after a blocked crawl
- ensure issue counts do not contradict Recommendations

### 3. Protect publish flows from stale or unsafe actions

Requirement:

- no execution if `quality_gate.visible=false`, `payload_safe=false`, `snapshot_reliable=false`, stale engine version, or blocked re-audit state

Follow-up:

- run publish-safety QA on approved actions, scheduled executions and rollback paths
- verify UI copy does not imply blocked actions are ready to publish

## P1: Business Value

### 1. GSC opportunity engine

Goal:

- turn title/meta recommendations into measured SEO opportunities when GSC exists

Rules:

- require impressions, position, CTR under benchmark, reliable snapshot and reliable page type
- show estimated click uplift only with GSC
- never invent revenue unless conversion rate and AOV exist

Next:

- QA on a project with real GSC data
- add tests for CTR threshold edge cases
- keep URL matching tolerant of trailing slashes, query parameters, canonical normalization and `sc-domain` properties
- treat page-level missing Search Console rows as "No Search Console data for this page yet", not as a disconnected project

### 2. Product schema quality

Goal:

- recommend schema fixes only when visible commerce evidence supports them

Rules:

- never invent price, stock, rating, review, GTIN, SKU or brand
- Product/Offer recommendations must compare JSON-LD with visible/trusted page data

Next:

- build fixtures for product pages with visible price/availability and incomplete Product/Offer JSON-LD
- QA on a crawlable ecommerce site with product pages

### 3. Internal linking opportunities

Goal:

- surface low-inlink business pages without creating hundreds of duplicate URL cards

Rules:

- group by template or cluster where repeated
- require at least one relevant source page

Next:

- improve internal graph extraction quality
- test source-page suggestions for category/product/guide relationships

### 4. Category content gaps

Goal:

- identify important category pages that lack useful buying guidance

Rules:

- avoid generic long SEO copy
- require listing/product evidence and business importance

Next:

- add tests for category pages with low helpful content but strong product/listing evidence
- add dashboard copy that explains "helpful buying guidance" instead of "add SEO content"

## P2: GEO and Platform Maturity

### 1. AI citation readiness

Goal:

- improve informational pages for readability, structure and answer extraction

Rules:

- only article/guide/support/local informational pages
- no product, account, checkout, cart or utility pages
- no guaranteed AI Overview or AI citation language

Next:

- add fixtures for guide/support pages
- keep YMYL pages manual-only

### 2. AI bot access policy

Goal:

- diagnose robots/WAF policy that may block AI search crawlers

Rules:

- manual-only
- distinguish search bots from training bots where possible
- do not auto-edit robots.txt or WAF settings

Next:

- add robots.txt parser signals for OAI-SearchBot, GPTBot, Claude-SearchBot and PerplexityBot
- expose strategy as a project/customer setting before making prescriptive recommendations

### 3. Dashboard recommendation UX

Goal:

- make each recommendation read like a business opportunity, not a raw technical issue

Next:

- improve card layout for evidence, impact, confidence, risk and KPI
- keep template labels human-readable, not raw URL-pattern strings
- avoid mixed-type "approve all" groups unless the UI makes the action types explicit
- show why GSC connection unlocks measured impact
- keep technical action type as secondary detail

### 4. Runtime separation

Goal:

- separate API, crawl worker, scheduler, GSC sync and measurement workers for scale

Next:

- introduce process-specific startup flags
- document worker deployment separately
- add queue-depth and worker-health monitoring
- worker heartbeat status must not remain `unknown` after backend startup; use explicit `running`, `disabled`, `stopped` or `not_started`

## CMS and Execution Follow-Ups

### WordPress Companion

Current:

- FAQ rendering and matching JSON-LD on supported WordPress resources

Next:

- validate on Gutenberg, classic editor and product pages
- decide whether future advanced WordPress actions should move into Companion

### ADD_ALT_TEXT

Current:

- recommendation flow exists
- WordPress/WooCommerce-like execution exists through direct CMS media APIs
- not universal across all CMS providers

Next:

- validate dry-run/apply/rollback on a real WordPress/WooCommerce site
- decide whether Companion should assist media resolution later

### Other GEO actions

Still mostly recommendation-first:

- `ADD_TLDR_SUMMARY`
- `ADD_CITATION_SOURCES`
- `ADD_STATISTICS`
- `ADD_AUTHOR_EXPERTISE`
- `ADD_DEFINITION_LIST`
- `IMPROVE_ENTITY_COVERAGE`

Next:

- decide per action whether it remains manual-only, becomes LLM-enriched draft, or gets CMS execution support

## QA Required Before Broader Demo

Run:

1. TDiscount or another protected site
2. one crawlable ecommerce site
3. one project with real GSC data
4. one WordPress site with Companion installed

Check:

- no publishable actions from unreliable snapshots
- no fake ROI without GSC
- no schema values invented from non-visible data
- no AI guarantee language
- dashboard counts align with latest completed scan
- Publish tab does not overstate executable actions

## Documentation Rule

When product behavior changes, update:

- `README.md`
- `docs/architecture.md`
- `docs/recommendation-engine.md`
- `docs/qa-validation.md`
- relevant deployment or CMS docs

Historical planning files should not be treated as current product truth.
