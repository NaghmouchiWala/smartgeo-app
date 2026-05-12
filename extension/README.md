# SmartGEO Browser Collector

The browser collector is a lightweight extension used when server-side crawling cannot reliably fetch a page because of WAF, anti-bot protection, rendering constraints or authenticated browser context.

It is not the default crawl path. It is a support tool for hard-to-fetch pages.

## Current Scope

The extension can:

- capture the active tab URL
- collect rendered page HTML from the browser context
- send the captured payload to the SmartGEO backend collector API
- help debug pages that differ between server fetch and real browser rendering

It should not be used to bypass site policies or customer consent. Use it only for sites the customer owns or is authorized to analyze.

## Files

- `extension/manifest.json`
- `extension/background.js`
- `extension/popup.html`
- `extension/popup.js`
- `extension/styles.css`

Backend collector:

- `backend/app/api/collector.py`
- `backend/app/services/collector_service.py`

## Product Use

Use the collector when:

- a crawl job reports many unreliable snapshots
- server-side fetch receives WAF/captcha/error pages
- Playwright fallback is unavailable in the deployment profile
- the customer can provide browser-context access for owned pages

Do not use it as a replacement for normal crawling. The normal crawler remains the source for scalable site-wide audits.

## Security Notes

- Avoid capturing private pages unless explicitly needed for customer support.
- Do not collect credentials or personal account screens.
- Treat collected HTML as customer data.
- Apply the same retention and deletion policies as other crawl artifacts.
