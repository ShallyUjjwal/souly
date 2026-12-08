# Souly AI - First Release Deployment Checklist

This is the exact checklist for the selected first-release architecture:

```text
Internet
  -> Caddy on a single Linux VM (TLS, ports 80/443)
  -> Next.js frontend, loopback 127.0.0.1:3000
  -> FastAPI backend, loopback 127.0.0.1:8000, internal Compose network
  -> PostgreSQL 18 container with named persistent volume
  -> External AI provider (Groq/OpenAI-compatible or Gemini)
```

This is a **single-node first release**, not a high-availability deployment.
Managed PostgreSQL can replace the `db` service later without changing the app
contract; document and test that migration separately.

## Local preflight already verified (2026-11-13)

- [x] `docker compose config -q` passed.
- [x] `souly-backend:latest` (778 MB) and `souly-frontend:latest` (332 MB)
      built from the production Dockerfiles.
- [x] Full Compose stack healthy: PostgreSQL 18, backend, frontend.
- [x] Migrations reached `0016_identity_workspaces`; `/health` and `/health/db`
      returned 200; the proxy returned 200.
- [x] CSV upload through the frontend proxy returned 201 and detected schema.
- [x] Dataset survived restart and `down`/`up` (named `pgdata` volume).
- [x] Logical backup restored into a fresh database with the dataset and
      migration head intact.
- [x] Live Groq-compatible analysis produced SQL, four rows, insights and a
      chart; conversation follow-up and PDF report export worked.
- [x] Cross-origin mutation rejected (403); unsupported/empty uploads rejected
      (422); login page rendered without console errors.

These prove the images and Compose wiring work locally. They do **not** prove
public TLS, production DNS, live sign-in on the deployed origin, managed PostgreSQL, or
cross-account isolation; those remain deployment checks below.

## 0. Preconditions

- [ ] A Linux VM (Ubuntu 24.04 LTS or equivalent), root/sudo access.
- [ ] A DNS A/AAAA record for the chosen domain pointing at the VM.
- [ ] Ports 22 (restricted), 80 and 443 reachable; 3000/8000 not reachable
      from the internet.
- [ ] Docker Engine + Compose v2 installed.
- [ ] Caddy installed on the host.
- [ ] An AI provider key (or explicitly launch with AI disabled; non-AI
      features still work).
- [ ] Optional: SMTP credentials, so users can reset passwords themselves.
- [ ] A backup destination for PostgreSQL and `exports` storage.

## 1. Put the repository on the host

```bash
sudo mkdir -p /opt/souly
sudo chown "$USER":"$USER" /opt/souly
git clone <your-repository-url> /opt/souly
cd /opt/souly
git checkout <release-commit>
```

Keep the release commit in the deployment record. Do not deploy an uncommitted
working tree; this repository currently has uncommitted release changes, so
commit them first.

## 2. Create the production environment file

Create `/opt/souly/.env` (mode `600`, owned by the deploy user). Never commit it
and never paste its values into chat.

```bash
umask 077
cat > /opt/souly/.env <<'EOF'
POSTGRES_USER=souly
POSTGRES_PASSWORD=<generate-a-long-random-password>
POSTGRES_DB=souly

# Backend server-to-server key: at least 32 random characters.
SOULY_API_KEY=<openssl rand -hex 32>

ENVIRONMENT=production
AUTH_REQUIRED=true
# Signs Souly access tokens: at least 32 random characters.
AUTH_JWT_SECRET=<openssl rand -base64 48>
AUTH_REQUIRE_EMAIL_VERIFICATION=false

# Optional email for password reset / confirmation links.
# EMAIL_PROVIDER=smtp
# EMAIL_FROM=souly@<your-domain>
# SMTP_HOST=<smtp-host>
# SMTP_PORT=587
# SMTP_USER=<smtp-user>
# SMTP_PASSWORD=<smtp-password>

# Exact browser origin; no wildcard, no trailing path.
CORS_ORIGINS=https://<your-domain>
PUBLIC_BASE_URL=https://<your-domain>
TRUST_PROXY_HEADERS=true

# Owner of rows that predate identity (migration 0016). Activate it after
# deployment with app.auth_admin (section 3).
SOULY_BOOTSTRAP_OWNER_EMAIL=<your-owner-email>

# AI provider: choose one path.
AI_PROVIDER=openai_compatible
AI_API_KEY=<provider-key>
AI_BASE_URL=https://api.groq.com/openai/v1
AI_MODEL=openai/gpt-oss-120b
# Alternative:
# AI_PROVIDER=gemini
# GEMINI_API_KEY=<gemini-key>
# GEMINI_MODEL=gemini-2.5-flash

MAX_REQUEST_BYTES=62914560
SOULY_MAX_REQUEST_BYTES=62914560
RATE_LIMIT_REQUESTS=120
RATE_LIMIT_WINDOW_SECONDS=60
EOF
chmod 600 /opt/souly/.env
```

