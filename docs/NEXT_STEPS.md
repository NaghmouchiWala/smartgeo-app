# Next Steps

This file tracks the work that still needs validation or follow-up after the current SmartGEO FAQ + WordPress Companion rollout.

## Done

- SmartGEO rebrand completed across backend, frontend, plugin naming, and browser icons.
- `ADD_FAQ_SCHEMA` recommendation upgraded to a grounded LLM-backed manual recommendation flow.
- WordPress Companion added for FAQ render + JSON-LD execution.
- FAQ scheduling now freezes the approved payload at schedule time.
- Execution timeline now separates `warning_detail` from `error_detail`.

## Feature maturity snapshot

This section is the fast reminder of what is complete, what is only partially complete, and what still needs a later V2.

### Completed enough for current scope

- SmartGEO branding / naming refresh
- FAQ recommendation intelligence (`ADD_FAQ_SCHEMA`) as a grounded LLM-backed recommendation
- FAQ auto-apply on WordPress through SmartGEO Companion
- `ADD_ALT_TEXT` recommendation V1
- `ADD_ALT_TEXT` WordPress-first execution V2 through direct CMS media APIs

### V2 partial / WordPress-first only

#### `ADD_FAQ_SCHEMA`

- Detection/generation is multi-site
- Auto-apply is currently **WordPress Companion-only**
- Not yet implemented for Shopify, PrestaShop, Magento, or other CMSs

#### `ADD_ALT_TEXT`

- Recommendation flow is implemented
- Auto-apply works for **WordPress / WooCommerce-like media resolution**
- Current implementation uses direct CMS media APIs, not the Companion plugin
- Not yet implemented for Shopify, PrestaShop, Magento, or other CMSs

### Still effectively V1 / recommendation-only

These GEO actions still behave more like recommendation V1s than fully executed V2 workflows:

- `ADD_TLDR_SUMMARY`
- `ADD_CITATION_SOURCES`
- `ADD_STATISTICS`
- `ADD_AUTHOR_EXPERTISE`
- `ADD_DEFINITION_LIST`
- other GEO content actions that do not yet have a dedicated execution path

For these, we still need to decide later:
- whether they stay manual-only
- whether they become LLM-enriched
- whether they get Companion-backed or CMS-native execution

## Validate Next

### 1. Backend tests with MongoDB available

Reason:
- Some backend/API tests could not be executed in this environment because MongoDB was not available on `localhost:27017`.

Run:

```powershell
python -m pytest backend/tests -q
```

Success criteria:
- No DB/API regressions in execution, CMS, FAQ, or scheduling flows.

### 2. Manual WordPress Companion validation

Use a real WordPress dev site connected through the dashboard.

Checklist:

1. Install and activate `wordpress-companion/smartgeo-companion.php`.
2. In SmartGEO dashboard, open CMS Connections.
3. Click `Re-check Companion`.
4. Confirm the dashboard shows:
   - Companion installed
   - compatible version
   - FAQ capabilities present
5. Approve a valid `ADD_FAQ_SCHEMA` action.
6. Run dry-run and confirm preview shows:
   - current FAQ state
   - proposed FAQ items
   - JSON-LD preview
7. Apply the action.
8. Verify on the WordPress page:
   - visible FAQ block appears at the bottom of the content
   - JSON-LD is present only when the visible block is rendered
9. Roll back the execution.
10. Verify the FAQ block and JSON-LD are removed/restored correctly.

### 3. Manual validation without Companion

Checklist:

1. Use a WordPress site without the plugin installed.
2. Confirm FAQ recommendations still appear in the dashboard.
3. Confirm they remain manual-only.
4. Confirm deploy UI explains that SmartGEO Companion is required for auto-apply.

## Follow-up Later

These are intentional follow-ups, not blockers for the current commits.

### Product / CMS support

- Propagate `supported_resource_types` end-to-end before enabling `product` support more broadly.
- Consider assisted Companion installation from the dashboard only where WordPress permissions and hosting allow it.
- Keep the Companion product model generic, but implement each CMS natively instead of forcing a shared plugin codebase.
- Do not treat WordPress completion as universal CMS completion.
- When we say “done”, always qualify whether it is:
  - multi-site recommendation only
  - WordPress-only execution
  - or true multi-CMS execution

### CMS sync follow-up

Current state:
- The current WordPress / WooCommerce content sync is still synchronous.
- We reduced the payload size and raised the UI timeout so large sites can finish syncing for the current pilot.
- This is acceptable for the TDiscount pilot, but it is not the final SaaS architecture.

