# Recommendation Engine

This document describes the current recommendation quality contract.

## Product Principle

SmartGEO should not optimize for recommendation volume. It should optimize for recommendation density: fewer recommendations, better evidence, clearer business value and lower SEO/GEO risk.

A visible recommendation should be:

- based on a reliable snapshot or a clear crawl/access diagnostic
- tied to a reliable page type
- supported by crawl, GSC, schema, source-mix or dashboard evidence
- explicit about impact and confidence
- explicit about risk and automation level
- actionable without inventing data
- measurable after implementation

## Pipeline

```text
crawl/fetch
-> feature extraction
-> snapshot_quality
-> page_type_inference
-> audit issues
-> action candidates
-> recommendation_gate
-> business_context enrichment
-> template fingerprint and group key
-> dynamic confidence enrichment
-> write_policy
-> prioritization and dashboard grouping
```

## Snapshot Quality

Relevant file:

- `backend/app/services/snapshot_quality.py`

Snapshot quality blocks false recommendations before they reach the dashboard.

Signals:

- missing core SEO signals
- render-required pages where JS fallback did not resolve
- thin HTML
- binary/gibberish text
- CDN/WAF/captcha/access-denied/error pages
- server error pages such as 500, 502, 503 and 504
- `html_sha256` for snapshot identity

If `snapshot_reliable=false`, the page cannot produce publishable structural SEO/GEO actions. At most, it can contribute to a site-level crawl/access diagnostic.

## Recommendation Gate

Relevant file:

- `backend/app/services/recommendation_gate.py`

The gate attaches:

- `quality_gate.visible`
- `quality_gate.suppression_reason`
- `quality_gate.snapshot_reliable`
- `quality_gate.page_type_reliable`
- `quality_gate.payload_safe`
- `quality_gate.publish_eligible`
- `quality_gate.llm_validated`

Suppressed actions remain useful for debug and metrics, but they are hidden from prioritized client-facing lists.

Common suppression reasons:

- `unreliable_snapshot`
- `unreliable_page_type`
- `utility_page`
- `unsafe_payload`
- `existing_structured_data`
- `destructive_title_change`
- `sitewide_unreliable_crawl`

## Business Context

Relevant file:

- `backend/app/services/business_context.py`

V1 enriches the existing `actions` collection. It does not create a separate recommendation collection.

Each action can include:

- `business_context.version`
- `business_context.channel`
- `business_context.outcome`
- `business_context.category`
- `business_context.grouping_scope`
- `business_context.business_fingerprint`
- `business_context.title`
- `business_context.user_problem`
- `business_context.business_reason`
- `business_context.evidence`
- `business_context.impact`
- `business_context.action_plan`
- `business_context.safety`
- `business_context.baseline`
- `business_context.follow_up`
- `business_context.no_gsc_mode`

Additional top-level fields:

- `business_fingerprint`
- `business_value_score`
- `automation_level`
- `risk_level`
- `template_fingerprint`
- `template_group_key`
- `confidence_level`
- `confidence_reason`

## Template Intelligence

Relevant file:

- `backend/app/services/template_detection.py`

Template grouping is used to reduce repeated URL-level noise. It does not replace the underlying `actions` records. The product should expose one grouped opportunity when repeated pages share the same action type, page type and template pattern, while still allowing inspection of individual examples.

The backend stores:

- `template_fingerprint`: stable page/template pattern such as a product or category URL family
- `template_group_key`: template plus outcome/action grouping metadata

Grouped approval remains subject to the same reviewability, manual-only, stale-action and quality-gate filters as individual approval.

## Confidence and Measurement

Relevant files:

- `backend/app/services/confidence_engine.py`
- `backend/app/services/measurement_worker.py`

Confidence is learned by project, CMS type, action type and template fingerprint. Approvals are weak positive signals. Rejections and measured regressions are stronger negative signals. Post-publish measurement verdicts are the strongest signal.

Current confidence levels:

- `REVIEW_READY`
- `AUTO_DRAFT`
- `AUTO_PUBLISH_ELIGIBLE`
- `DIAGNOSTIC`

`AUTO_PUBLISH_ELIGIBLE` is not a permission to bypass execution safety. It only means the action/template has enough historical proof to be considered by project autopilot settings. Write policy, stale checks, payload safety, quality gates, CMS mapping, rollback support and project autopilot config still decide whether anything can execute.

## Business Outcomes

Dashboard grouping uses business outcomes rather than raw technical action types.

Current outcomes:

- `crawl_indexing`: unblock crawl, indexing or audit reliability
- `seo_clicks`: improve snippets and measured search performance
- `product_category_growth`: improve commerce pages and buying journeys
- `structured_data_quality`: fix schema quality where visible evidence supports it
- `internal_linking`: improve discovery and authority flow
- `ai_citation_readiness`: improve readability and citation readiness for informational pages
- `template_impact`: grouped or fallback template-level issues