Generate the three secrets without printing them into shell history:

```bash
openssl rand -hex 32   # copy into SOULY_API_KEY
openssl rand -base64 48  # copy into AUTH_JWT_SECRET
openssl rand -base64 32  # copy into POSTGRES_PASSWORD
```

`SOULY_API_KEY` must match the Next.js server key (Compose supplies it from the
same `.env`). Never put it in `NEXT_PUBLIC_*`.

## 3. Authentication

Souly authenticates users itself (Argon2id passwords, short-lived signed access
tokens, rotating refresh tokens in HttpOnly cookies). Nothing to configure
outside `.env`:

- [ ] `AUTH_JWT_SECRET` is set (32+ characters). Startup refuses to run in
      production otherwise.
- [ ] `PUBLIC_BASE_URL` is the exact HTTPS origin, so reset/confirmation links
      point at the deployed site.
- [ ] If SMTP is configured, test "Forgot password" end to end. Turn on
      `AUTH_REQUIRE_EMAIL_VERIFICATION` only once email delivery works.
- [ ] Activate accounts that predate Souly passwords (their data is kept):
      ```bash
      docker compose exec backend python -m app.auth_admin status
      docker compose exec backend python -m app.auth_admin issue-activation-link --email <owner-email>
      ```
      Send the printed single-use link to the owner privately.
- [ ] If existing local data must belong to the first account, set
      `SOULY_BOOTSTRAP_OWNER_EMAIL` before the first migration and register with
      that exact email. The legacy row is bound once; later email matching is
      disabled.

The callback route is `/auth/callback`; registration and recovery already send
`next` targets. Password sign-in is immediate (no callback required).

## 4. Build and start the stack

```bash
cd /opt/souly

# Validate interpolation and required values without starting containers.
docker compose --env-file /opt/souly/.env config -q

# Build and start; backend entrypoint runs `alembic upgrade head` first.
docker compose --env-file /opt/souly/.env up -d --build

docker compose --env-file /opt/souly/.env ps
docker compose --env-file /opt/souly/.env logs --tail=100 backend
```

Expected:

- `db` healthy.
- `backend` healthy on `/health`.
- `frontend` healthy, serving its login page on `127.0.0.1:3000`.
- Backend and frontend are bound to loopback, not public interfaces.
- PostgreSQL data uses the `pgdata:/var/lib/postgresql` mount for Postgres 18.
- `exports` volume persists generated PDF/PPTX files.

**Migration note:** the image runs migrations on startup. That is safe for this
single-replica release. With multiple backend replicas, run migrations once as a
separate release job before rolling replicas; concurrent `alembic upgrade` is
not a multi-replica migration strategy.

## 5. Put Caddy in front

```bash
DOMAIN='<your-domain>'
sed "s/souly.example.com/$DOMAIN/" deploy/Caddyfile.example \
  | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo systemctl enable --now caddy
sudo systemctl reload caddy
sudo journalctl -u caddy -n 50 --no-pager
```

