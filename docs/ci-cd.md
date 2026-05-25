# CI/CD

SmartGEO uses GitHub Actions for validation and a protected production deploy.

## Workflows

- `.github/workflows/ci.yml`
  - Runs targeted backend tests.
  - Runs frontend typecheck and focused tests.
  - Validates `docker-compose.prod.yml` with non-secret CI env files.

- `.github/workflows/deploy-production.yml`
  - Runs on `main` pushes and manual `workflow_dispatch`.
  - Uses the GitHub `production` environment, which should require manual approval.
  - Uploads a source archive to the VPS.
  - Preserves server-side env files:
    - `.env.deploy`
    - `backend/.env.prod`
    - `frontend/.env.production`
  - Rebuilds backend/frontend on the VPS.
  - Runs public health checks after deployment.

## Required GitHub Secrets

Configure these in the repository or in the `production` environment:

- `VPS_HOST`: `51.255.204.242`
- `VPS_USER`: `debian`
- `VPS_SSH_KEY`: the private SSH key allowed to connect to the VPS

Do not store production `.env` contents in GitHub unless we intentionally move to
GitHub-managed secrets later. For the current V1 deployment, production secrets
stay on the VPS under `/opt/smartgeo`.

## Optional GitHub Variables

- `VPS_DEPLOY_PATH`: defaults to `/opt/smartgeo`

## Required GitHub Environment Protection

Create a GitHub environment named `production` and enable required reviewers.
This prevents every `main` push from touching production without a human approval.

## Deployment Model

The VPS keeps the production env files. The workflow only replaces source code,
then restores the env files before running Docker Compose.

This keeps the first launch simple:

- no registry credentials on the VPS;
- no production secrets in GitHub Actions logs;
- no public Redis/Mongo/backend ports;
- manual approval before deploy.

## Rollback

Each deploy creates a backup under:

```text
~/smartgeo-backups/smartgeo.YYYYMMDDHHMMSS
```

To rollback manually:

```bash
cd /opt/smartgeo
docker compose --env-file .env.deploy -f docker-compose.prod.yml down
cp -a ~/smartgeo-backups/<backup>/. /opt/smartgeo/
docker compose --env-file .env.deploy -f docker-compose.prod.yml up -d --build
curl -fsS https://api.geo4seo.com/health
```
