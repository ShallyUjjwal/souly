# Souly AI — Project Completion Status

Living progress record. Resume from here after an interrupted session.

Statuses: **COMPLETE** (implemented + verified in this repository) · **PARTIAL** ·
**BLOCKED** (external access/configuration required) · **NOT STARTED** ·
**FAILED**.

_Last updated: 2026-11-14_

## Release audit and hardening pass (2026-11-13)

This pass audited the repository against the actual code and test behavior,
without treating prior completion labels as evidence. Changes made:

- **Workspace role escalation fixed:** an admin could previously change an
  owner/admin role or grant owner/admin through
  `PATCH /workspaces/{id}/members/{user_id}`. The service now receives the
  verified actor role and only owners may grant/revoke owner or admin or
  modify an existing owner/admin. The last-owner guard remains. Regression
  tests cover self-promotion, owner demotion and owner-only promotion.
- **SQL isolation hardened:** explicit non-`public` schemas, `SELECT INTO`,
  row-locking selects, sequence functions (`nextval`/`setval`/`currval`/
  `lastval`), `pg_sleep*` and advisory-lock functions are rejected. The
  executor pins `search_path` to `public` in addition to its read-only
  transaction and statement limits. Data-modifying CTEs (a top-level `SELECT`
  containing `INSERT`/`UPDATE`/`DELETE`/`MERGE`) are rejected by the AST walk,
  not left to the read-only transaction alone.
- **Report endpoints repaired:** the malformed `prepare-summary` decorator was
  fixed; the route is now present in OpenAPI and validates the requested block
  belongs to the report and matches the analysis. Broken/unreferenced
  `/analysis-summary` and `/conclusion` implementations were removed. Report
  detail now uses a deterministic verified-evidence executive summary and no
  longer calls an async AI function from a synchronous read. The deterministic
  fallback now includes verified facts for analyses without narrative text.
- **Token logging hardened:** access/error logs redact `/shared/reports/*` and
  `/reports/shared/*` capability paths. The production image disables
  uvicorn's raw access log because the application middleware already logs an
  equivalent, redacted line.
- **Frontend production configuration fails closed:** a missing production
  `SOULY_BACKEND_URL` returns 503 instead of silently calling localhost;
  unknown auth-provider errors return a generic message; redirect paths reject
  backslashes/control characters.
- **Deployment inputs completed:** root `.env.example` documents every value
  Compose requires, backend/frontend `.dockerignore` files exclude secrets and
  build artifacts, and CI now validates Compose and builds both production
  images.

Verification from this pass is recorded in the evidence table below. Live
Supabase/Gemini, managed PostgreSQL and deployment remain externally blocked.

## Local Docker production-stack verification (2026-11-13)

The local Docker engine was started and the production images were built and
run. This is **local single-host verification**, not a public deployment:

- **Images built:** `souly-backend:latest` (778 MB) and
  `souly-frontend:latest` (332 MB).
- **Stack started:** PostgreSQL 18, backend and frontend; all three containers
  report healthy. Backend and frontend publish only on `127.0.0.1`; PostgreSQL
  is not published to the host.
- **Migrations and health:** the backend ran all 16 migrations at startup;
  the database's `alembic_version` contains `0016_identity_workspaces`;
  `/health` and `/health/db` return 200.
- **Proxy and upload:** `GET /api/backend/datasets` through the Next.js proxy
  returned 200; a CSV upload through the proxy returned 201 with a detected
  schema and four rows.
- **Restart and persistence:** the dataset survived `restart backend frontend`
  and a full `down`/`up` cycle with the named `pgdata` volume.
- **Backup and restore:** `pg_dump` produced an 81,436-byte archive; restoring
  it into a fresh temporary database preserved migration head
  `0016_identity_workspaces` and the dataset row; the temporary database was
  dropped.
- **Live AI in the stack:** with the existing server-side Groq-compatible
  configuration, the stack produced a completed aggregation with SQL, four
  rows, insights and a chart. A two-turn conversation completed both turns,
  and a report created from the analysis exported a valid 22,914-byte PDF.
- **Security checks:** cross-origin mutation returned 403; an unsupported file
  type and an empty upload returned 422 with controlled error envelopes; the
  login page rendered without console errors.
- **Frontend healthcheck:** added to Compose; all three services now report
  healthy.

**Still blocked:** a public production deployment requires a host/domain,
Supabase project credentials, TLS termination, and live authenticated
two-account acceptance. No production URL exists.

## Release preparation pass (2026-11-11)

The repository has been reviewed for first-release deployment without adding
product features. Fixed and verified in this pass:

