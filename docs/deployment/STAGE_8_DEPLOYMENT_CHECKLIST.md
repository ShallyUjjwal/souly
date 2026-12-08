# Stage 8 — Deployment Preparation Checklist

Status: **PREPARATION ONLY. Nothing here has been executed.** No infrastructure, DNS, production database, migration, image push or deployment has been touched, and none will be until you give explicit approval for the specific step (see section 7).

Sources: `docs/deployment/DEPLOYMENT.md` (procedures), `docs/testing/STAGE_7_BROWSER_E2E_REPORT.md`, the Stage 5 audit, `docker-compose.yml`, `deploy/Caddyfile.example`, `deploy/backup.sh`, `deploy/restore-verify.sh`, `backend/.env.example`, `frontend/.env.example`.

## 1. Readiness snapshot

| Area | State | Evidence |
|---|---|---|
| Backend tests | 1463 passed, 26 skipped (live-provider, opt-in), 0 failed | Stage 7 |
| Frontend | 366 tests, `tsc`, lint (0 errors), production build all pass | Stage 7 |
| Browser E2E | PARTIAL: all core journeys pass; items below not verified | Stage 7 |
| Live Groq / Langfuse | Verified live in Stages 3-4; Groq rate-limited on later tries | Stages 3, 4, 7 |
| Compose config | Valid with required variables | Stage 5 |
| Migrations | Clean upgrade to `0025_email_verification`, idempotent, single head, no drift (disposable DB) | Stage 5 |
| Production config guards | Reject auth off, short JWT secret, wildcard CORS, http public URL, missing API key | Stage 5 |
| Backup / restore | DB dump/restore mechanics verified; encrypted round trip **not run** | Stage 5 |
| Docker image build, Caddy, `age` | **Not run** (no Docker engine, Caddy or `age` on the dev machine) | Stage 5 |

Known open defects: none Critical/High. Ten Low observations are listed in the Stage 7 report (O1-O10).

## 2. Items that block a real deployment (must be closed first)

| # | Blocker | Owner | How to close |
|---|---|---|---|
| B1 | No hosting target, domain or DNS access | You | Decide host (single Linux VM with Docker per `DEPLOYMENT.md`), domain, registrar access |
| B2 | No production PostgreSQL | You / host | Use the Compose `db` service on the VM, or a managed PostgreSQL 18 instance |
| B3 | PARTIAL (Stage 8): images build and a throwaway stack runs healthy locally; real VM run still pending | Us (on a Docker host) | Build both images, bring up the stack on a staging VM, check health checks |
| B4 | PARTIAL (Stage 8): Caddyfile bug fixed and validated, proxy headers confirmed; real TLS issuance pending | Us (on the VM) | `caddy validate`, then real TLS issuance for the domain |
| B5 | Encrypted backup round trip never run (`restore-verify.sh` checksum bug fixed in Stage 5 but not exercised with real `age`) | Us (on the VM) | Install `age`, run `backup.sh` then `restore-verify.sh`, confirm PASS |
| B6 | No email provider; password reset and email verification unverified | You | Pick SMTP/provider; or deploy with `AUTH_REQUIRE_EMAIL_VERIFICATION=false` and accept that reset email will not send |
| B7 | Production secrets do not exist yet | You | Generate `SOULY_API_KEY` and `AUTH_JWT_SECRET` (>= 32 chars each) in the host's secret store; never in git |
| B8 | AI quota | You | Confirm Groq plan/rate limits are adequate for expected use; real-AI report/analysis journey should be re-run once capacity is available |
| B9 | Off-host backup destination | You | Choose where `BACKUP_ROOT` is synced (the script never uploads) |

## 3. Decisions needed from you

1. Hosting target and domain name (replaces `souly.example.com`).
2. New empty production database vs migrating existing data. The local `souly` database is at revision `0024_custom_auth` with 2,068 rows; it appears to be a development database. Recommendation: start production with a **new** database and do not copy it, unless you tell us otherwise.
3. `GUEST_ACCESS_ENABLED`: default is false and production validation allows true. Recommendation: keep false.
4. `AUTH_REQUIRE_EMAIL_VERIFICATION`: true only if an email provider is configured and working; otherwise false.
5. AI provider: Groq via the OpenAI-compatible provider (Gemini is implemented but unverified). Confirm key ownership and plan.
6. Langfuse: enable in production, and whether `LANGFUSE_CAPTURE_CONTENT` should be true (prompts containing user data would go to a third party) or false. Recommendation: false for production.
7. Staging first? Recommendation: deploy to a staging VM before production.

