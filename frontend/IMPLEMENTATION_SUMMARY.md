# Frontend Implementation Summary

Updated for the current repository state in June 2026.

## Overview

The frontend is now much broader than the original auth-only milestone. It is a full SmartGEO web app built with:

- Next.js 16
- React 19
- TypeScript
- Tailwind CSS 4
- Radix UI primitives
- Recharts

The app is mostly client-side and talks directly to the FastAPI backend through typed fetch helpers in `frontend/lib/`.

## Main routes

- `/`
- `/login`
- `/signup`
- `/onboarding`
- `/dashboard`
- `/contact`

Global layout and styling entrypoints:

- `frontend/app/layout.tsx`
- `frontend/app/globals.css`

## Session model

The current frontend auth model is still simple and local:

- token stored in `seo_token`
- user stored in `seo_user`
- selected project stored in `seo_project_id`

These helpers live in:

- `frontend/lib/auth.ts`

This works for controlled launch and private QA, but it is not the final
hardened production session model. Before broad public access, move toward
secure HTTP-only sessions, stronger revocation and tenant-level audit logs.

## API layer

All main backend calls go through:

- `frontend/lib/api-client.ts`

This wrapper:

- prefixes requests with `NEXT_PUBLIC_API_BASE_URL` when provided
- injects the JWT bearer token
- handles timeouts
- can auto-logout on `401`

Domain-specific API helpers:

- `frontend/lib/crawl-api.ts`
- `frontend/lib/geo-api.ts`
- `frontend/lib/connections-api.ts`
- `frontend/lib/executions-api.ts`

## Product flows implemented in the frontend

### Auth and onboarding

- signup calls `/auth/signup`
- login calls `/auth/login`
- email verification can be enforced by environment
- password reset is available
- Google login is available when the production OAuth client is configured
- onboarding creates a project with `/projects`
- onboarding triggers quick scan with `/projects/{project_id}/quick-scan`
- onboarding polls `/projects/{project_id}/onboarding-status`

Important files:

- `frontend/app/login/page.tsx`
- `frontend/app/signup/page.tsx`
- `frontend/app/onboarding/page.tsx`
- `frontend/components/onboarding-steps.tsx`
- `frontend/components/quick-scan-progress.tsx`

### Dashboard shell

The real center of the frontend is:

- `frontend/components/dashboard-content.tsx`

It is responsible for:

- auth and selected-project checks
- project loading and switching
- tab routing through the `tab` query param
- single-action approve and reject flows
- batch approve and reject flows
- opening the action detail drawer

Sidebar and project switching:

- `frontend/components/dashboard-sidebar.tsx`
- `frontend/components/project-switcher.tsx`

## Dashboard sections

### Summary

- `frontend/components/dashboard-overview-tab.tsx`

Uses project-scoped stats and prioritized actions to render the top-level health and opportunity view.

### Recommendations

- `frontend/components/dashboard-actions-tab.tsx`
- `frontend/components/dashboard-action-drawer.tsx`

Supports filtering, search, grouping, pagination, and batch operations on recommended actions.

### Site Issues

- `frontend/components/dashboard-audit-tab.tsx`

Combines audit summary and action context to highlight issue severity and impact.

### Performance

- `frontend/components/dashboard-insights-tab.tsx`

Shows traffic and visibility metrics, top pages, and click-through opportunities.

### AI Visibility

- `frontend/components/geo-overview-tab.tsx`
- `frontend/components/geo-page-detail.tsx`
- `frontend/components/geo-opportunities-table.tsx`
- `frontend/components/geo-radar-chart.tsx`

Shows GEO overview metrics, page details, and AI-focused opportunities.

### Pages

- `frontend/components/dashboard-pages-tab.tsx`

Rebuilds page-level summaries by combining pages, audits, and scoped actions on the client.

### Site Scan

- `frontend/components/dashboard-crawl-tab.tsx`
- `frontend/components/crawl-start-scan-form.tsx`
- `frontend/components/crawl-job-table.tsx`
- `frontend/components/crawl-job-drawer.tsx`
- `frontend/components/crawl-urls-tab.tsx`
- `frontend/components/crawl-errors-tab.tsx`

Supports scan creation, job listing, detail views, discovered URLs, and crawl errors.

### Connections

- `frontend/components/dashboard-connections-tab.tsx`
- `frontend/components/gsc-connection-card.tsx`
- `frontend/components/cms-connection-card.tsx`
- `frontend/components/cms-mappings-table.tsx`
- `frontend/components/cms-preview-drawer.tsx`

Supports Google Search Console and CMS connection workflows.

### Publish

- `frontend/components/dashboard-deploy-tab.tsx`
- `frontend/components/execute-actions-dialog.tsx`
- `frontend/components/execution-timeline.tsx`
- `frontend/components/rollback-dialog.tsx`
- `frontend/components/schedule-dialog.tsx`
- `frontend/components/impact-estimate-card.tsx`

Supports dry-run, impact estimate, apply now, schedule, rollback, and execution history for supported action/CMS paths.

## Marketing and public pages

Landing page sections:

- `frontend/components/header.tsx`
- `frontend/components/hero-section.tsx`
- `frontend/components/search-everywhere-section.tsx`
- `frontend/components/proof-section.tsx`
- `frontend/components/how-it-works-section.tsx`
- `frontend/components/dashboard-mockup.tsx`
- `frontend/components/ai-section.tsx`
- `frontend/components/integrations-section.tsx`
- `frontend/components/pricing-section.tsx`
- `frontend/components/faq-section.tsx`
- `frontend/components/footer.tsx`

Contact page:

- `frontend/app/contact/page.tsx`
- `frontend/components/contact-page-content.tsx`
- `frontend/components/contact-form.tsx`
- `frontend/app/api/contact/route.ts`

## Feature flags and routing notes

`frontend/proxy.ts` supports a simple landing-only mode:

- when `NEXT_PUBLIC_LANDING_ONLY=true`, non-public routes are redirected to `/`
- this is useful for demo or marketing-only deployments

## Current architectural characteristics

The frontend intentionally favors simplicity:

- no React Query or SWR global cache layer
- no centralized client state library
- fetches are usually done per tab with `useEffect`
- several dashboard views derive aggregates client-side from backend data

This keeps the code easy to follow, but it also means:

- some data loading logic is duplicated across tabs
- cross-tab caching is minimal
- the frontend depends heavily on stable backend response contracts

## Current limitations

- auth is still `localStorage`-based
- some dashboard values are still partly derived on the client
- not every CMS/action combination is executable yet
- WordPress remains the most mature execution path
- Vercel Analytics and Speed Insights are disabled by default in the self-hosted
  production profile unless `NEXT_PUBLIC_ENABLE_VERCEL_ANALYTICS=true`

## Quality checks

Use these from the repository root:

```powershell
pnpm -C frontend lint
pnpm -C frontend build
```

## Most important files to read first

- `frontend/app/layout.tsx`
- `frontend/app/dashboard/page.tsx`
- `frontend/app/onboarding/page.tsx`
- `frontend/components/dashboard-content.tsx`
- `frontend/components/dashboard-sidebar.tsx`
- `frontend/components/dashboard-overview-tab.tsx`
- `frontend/components/dashboard-actions-tab.tsx`
- `frontend/components/dashboard-pages-tab.tsx`
- `frontend/components/dashboard-crawl-tab.tsx`
- `frontend/components/geo-overview-tab.tsx`
- `frontend/components/dashboard-connections-tab.tsx`
- `frontend/components/dashboard-deploy-tab.tsx`
- `frontend/lib/api-client.ts`
- `frontend/lib/auth.ts`
