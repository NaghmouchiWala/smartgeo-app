# SmartGEO Companion

WordPress companion plugin for SmartGEO.

This plugin is currently focused on SmartGEO-managed FAQ rendering for supported WordPress resources.

## Current scope

What it does today:

- exposes a health endpoint so the SaaS can detect the plugin
- reports plugin version, capability flags, and supported resource types
- stores FAQ payloads per resource through the WordPress REST API
- renders a visible FAQ block below content
- injects matching FAQPage JSON-LD only when the visible FAQ block is rendered

What it does not claim yet:

- universal SmartGEO write support for all action types
- universal CMS parity outside WordPress
- full ownership of the current `ADD_ALT_TEXT` execution path

## Supported resource types

The health endpoint reports supported resource types dynamically. By default the plugin supports:

- `post`
- `page`
- `product` when the WordPress site exposes that post type, though SmartGEO product workflows should still be treated as capability-dependent until product support is validated end to end

## Install

1. Download the ZIP from the SmartGEO dashboard.
2. In WordPress, go to Plugins > Add New > Upload Plugin.
3. Upload the ZIP and activate the plugin.
4. Return to SmartGEO and click `Re-check Companion`.

## REST endpoints

- `GET /wp-json/smartgeo/v1/health`
- `GET /wp-json/smartgeo/v1/resources/<type>/<id>/faq`
- `POST /wp-json/smartgeo/v1/resources/<type>/<id>/faq`
- `DELETE /wp-json/smartgeo/v1/resources/<type>/<id>/faq`

## Health response

The health endpoint is used by SmartGEO to verify:

- plugin installation
- plugin version
- capability flags
- supported resource types

## Notes

- FAQ payload validation is intentionally strict.
- JSON-LD is only rendered when the visible FAQ block is rendered too.
- The plugin is a WordPress-specific execution companion, not a shared implementation for every CMS.
