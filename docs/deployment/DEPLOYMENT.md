# Souly AI - Deployment and Production Readiness

## Current status

**LOCAL DOCKER STACK VERIFIED - PUBLIC DEPLOYMENT BLOCKED.**

Both production images were built and the complete Compose stack ran locally
on 2026-11-13. PostgreSQL 18, the backend and the frontend all reported healthy;
migrations reached `0016_identity_workspaces` at that time (the application
head is now `0025_email_verification`, and the local database is at
`0024_custom_auth`); health, proxy upload, live AI analysis, conversation
follow-ups, report creation and PDF export all passed.
Restart, `down`/`up` persistence, and a PostgreSQL dump/restore into a fresh
database were also verified.

There is still no public host, domain, TLS certificate, managed PostgreSQL
instance or production auth secret. The local stack is **not** a
production deployment: it uses `AUTH_REQUIRED=false` and local-only data so the
non-auth flows could be exercised without fake identity claims.

The selected first-release architecture and exact commands are in
[RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md): one Linux VM running Docker
Compose behind host Caddy, with Souly's built-in authentication and an
external AI provider.
Only Caddy exposes 80/443; the frontend and backend are loopback-bound.

## Components

- PostgreSQL database.
- FastAPI backend (migrations at startup in the Docker image).
- Next.js frontend, built with `output: "standalone"`.
- Optional external AI provider, file storage, SMTP and shared rate limiting
  infrastructure. Authentication is built in (FastAPI + PostgreSQL); there is
  no external identity provider.

## Required backend environment

| Variable | Requirement |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string (secret) |
| `SOULY_API_KEY` | At least 32 characters in production (secret, server-to-server) |
| `AUTH_JWT_SECRET` | At least 32 characters in production (secret; signs access tokens) |
| `EMAIL_PROVIDER`, `EMAIL_FROM`, `SMTP_*` | Optional; enables self-service password reset and email confirmation |
| `AUTH_REQUIRE_EMAIL_VERIFICATION` | Optional; requires `EMAIL_PROVIDER` |
| `AUTH_REQUIRED=true` | Required in production |
| `CORS_ORIGINS` | **Required in production**: explicit comma-separated origins; no wildcard; HTTPS outside localhost |
| `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL` | OpenAI-compatible provider, or Gemini variables |
| `SOULY_BOOTSTRAP_OWNER_EMAIL` | Owner of pre-identity rows (migration 0016) |
| `MAX_UPLOAD_SIZE_MB`, `MAX_REQUEST_BYTES`, `MAX_QUERY_ROWS`, `MAX_QUERY_EXECUTION_SECONDS`, `MAX_RESULT_BYTES` | Resource limits |
| `TRUST_PROXY_HEADERS` | `true` behind the Next.js BFF (the Compose default); Caddy must overwrite `X-Forwarded-For` |
| `TRUSTED_PROXY_IPS` | Optional comma-separated IPs/CIDRs allowed to supply `X-Forwarded-For`; empty = loopback + private ranges |
| `EXPORT_STORAGE_DIR` | Writable export storage |
| `PUBLIC_BASE_URL` | **Required in production**: exact browser origin used in share/email links |

Never put `SOULY_API_KEY`, `AUTH_JWT_SECRET`, `DATABASE_URL`, AI keys or SMTP credentials in
`NEXT_PUBLIC_*` variables.

## Required frontend environment