- **Docker persistence blocker fixed:** `postgres:18-alpine` stores data in
  `/var/lib/postgresql/18/docker`; `docker-compose.yml` now mounts `pgdata` at
  `/var/lib/postgresql` instead of the pre-18 `/var/lib/postgresql/data` path.
- **Port exposure reduced:** backend and frontend container ports are bound to
  `127.0.0.1`; the selected single-VM architecture exposes only Caddy on 80/443.
- **Release config completed:** Compose now passes `PUBLIC_BASE_URL` and
  `TRUST_PROXY_HEADERS`; the Caddy example and exact launch steps are in
  `docs/deployment/RELEASE_CHECKLIST.md`.
- **Auth callback reviewed:** registration and recovery use
  `/auth/callback?next=...`; the callback exchanges the Supabase code for a
  cookie session. Site/redirect URLs are documented for local and production.
- **Migration round trip verified:** fresh temporary database upgraded to head,
  `alembic check` passed, downgraded to base, upgraded to head again, then the
  temporary database was dropped. 16 migrations, head `0016_identity_workspaces`.
- **Fail-closed/auth isolation suite:** 25 tests passed (production config,
  CORS, body/rate limits, secret redaction, JWT/config, workspace roles and
  cross-workspace access). Frontend auth helper tests: 2 passed.
- **Compose validation:** `docker compose config -q` passed with dummy values;
  resolved volume target is `/var/lib/postgresql` and both published ports have
  host IP `127.0.0.1`.
- **Repeatable live isolation tool:** `scripts/live_workspace_isolation.py`
  creates one dataset per user, checks list/read/rename/delete isolation and
  cleans up. With no tokens it exits 2 with `BLOCKED`; no values are printed.

Release-prep limitations at that time: the local Docker daemon was unavailable,
so images were not built/run in that pass; live Supabase tokens and a Gemini
key were absent. A later pass on 2026-11-13 built and ran both images (see
above). CI builds the images as a gate but does not run or deploy them.

## Decision record

- The existing architecture is the source of truth; no feature was rewritten or
  replaced with a mock.
- **AI proposes, backend verifies, user decides.** No new path bypasses the AST
  validator, read-only executor or workspace authorization.
- The configured development provider is Groq (OpenAI-compatible). Gemini remains
  implemented but live verification is blocked by a missing key.
- Token streaming and controlled data repair are deliberately deferred to v1.1
  because they need new contracts/approval/audit semantics; adding them quickly
  would weaken the stable verified workflow.
- Anomaly detection was added as a deterministic statistical feature, not an AI
  claim generator.

## Completion summary

- **Repository-achievable v1.0 scope: essentially complete.**
- **Full requested programme (including live integrations, deployment and
  exhaustive browser QA): repository scope is essentially complete; public
  deployment and live Supabase acceptance remain blocked.**
- No live-critical integration is represented as verified when it is not.
- All changes remain **uncommitted**, preserving pre-existing user work.

## Feature status