Caddy obtains TLS automatically. Only 80/443 should be open; do not publish
3000/8000. Verify:

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/health/db
curl -fsSI https://<your-domain>/
```

`/health` is liveness; `/health/db` must return `{"status":"ok","database":"connected"}`.

## 6. Post-deploy smoke tests

- [ ] Open `https://<your-domain>` and confirm the login page.
- [ ] Register user A; receive and open the confirmation email.
- [ ] Log in, refresh, confirm the session persists, log out, log in again.
- [ ] Create/use a workspace.
- [ ] Upload a CSV; confirm Ready, profile and preview.
- [ ] Ask a question; confirm SQL validation, execution, result, chart and
      evidence; refresh and reopen the analysis.
- [ ] Export CSV/XLSX; confirm the downloaded file matches the persisted result.
- [ ] Create a second account (user B) in a separate browser/profile.
- [ ] Run the live isolation script with both access tokens (never paste tokens
      into chat).
- [ ] Create a report and export PDF/PPTX.
- [ ] Confirm `/health` and `/health/db` after the smoke run.
- [ ] Confirm the AI provider is live; if AI is intentionally disabled, verify
      the clean `AI_NOT_CONFIGURED` state instead.

Live two-user check:

```bash
cd /opt/souly/backend
SOULY_BACKEND_URL=http://127.0.0.1:8000 \
SOULY_API_KEY='<from-server-env>' \
SOULY_USER_A_TOKEN='<user-A-access-token>' \
SOULY_USER_B_TOKEN='<user-B-access-token>' \
.venv/Scripts/python.exe ../scripts/live_workspace_isolation.py
```

On Linux use `.venv/bin/python`. The script creates and removes one dataset per
user; it verifies cross-workspace read, rename and delete return 404 and that a
blocked mutation does not change the owner's dataset.

## 7. Gemini live check (only if a key exists)

```bash
cd /opt/souly/backend
SOULY_LIVE_AI=1 GEMINI_API_KEY='<key>' AI_PROVIDER=gemini \
  .venv/bin/python -m pytest tests/test_live_ai_smoke.py -s -q
```

The key must remain server-side. If `GEMINI_API_KEY` is absent, mark Gemini
**BLOCKED - external credential required**; do not claim a live Gemini result.
The same principle applies to email: without SMTP, password reset is
operator-issued (`app.auth_admin`), and self-service reset is not verified.

## 8. Backup and restore

PostgreSQL:

```bash
mkdir -p /var/backups/souly
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  | gzip > "/var/backups/souly/souly-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
```

Also back up the `exports` volume (or the chosen object-storage bucket). Test a
restore into a disposable database before relying on the backup. Never run a
destructive restore against the live database without explicit approval.

## 9. Rollback

- [ ] Keep the previous release commit and image tags.
- [ ] Keep a pre-deploy database backup.
- [ ] Roll back the application image first; only downgrade migrations with a
      tested backup and an explicit migration plan.
- [ ] Re-run `/health`, `/health/db`, login and dataset smoke tests after
      rollback.

## 10. CI/CD status and remaining release gates

Current repository CI (`.github/workflows/ci.yml`) runs:

- backend migrations on an empty database, `alembic check`, downgrade/upgrade
  round trip, pytest and `pip-audit -r requirements.txt`;
- frontend Vitest, TypeScript, ESLint, production build and npm production
  audit;
- gitleaks secret scan.

It also validates Compose and builds both production images, but does **not**
start services, run deployment smoke tests, or deploy. The separate local
verification pass built and ran the images and is recorded in
`docs/deployment/DEPLOYMENT.md`; no public deployment has occurred.

External release blockers must remain visible:

1. Live browser sign-in and two-account isolation on the deployed origin not
   yet verified (covered by automated tests only).
2. No Gemini key: Gemini live smoke not run.
3. No production PostgreSQL instance or deployment access: production
   deployment not performed.
4. No public host/domain/TLS: the deployed-origin smoke tests are not run.

## Final launch decision

Do not announce a public launch until:

- [ ] Registration/login/password reset/logout and two-user isolation pass on
      the deployed origin.
- [ ] The chosen AI provider is live-verified or explicitly disclosed as
      disabled.
- [ ] PostgreSQL backups and a restore test exist.
- [ ] Caddy/TLS, firewall and loopback port binding are verified.
- [ ] The post-deploy smoke checklist above is complete.