What remains later:
- Move CMS sync to a background job flow for large catalogs and slower hosting environments.
- Desired behavior:
  - `POST /cms/sync` starts a sync job and returns immediately
  - the dashboard polls a sync-status endpoint
  - progress, completion, and failure state are persisted
  - the sync survives long runs, browser refreshes, and hosting request time limits
- Keep the current lightweight field-only fetch strategy even after the async refactor.


### FAQ execution

- Consider a retry strategy for malformed LLM FAQ output if real-world runs show frequent one-shot failures.
- Revisit the FAQ generation timeout if local CPU inference is consistently slower than current limits.

### Companion roadmap

- Reuse the WordPress Companion foundation for future plugin-backed actions, and decide later whether `ADD_ALT_TEXT` should eventually move under Companion.
- Decide whether SmartGEO Companion should stay FAQ-focused or become the main home for advanced WordPress write operations.
- If Companion grows, define capability flags per feature instead of one generic “installed = supports everything”.

### `ADD_ALT_TEXT` follow-up

Current state:
- `ADD_ALT_TEXT` V1 is implemented.
- `ADD_ALT_TEXT` V2 is also implemented for WordPress-like media flows through direct CMS media APIs.
- The current V2 does **not** use the SmartGEO Companion plugin yet.

What is still worth doing later:

#### WordPress / WooCommerce

- Validate the current `ADD_ALT_TEXT` V2 flow manually on a real WordPress and WooCommerce site:
  - dry-run
  - apply
  - rollback
  - verify the updated alt text in WordPress media
- Decide whether `ADD_ALT_TEXT` should stay API-driven or also gain a Companion-backed path.
- If moved into Companion later:
  - define a companion capability for image/media support
  - decide whether Companion should only assist resolution, or fully own media alt updates
  - keep rollback parity with the existing execution engine flow
- Decide whether WooCommerce product-image coverage is sufficient as-is, or needs extra resource typing / product-specific handling.

#### Shopify

- Define the native implementation path for image alt updates:
  - likely app/metafield/theme extension territory, not a WordPress-style plugin
- Decide whether support is:
  - API-direct
  - app-assisted
  - or manual-only at first

#### PrestaShop

- Define a native module strategy if we want auto-apply.
- Otherwise keep `ADD_ALT_TEXT` manual-only until media resolution and update APIs are reliable enough.

#### Magento / other CMS

- Treat them as separate native integrations, not as “just another Companion plugin”.
- Reuse the SmartGEO Companion product model, but implement execution per CMS.

#### Product decisions still open

- Whether `ADD_ALT_TEXT` should eventually be unified under the broader Companion concept for all advanced CMS edits.
- Whether WordPress Companion should become the single home for:
  - FAQ visible blocks
  - media hooks / alt text support
  - future advanced structured content writes
- How to expose capabilities cleanly in the dashboard once non-FAQ Companion features exist.

### `ADD_FAQ_SCHEMA` follow-up

Current state:
- Recommendation V1 is implemented and grounded.
- Execution V2 exists only for WordPress via SmartGEO Companion.

What remains later:

#### WordPress Companion hardening

- Validate on real WordPress content variations:
  - classic editor
  - Gutenberg pages
  - pages with custom templates
- Decide whether `product` should be supported only after `supported_resource_types` is propagated end-to-end.
- Decide whether future FAQ placement needs more control than append-to-bottom.

#### Other CMS support

- Shopify:
  - define whether FAQ visible blocks should be app-based, theme-based, or stay manual-only at first
- PrestaShop:
  - decide whether to build a native module or keep FAQ manual-only
- Magento / others:
  - define native implementation path per CMS

#### Dashboard / install flow

- Consider assisted Companion installation only when the WordPress environment allows it.
- Keep the default promise modest:
  - recommendation is multi-site
  - auto-apply is CMS-specific

### Other GEO execution paths to revisit

These are not yet “Companion-grade” or CMS-executable:

- `ADD_TLDR_SUMMARY`
- `ADD_CITATION_SOURCES`
- `ADD_STATISTICS`
- `ADD_AUTHOR_EXPERTISE`
- `ADD_DEFINITION_LIST`

For each one later, decide:
- recommendation-only forever
- better payload only
- LLM-enriched draft
- WordPress Companion execution
- direct CMS API execution

## Reminder

Do not present the current FAQ implementation as universal CMS auto-apply.

Current truth:
- FAQ recommendation flow is multi-site.
- FAQ auto-apply is WordPress Companion-only.
- `ADD_ALT_TEXT` auto-apply is WordPress/WooCommerce-first, not universal.
- Most other GEO actions are still recommendation-first, not executed CMS workflows.
- Rich-result expectations should remain modest and accurate.
