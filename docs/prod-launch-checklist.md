# SmartGEO Production Launch Checklist

Use this before opening `geo4seo.com` to real users. The goal is a controlled first launch, not maximum automation.

## Must Pass Before Launch

- DNS returns `51.255.204.242` for `geo4seo.com`, `www.geo4seo.com` and `api.geo4seo.com`.
- HTTPS is valid for all public domains through Caddy.
- Frontend health responds at `https://geo4seo.com/api/health`.
- Backend health responds at `https://api.geo4seo.com/health` and reports Mongo and Redis as `ok`.
- Mongo Atlas network access allows the VPS IP when IP allowlisting is enabled.
- Redis is internal only and not exposed publicly.
- CORS only allows `https://geo4seo.com` and `https://www.geo4seo.com`.
- Sentry backend and frontend projects receive a test event with the production release value.
- GitHub Actions sets `SENTRY_RELEASE` / `NEXT_PUBLIC_SENTRY_RELEASE` to the deployed commit SHA.
- Frontend source-map upload is either intentionally disabled, or enabled only with `SENTRY_UPLOAD_SOURCE_MAPS=1` plus the GitHub `Production` secret `SENTRY_AUTH_TOKEN`.
- Uptime monitors cover `https://geo4seo.com` and `https://api.geo4seo.com/health`.
- Docker logs are bounded and readable with `docker compose logs`.
- Email verification, forgot password, contact sales and request demo send real emails.
- SPF, DKIM and DMARC are configured for the sending domain.
- Google OAuth and GSC redirect URIs use the production API domain.
- Autopublish remains disabled for launch.
- Product Schema writes remain disabled.
- Alt text writes remain disabled unless a dedicated publish path is validated.
- Apply/Publish still requires explicit approval and final preview.

## Observability

- Sentry backend DSN configured in `backend/.env.prod`.
- Sentry frontend DSN configured in `frontend/.env.production`.
- `SENTRY_ENVIRONMENT=production`.
- `SENTRY_RELEASE` set to the deployed commit or release tag.
- Backend traces sampled conservatively, for example `SENTRY_TRACES_SAMPLE_RATE=0.05`.
- Sentry debug routes disabled in production.
- Structured Sentry logs enabled with redaction; no raw passwords, OAuth tokens, CMS keys or email bodies in log attributes.
- Uptime monitor checks the frontend and backend health URLs every 1-5 minutes.
- Alert thresholds exist for API 5xx, frontend crashes, disk over 80%, memory over 85%, and container restart loops.

Recommended first Sentry rules:

- Backend issue alert for new high-priority or error-level issues in `python-fastapi`.
- Frontend issue alert for new high-priority or error-level issues in `javascript-nextjs`.
- Backend error spike alert when error count is greater than 0 over a short launch window.
- Frontend error spike alert when error count is greater than 0 over a short launch window.
- Keep replay sampling at error-only for launch: `NEXT_PUBLIC_SENTRY_REPLAYS_SESSION_SAMPLE_RATE=0` and `NEXT_PUBLIC_SENTRY_REPLAYS_ON_ERROR_SAMPLE_RATE=1.0`.

## Security And Abuse Limits

- SSH password login disabled on the VPS.
- UFW exposes only SSH, 80 and 443.
- MongoDB, Redis, backend and Ollama are not exposed publicly.
- Login, signup, forgot password, contact form and collector endpoints have rate limits.
- Production secrets are not present in frontend build variables or committed files.
- OAuth tokens and CMS keys are never logged.
- LLM calls are bounded by max calls, timeout and concurrency.
- Crawl concurrency and Playwright concurrency are conservative for the first launch.

## Data And Recovery

- Mongo Atlas backups are enabled.
- Backup retention is known.
- A restore procedure is documented and tested on a non-production database.
- VPS deployment files and env files are backed up outside Git in a secure location.
- Rollback command is documented with the previous Git commit.

## Email Deliverability

- SPF includes the SMTP provider.
- DKIM is enabled for the sending domain.
- DMARC exists, starting with a monitoring policy such as `p=none`.
- A deliverability test is run with a real mailbox before launch.
- Verification and reset-password emails do not land in spam.

## First User QA

- Sign up with a fresh user.
- Verify email.
- Create a project.
- Run a limited crawl.
- Connect GSC or confirm the skipped/no-data state is clear.
- Connect CMS read-only.
- Open Recommendations and verify buckets: Needs review, Ready for Publish, WordPress setup, Manual tasks, Safety hold.
- Confirm Ready for Publish is empty until approval plus final preview.
- Submit contact sales and request demo forms.
- Log out, log in, and test forgot password.

## Post Launch Watch

- Watch Sentry issues during the first user sessions.
- Watch Docker container restarts and disk growth.
- Watch Azure/OpenAI usage and set a budget alert.
- Watch Mongo Atlas usage and billing alerts.
- Classify user feedback into bug, UX confusion, recommendation quality, CMS/GSC integration, pricing or feature request.