| Feature | Status | Implementation / evidence | Remaining limitation |
|---|---|---|---|
| CSV/XLSX/XLS ingestion, profiling, preview, deletion | COMPLETE | `backend/app/services/ingestion_service.py`, `profiling_service.py`; API/ingestion tests | File formats limited to supported tabular types |
| Verified single-table analysis | COMPLETE | Planner -> provider -> `sql_validation_service.py` -> `sql_execution_service.py`; 694-test suite | Live model quality is not benchmarked |
| Conversations and follow-ups | COMPLETE | Conversation routers/services, bounded context; API/UI tests | No token streaming |
| Dashboards | COMPLETE | Dashboard services/UI; persistence/reorder tests | No dashboard sharing/export |
| Data models and multi-table joins | COMPLETE | Model/relationship/join-path services, AST JOIN checks; tests | No scheduled derived-data refresh |
| Reports, PDF/PPTX, sharing, schedules | COMPLETE | Report builders/exporters/distribution; tests | Email requires external SMTP |
| AI Analyst investigations | COMPLETE | Bounded planner/runner/workspace; tests | Synchronous, user-initiated only |
| Workspace auth/roles (code) | COMPLETE | JWT verification, membership dependencies, resource authorization; auth/workspace tests | Live Supabase not configured |
| Dataset display-name rename | COMPLETE | `PATCH /datasets/{id}`; `rename_dataset`; modal; backend/frontend tests | Display name only by design |
| Persisted-result CSV/XLSX export | COMPLETE | `analysis_export_service.py`; 7 tests; formula-injection neutralization | In-memory generation; bounded by result limits |
| Data-quality score | COMPLETE | `profiling_service.py`; documented formula/bands; UI caveat; profile tests | Heuristic, not a correctness guarantee |
| Standalone anomaly detection | COMPLETE | `anomaly_service.py`, `POST /datasets/{id}/anomalies`, `anomaly-panel.tsx`; 8 backend + 3 frontend tests | Statistical only; no causal/business confirmation |
| 50-case deterministic evaluation | COMPLETE | `test_evaluation_suite.py`; 53 passing tests | Not a live model-quality benchmark |
| Full responsive browser QA | PARTIAL | 15 rendered captures across 1440/1280/768/390; no page-level overflow | Not every detail route/state or authenticated role visually exercised |
| Security review (repo scope) | COMPLETE | AST/executor/authorization/export/proxy tests; origin bug fixed | No external penetration test |
| Token streaming | NOT STARTED | Deferred to v1.1 | Requires cancellation/idempotent persistence/recovery protocol |
| Controlled data repair | NOT STARTED | Deferred to v1.1 | Requires preview, approval, derived dataset and audit design |
| Live Supabase verification | BLOCKED | No project URL/anon key/JWT credentials | Registration/login/logout/two-account isolation unverified |
| Live Gemini verification | BLOCKED | No `GEMINI_API_KEY` | No real Gemini call |
| Production PostgreSQL | BLOCKED | Local PostgreSQL used for tests/QA | No production instance verified |
| Deployment | BLOCKED | Local Docker stack verified end to end | No public hosting/domain/TLS; nothing public deployed |
| Product/architecture/security/testing/case-study docs | COMPLETE | `docs/` package + README | Live/deployment claims intentionally excluded |

## Automated evidence (2026-11-13 audit pass)

| Check | Result |
|---|---|
| Backend suite | **694 passed, 12 skipped** in 354.94s (2026-11-13 audit rerun) |
| Frontend suite | **174 passed** (20 files) |
| TypeScript (`tsc --noEmit`) | PASS |
| ESLint | PASS |
| Next production build | PASS |
| `pip check` | PASS (2026-11-13) |
| `pip-audit` | PASS (prior 2026-11-11 pass; not rerun) |
| `npm audit --omit=dev --audit-level=high` | PASS — 0 vulnerabilities (2026-11-13) |
| Alembic `check` on migrated temporary DB | PASS — no new upgrade operations |
| Targeted auth/SQL/report/hardening regressions | **101 passed** |
| OpenAPI schema | **88 paths**; prepare-summary present; broken analysis-summary/conclusion removed |
| Release auth/security tests | **25 passed** (prior focused suite; current targeted suite is above) |
| Frontend auth helper tests | **2 passed** |
| Temporary-DB migration round trip | **PASS** (upgrade → check → downgrade → upgrade) |
| `docker compose config -q` | **PASS** (dummy values; loopback ports, Postgres 18 volume path) |
| Docker image build | **PASS — backend 778 MB, frontend 332 MB** |
| Compose stack + container health | **PASS — all three services healthy; loopback ports** |
| Restart/persistence | **PASS — dataset survived restart and down/up** |
| Local PostgreSQL backup/restore | **PASS — 81,436-byte dump restored into a fresh DB** |
| Live Groq-backed analysis in Compose | **PASS — SQL, 4 rows, insights, chart** |
| Conversation/report/PDF in Compose | **PASS — two turns, report export 22,914-byte PDF** |
| Public production deployment | **BLOCKED — no host/domain/TLS/Supabase project** |

Final clean-start production-build regression (after dependency upgrades): a
standalone Next production server plus a fresh backend returned `/health` 200,
`/health/db` 200, frontend 200, proxy `/datasets` 200, same-origin
upload/anomaly 200, and cross-origin anomaly 403; the temporary dataset was
deleted. The production frontend correctly failed closed (503) until a server
API key was supplied.

The 12 skipped backend tests are opt-in live-AI tests. Live Gemini remains
blocked; the configured Groq provider was exercised through the running app.

## Live verification

| Capability | Status |
|---|---|
| Groq-backed analysis | LIVE EXERCISED — local app and Compose stack; SQL validation, execution, persistence, insights, chart |
| Gemini | BLOCKED — external credential required |
| Supabase auth | BLOCKED — no Supabase URL/anon key/JWT project credentials |
| Production PostgreSQL | BLOCKED — no production database verified |
| Deployment | BLOCKED — local Docker stack verified; no public host/domain/TLS |

## Browser QA evidence

