# Souly AI — Execution Log

**Execution date:** 2026-11-22  
**Host:** Windows 11, workspace: the repository root (`souly/`)  
**Executor:** Coding agent audit session  
**Scope:** Phases 2–6: documentation, local execution, testing, fixes, release readiness

> This log records what was actually run and observed. It separates passed checks, skipped/opt-in checks and blocked external integrations. It does not claim that an unexecuted check passed. Long runs were executed against an isolated audit database; pre-existing databases and services were not modified.

---

## 1. Operating constraints

- Preserve all existing working-tree changes; no `git reset`, `git clean`, force checkout or destructive database operation.
- Do not deploy publicly or migrate production data.
- Do not read or print existing real `.env` secrets.
- Do not modify tests to force a pass.
- Fix only critical/high issues where safe; explain before major changes.
- Treat live Supabase, live AI, SMTP, CI and public hosting as blocked if credentials/infrastructure are unavailable.

No application code was changed to make checks pass during this audit. No test assertions were weakened or skipped. Documentation was added/updated.

---

## 2. Baseline inspection

| Step | Action | Result |
|---|---|---|
| 1 | Read `docs/project-status/PROJECT_DISCOVERY.md`, `docs/project-status/DEVELOPMENT_HISTORY.md`, `docs/README.md`, `docs/deployment/DEPLOYMENT.md`, `docs/testing/TESTING.md`, `PROJECT_COMPLETION_STATUS.md` | Established documented claims/contradictions to verify |
| 2 | Inspected backend app modules, routers, tests, migrations and frontend structure | Confirmed 88 OpenAPI paths, 26 ORM tables, 16 migrations |
| 3 | Checked Git state | Branch `main`, 3 commits, 44 modified tracked files, untracked docs/audit areas; no commits made |
| 4 | Inventoried environment | Node 22.20.0, npm 11.14.1, Python 3.13.7, Docker 28.0.4, PostgreSQL 18.6/18.7 |
| 5 | Verified existing Docker images | `souly-backend:latest` 778 MB, `souly-frontend:latest` 332 MB; not rebuilt |

---

## 3. Isolated database setup

The existing Windows PostgreSQL service/databases were not used or altered. A separate Docker container was created:

```bash
docker run --name souly-audit-db \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=<disposable-audit-password> \
  -e POSTGRES_DB=souly \
  -p 5433:5432 \
  -d postgres:18
```

Verification:

```bash
docker exec souly-audit-db pg_isready -U postgres -d souly
```

Result: database accepting connections on `127.0.0.1:5433`.

The audit test database was `souly_test`; the application audit database was `souly`. Both were disposable.

---

## 4. Database migrations

```bash
cd backend
DATABASE_URL='postgresql+psycopg2://postgres:<disposable>@127.0.0.1:5433/souly' \
.venv/Scripts/python.exe -m alembic upgrade head
```

Result:

- 16 migrations applied successfully (`0001` through `0016_identity_workspaces`);
- current head: `0016_identity_workspaces`.

Drift check:

```bash
DATABASE_URL='...' .venv/Scripts/python.exe -m alembic check
```

Result: **“No new upgrade operations detected.”**

No downgrade or destructive schema operation was run against a non-disposable database.

---

## 5. Backend automated tests

Command:

```bash
cd backend
DATABASE_URL='postgresql+psycopg2://postgres:<disposable>@127.0.0.1:5433/souly' \
AUTH_REQUIRED=false \
ENVIRONMENT=test \
.venv/Scripts/python.exe -m pytest -q
```

Result:

```text
694 passed, 12 skipped in 200.79s
exit code 0
```

The 12 skips are opt-in live-AI tests that require external provider credentials. No tests were edited, marked skip, or excluded to obtain this result.

Coverage themes exercised by the suite:

- ingestion/validation/profiling;
- SQL generation fixtures, AST validation and read-only execution;
- result processing, calculations, visualization, insights/evidence;
- conversations, dashboards, data models/joins, reports and distribution;
- AI report actions, AI modeling, investigations;
- auth/workspaces/roles, hardening/security, health;
- full-journey E2E.

