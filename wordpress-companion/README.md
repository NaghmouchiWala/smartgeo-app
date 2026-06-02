# SmartGEO Companion

SmartGEO Companion is a WordPress plugin used for supported SmartGEO write paths that need WordPress-side rendering or state.

The plugin is intentionally narrow. It is not a universal CMS bridge and it does not make every SmartGEO recommendation auto-publishable.

## Current Scope

Today the Companion supports SmartGEO-managed FAQ rendering and SEO-only meta description updates on supported WordPress resources.

It can:

- expose a health endpoint for SmartGEO detection
- report plugin version and capability flags
- report supported WordPress resource types
- store FAQ payloads through the WordPress REST API
- render a visible FAQ block below content
- inject matching FAQPage JSON-LD only when the visible FAQ block is rendered
- remove stored FAQ payloads for rollback
- read SEO title and meta description fields for supported SEO plugins
- update meta description fields for supported SEO plugins
- render updated WooCommerce category meta descriptions in public Yoast category output when category SEO support is available

It does not currently claim:

- universal SmartGEO write support
- universal CMS parity outside WordPress
- ownership of all SEO/GEO action types
- ownership of the current `ADD_ALT_TEXT` execution path
- media-library matching or media hooks
- Product Schema publishing

## Supported Resource Types

The health endpoint reports supported resource types dynamically.

Default support:

- `post`
- `page`
- `product` when the WordPress installation exposes that post type
- `product_cat` when the WordPress installation exposes the WooCommerce product category taxonomy

Product support should still be treated as capability-dependent until the full SmartGEO product workflow is validated end to end.
Product category meta descriptions require Companion `0.3.2` or newer and are currently accepted for Apply V0 only on Yoast SEO, because earlier versions could store taxonomy SEO fields without proving that the public category page rendered the updated description. Rank Math category publishing remains review-only until its public rendering path is verified.

## Installation

1. Download the plugin ZIP from the SmartGEO dashboard.
2. In WordPress, open Plugins > Add New > Upload Plugin.
3. Upload and activate the plugin.
4. Return to SmartGEO.
5. In Connections, run `Re-check Companion`.

## REST Endpoints

- `GET /wp-json/smartgeo/v1/health`
- `GET /wp-json/smartgeo/v1/resources/<type>/<id>/faq`
- `POST /wp-json/smartgeo/v1/resources/<type>/<id>/faq`
- `DELETE /wp-json/smartgeo/v1/resources/<type>/<id>/faq`
- `GET /wp-json/smartgeo/v1/resources/<type>/<id>/seo`
- `POST /wp-json/smartgeo/v1/resources/<type>/<id>/seo`

## Health Response

SmartGEO uses the health endpoint to verify:

- plugin installation
- plugin version
- capability flags
- supported resource types

The SaaS should not infer unsupported capabilities from plugin presence alone.

## SEO Metadata Rules

- SEO metadata writes are limited to supported providers exposed by the health endpoint.
- Current supported providers are Yoast SEO and Rank Math.
- The Companion writes only SEO-specific meta fields, not visible WooCommerce product descriptions.
- For WooCommerce categories, the Companion clears relevant WordPress/cache-plugin caches after taxonomy SEO writes and filters Yoast category description output from the stored taxonomy SEO field.
- SmartGEO must still run dry-run preview, approval, and rollback checks before any publish.

## Rendering Rules

- FAQ payload validation is strict.
- JSON-LD is rendered only when the visible FAQ block is rendered.
- The visible block and structured data should stay aligned.
- Rollback should remove or restore the SmartGEO-managed payload.

## Product Positioning

Correct:

- FAQ recommendation flow is multi-site.
- FAQ auto-apply is WordPress Companion-first.
- Other CMS providers need native support or manual workflows.

Incorrect:

- SmartGEO Companion supports every CMS.
- Installing the Companion makes every recommendation auto-publishable.
- FAQ schema guarantees rich results.

## License And Ownership

SmartGEO Companion is licensed under GPL-2.0-or-later.

- Author: Galylio
- Product owner: Galylio
- Original author: Mohamed Wassim Azaiez
- Copyright: (c) 2026 Galylio / Mohamed Wassim Azaiez

This license applies to the WordPress companion plugin component in this
directory. The SmartGEO / geo4seo SaaS platform outside this directory remains
proprietary unless a file explicitly says otherwise.

## Future Extension Points

Possible future Companion-backed capabilities:

- advanced FAQ placement controls
- additional structured content blocks
- WordPress-specific media helpers
- richer capability flags per action type

Each new capability should be exposed explicitly through the health endpoint before the SaaS enables automatic execution.