Server-only:
- `SOULY_BACKEND_URL`
- `SOULY_API_KEY`
- `SOULY_MAX_REQUEST_BYTES`
- `SOULY_GUEST_ACCESS` (must match the backend's `GUEST_ACCESS_ENABLED`)
- `SOULY_COOKIE_SECURE` (optional override; session cookies are `Secure`
  automatically when `NODE_ENV=production`)

There are no `NEXT_PUBLIC_*` values. Session tokens stay in HttpOnly cookies
set by the Next.js server.

## Production checks

- `ENVIRONMENT=production` fails startup if the API key or `AUTH_JWT_SECRET`
  is short, auth is not required, auth rate limiting is off, or CORS is
  wildcard/empty.
- `/health` is liveness; `/health/db` verifies database connectivity and returns
  503 when unreachable.
- `/docs`, `/redoc` and `/openapi.json` are disabled when `ENVIRONMENT=production`.
- Security headers are sent by the frontend (nosniff, frame denial, referrer and
  permissions policy) and by Caddy (HSTS, CSP); `X-Powered-By` is disabled.
  The CSP allows Next.js inline bootstrap scripts/styles but pins images,
  fonts, connections and workers to this origin.
- Run `alembic upgrade head` before serving traffic (the image also does this).
- Terminate TLS at the proxy and forward the correct host/protocol.
- Set `PUBLIC_BASE_URL` to the exact production origin; password-reset and
  confirmation links point at `/reset-password` and `/verify-email` there.
- Use a single backend process and a single Next.js instance. Production
  refuses to start when `WEB_CONCURRENCY`/`UVICORN_WORKERS` is greater than 1;
  see [Single-instance architecture](#single-instance-architecture).
- Verify registration, login, refresh, logout, password reset, workspace
  switching and cross-workspace denial after deployment. Activate accounts
  that predate Souly passwords with
  `python -m app.auth_admin issue-activation-link --email ...` (or "Forgot
  password" once email is configured).
- Verify upload, profile, analysis, persistence, export, dashboard and report
  flows on the deployed origin.
- Confirm no secrets or source maps are exposed in public assets.

## Single-instance architecture

Souly v1 runs as **one backend process and one Next.js server**. Several
correctness guarantees depend on process-local state, so a second worker or
replica is not merely slower: it changes behaviour.

| Concern | Code | Process-local state | Effect of a second process |
| --- | --- | --- | --- |
| General API rate limit | `app/main.py` (`app.state.rate_limiter`), `SlidingWindowRateLimiter` in `app/http_security.py` | Sliding-window buckets | The configured limit multiplies by the number of workers; one client's burst is spread across buckets. |
| Auth rate limits | `app/auth_rate_limit.py` (`_limiters`, `FailureThrottle`) | Per-client buckets, per-email failed-login throttle, per-address auth-email cap | Per-email brute-force protection weakens by the worker count; the email-send cap can be exceeded once per worker. |
| Report scheduler | `app/main.py` `start_report_scheduler` → `ReportScheduleService.run_due_schedules` | One asyncio loop per process | Every process delivers the same due schedules: duplicate exports and duplicate emails to recipients. |
| Guest cleanup | `app/main.py` `start_guest_purge_loop` → `guest.service.sweep_expired` | Loop per process | Two loops race over the same expired sessions. The fenced purge uses advisory locks, so it fails rather than corrupting data, but ticks log failures and work is duplicated. |
| Startup migrations | `backend/Dockerfile` entrypoint (`alembic upgrade head`) | One migration run per container | Concurrent DDL against the same database; run migrations once, as a separate job, if a second container ever exists. |
| BFF refresh coordination | `frontend/src/lib/auth-session.ts` (`refreshes` map) | In-flight rotation per refresh-token hash | Two instances each rotate the same rotating token. The backend treats reuse as theft and revokes the session, so users are signed out mid-session. |
| BFF guest bootstrap | `frontend/src/lib/guest-bootstrap.ts`, coordinator instance in `app/api/backend/[...path]/route.ts` | In-flight map + short cookie cache | One guest session per instance instead of one per browser tab, leaving orphaned guest rows. |
| Overview TTL cache | `app/services/dataset_overview_service.py` (`_cache`) | 120-second cache | Only a lower hit rate; no correctness impact. |
| Tracing client | `app/observability/tracing.py` (`_client`) | One Langfuse client per process | Intended per-process behaviour; no impact. |

The two that must not be duplicated are **refresh rotation** (it logs users
out) and the **report scheduler** (it emails the same report twice). The rate
limiters fail safe but stop being the limit they claim to be.

Enforcement: `Settings.web_concurrency` reads `WEB_CONCURRENCY` /
`UVICORN_WORKERS` and production refuses to start with a value above 1; the
backend image passes `--workers 1` explicitly and the frontend image runs a
single `node server.js`. Scale-out is deliberately out of scope for v1 and
needs no new infrastructure today: it would require sticky sessions for the
BFF, a shared rate-limit store and a single scheduler leader (for example a
PostgreSQL advisory lock). No Redis or other distributed component is
introduced.

## Request timeouts

Every hop is bounded. Outer bounds are set at or above the inner ones so a
legitimate slow analysis completes, while a hung component fails with a clear
error instead of holding a connection.

| Hop | Bound | Configured in |
| --- | --- | --- |
| Client → Caddy headers / body / idle | 20s / 5m / 5m | `deploy/Caddyfile.example` global `servers { timeouts }` |
| Caddy → Next.js | dial 5s, response headers 660s, keepalive 30s | `deploy/Caddyfile.example` `transport http` |
| Next.js BFF → FastAPI (data/API calls) | 660s (504 `BACKEND_TIMEOUT`) | `frontend/src/lib/auth-session.ts`, `SOULY_BACKEND_TIMEOUT_MS` |
| Next.js BFF → FastAPI (login, refresh, reset, guest bootstrap) | 15s | `AUTH_TIMEOUT_MS` in `frontend/src/lib/auth-session.ts` |
| FastAPI → PostgreSQL connect / pool acquire | 10s / 15s | `DB_CONNECT_TIMEOUT_SECONDS`, `DB_POOL_TIMEOUT_SECONDS` |
| FastAPI → PostgreSQL query | 30s (`statement_timeout`), plus guest fence timeouts | `MAX_QUERY_EXECUTION_SECONDS`, `app/services/sql_execution_service.py`, `app/guest/fence.py` |
| FastAPI → AI provider | 60s per attempt, 2 retries | `AI_TIMEOUT_SECONDS`, `AI_MAX_RETRIES` |
| FastAPI → SMTP | 30s | `app/notifications/email.py` |
| Whole investigation | 600s wall clock | `MAX_INVESTIGATION_RUNTIME_SECONDS` |
| Container shutdown | 30s graceful | `--timeout-graceful-shutdown` in `backend/Dockerfile` |

Keep the ordering intact when changing values: `MAX_INVESTIGATION_RUNTIME_SECONDS`
< `SOULY_BACKEND_TIMEOUT_MS` <= Caddy's `response_header_timeout`. Raising the
BFF timeout without raising Caddy's cuts long analyses off at the edge with a
proxy error instead of the application's message. Auth endpoints use a fixed
15-second bound because they must answer quickly and never run AI work.

## Docker

Existing `docker-compose.yml` runs PostgreSQL, an auto-migrating backend and the
frontend. Supply secrets through the environment, not committed files. The
frontend image needs no build-time values; pass server values at runtime.

PostgreSQL 18 persists data in `/var/lib/postgresql/18/docker`; the Compose
volume must be mounted at `/var/lib/postgresql` (not the pre-18
`/var/lib/postgresql/data` path). Backend and frontend ports are bound to
`127.0.0.1`; Caddy is the only public listener. The backend image applies
migrations at startup through `python -m app.migrate`, which takes a
PostgreSQL advisory lock before running `alembic upgrade head` (see
[Migration execution safety](#migration-execution-safety)). That suits this
single-replica release; multi-replica deployments should run migrations as a
separate release job instead.

Keep `POSTGRES_USER` and `POSTGRES_DB` consistent with an existing `pgdata`
volume. Changing either value later does not rename the existing role or
database; use a fresh volume for a new database identity.

The frontend has a healthcheck that requests its login page through the
container hostname (the Next standalone server binds there, not loopback).
`docker compose ps` should show all three services as `healthy` before routing
traffic to them.

### Verified local commands

```bash
cp .env.example .env              # replace every placeholder before use
docker compose --env-file .env config -q
docker compose --env-file .env build backend frontend
docker compose --env-file .env up -d
docker compose --env-file .env ps
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/health/db
curl -fsS http://127.0.0.1:3000/api/backend/datasets
```

The local verification pass used a disposable environment file with
`AUTH_REQUIRED=false` and the live AI key, not `.env.example`. Do not use
`.env.example` values for a public host; supply the real environment through a
mode-600 `.env` or the platform secret store.

### Backups

`deploy/backup.sh` produces an encrypted, checksummed backup set and
`deploy/restore-verify.sh` proves it restores. Nothing is uploaded
automatically.

| Asset | Backup method | Restore |
| --- | --- | --- |
| PostgreSQL | `pg_dump -Fc` through `deploy/backup.sh` | `deploy/restore-verify.sh` into a throwaway DB |
| Export files (`exports` volume, `/srv/app/storage`) | `tar.gz` through `deploy/backup.sh` | extract into the backend's storage directory |
| Configuration and secrets | platform secret store / mode-600 `.env` | re-provision from the secret store; never part of a dump |

Each run writes `daily/<UTC timestamp>/` containing `database.dump.age`,
`exports.tar.gz.age`, their `.sha256` files and a `manifest.txt` with the
Alembic revision, representative row counts and checksums.

```bash
# On the Docker host, from the repository root. `/etc/souly/backup.env` is
# mode 600, owned by the deploy user, and defines BACKUP_ROOT and BACKUP_AGE_RECIPIENT.
set -a; . /etc/souly/backup.env; set +a
./deploy/backup.sh

# Monthly verification: restores into souly_restore_check_<timestamp>,
# checks revision and counts against the manifest, then drops it.
./deploy/restore-verify.sh "$(find "$BACKUP_ROOT/daily" -name 'database.dump.age' | sort | tail -1)"
```

Schedule (server time UTC):

```cron
30 2 * * *  cd /opt/souly && set -a && . /etc/souly/backup.env && set +a && ./deploy/backup.sh >> /var/log/souly-backup.log 2>&1
0  5 1 * *  cd /opt/souly && set -a && . /etc/souly/backup.env && set +a && ./deploy/restore-verify.sh "$(find "$BACKUP_ROOT/daily" -name 'database.dump.age' | sort | tail -1)" >> /var/log/souly-restore-verify.log 2>&1
```

- **Retention:** 7 daily sets and 4 weekly sets (the Sunday run is copied to
  `weekly/<ISO week>`). Older sets are pruned by name pattern only; the script
  never deletes anything it did not create.
- **Encryption:** every artifact is encrypted with `age` to
  `BACKUP_AGE_RECIPIENT`. The private identity stays offline (secret manager or
  a root-only file) and is required to verify or restore; the public key alone
  is enough to back up. Rotate the keypair by creating a new recipient and
  keeping the old identity until its backups expire.
- **Credentials:** the database password comes from the Compose `.env`; it is
  never passed on a command line, logged, or written into the manifest.
  `BACKUP_ROOT` must be mode 700 and `/etc/souly/backup.env` mode 600, both
  owned by the deploy user (never world-readable, never in the repository).
- **Off-host:** sync `$BACKUP_ROOT` to a different machine/provider account with
  `rsync -a /var/backups/souly/ backup@offhost:/srv/backups/souly/` (or a
  restic/Borg repository), then verify the remote checksums. Backups must not
  share a disk, account or provider with the database they protect.
- **Integrity:** set `BACKUP_AGE_IDENTITY` during the nightly run to have the
  script decrypt and open the archive with `pg_restore --list` immediately.
  The monthly run restores the newest set completely.

### Restore procedure

For a real recovery, never restore over the live `souly` database:

1. Stop writers: `docker compose stop frontend backend`.
2. Restore into a new database (for example `souly_recovered`) and validate it
   with the checksum, revision and counts exactly as `restore-verify.sh` does;
   set `KEEP_RESTORE_DB=1` to keep that database for inspection.
3. Point `DATABASE_URL` at the recovered database (or, with the stack stopped,
   rename `souly` to `souly_broken` and the recovered database to `souly` after
   terminating connections), then start `db`, `backend` and `frontend`.
4. Run `/health/db`, sign in and open a dataset and a report before resuming
   traffic. Keep the old database and the backup until the recovery is signed
   off.
5. Extract export files into the backend storage path with
   `age -d -i "$BACKUP_AGE_IDENTITY" exports.tar.gz.age | docker compose exec -T backend tar -C /srv/app/storage -xzf -`
   (stop the backend first; keep the previous volume until verified).

A disposable verification on 2026-12-08 migrated a database from
`0024_custom_auth` to `0025_email_verification`, produced a 116,577-byte
`pg_dump -Fc`, restored it into a second disposable database, matched every
count and logged in against the restored copy. The main database was not
dumped, restored or modified.

### Database migrations

The application migration head is `0025_email_verification`; it adds one
nullable `users.email_verified_at TIMESTAMP WITH TIME ZONE` and nothing else.
The deployed local database is at `0024_custom_auth`. Existing accounts start
unverified (`NULL`) and keep their ids, emails, memberships, datasets and
reports. Verification tokens are stateless signed JWTs, so no table is added.

If `AUTH_REQUIRE_EMAIL_VERIFICATION=true`, existing accounts are blocked from
password sign-in until they verify their address or complete a password reset
(a completed reset marks the address verified). Deploy with the flag `false`
and send verification links before enabling it, or accept that every existing
user must verify first.

Alembic stores the URL from `DATABASE_URL`; run commands inside the backend
image. Inspect the exact DDL without applying it:

```bash
docker compose run --rm --entrypoint alembic backend upgrade 0024_custom_auth:0025_email_verification --sql
```

### Production migration procedure

1. **Maintenance mode.** `docker compose stop frontend` so users cannot write,
   while leaving PostgreSQL and the backend up for the export archive. Record
   the current revision and representative counts with a read-only query.
2. **Back up.** Run `deploy/backup.sh`; confirm the manifest revision/counts,
   verify the checksum, and copy the set off-host. Do not continue without a
   verified restore point.
3. **Stop the backend.** `docker compose stop backend` so no application
   connection can write during the DDL.
4. **Rehearse.** Restore the backup with `KEEP_RESTORE_DB=1` and apply
   `alembic upgrade head` to that throwaway database, then re-check revision,
   column nullability and counts. Drop it afterwards.
5. **Apply.** With the application stopped:
   `docker compose run --rm --entrypoint python backend -m app.migrate`
   (advisory-locked) or `docker compose run --rm --entrypoint alembic backend upgrade head`.
6. **Verify schema.** Confirm `alembic_version` is `0025_email_verification`,
   `users.email_verified_at` is nullable `timestamptz`, table counts are
   unchanged, and `docker compose run --rm --entrypoint alembic backend check`
   reports no new operations.
7. **Smoke test authentication.** Start the backend, confirm `/health` and
   `/health/db`, then register/sign in a disposable test account, call
   `/auth/me`, refresh once, and remove the test account afterwards.
8. **Resume.** Start the frontend, confirm the proxy and an existing account's
   sign-in, then keep the pre-migration backup for at least one full backup
   cycle.

**Rollback limits.** The previous application image works without the new
column, so rolling the image back is safe. `alembic downgrade 0024_custom_auth`
drops `users.email_verified_at` and therefore every verification timestamp;
use it only in maintenance mode after a fresh verified backup. Restoring the
pre-migration dump is the fallback and discards writes made after that dump.

### Production database safety checklist

- [ ] Confirmed target with `select current_database(), version_num from
      alembic_version`; never assume the connection string is production.
- [ ] Frontend stopped before the backup and backend stopped before the DDL
      (or the site is explicitly in maintenance mode).
- [ ] Fresh backup exists, checksum matches, `pg_restore --list` succeeds, and
      a copy is off-host.
- [ ] Migration was rehearsed against a restore of that backup.
- [ ] No other migration job is running (single backend replica or one-off
      container only). The startup advisory lock serializes accidental
      concurrency, but it is not a substitute for a single controlled run.
- [ ] Post-migration revision, column definition and row counts verified.
- [ ] Auth smoke test passed on the migrated database.
- [ ] Rollback path and pre-migration backup documented and reachable.
- [ ] `souly` was never restored over in place; recovery uses a new database.

## Container resources and logs

Every Compose service is bounded, so one runaway request cannot take the whole
VM down and logs cannot fill the disk.

| Service | `mem_limit` | `cpus` | Why |
| --- | --- | --- | --- |
| `db` | 1 GB | 1.0 | Query work is `statement_timeout`-bounded; shared buffers stay small on a single VM. |
| `backend` | 2 GB | 2.0 | Uploads (`MAX_CONCURRENT_UPLOADS`), profiling, PDF/PPTX rendering (matplotlib/PPTX) and AI orchestration run here. |
| `frontend` | 768 MB | 1.0 | Next.js serves pages and proxies; no rendering happens here. |

Logging uses the `json-file` driver with `max-size: 10m` and `max-file: 3` per
service (about 30 MB maximum each, oldest rotated out automatically). Caddy
runs on the host, outside Compose: rotate `/var/log/caddy/*.log` with logrotate
or bound it with `systemd` `MemoryMax=` if the host needs the same protection.

Adjusting limits: override the variables in `.env` (`BACKEND_MEM_LIMIT`,
`BACKEND_CPUS`, `DB_MEM_LIMIT`, `DB_CPUS`, `FRONTEND_MEM_LIMIT`,
`FRONTEND_CPUS`) and re-run `docker compose up -d`. Raise
`BACKEND_MEM_LIMIT` before raising `MAX_UPLOAD_SIZE_MB` or
`MAX_CONCURRENT_UPLOADS`: memory per upload scales with file size (see
[Upload memory](#upload-memory)). A container killed for memory shows
`OOMKilled` in `docker inspect --format '{{.State.OOMKilled}}' <container>`.

## Upload memory

Where a file lives while it is uploaded:

1. Starlette spools the multipart upload to a temporary file beyond ~1 MB, so
   the raw request is not fully in memory.
2. `_read_upload` then reads it once into `bytes`, bounded by
   `MAX_UPLOAD_SIZE_MB` (50 MB default, +1 byte to detect oversize) and rejects
   a larger file with `FILE_TOO_LARGE` without buffering it.
3. Pandas parses that buffer: roughly 2–4× the file size for CSV and up to
   ~10× for XLSX worksheets, plus profiling and the `COPY` load add another
   copy while the dataset table is built.

Streaming was deliberately not adopted for v1: ingestion needs a complete
parse (pandas DataFrame) and the load path is a single `COPY`, so chunked
streaming would mean re-architecting ingestion and profiling, not just the
route.

Instead the parse step is gated: at most `MAX_CONCURRENT_UPLOADS` (default 2)
run at once, and a request that arrives when every slot is busy gets
`429 UPLOAD_BUSY` with `Retry-After: 10` rather than queueing more memory.

Documented budget: worst case ≈ `MAX_CONCURRENT_UPLOADS × MAX_UPLOAD_SIZE_MB × 10`
= 2 × 50 MB × 10 = **1 GB** for parsing, inside the 2 GB backend limit that
also serves exports and AI work. Typical CSV uploads use a small fraction of
that. Lower `MAX_CONCURRENT_UPLOADS` to 1 on a smaller VM; raise
`BACKEND_MEM_LIMIT` before raising either upload setting.

## Migration execution safety

The image applies migrations at container start, which is correct for the
single-replica v1 design: one container, one migration run. Because
`alembic upgrade head` itself has no cross-process lock, the entrypoint uses
`python -m app.migrate`, which:

1. opens one autocommit connection and waits for a PostgreSQL advisory lock
   (`LOCK_KEY` in `app/migrate.py`), bounded by
   `MIGRATION_LOCK_TIMEOUT_SECONDS` (300 s default);
2. runs `alembic upgrade head` while holding it;
3. releases the lock, then starts uvicorn.

A second container therefore waits for the first and then finds the schema at
head, applying nothing. A wait beyond the timeout exits non-zero with
`migration_lock_timeout` in the log instead of racing DDL. No service is
introduced: the lock lives in the database being migrated.

The manual release path still works and keeps the same safety when used through
the module:

```bash
docker compose run --rm --entrypoint python backend -m app.migrate
# or, unaffected by the lock, for an explicit offline-style step:
docker compose run --rm --entrypoint alembic backend upgrade head
```

Keep the production migration procedure below for any real release; the lock
prevents a race, it does not replace a verified backup or a rehearsal.

## Export retention

`EXPORT_RETENTION_DAYS` defaults to `0`, which keeps every generated export
forever. When set (for example 30), an in-process loop started at boot runs
`app.reports.retention.purge_expired_exports()` every
`EXPORT_CLEANUP_INTERVAL_SECONDS` (default 21,600 s = 6 h).

It removes a file only when all of these hold:

- the export row is `completed` and older than the window;
- the stored file is also older than the window (mtime check);
- no `report_deliveries` row references the export (scheduled email history);
- it is not the newest completed export of its report.

Failures to delete a file are logged (`export_cleanup_failed`) and counted;
the tick continues and retries on the next run. Export history rows are never
deleted, so a report keeps its list; downloading a removed file answers 410
with "generate a new export" (`REPORT_EXPORT_FAILED`).

Run it once by hand after changing the policy:

```bash
docker compose run --rm --entrypoint python backend -c "from app.database import SessionLocal; from app.reports.retention import purge_expired_exports; from app.storage.files import get_file_storage; db = SessionLocal(); print(purge_expired_exports(db, get_file_storage(), 30)); db.close()"
```

## Deployment sequence

1. Provision PostgreSQL; generate `SOULY_API_KEY` and `AUTH_JWT_SECRET`.
2. Set backend/frontend environment values and secrets in the hosting platform.
3. Apply migrations with the production migration procedure above.
4. Start the backend; verify `/health` and `/health/db`.
5. Build and start the frontend; verify the proxy reaches the backend.
6. Configure the exact CORS origin and `PUBLIC_BASE_URL`.
7. Run authenticated smoke tests and two-account isolation checks.
8. Run an upload -> analysis -> export journey on the deployed origin.
9. Only then publish/invite users.

## External blockers

- No hosting/domain credentials.
- No managed PostgreSQL production instance.
- No production `AUTH_JWT_SECRET` or email provider configured.
- No SMTP or shared rate-limit infrastructure.
- No live deployment or production TLS verification.

## Rollback

- Keep the previous application image and the verified pre-migration backup.
- Rolling the application image back is safe: the code ignores
  `users.email_verified_at`.
- `alembic downgrade 0024_custom_auth` drops the column and all verification
  timestamps; run it only in maintenance mode after a fresh verified backup.
- Restoring a dump is the last resort and loses writes made after it. Restore
  into a new database, validate, then switch; never restore over `souly`.
- Export files are stored outside PostgreSQL; preserve `EXPORT_STORAGE_DIR`
  and back up the `exports` volume.
- Rotating a share token revokes prior links; deleting a site would be a
  separate destructive action and was not performed.
