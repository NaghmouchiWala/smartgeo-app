# SmartGEO Production Runbook

This runbook is for the first `geo4seo.com` VPS launch.

## Files On The VPS

Expected deployment directory:

```bash
/opt/smartgeo
```

Required local-only files on the VPS:

- `.env.deploy`
- `backend/.env.prod`
- `frontend/.env.production`

Do not commit these files.

## Preflight

Run from `/opt/smartgeo`:

```bash
docker compose --env-file .env.deploy -f docker-compose.prod.yml config --quiet
docker compose --env-file .env.deploy -f docker-compose.prod.yml build backend frontend
```

If either command fails, do not deploy.

## Deploy

```bash
docker compose --env-file .env.deploy -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.deploy -f docker-compose.prod.yml ps
```

Expected services:

- `smartgeo_caddy`
- `smartgeo_frontend`
- `smartgeo_backend`
- `smartgeo_redis`

## Smoke Tests

```bash
curl -fsS https://geo4seo.com/api/health
curl -fsS https://api.geo4seo.com/health
docker compose --env-file .env.deploy -f docker-compose.prod.yml logs --tail=100 caddy
docker compose --env-file .env.deploy -f docker-compose.prod.yml logs --tail=100 frontend
docker compose --env-file .env.deploy -f docker-compose.prod.yml logs --tail=100 backend
```

The backend health response should include `mongo: ok` and `redis: ok`.

## Rollback

Rollback to the previous commit:

```bash
git fetch --all
git checkout <previous_commit>
docker compose --env-file .env.deploy -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.deploy -f docker-compose.prod.yml ps
```

Then rerun the smoke tests.

## Common Incidents

### Frontend Down

```bash
docker compose --env-file .env.deploy -f docker-compose.prod.yml ps
docker compose --env-file .env.deploy -f docker-compose.prod.yml logs --tail=200 frontend
docker compose --env-file .env.deploy -f docker-compose.prod.yml logs --tail=200 caddy
```

### Backend Down

```bash
curl -fsS https://api.geo4seo.com/health
docker compose --env-file .env.deploy -f docker-compose.prod.yml logs --tail=200 backend
docker compose --env-file .env.deploy -f docker-compose.prod.yml logs --tail=80 redis
```

Check Mongo Atlas network access if health reports Mongo down.

### TLS Not Issued

```bash
dig +short geo4seo.com
dig +short www.geo4seo.com
dig +short api.geo4seo.com
docker compose --env-file .env.deploy -f docker-compose.prod.yml logs --tail=200 caddy
```

DNS must point to the VPS before Caddy can issue certificates.

### Google OAuth Or GSC Fails

Check Google Cloud authorized origins and redirect URI:

- `https://geo4seo.com`
- `https://www.geo4seo.com`
- `https://api.geo4seo.com/auth/google/callback`

### Email Fails Or Lands In Spam

Check:

- SMTP credentials in `backend/.env.prod` and `frontend/.env.production`
- SPF
- DKIM
- DMARC
- provider sending logs

## Cost Controls

- Keep `MAX_PROMPT_TEST_PAGES` bounded.
- Keep LLM concurrency low for launch.
- Keep Playwright concurrency low for launch.
- Add Azure/OpenAI and Mongo Atlas budget alerts before broad access.