### 3a. Decisions recorded (2026-12-08)

| Decision | Answer | Consequence |
|---|---|---|
| Hosting | Staging VM with Docker (Compose + Caddy) first | Staging rehearsal comes before production; closes B3-B5 on that VM. Domain name not yet provided (still needed, B1) |
| Database | **Migrate local data** (not the recommended empty start) | See the data-migration steps below; needs gate G4 |
| Email | No email yet | `AUTH_REQUIRE_EMAIL_VERIFICATION=false`; password-reset emails will not send, so reset is unavailable to users until SMTP is configured (B6 stays open as a known limitation) |
| Langfuse | Metadata only | `LANGFUSE_CAPTURE_CONTENT=false`; keys optional |
| Guest access | Not asked; default stays off | `GUEST_ACCESS_ENABLED=false` |

**Data-migration steps (because local data will be carried over; none executed):**
- [ ] Review what is in the local `souly` database (revision `0024_custom_auth`, 2,068 rows) before copying: it may hold test accounts, synthetic or real uploads, and the legacy bootstrap owner. Decide what to keep; remove test accounts rather than carrying them to production.
- [ ] Take a read-only `pg_dump -Fc` of the local database; never alter the local database. Record revision and per-table counts as the reference.
- [ ] Restore into a **new** staging database (never over an existing one), then apply `app.migrate` to reach `0025_email_verification`; verify counts and `alembic check`.
- [ ] Uploaded dataset data lives in per-dataset tables inside the database (included in the dump); generated report exports are files in `EXPORT_STORAGE_DIR` and are **not** in the dump, so decide whether to carry them or regenerate.
- [ ] Accounts keep their password hashes; with email verification off and no SMTP, an existing user who forgets their password cannot reset it. The legacy-account bootstrap path needs the email provider too, so confirm the owner can sign in before launch.
- [ ] Only after staging passes the post-deploy smoke tests, repeat the same procedure for production (separate approval).

## 4. Pre-deployment checklist (nothing executed)

