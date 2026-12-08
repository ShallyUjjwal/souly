# Stage 8 — Deployment Readiness Report

Scope: deployment preparation only. Nothing was deployed, committed, pushed or migrated in production. The main `souly` database and `.env` were not touched.
All container tests used a throwaway Compose project (`souly_stage8_check`) with random secrets, now removed along with its volumes and network.

## Category results

| # | Category | Result | Evidence / gap |
|---|---|---|---|
| 1 | Production configuration | **PASS** | Startup guards verified in code and live: auth required, JWT secret and API key >= 32 chars, explicit CORS, https base URL, single worker. API docs return 404 in production. API key enforced. Security headers present. Cookies HttpOnly, SameSite=Lax, CSRF cookie Secure in production. Rate limiting active. Request/upload limits configured. |
| 2 | Docker / infrastructure | **PARTIAL** | Both images build; Compose stack (db, backend, frontend) comes up healthy; ports bound to 127.0.0.1; non-root users; memory/CPU limits and log rotation present; persistent volumes. Not exercised: a real VM, real DNS/TLS issuance. |
| 3 | Caddy / TLS | **PARTIAL** | Defect found and fixed: `deploy/Caddyfile.example` had site-level `timeouts` that Caddy rejects; moved to the global `servers` block; now `caddy validate` passes. A real Caddy container proxied the app and returned HSTS, CSP, X-Frame-Options DENY, and no Server header. The app (register, home, data, reports) ran through the proxy with **no CSP violations**. Real certificate issuance is BLOCKED (needs a domain). |
| 4 | Database / migrations | **PASS** (disposable DB) | Fresh database upgraded to head `0025_email_verification` by the entrypoint. Advisory-locked migration runner. Not run on any real production database. |
| 5 | Backup / restore | **PARTIAL** | `backup.sh` and `restore-verify.sh` ran end to end (unencrypted dry run): checksums matched, revision restored, row counts matched. The Stage 5 checksum bug stays fixed. The **age-encrypted round trip is BLOCKED** (`age` not installed here). Off-host sync is not automated. |
| 6 | Application reliability | **PARTIAL** | Health endpoints, DB pool and timeouts, upload concurrency limit, export retention and scheduler are configured and documented. Single worker is a hard constraint. No external monitoring or alerting exists. Real-AI journey was limited by AI quota in Stage 7. |
| 7 | Email flows | **BLOCKED** | No provider. Decision: `AUTH_REQUIRE_EMAIL_VERIFICATION=false`; password reset cannot send mail. |
| 8 | Documentation | **PASS** | `docs/deployment/PRODUCTION_DEPLOYMENT_GUIDE.md` created (names only, no values); `docs/deployment/DEPLOYMENT.md` timeout reference corrected; checklist kept as the gate list. |

## Changes made in Stage 8

- `deploy/Caddyfile.example`: `timeouts` moved to a global `servers {}` block (validated).
- `docs/deployment/DEPLOYMENT.md`: one-line reference corrected.
- `docs/deployment/PRODUCTION_DEPLOYMENT_GUIDE.md`: new.
- `docs/deployment/STAGE_8_DEPLOYMENT_READINESS_REPORT.md`: new.
- Earlier this stage family: `deploy/restore-verify.sh` checksum fix; reports page stale-section fix with a regression test.

## Safety confirmation

- Main `souly` database fingerprint unchanged (rev 0024_custom_auth, 42 tables, 2068 rows at last check).
- No migrations on production, no deployment, no commit or push, no `.env` access, no paid services.
- The two unrelated containers (`eldercare_db`, `souly-audit-db`) were left alone.

## Final release decision

**Ready after specific blockers are resolved.** The application and its deployment artifacts are sound; what remains is owner decisions and one rehearsal on a real host.

### Critical blockers (must clear before any production release)
1. **No hosting target, domain or DNS** (owner decision; gates G1, G2).
2. **Production secrets do not exist** (`SOULY_API_KEY`, `AUTH_JWT_SECRET`, `POSTGRES_PASSWORD`; gate G6).
3. **Encrypted backup round trip not run** with real `age`; **off-host backup destination** not chosen.
4. **Staging rehearsal not performed on a real VM** (real TLS issuance, the data migration from local data, and a full user journey over HTTPS).

### High priority
- Choose an email provider, or consciously accept that password reset and email verification do not work. Public signups without verification invite abuse.
- Confirm AI quota/plan and re-run the real-AI report and analysis journey (Stage 7 left it unverified).
- Add an external uptime/alert check on `/health`.
- Data migration plan for existing local data needs approval (G4) and a row-count verification.

### Low priority
- Registration shows a generic error for rejected emails (Stage 7 O6).
- Anonymous requests produce 401 console noise on stale sessions.
- Run a Windows-free Linux host rehearsal of `backup.sh` as a cron/systemd timer.

### Optional future enhancements (not blockers)
- Horizontal scaling (needs shared rate-limit, scheduler and refresh coordination).
- Managed PostgreSQL, automated off-host backup upload, log shipping.

## Approval gates still open

G1 host/domain, G2 DNS, G3 install Caddy/Docker/age and issue certificates, G4 create production DB and migrate, G5 build and start stack, G6 create secrets and provider accounts, G7 open to users. None has been requested or passed.

**Stopped here. Waiting for your explicit approval before any deployment activity.**