Raw action types such as `UPDATE_META_DESCRIPTION` remain visible as secondary technical detail, not the main product message.

## Eligibility Matrix

### Crawl Access Blocker

Action:

- `CRAWL_ACCESS_BLOCKER`

Create when:

- unreliable snapshots are high at job level
- error snapshots are high at job level
- sitemap/media noise consumes a material part of discovery
- WAF, CDN, captcha or access-denied patterns prevent reliable auditing

Scope:

- site

Automation:

- `manual_only`

Notes:

- This is the only client-facing recommendation allowed when the latest crawl is globally unreliable.
- When this action is created, page-level content actions from the same crawl job are suppressed with `sitewide_unreliable_crawl`.

### CTR Opportunity

Create when:

- GSC is connected
- impressions are high enough
- average position is in an exploitable range
- CTR is below benchmark for the position
- snapshot and page type are reliable
- title or meta is actually weak, generic, duplicated, missing or query-misaligned

Automation:

- usually `needs_review`
- `auto_publish_safe` only for narrow, empty/boilerplate cases where protected tokens are preserved and CMS preview is safe

No GSC:

- no numeric click uplift
- no revenue estimate
- use qualitative impact only

### Product Schema Quality

Create when:

- page type is product
- snapshot is reliable
- product name and at least one visible commerce signal exists
- Product/Offer JSON-LD is missing, incomplete or contradicts visible content

Never invent:

- price
- availability
- rating
- reviews
- GTIN
- SKU
- brand

Automation:

- `needs_review` when values are visible and clear
- `manual_only` when values are ambiguous

### Internal Linking Opportunity

Create when:

- business page is reliable and indexable
- internal inlinks are low
- relevant source pages were discovered
- issue is better represented as a template/group opportunity where repeated

Automation:

- `needs_review` or `manual_only`

Avoid URL spam. Prefer grouped recommendations for repeated template issues.

### Category Business Content Gap

Create when:

- page type is category
- snapshot is reliable
- page is indexable
- listing/product evidence exists
- helpful buying guidance is weak
- business importance is supported by GSC, navigation proximity or product/listing count

Action should focus on user value:

- selection criteria
- subcategory links
- top products
- buying guidance
- concise FAQ only when real questions are present

Avoid generic SEO text.

### AI Citation Readiness

Create only for:

- article
- guide
- support
- local informational pages

Requires:

- reliable snapshot
- sufficient content
- indexable page
- concrete structure gap such as missing answer block, unclear headings, no table/list, weak evidence or stale content

Forbidden by default:

- product pages
- utility pages
- checkout/cart/account/search pages

Language rule:

- say "improve citation/readability readiness"
- do not say "guarantee AI citation" or "guarantee AI Overview"

### AI Bot Access Policy

Create when robots/WAF evidence suggests that relevant AI search bots are blocked and the project strategy values AI search visibility.

Automation:

- always `manual_only`

Notes:

- distinguish search bots from training bots where possible
- never auto-edit robots.txt or WAF rules

## Scoring

`business_value_score` is separate from the legacy `priority_score`.

The score considers:

- traffic opportunity
- business/revenue relevance
- GEO/readiness
- confidence
- implementation feasibility
- safety

Without GSC, scoring stays qualitative and does not include numeric click uplift.

## No-GSC Mode

When GSC is not connected:

- show qualitative impact
- keep crawl/indexation diagnostics
- keep schema quality when visible evidence is sufficient
- keep internal-linking and category recommendations where crawl evidence is strong
- show a GSC CTA for measured click uplift

Do not show:

- estimated click uplift
- revenue uplift
- CTR benchmark-based wins

## Publish Safety

An action is not publishable when:

- `snapshot_reliable=false`
- `payload_safe=false`
- `page_type_reliable=false` for structural or GEO actions
- `quality_gate.visible=false`
- action is stale or blocked by re-audit
- write policy is not safe for the provider/action/resource
- project autopilot is disabled or does not allow the action type when auto execution is requested

Manual review can still present diagnostic information, but auto-apply should remain narrow and explicit.

## Validation Baseline

Recent QA used:

- TDiscount as a blocked/unreliable crawl case
- Books to Scrape as a crawlable commerce test site

Observed expected behavior:

- TDiscount produces crawl/access diagnostics instead of generic SEO actions.
- Books produces qualitative commerce snippet recommendations without fake ROI.
- A 40-recommendation DOM sample on Books confirmed true missing meta descriptions and no numeric uplift without GSC.

For the internal QA protocol, see `docs/internal/qa-validation.md`.
