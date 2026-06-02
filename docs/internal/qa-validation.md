# QA Validation

This document defines the validation protocol for recommendation quality, crawl behavior and dashboard truthfulness.

## Goals

The QA process should answer three questions:

1. Is the crawler collecting reliable page evidence?
2. Are unsafe or low-confidence recommendations suppressed?
3. Do visible recommendations have business value and a clear action path?

The objective is not to maximize recommendation count. The objective is to maximize recommendation quality.

## Required Local Setup

Run locally with:

- backend on `http://127.0.0.1:8000`
- frontend on `http://localhost:3000`
- MongoDB and Redis running through Docker Compose or equivalent local services
- `AUTH_ENFORCE_EMAIL_VERIFICATION=0` for QA accounts

Useful health check:

```text
GET /health
```

Expected:

- `status=ok`
- `mongo=ok`
- `redis=ok` or a known degraded state

## QA Account

Use a fresh account for each full QA run. Keep both test projects in the same account so project switching is covered.

Suggested format:

```text
qa.smartgeo.<date-or-run-id>@example.com
```

## Test Sites

Use at least two site profiles:

### Blocked or unreliable site

Purpose:

- validate crawl/access diagnostics
- validate suppression of unsafe content recommendations
- validate source-mix and unreliable snapshot statistics

Example used during current QA:

- `https://tdiscount.tn/`

Expected result:

- site-level `CRAWL_ACCESS_BLOCKER`
- no publishable SEO/GEO content actions from unreliable snapshots
- clear evidence: unreliable snapshots, error snapshots, sitemap noise and sample URLs

### Crawlable commerce site

Purpose:

- validate normal recommendations when crawl evidence is reliable
- validate no-GSC mode
- validate business outcome grouping

Example used during current QA:

- `https://books.toscrape.com/`

Expected result:

- reliable snapshots
- commerce recommendations where evidence supports them
- qualitative impact only when GSC is absent

## Crawl Protocol

Default QA crawl:

```json
{
  "strategy": "HYBRID",
  "discovery_mode": "REAL_CRAWL_FIRST",
  "max_urls_total": 300,
  "max_depth": 3,
  "concurrency": 3,
  "allow_subdomains": false,
  "respect_robots": true,
  "sitemap_only": false,
  "crawl_discovery_budget_ratio": 0.3,
  "params_policy": {
    "allow_params": ["page", "p", "paged"],
    "pagination_max": 10
  }
}
```

Use lower concurrency for protected or sensitive hosts.

## Crawl Metrics to Record

For each run, capture:

- status
- queued total
- fetched OK
- audits done
- actions created
- actions surfaced
- suppressed action count
- suppressed reasons
- sitemap discovered
- crawl discovered
- sitemap queued
- crawl queued
- sitemap audited
- crawl audited
- sitemap noise rejected
- unreliable snapshots
- error snapshots

Key interpretation:

- high unreliable/error snapshots should produce crawl/access diagnostics, not content recommendations
- high sitemap noise means the sitemap should be cleaned or filtered before budget is consumed
- zero GSC means no numeric click uplift should appear

## Recommendation Audit Protocol

For each site:

1. Open Recommendations in grouped mode.
2. Use `scan_scope=latest_completed`.
3. Group by business outcome.
4. Sample at least 40 visible recommendations if available.
5. If fewer than 40 are visible, audit all visible recommendations and inspect suppression counters.
6. Validate each sampled recommendation against API evidence and live DOM where possible.

Record for each sample:

- URL or group target
- business outcome
- raw action type
- page type and source
- snapshot quality
- evidence fields
- proposed payload
- automation level
- risk level
- no-GSC state
- verdict

Verdict scale:

- `A`: high-value, proven, safe and actionable
- `B`: correct and safe, but value or copy can improve
- `C`: technically correct but weak business value
- `D`: weak, generic or not sufficiently proven
- `F`: false, dangerous or non-actionable

Success target:

- at least 70 percent A/B on crawlable sites
- less than 10 percent D/F
- zero dangerous publishable actions
- zero numeric ROI without GSC
- zero schema values invented from non-visible data
- zero SEO/GEO content action from unreliable snapshots

## Recent QA Baseline

### TDiscount

Run profile:

- `REAL_CRAWL_FIRST`
- 300 URL budget
- low concurrency

Result:

- 300 URLs queued
- 297 audits
- 296 unreliable snapshots
- 290 error snapshots
- high sitemap media/noise rejection

Expected final dashboard behavior:

- one crawl/indexing diagnostic
- no visible page-level SEO/GEO content recommendation from that job

This validated the site-wide blocker behavior.

### Books to Scrape

Run profile:

- `REAL_CRAWL_FIRST`
- 300 URL budget

Result:

- 85 URLs discovered and fetched
- 85 audits
- 0 unreliable snapshots
- 0 error snapshots
- 53 visible recommendations

Sample audit:

- 40 recommendations checked against live DOM
- 40/40 classified as `B`
- all sampled items were true missing meta descriptions
- no numeric click uplift was shown without GSC
- automation stayed `needs_review`

## Dashboard Checks

For each QA run, inspect:

- Summary: scores and top opportunities are not misleading
- Recommendations: grouping, counts, labels, evidence, automation and risk
- Performance: no fake GSC data when not connected
- AI Visibility: readiness language stays conservative
- Site Issues: structural issues from unreliable snapshots are suppressed or marked unauditable
- Pages: page type and feature values match crawl evidence
- Site Scan: source mix and suppression stats are visible
- Connections: disconnected states are clear
- Publish: manual-only and blocked states do not show publish CTAs

## Known Non-Blocking Test Noise

Frontend component tests may emit React `act(...)` warnings around async Select interactions. These warnings should still be cleaned up later, but they are not equivalent to failing assertions when Vitest reports passing tests.

ESLint currently reports an existing warning in `verify-email-page-content.tsx` about a missing `submitCode` dependency. It is outside the recommendation QA scope.