Screenshots: [`docs/testing/qa/`](../testing/qa/); script: [`docs/testing/qa/run-qa.mjs`](../testing/qa/run-qa.mjs).

Captured and inspected:
- Home dark/light at 1440x900.
- Dataset overview, data quality, anomalies, rename modal at 1440x900.
- Analysis result at 1280x800.
- Reports, dashboards, models, conversations, not-found at 1440x900.
- Dataset overview at 768x1024.
- Home, dataset overview and anomalies at 390x844.

Observed:
- No page-level horizontal overflow at any captured width.
- Mobile controls stack; the dataset tab strip scrolls intentionally.
- Rename dialog, quality badge and anomaly result render correctly.
- A real medium bug was found in browser QA: Next.js canonicalized the request
  host and the proxy rejected a legitimate same-origin anomaly POST. Fixed by
  comparing Origin to the forwarded Host, with a regression test and live
  `200`/`403` verification.

Not covered: all 21 pages at every width, authenticated login/role matrix,
analysis at mobile, report/dashboard/model detail variants, every
loading/error/empty state, Firefox/Safari, screen readers.

## Security status

- **Critical/high findings:** none identified in the reviewed repository scope.
- **Fixed:** same-host origin check bug (medium integration/security issue).
- SQL injection, stacked statements, DDL/DML, table/column scope, unsafe joins,
  workspace/IDOR, formula injection, upload limits, invalid JWT behavior and
  proxy credential stripping are covered by automated tests.
- Residual risks: in-process rate limiting/scheduler, unverified live Supabase
  policies, no external pentest, no production TLS/header verification.

## Deployment status

Prepared: Docker Compose, 16 chained Alembic migrations, production fail-closed
configuration, health/DB endpoints, standalone Next build, CI workflow.

Not performed: managed PostgreSQL, Supabase project, hosting/domain, TLS,
production secrets, authenticated deployment smoke tests. See
[`docs/deployment/DEPLOYMENT.md`](../deployment/DEPLOYMENT.md).

## Known limitations

- No live Supabase acceptance run (signup, confirmation, refresh, logout,
  two-account isolation, role matrix).
- No live Gemini call.
- No production deployment or production PostgreSQL verification.
- No token streaming.
- No controlled data-repair workflow; source data is never auto-modified.
- Quality score is a documented heuristic, not a statistical guarantee.
- Anomaly detection describes statistical deviation, not a cause or confirmed
  business problem.
- Browser QA is substantial but not exhaustive.
- In-process rate limiter/scheduler are single-worker; shared infrastructure is
  required for multi-worker production.
- No customer counts, revenue, traffic, performance improvement or commercial
  launch claims are made.

## Important changed files

New:
- `backend/app/schemas/anomaly.py`
- `backend/app/services/anomaly_service.py`
- `backend/app/services/analysis_export_service.py`
- `backend/tests/test_anomalies.py`
- `backend/tests/test_analysis_export.py`
- `backend/tests/test_evaluation_suite.py`
- `frontend/src/components/datasets/anomaly-panel.tsx`
- `frontend/src/components/datasets/anomaly-panel.test.tsx`
- `docs/` (product, architecture, AI, security, testing, deployment, case study, QA)

Modified:
- `backend/app/routers/datasets.py` (rename + anomaly endpoint)
- `backend/app/routers/analysis.py` (export)
- `backend/app/schemas/dataset.py`, `schemas/profile.py`
- `backend/app/services/dataset_service.py`, `profiling_service.py`
- `backend/tests/test_datasets.py`, `test_profiling.py`
- `frontend/src/app/datasets/[id]/page.tsx`
- `frontend/src/app/analysis/[id]/page.tsx`
- `frontend/src/components/datasets/dataset-components.tsx`
- `frontend/src/lib/api.ts`, `lib/types.ts`
- `frontend/src/lib/backend-proxy.ts` + test (origin fix)
- `frontend/src/lib/api.test.ts`, `dataset-states.test.tsx`
- `README.md`, `PROJECT_COMPLETION_STATUS.md`

Pre-existing uncommitted work in `backend/app/analysis/planner.py`,
`backend/tests/test_analysis_planner.py` and
`frontend/src/app/conversations/[id]/page.tsx` was preserved.

## Remaining external work

1. Configure Supabase and execute live auth/role/two-account acceptance tests.
2. Configure `GEMINI_API_KEY` and run the opt-in live Gemini smoke suite.
3. Provision production PostgreSQL, deploy, and repeat security/journey checks.
4. Expand browser QA to authenticated/detail/error states.
5. Ship streaming and controlled repair only as designed v1.1 features.