---

## 6. Frontend automated checks

```bash
cd frontend
npm test -- --run
```

Result: **174/174 tests passed** across 20 test files.

```bash
npx tsc --noEmit
npm run lint
npm run build
```

Result: all exit code 0.

No frontend test was modified. Build output was produced in `.next`.

---

## 7. Dependency and configuration checks

### Backend

```bash
cd backend
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m pip_audit -r requirements.txt
```

Result:

- `pip check`: no broken requirements;
- `pip-audit`: no known vulnerabilities in `requirements.txt`.

### Frontend

```bash
cd frontend
npm audit --omit=dev --audit-level=high
```

Result: 0 vulnerabilities at high/critical threshold for production dependencies.

### Docker Compose

```bash
docker compose --env-file <temporary-dummy-env> config -q
```

Result: exit 0. This validates configuration syntax; it does not deploy the stack or prove production readiness.

The audit did **not** rebuild the existing backend/frontend images.

---

## 8. Local native application run

Services were run natively rather than rebuilding the Docker stack.

### Backend

```bash
cd backend
DATABASE_URL='postgresql+psycopg2://postgres:<disposable>@127.0.0.1:5433/souly' \
AUTH_REQUIRED=false \
SOULY_API_KEY='<local-audit-key>' \
AI_PROVIDER=openai_compatible \
AI_API_KEY='mock-local' \
AI_BASE_URL='http://127.0.0.1:8971/v1' \
AI_MODEL='mock' \
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Scripted AI provider

```bash
backend/.venv/Scripts/python.exe scripts/mock_ai_server.py
```

Port: `127.0.0.1:8971`.

The scripted provider is fixture-specific, not a general model. It verifies orchestration/contracts; it does not verify live model quality.

### Frontend

```bash
cd frontend
SOULY_BACKEND_URL='http://127.0.0.1:8000' \
SOULY_API_KEY='<local-audit-key>' \
NEXT_PUBLIC_SUPABASE_URL='' \
NEXT_PUBLIC_SUPABASE_ANON_KEY='' \
npm run dev -- --port 3000
```

Note: Next.js initially selected a transient alternate port because 3000 was briefly occupied; it was explicitly restarted with `--port 3000` for the recorded checks.

Health/proxy checks:

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/health/db
curl -fsS http://127.0.0.1:3000/api/backend/datasets
```

Result: backend healthy; DB connected; proxy list endpoint 200.

---

## 9. Live functional checks

All values below are from this audit's disposable data.

### 9.1 Uploads

| Check | Result |
|---|---|
| CSV upload | `201`; dataset `64f5cd8c-2fe6-4b16-93d2-8a0bb3eb93f5`; 3 rows |
| XLSX upload | `201`; separate dataset |
| Invalid extension | `422` controlled error |
| Empty file | `422` controlled error |
| Profile | `200` with columns/profile |
| Preview | `200` with bounded rows |
| Rename | `200` updated display name; physical table unchanged |

### 9.2 Verified analysis

- `POST /analysis/query` -> `201`.
- Analysis `8db8f231-9a97-402a-b5af-0006f752b030`.
- Status completed; 3 result rows.
- Response included SQL, evidence, visualization and execution metadata.
- Engine execution time measured ~130 ms for this query.

### 9.3 Analysis exports

| Format | Result |
|---|---|
| CSV | `200`, 51 bytes |
| XLSX | `200`, 4,984 bytes |

Exports used persisted results; no second SQL execution was required.

### 9.4 Conversations

- Created a conversation on the dataset.
- Turn 1 produced a completed analysis.
- Turn 2 (“by month”) produced a second completed analysis.
- History contained 4 messages; each analytical turn had its own persisted analysis.

### 9.5 Anomaly detection

- `POST /datasets/{id}/anomalies` -> `200`.
- Metric/date columns: revenue/month on a six-period fixture.
- Detected `2024-05-01` = `500.0` vs baseline `103.5`.
- Response included method, baseline, deviation, period and limitations.
- Source data unchanged.

