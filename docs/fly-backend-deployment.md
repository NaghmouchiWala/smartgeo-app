# SmartGEO Fly.io Backend Deployment

This profile keeps the frontend on Vercel and deploys only the FastAPI backend on Fly.io.

## 1. Files added in the repo

- `backend/Dockerfile`
- `backend/requirements.fly.txt`
- `.dockerignore`
- `fly.toml`
- `backend/fly.secrets.example`

## 2. Architecture

- Frontend: Vercel
- Backend API: Fly.io
- MongoDB: external/managed
- Redis: external/managed

The current backend still starts the crawl worker and schedule runner inside the same web process. This is acceptable for the first Fly deployment and keeps the migration simple.

The Fly image intentionally uses `backend/requirements.fly.txt`, not the full local development requirements. Heavy optional packages such as Playwright, spaCy, Ollama, and sentence-transformers are excluded so the image can build and boot quickly. The backend already falls back safely when:

- `LLM_PROVIDER=none`
- `EMBEDDING_PROVIDER=none`

That means the API remains deployable on Fly without model downloads or browser-install overhead.

## 3. Local Docker validation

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

## 4. Fly launch

Install and authenticate `flyctl`, then from the repo root:

```powershell
fly launch --no-deploy
```

If Fly asks whether to reuse the existing `fly.toml`, accept it.

## 5. Secrets to set on Fly

Use `backend/fly.secrets.example` as the source of truth.

Example:

```powershell
fly secrets set MONGO_URI="..." MONGO_DB="..." REDIS_URL="..." JWT_SECRET_KEY="..." TOKEN_ENCRYPTION_KEY="..."
fly secrets set ALLOWED_ORIGINS="https://your-frontend.vercel.app" FRONTEND_BASE_URL="https://your-frontend.vercel.app"
fly secrets set GOOGLE_OAUTH_CLIENT_ID="..." GOOGLE_CLIENT_ID="..." GOOGLE_CLIENT_SECRET="..." GOOGLE_REDIRECT_URI="https://your-fly-app.fly.dev/auth/google/callback"
fly secrets set RESEND_API_KEY="..." EMAIL_FROM="noreply@yourdomain.com"
fly secrets set SERPER_ENABLED="false"
```

## 6. Frontend env on Vercel

Set:

- `NEXT_PUBLIC_API_BASE_URL=https://your-fly-app.fly.dev`
- `NEXT_PUBLIC_GOOGLE_OAUTH_CLIENT_ID=...`
- `NEXT_PUBLIC_AUTH_ENFORCE_EMAIL_VERIFICATION=0`

## 7. Google OAuth changes

Update Google Cloud:

- Authorized JavaScript origins: the Vercel frontend domain
- Authorized redirect URIs: `https://your-fly-app.fly.dev/auth/google/callback`

## 8. Deploy

```powershell
fly deploy
```

Then validate:

- `GET /health`
- login
- signup
- onboarding
- dashboard
- Google login

## 9. Notes

- `auto_stop_machines` is disabled in `fly.toml`, so the backend should not sleep.
- `EMBEDDING_PROVIDER=none` and `LLM_PROVIDER=none` keep startup predictable and avoid runtime model downloads.
- If you later want cleaner isolation, split API and worker into separate Fly processes/apps.
