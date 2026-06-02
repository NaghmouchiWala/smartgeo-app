# Next Steps

## Current Launch Focus - 2026-05-25

The next phase is production launch readiness, not further Tdiscount-specific tuning.

Immediate focus:

- cleanly commit the current product slices;
- prepare VPS/domain deployment;
- configure production authentication, email, CORS, secrets and logs;
- smoke test the full public journey;
- keep Publish narrow and controlled.

Current product state is summarized in `docs/CURRENT_STATE.md`.

Launch constraints:

- keep broad autopublish disabled;
- keep Product Schema review-only;
- keep meta description publish limited to manually approved, previewed WordPress Companion changes;
- keep paid plans contact-led until subscription billing and limits are finalized.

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
- Bloc A foundation validated on 2026-05-15:
  - full backend suite: 561 passed
  - frontend test suite: 64 passed
  - TypeScript check passed
  - `git diff --check` passed
  - Tdiscount GSC QA synced with real Search Console data
  - recommendations distinguish project-level Search Console connection from page-level no-data states
  - observability worker heartbeats report explicit statuses instead of unknown after backend startup

Validated in QA:

- blocked/unreliable crawl profile: TDiscount
- crawlable commerce profile: Books to Scrape
- 40 sampled commerce recommendations verified against live DOM on Books to Scrape
- 500-URL crawl QA profiles:
  - Tdiscount: GSC-connected commerce crawl with mixed pages with/without Search Console metrics
  - Electro MBH: commerce crawl without GSC, expected to explain qualitative-only impact
  - Zoom: crawlable commerce site with malformed/404 URLs handled as crawl quality issues

## Bloc A Closure: SaaS-Ready Foundation

Status: validated.

Bloc A is considered complete for the current stage because the product now has a clean, auditable recommendation foundation:

- recommendations use human-facing labels and business context rather than raw template keys
- grouped/list/outcome recommendation views have bulk confirmation and safer copy
- Site Issues avoids duplicate issue visuals and avoids technical terms such as raw, suppressed and unknown in user-facing cards
- golden dataset V0, fact bank V0, auditable V2 backfill, E2E pipeline, observability funnel and demo readiness report exist
- Tdiscount GSC QA is connected and synced; page-level missing GSC data is explained as no Search Console data for this page yet
- critical gates are covered by tests: quality gate, write policy, manual-only handling, stale action handling, audit trail, measurement job creation and backfill idempotence

Remaining non-blockers:

- React test warnings about missing `act(...)` wrappers remain in a few frontend tests, but the test suite passes
- measurement-ready recommendations remain zero until actions are approved/applied and post-apply checks exist for the project
- real CMS write-path QA is still required before any autopublish or broad execution demo

## Bloc B: Render Coverage and Exploitable Crawl Coverage

Status: partially started, not yet validated as a complete phase.

Already implemented:

- priority-aware browser rendering for thin HTML pages
- high priority for homepage, product pages and category pages
- low priority for query/tag/search-like URLs
- render queue timeout by priority
- explicit render outcomes:
  - `JS_RENDER_REQUIRED`
  - `JS_RENDER_BUDGET_EXHAUSTED`
- crawl stats for render attempted, succeeded, required, budget exhausted and priority buckets
- observability summary for render coverage and capacity-busy states
- render coverage report endpoint: `/projects/{project_id}/observability/render-coverage`
- per-URL render metadata for new crawls: backend used, render attempted, priority, timeout and skip reason
- render reports now separate pages not loaded for non-render reasons, such as HTTP errors or crawl rules, so priority totals reconcile cleanly
- render reports now expose outcomes by page type, so product/category/support/utility render coverage can be QAed separately from generic priority buckets
- Crawl Job Details now uses the render coverage report to distinguish current browser-capacity blockers from capacity waits recovered by retry
- Site Scan now shows latest crawl render recovery in the main crawl quality panel, including JavaScript pages loaded and recovered pages by type
- Site Scan now compares the latest completed crawl with the previous completed crawl, with a clear verdict when coverage improved, stayed stable or needs attention
- crawl comparison copy marks runs as directional when crawl size changed, so larger 1000-URL QA runs are not presented as directly comparable to 500-URL runs
- tests for render priority and render stats

Latest Bloc B QA evidence:

- Tdiscount run `6a07126f7860d11039069e66` on 2026-05-15 was launched with `max_urls_total=500`, but the site scope only produced 150 discovered URLs for that run
- render coverage report was complete for that crawl: 130 browser renders attempted, 130 succeeded, 0 still needing render, 0 capacity-busy pages
- high-priority coverage: 120 pages recovered by browser rendering, 3 loaded without browser rendering, 13 not loaded for non-render reasons
- normal-priority coverage: 10 pages recovered by browser rendering, 1 loaded without browser rendering, 2 not loaded for non-render reasons
- low-priority coverage: 1 page not loaded for a non-render reason
- report acceptance was `ready`, with GSC synced and 22 recommendations carrying Search Console metrics
- Electro MBH run `6a0719056ce2c2e2f0402c23` on 2026-05-15 was launched with `max_urls_total=500`, but the site scope produced 443 discovered URLs for that run
- Electro MBH render coverage: 444 browser render attempts including retries, 441 succeeded, 3 still needing render, 0 capacity-busy pages
- Electro MBH high-priority coverage: 225 pages recovered by browser rendering, 0 still needing render, 0 capacity-busy pages, 0 unreliable after browser rendering
- Electro MBH report acceptance was `ready`; the project had 403 visible recommendations and 403 publishable draft recommendations, with Search Console marked pending because the project is not connected to GSC
- Zoom run `6a071c782928b6098d69be91` on 2026-05-15 was launched with `max_urls_total=500`, but the site scope produced 341 discovered URLs for that run
- Zoom did not require browser rendering: 337 pages loaded without Playwright, 4 pages failed for non-render crawl reasons, and report acceptance was `ready`
- Zoom is useful as a crawl/error-control profile, but not as a heavy render-coverage profile
- Tdiscount large run `6a071f352928b6098d69c3d6` on 2026-05-15 was launched with `max_urls_total=1000` and produced 900 discovered URLs
- Tdiscount large render coverage: 742 browser render attempts including retries, 741 succeeded, 0 still needing render, 1 capacity-busy attempt recovered by retry, and report acceptance was `ready`
- Tdiscount large high-priority coverage: 677 pages recovered by browser rendering, 15 loaded without browser rendering, 142 not loaded for non-render reasons, 0 final capacity-busy pages, 0 unreliable after browser rendering
- Tdiscount large page-type coverage: 517 product pages, 103 category pages, 21 landing pages, 15 article pages, 83 utility pages and 2 support pages recovered by browser rendering; 0 page-type buckets had final capacity blockers or unreliable rendered snapshots
- Tdiscount large demo readiness: GSC synced, 1116 visible recommendations, 184 publishable draft recommendations, 90 recommendations with Search Console metrics

Bloc B render coverage v1 is now complete enough for product QA because it covers both backend observability and the main user-facing Site Scan loop:

- Crawl Job Details exposes per-job render coverage, retries and recovered capacity waits
- Site Scan exposes latest render recovery by page type
- Site Scan compares the latest completed crawl with the previous completed crawl
- comparison verdicts explain whether JavaScript page coverage improved, remained stable or needs attention
- the Tdiscount 1000-URL run demonstrates that 741 JavaScript pages loaded, 0 pages remained waiting and 517 product pages were recovered by browser rendering

Remaining Bloc B follow-ups:

- wire the render comparison verdict into Demo Readiness so project-level QA can say whether render coverage is ready
- add a compact list of top non-render crawl failure reasons for pages that still fail after render coverage succeeds
- run one additional 500+ URL JS-heavy ecommerce crawl after a future render tuning change to verify the comparison catches regressions

Bloc B acceptance criteria:

- run at least one 500-URL crawl on a JS-heavy or thin-HTML ecommerce site
- show render coverage counts by priority: high, normal and low
- show how many high-priority pages were recovered by Playwright
- show how many high-priority pages still need rendering or hit capacity limits
- ensure capacity-busy pages are retriable or clearly explained, not treated as bad content evidence
- ensure unreliable rendered snapshots remain blocked by quality gates
- keep robots, SSRF, scope and WAF safety unchanged
- verify Recommendations, Pages, Site Issues and Demo Readiness use user-friendly render explanations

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
- SEO-only meta description reads/writes for supported Yoast and Rank Math resources
- WooCommerce product meta descriptions use Companion as the safe write target; SmartGEO must not write them into visible product descriptions
- WooCommerce category meta descriptions require Yoast SEO plus Companion `0.3.2+`; older Companion versions can store taxonomy SEO fields but are not accepted for Apply V0 because public category rendering was not verified. Rank Math category publishing remains review-only until its public rendering path is tested.

Next:

- install and re-check Companion `0.3.2+` on Tdiscount, verify one controlled category meta description appears in public HTML, then rerun Apply V0 readiness for `UPDATE_META_DESCRIPTION`
- keep Product Schema, alt text media resolution, internal linking and broader GEO actions on their own review/write-path tracks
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
- `docs/internal/qa-validation.md`
- relevant deployment or CMS docs

Historical planning files should not be treated as current product truth.