### 9.6 Reports and exports

- Report `7faba1ff-2534-4923-9d82-1ba5c0c84a47` created from a verified analysis.
- PDF export `0712b01e-7d6a-4e44-bdc2-298ada7529f6`: 30,986 bytes, 2 pages, valid PDF.
- PPTX export `fd1e85a4-6f91-4e3d-be20-d1669442a27b`: 42,985 bytes, valid PowerPoint package.
- Downloads returned `200` through the Next.js proxy.

### 9.7 Security checks

| Check | Result |
|---|---|
| Direct SQL `DELETE` | Rejected by validator |
| Multiple statements | Rejected |
| `pg_sleep` | Rejected |
| Foreign-origin mutation through proxy | `403` |
| Invalid upload | Controlled `422`; no stack trace |
| Health endpoints | Open as designed |

---

## 10. Browser smoke checks

Browser used: local Chromium preview panel.

| Page/flow | Observation |
|---|---|
| Home | Rendered; navigation visible |
| Analysis page | Rendered verified result/chart/evidence |
| Report page | Rendered report content |
| `/login` | Rendered; live auth unavailable because no Supabase project |
| API calls | Dataset/analysis endpoints returned 200 |
| Console | No critical errors on the exercised pages |

This was a smoke check, not an exhaustive click-through of every page/role. Dashboards, models, investigations, sharing/schedules and all authenticated role states were not exercised in the browser.

---

## 11. Issues, fixes and dispositions

### 11.1 Application defects

No critical/high application defect was found that required a code change during the checks performed. No application code was modified to change behavior.

### 11.2 Documentation inconsistencies

Found and queued for Phase 5 consistency fixes:

- `docs/testing/TESTING.md` contained a stale statement that Docker could not be used; Docker was available and Compose configuration validated.
- `backend/README.md` listed implemented endpoints as “planned.”
- Historical docs contain claims that require current-release qualification (e.g. prior Groq/Docker verification versus this audit’s local mock).

These are documentation issues, not passing-test evidence.

### 11.3 Environment issues

| Issue | Resolution |
|---|---|
| No live Supabase credentials | Documented as blocked; used `AUTH_REQUIRED=false` for local checks |
| No live AI key | Used fixture-specific OpenAI-compatible mock; live provider remains unverified |
| No SMTP/host/domain | Documented as blocked; no public deployment attempted |
| Port 3000 transiently occupied | Explicit restart on port 3000 |
| Existing Windows PostgreSQL must not be touched | Used an isolated Docker container on 5433 |

---

## 12. Temporary audit artifacts

Created during execution (to be removed only if they are confirmed audit-created):

- `backend/.audit-pytest.log`
- `backend/.audit-pytest.exit`
- `backend/.audit-backend.log`
- `backend/.audit-mock.log`
- `frontend/.audit-frontend.log`
- `backend/.audit-tmp/`

No pre-existing user files were deleted. Docs created in this task remain intentionally.

---

## 13. Final evidence summary

| Area | Status |
|---|---|
| Backend tests | Passed: 694 passed, 12 opt-in skips |
| Frontend tests | Passed: 174/174 |
| Typecheck/lint/build | Passed |
| Migrations | Passed: 16 applied, no drift |
| Dependency checks | Passed (no known vulnerabilities) |
| Compose configuration | Passed |
| Local API/UI | Passed smoke checks |
| CSV/XLSX analysis/export | Passed |
| Report PDF/PPTX | Passed |
| Anomaly detection | Passed |
| Workspace isolation (live) | Blocked: no Supabase project |
| Live AI | Blocked: no credentials; mock used |
| Public deployment | Blocked: no host/domain/TLS/managed DB |
| SMTP/scheduler | Not verified |
| Load/security certification | Not performed |

**Conclusion:** the existing application is locally executable and substantially verified for its core analytics path. It is **not** production-deployable until live identity/workspace isolation and hosting acceptance are completed. See [RELEASE_READINESS_REPORT.md](../product/reports/RELEASE_READINESS_REPORT.md).