### 4.1 Configuration and secrets
- [ ] Generate `SOULY_API_KEY`, `AUTH_JWT_SECRET` (>= 32 chars), `POSTGRES_PASSWORD`; store in the host secret store.
- [ ] Set `CORS_ORIGINS` and `PUBLIC_BASE_URL` to the exact `https://<domain>` origin (no path, no wildcard).
- [ ] Keep `ENVIRONMENT=production`, `AUTH_REQUIRED=true`, `TRUST_PROXY_HEADERS=true` behind Caddy (backend and frontend bind to 127.0.0.1 only).
- [ ] Set `SOULY_COOKIE_SECURE` only if auto-detection is not wanted (default is secure in production).
- [ ] AI: `AI_PROVIDER`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`; leave Gemini unset.
- [ ] Langfuse keys (optional) and `LANGFUSE_CAPTURE_CONTENT` per decision 6.
- [ ] Email: `EMAIL_PROVIDER`, `EMAIL_FROM`, SMTP settings, or an explicit decision to run without email.
- [ ] Confirm `WEB_CONCURRENCY` stays 1 (in-process rate limit, scheduler and refresh coordination are single-instance; production validation enforces this).
- [ ] Size resources: `BACKEND_MEM_LIMIT` (default 2g), `DB_MEM_LIMIT` (1g), `FRONTEND_MEM_LIMIT` (768m); raise memory before raising `MAX_CONCURRENT_UPLOADS` or `MAX_UPLOAD_SIZE_MB`.
- [ ] No `.env` committed; compare production variables against `backend/.env.example`.

### 4.2 Host and network
- [ ] VM with Docker, Docker Compose, Caddy, `age`, `sha256sum`, GNU `find`/`date` (the backup script uses GNU-only options).
- [ ] Firewall: only 80/443 public; 3000, 8000 and 5432 not reachable from outside.
- [ ] DNS A/AAAA for the domain points at the VM (only after approval, section 7).
- [ ] Caddy installed from `deploy/Caddyfile.example` with the real domain; timeouts unchanged (660 s upstream must stay above `SOULY_BACKEND_TIMEOUT_MS`).

### 4.3 Build and start (staging first)
- [ ] `docker compose config` with the real variables.
- [ ] `docker compose build`; record image digests.
- [ ] `docker compose up -d`; wait for `db`, `backend`, `frontend` to report healthy.
- [ ] `curl` `/health` and `/health/db` on the backend, and `/login` through Caddy over HTTPS.
- [ ] Security headers present (HSTS, CSP, `X-Frame-Options: DENY`); `Server` and `X-Powered-By` removed.

### 4.4 Database and migrations (production DB must be a new or approved target)
- [ ] Confirm target: `select current_database(), version_num from alembic_version`.
- [ ] Follow `DEPLOYMENT.md` "Production migration procedure" and the safety checklist (maintenance mode, verified backup, rehearsal on a restore, advisory-locked `python -m app.migrate`, schema verification, auth smoke test).
- [ ] Final revision must be `0025_email_verification`; `alembic check` clean.
- [ ] Never restore over the live database; recovery restores into a new database.

### 4.5 Backups
- [ ] Generate an `age` key pair; keep the identity file offline (mode 600); put only the public recipient on the host.
- [ ] `/etc/souly/backup.env` (mode 600) with `BACKUP_ROOT` and `BACKUP_AGE_RECIPIENT`.
- [ ] Run `deploy/backup.sh` once, then `deploy/restore-verify.sh` on that artifact: must report PASS (closes B5).
- [ ] Cron: daily backup and monthly restore verification (see `DEPLOYMENT.md`); off-host sync of `BACKUP_ROOT`.
- [ ] Back up the `exports` volume as well as the database.

### 4.6 Post-deploy smoke tests (on the deployed origin, with disposable accounts)
- [ ] Register, log in, log out, refresh; wrong-password message is generic.
- [ ] Two-account isolation: second user gets 404/403 on the first user's report, dataset, analysis and export.
- [ ] Upload CSV, schema save, ask a question (with the real provider), view SQL/chart, add to report, export PDF and PPTX, open both files.
- [ ] Destructive-prompt check: the request is blocked and data intact.
- [ ] Backend-down and rate-limit behaviour observed once.
- [ ] Remove the disposable accounts and data afterwards.
- [ ] Publish or invite users only after all of the above pass (`DEPLOYMENT.md` step 9).

## 5. Rollback plan
- Keep the previous image digest and the verified pre-migration backup.
- Rolling the application image back is safe; the code ignores `users.email_verified_at`.
- `alembic downgrade 0024_custom_auth` drops verification timestamps; only in maintenance mode after a fresh verified backup.
- Last resort is restoring a dump into a **new** database, validating, then switching; writes after the dump are lost.
- Caddy/DNS rollback: revert the Caddyfile and DNS record (only with approval).

## 6. Residual risks to accept or schedule
- Real-AI behaviour through the report UI is unverified (Groq rate-limited during Stage 7); the claim gate is keyword-based and may over- or under-reject.
- Multi-table question, email reset/verification, upload concurrency in the browser, PPTX visual fit and several-KPI export layout were not verified.
- Single-instance design: no horizontal scaling; a VM failure means downtime until restore.
- Langfuse content capture, if enabled, sends prompt content to a third party.
- Low UX items O1-O10 (Stage 7 report) are accepted unless you want them fixed first.
- FastAPI `on_event` deprecation in `app/main.py` (not blocking).
- Git: no commits exist for this work; the repository has a large uncommitted working tree. Decide when and how to commit before any release tagging.

## 7. Approval gates (nothing proceeds without your explicit yes)

| Gate | Action that needs approval |
|---|---|
| G1 | Choose host, domain and provisioning method; create or modify any cloud/VM resource |
| G2 | Any DNS change |
| G3 | Install Caddy/Docker/`age` on a remote host; issue TLS certificates |
| G4 | Create the production database; run any migration on it |
| G5 | Build and push images; start the stack on a host |
| G6 | Create production secrets / provider accounts (email, AI, Langfuse) |
| G7 | Open the site to users |

No gate has been requested or passed. Suggested next step after your answers to section 3: a **staging** deployment (G1, G3, G5, G6 for staging only), which also closes B3-B5.
