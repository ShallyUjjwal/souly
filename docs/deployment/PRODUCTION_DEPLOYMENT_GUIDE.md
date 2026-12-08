# Souly Production Deployment Guide

Runbook for deploying Souly on a single Linux VM with Docker Compose and Caddy (TLS).
Companion to `docs/deployment/DEPLOYMENT.md` (design detail) and `docs/deployment/STAGE_8_DEPLOYMENT_CHECKLIST.md` (approval gates).

**Nothing in this guide has been executed against a real host.** Every step marked *(approval)* requires the owner's explicit go-ahead.
Environment variable **names** only appear here. Never put values in git, tickets or chat.

## 1. Prerequisites

| Item | Notes |
|---|---|
| Linux VM | 2+ vCPU, 4+ GB RAM, 20+ GB disk, Docker Engine + Compose v2 |
| Domain + DNS | `A`/`AAAA` record pointing at the VM; ports 80 and 443 open |
| Caddy v2 | Installed on the host (not in Compose) |
| `age` | For encrypted backups (`BACKUP_AGE_RECIPIENT` is required by `deploy/backup.sh`) |
| Secret store | Root-owned `0600` env file or the host's secret manager |
| Off-host backup target | `BACKUP_ROOT` must be synced elsewhere; the script never uploads |
| AI provider key | Groq (`AI_PROVIDER`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`) |

Optional: Langfuse keys, SMTP credentials.

## 2. Environment variables (names only)

Compose refuses to start if a required one is missing.

**Required (Compose fails without them)**
`POSTGRES_PASSWORD`, `SOULY_API_KEY`, `AUTH_JWT_SECRET`, `CORS_ORIGINS`, `PUBLIC_BASE_URL`

**Production guards enforced by the backend at startup** (`app/config.py`)
- `ENVIRONMENT=production`
- `AUTH_REQUIRED=true`
- `AUTH_JWT_SECRET` and `SOULY_API_KEY` at least 32 characters
- `CORS_ORIGINS` explicit (no wildcard), `PUBLIC_BASE_URL` is `https://`
- Single worker (`WEB_CONCURRENCY` must be 1)

**AI / observability**
`AI_PROVIDER`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`, `AI_TIMEOUT_SECONDS`,
`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`, `LANGFUSE_CAPTURE_CONTENT` (keep `false`)

**Proxy / limits**
`TRUST_PROXY_HEADERS`, `TRUSTED_PROXY_IPS`, `RATE_LIMIT_ENABLED`, `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS`,
`AUTH_RATE_LIMIT_ENABLED`, `AUTH_LOGIN_MAX_FAILURES`, `MAX_REQUEST_BYTES`, `MAX_UPLOAD_SIZE_MB`, `MAX_CONCURRENT_UPLOADS`

**Auth / email**
`AUTH_REQUIRE_EMAIL_VERIFICATION`, `EMAIL_PROVIDER`, `EMAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_USE_TLS`,
`SOULY_BOOTSTRAP_OWNER_EMAIL`

**Storage / retention**
`EXPORT_STORAGE_DIR`, `EXPORT_RETENTION_DAYS`, `EXPORT_CLEANUP_INTERVAL_SECONDS`, `UPLOAD_DIR`, `SOULY_SCHEDULER_ENABLED`

**Backups (host side)**
`BACKUP_ROOT`, `BACKUP_AGE_RECIPIENT`, `COMPOSE_CMD`

Current decisions: `AUTH_REQUIRE_EMAIL_VERIFICATION=false` (no email provider yet, so password-reset email will not send), `LANGFUSE_CAPTURE_CONTENT=false`, guest access off.

## 3. Generating secrets

```bash
openssl rand -base64 48   # run once each for SOULY_API_KEY, AUTH_JWT_SECRET, POSTGRES_PASSWORD
age-keygen -o backup-key.txt   # keep the private key OFF the VM; put only the public key in BACKUP_AGE_RECIPIENT
```

Store them in the root-owned env file (`chmod 600`). Do not paste them into chat or commit them.

## 4. Database preparation

- Use the Compose `db` service (PostgreSQL 18, volume `pgdata`). The database is private to the Compose network; no host port is published.
- Migrations run automatically at backend start (`python -m app.migrate`, advisory-locked). Head revision: `0025_email_verification`.
- **Migrating existing local data** *(approval, gate G4)*: take a `pg_dump -Fc` of the local database, copy it to the VM over SSH, `pg_restore` into the empty production database before first backend start, then let the entrypoint migrate to head. Verify row counts against the source. Never run this against the real database without approval.

## 5. First start *(approval, gates G1, G3, G5, G6)*

```bash
git clone <repo> && cd souly          # or copy the release
set -a; . /etc/souly/env; set +a     # load the secret file
docker compose build
docker compose up -d
docker compose ps                     # db, backend, frontend should be healthy
```

Services bind to `127.0.0.1:8000` (backend) and `127.0.0.1:3000` (frontend) only. Caddy is the only public entry.

## 6. TLS with Caddy *(approval, gates G2, G3)*

1. Copy `deploy/Caddyfile.example` to `/etc/caddy/Caddyfile` and replace `souly.example.com` with the real domain.
2. `caddy validate --config /etc/caddy/Caddyfile` (verified valid in Stage 8 with the example).
3. `systemctl reload caddy`. Caddy obtains and renews certificates automatically once DNS points at the VM.
4. Check `https://<domain>` serves with HSTS, CSP, `X-Frame-Options: DENY`, and no `Server` header.

## 7. Health verification

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/health/db
curl -s -o /dev/null -w '%{http_code}\n' https://<domain>/docs   # expect 404 in production
```

Then in a browser: register, upload a small synthetic CSV, ask a question, build a report, export PDF/PPTX.

## 8. Backups

Daily (cron or systemd timer), on the VM:

```bash
BACKUP_ROOT=/var/backups/souly BACKUP_AGE_RECIPIENT=<age public key> bash deploy/backup.sh
```

- Retention: 7 daily + 4 weekly (built in). Sync `BACKUP_ROOT` off-host.
- Verify regularly: `bash deploy/restore-verify.sh <path>/database.dump.age <path>/manifest.txt` restores into a throwaway database, compares revision and row counts, then drops it. Decryption needs the private age key, which is kept off the VM, so run it where the key is available.
- `BACKUP_ALLOW_UNENCRYPTED=1` is for local dry runs only.

## 9. Migration procedure for later releases

1. Run `deploy/backup.sh` and confirm it succeeded.
2. `git pull`, `docker compose build`.
3. `docker compose up -d` (the backend entrypoint takes the advisory lock, applies migrations, then starts).
4. Check `/health/db` and the revision in the manifest of the next backup.

Migrations are forward only; rollback of a schema change means restoring a backup.

## 10. Rollback

- Application-only fault: check out the previous release, `docker compose build && docker compose up -d`.
- Schema or data fault: `docker compose stop backend frontend`, restore the pre-release backup into the database (`pg_restore --clean --if-exists`), start the previous release.
- Always take a fresh backup before rolling back so the failed state is preserved.

## 11. Restoring from backup

1. `age -d -i <private key> database.dump.age > database.dump`
2. Verify the checksum against `database.dump.sha256` / the manifest.
3. Stop backend and frontend; `pg_restore --clean --if-exists -d souly database.dump` inside the db container.
4. Restore exports: extract `exports.tar.gz` into the exports volume.
5. Start the stack, check `/health/db`.

## 12. Monitoring and troubleshooting

- Logs: `docker compose logs -f backend` (json-file, 10 MB x 3 rotation per service).
- Health: `/health`, `/health/db`; Docker health checks mark containers unhealthy.
- AI tracing: Langfuse (metadata only).
- Add an external uptime check against `https://<domain>/health` (not yet configured).

| Symptom | Check |
|---|---|
| Compose says a variable is unset | Required variables in section 2 are exported |
| Backend exits at startup | Production guards: secret lengths, https `PUBLIC_BASE_URL`, explicit `CORS_ORIGINS`, single worker |
| 429 on login | Auth rate limit (11th failed attempt in the window); wait and retry |
| 502 from Caddy | `docker compose ps`; frontend on 127.0.0.1:3000 |
| AI answers fail | `AI_API_KEY`, provider quota, Langfuse/backend logs |
| Registration shows a generic error | Domain-reserved emails (e.g. `.test`) are rejected; use a real domain |

## 13. Do not

- Run more than one backend worker or replica (rate limits, scheduler and refresh coordination are in-process).
- Publish the database port.
- Enable `LANGFUSE_CAPTURE_CONTENT` without reviewing the privacy impact.
