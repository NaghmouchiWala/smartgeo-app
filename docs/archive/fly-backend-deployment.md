# Fly.io Backend Deployment

Archived note: this was an earlier backend-only deployment profile. The current
first-production profile is the VPS Docker Compose stack documented in
`docs/deployment.md` and `docs/prod-runbook.md`.

This profile deploys only the FastAPI backend to Fly.io. The frontend remains on Vercel.

## Architecture

```text
Vercel frontend
-> Fly.io FastAPI backend
-> managed MongoDB
-> managed Redis
```

The backend currently starts the API, crawl worker, schedule runner, GSC sync worker and measurement worker in the same process. That is acceptable for a first Fly deployment. Split them later when queue volume, sync volume or memory pressure justifies it.

## Files

- `backend/Dockerfile`
- `backend/requirements.fly.txt`
- `.dockerignore`
- `fly.toml`
- `backend/fly.secrets.example`

The Fly image uses `backend/requirements.fly.txt`, not the full local development requirements. Heavy optional dependencies are excluded by default so the image builds and boots predictably.

Recommended Fly defaults:

```env
LLM_PROVIDER=none
EMBEDDING_PROVIDER=none
AUTH_ENFORCE_EMAIL_VERIFICATION=0
GSC_SYNC_WORKER_ENABLED=1
MEASUREMENT_WORKER_ENABLED=1
```

This keeps the backend deployable without local model downloads or browser-install overhead. Full crawl/GEO parity can be added later with a larger image and more memory.

## Local Docker Validation

From the repository root:

```powershell
docker build -f backend/Dockerfile -t smartgeo-backend .
docker run --rm -p 8080:8080 `
  -e ENV=production `
  -e PORT=8080 `
  -e MONGO_URI="mongodb://root:rootpassword@host.docker.internal:27017/?authSource=admin&replicaSet=rs0" `
  -e MONGO_DB=seo_optimizer `
  -e REDIS_URL=redis://host.docker.internal:6379/0 `
  -e JWT_SECRET_KEY=dev-secret-change-me `
  -e TOKEN_ENCRYPTION_KEY=dev-token-key-change-me `
  -e FRONTEND_BASE_URL=http://localhost:3000 `
  -e ALLOWED_ORIGINS=http://localhost:3000 `
  -e AUTH_ENFORCE_EMAIL_VERIFICATION=0 `
  -e LLM_PROVIDER=none `
  -e EMBEDDING_PROVIDER=none `
  smartgeo-backend
```

Check:

```powershell
curl http://127.0.0.1:8080/health
```

## Fly Launch

Install and authenticate `flyctl`, then from the repository root:

```powershell
fly launch --no-deploy
```

If Fly asks whether to reuse the existing `fly.toml`, accept it.

## Secrets

Use Fly secrets, not committed files.

Minimum:

```powershell
fly secrets set MONGO_URI="..." MONGO_DB="..."
fly secrets set REDIS_URL="..."
fly secrets set JWT_SECRET_KEY="..." TOKEN_ENCRYPTION_KEY="..."
fly secrets set ALLOWED_ORIGINS="https://your-frontend.vercel.app"
fly secrets set FRONTEND_BASE_URL="https://your-frontend.vercel.app"
fly secrets set AUTH_ENFORCE_EMAIL_VERIFICATION="0"
```

Google:

```powershell
fly secrets set GOOGLE_OAUTH_CLIENT_ID="..."
fly secrets set GOOGLE_CLIENT_ID="..."
fly secrets set GOOGLE_CLIENT_SECRET="..."
fly secrets set GOOGLE_REDIRECT_URI="https://your-fly-app.fly.dev/auth/google/callback"
```

Email:

```powershell
fly secrets set RESEND_API_KEY="..."
fly secrets set EMAIL_FROM="noreply@yourdomain.com"
```

Optional:

```powershell
fly secrets set SERPER_ENABLED="false"
fly secrets set LLM_PROVIDER="none"
fly secrets set EMBEDDING_PROVIDER="none"
```

## Frontend Env on Vercel

Set:

- `NEXT_PUBLIC_API_BASE_URL=https://your-fly-app.fly.dev`
- `NEXT_PUBLIC_GOOGLE_OAUTH_CLIENT_ID=...`
- `NEXT_PUBLIC_AUTH_ENFORCE_EMAIL_VERIFICATION=0`

Then redeploy the frontend.

## Google OAuth

Update Google Cloud:

- Authorized JavaScript origins: Vercel frontend domain
- Authorized redirect URIs: `https://your-fly-app.fly.dev/auth/google/callback`

## Deploy

```powershell
fly deploy
```

Validate:

1. `GET /health`
2. login/signup
3. project creation
4. onboarding quick scan
5. dashboard load
6. crawl job creation
7. GSC OAuth if enabled

## Notes

- `auto_stop_machines` should stay disabled if the goal is no sleep mode.
- A single always-on shared CPU machine is enough for early demos, but not for heavy concurrent crawling.
- If memory pressure appears, split API and worker into separate Fly apps or move the worker to a larger machine.
- If GSC sync or measurement jobs become noisy, disable them temporarily with worker env flags and run them in a separate process profile.
- Keep production secrets out of git and out of local `.env.production` files.
