# SmartGEO Companion

WordPress companion plugin for SmartGEO.

## MVP capabilities
- Health endpoint for SaaS detection
- Visible FAQ block rendered below content
- FAQPage JSON-LD injected only when the visible FAQ block is rendered
- Per-page enable/disable via REST-managed post meta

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
