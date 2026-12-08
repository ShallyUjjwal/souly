# Souly AI — Local Development Guide

**Verified on:** Windows 11, Git Bash, Node 22.20.0, npm 11.14.1, Python 3.13.7, Docker 28.0.4, PostgreSQL 18  
**Date:** 2026-11-22  
**Scope:** Run the existing application locally. This guide does not deploy it publicly or configure production data.

> **Secrets:** use disposable local values only. Never commit `.env`, `.env.local`, API keys, database passwords or SMTP credentials. This guide shows placeholders, not real secrets.

---

## 1. What you need

| Tool | Tested version | Notes |
|---|---|---|
| Git | Any recent | Repository checkout |
| Python | 3.13.7 local; image uses 3.12 | `requirements.txt` targets 3.11+ |
| Node.js / npm | 22.20.0 / 11.14.1 | Next.js 15.5.29 |
| PostgreSQL | 18 local/audit | A local server or Docker container |
| Docker Desktop | 28.0.4 | Optional for Compose or a disposable database |
| Browser | Chromium-based | For the UI |

The audit used an **isolated** PostgreSQL container on port `5433`, not the pre-existing Windows PostgreSQL databases on `5432`. Either is fine; keep test/dev data separate from anything you care about.

---

## 2. Repository layout

```text
souly/
├── backend/          FastAPI, SQLAlchemy, Alembic, pytest
├── frontend/         Next.js 15 App Router, Vitest
├── scripts/          evaluation harnesses and mock AI server
├── docs/             product/technical/release documentation
├── docker-compose.yml
├── .env.example      root Compose template
└── README.md
```

---

## 3. Option A — disposable PostgreSQL with Docker

Use a distinct container name and port. Do not reuse a production database.

```bash
docker run --name souly-local-db \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=local-only-change-me \
  -e POSTGRES_DB=souly \
  -p 5433:5432 \
  -d postgres:18
```

Wait until it accepts connections:

```bash
docker exec souly-local-db pg_isready -U postgres -d souly
```

Create the test database too:

```bash
docker exec souly-local-db createdb -U postgres souly_test
```

If port `5433` is occupied, choose another port and update `DATABASE_URL`.

Stop/remove the disposable container when done:

```bash
docker stop souly-local-db
docker rm souly-local-db
```

This is local data only. Do not run it against a database containing real customer data.

---

## 4. Option B — existing local PostgreSQL

Create dedicated databases rather than using an existing application database:

```sql
CREATE DATABASE souly;
CREATE DATABASE souly_test;
```

Use a dedicated role if possible. For a real environment, grant only the privileges the app needs:

- connect to the database;
- create/alter/drop tables (needed for migrations and dynamic dataset tables);
- select/insert/update/delete on application tables.

The audit did not change the existing Windows PostgreSQL service or its databases.

---

## 5. Backend setup

From the repository root:

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

```bash
# Git Bash on Windows
source .venv/Scripts/activate

# PowerShell
# .venv\Scripts\Activate.ps1

# macOS/Linux
# source .venv/bin/activate
```

Install:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Verify:

```bash
python -m pip check
python -c "import fastapi, sqlalchemy, pandas, sqlglot; print('backend deps ok')"
```

---

## 6. Backend configuration

```bash
cp .env.example .env
```

Edit `backend/.env` with local values. Minimal non-AI setup:

```dotenv
ENVIRONMENT=development
DATABASE_URL=postgresql+psycopg2://postgres:local-only-change-me@127.0.0.1:5433/souly
CORS_ORIGINS=http://127.0.0.1:3000,http://localhost:3000

# Local-only convenience: disables bearer identity checks.
# Production rejects this and requires AUTH_REQUIRED=true.
AUTH_REQUIRED=false

# Optional local transport gate. If set, the frontend must use the same value.
# Use at least 32 random characters when testing production-like behavior.
SOULY_API_KEY=local-only-32-character-value-change-me
```

For **real authentication locally**, set `AUTH_REQUIRED=true` and give the
backend a fixed signing secret. Authentication is built into Souly (FastAPI +
PostgreSQL); no external identity service is needed:

```dotenv
AUTH_REQUIRED=true
# >= 32 random characters. Empty = random per process (sign-ins end on restart).
AUTH_JWT_SECRET=<python -c "import secrets; print(secrets.token_urlsafe(48))">
SOULY_BOOTSTRAP_OWNER_EMAIL=you@example.com
# Optional: log reset/confirmation emails to the backend console instead of sending.
# EMAIL_PROVIDER=logging
```

Then register at `http://localhost:3000/register`. The frontend needs no auth
values: the Next.js server keeps Souly's tokens in HttpOnly cookies.

Accounts created before Souly passwords (for example under the earlier
Supabase setup) keep their data but must set a password once. From `backend/`:

```bash
python -m app.auth_admin status
python -m app.auth_admin issue-activation-link --email you@example.com
```

Open the printed single-use link to choose a password.

---

## 7. Migrations

```bash
cd backend
source .venv/Scripts/activate
python -m alembic upgrade head
python -m alembic current
python -m alembic check
```

Expected:

- current revision: `0016_identity_workspaces`;
- `alembic check`: “No new upgrade operations detected.”

Useful commands:

```bash
python -m alembic history
python -m alembic downgrade -1
python -m alembic revision --autogenerate -m "describe change"
```

Do not autogenerate against a production database. Review every generated migration.

---

## 8. Start the backend

```bash
cd backend
source .venv/Scripts/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify in another terminal:

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/health/db
```

Expected: health 200 and database connected. API docs: <http://127.0.0.1:8000/docs>.

The audit used:

- `AUTH_REQUIRED=false`
- a local `SOULY_API_KEY`
- the isolated database on `5433`
- a scripted provider on port `8971`

---

## 9. Frontend setup

```bash
cd frontend
npm install
cp .env.example .env.local
```

Edit `frontend/.env.local`:

```dotenv
SOULY_BACKEND_URL=http://127.0.0.1:8000

# Must match backend SOULY_API_KEY. Leave empty only if the backend key is empty.
SOULY_API_KEY=local-only-32-character-value-change-me

SOULY_MAX_REQUEST_BYTES=62914560
```

Auth needs no extra frontend values. Set `SOULY_GUEST_ACCESS=true` only if
the backend has `GUEST_ACCESS_ENABLED=true`.

Start on port 3000 (CORS defaults include it):

```bash
npm run dev -- --port 3000
```

Open <http://127.0.0.1:3000>.

The browser calls only `/api/backend/*`; the Next.js server adds the API key. Do not rename `SOULY_API_KEY` to `NEXT_PUBLIC_*`.

---

## 10. AI provider options

### 10.1 Real provider

OpenAI-compatible:

```dotenv
AI_PROVIDER=openai_compatible
AI_API_KEY=your-server-side-key
AI_BASE_URL=https://api.groq.com/openai/v1
AI_MODEL=openai/gpt-oss-120b
```

Or Gemini:

```dotenv
AI_PROVIDER=gemini
GEMINI_API_KEY=your-server-side-key
GEMINI_MODEL=gemini-2.5-flash
```

Restart the backend after changing provider values. Without a provider, the app serves non-AI features and analysis returns `503 AI_NOT_CONFIGURED`.

### 10.2 Scripted provider for pipeline testing

```bash
cd backend
source .venv/Scripts/activate
python ../scripts/mock_ai_server.py
```

It listens on `127.0.0.1:8971`. Configure the backend:

```dotenv
AI_PROVIDER=openai_compatible
AI_API_KEY=mock-local
AI_BASE_URL=http://127.0.0.1:8971/v1
AI_MODEL=mock
```

**Important:** the mock returns canned SQL tied to fixture table/column names. It is not a general-purpose model. For the audit fixture, the physical table was supplied through `MOCK_ORDERS_TABLE`, and single-table mode through `MOCK_SINGLE_TABLE=1`. Use it to test orchestration, validation, persistence and UI flow — not arbitrary business questions or model quality.

The mock was used in this audit because no live AI credentials were available. Live Groq/Gemini quality is therefore **not re-verified here**.

---

## 11. First local workflow

1. Open the home/datasets page.
2. Upload a small CSV or XLSX with a header row.
3. Confirm the dataset reaches Ready and the profile/preview render.
4. Ask a supported question (for the mock fixture: “revenue by region”).
5. Inspect SQL, result, chart and evidence.
6. Export CSV/XLSX.
7. Add the analysis to a report; export PDF/PPTX.
8. Try the anomaly tab with a numeric metric and date column.

Audit evidence: CSV/XLSX upload 201; analysis 201 with 3 rows; CSV export 51 bytes; XLSX 4,984 bytes; report PDF 30,986 bytes/2 pages; PPTX 42,985 bytes; anomaly detected one period with baseline 103.5.

---

## 12. Run the tests

### Backend

The test fixture uses `souly_test` on the configured PostgreSQL server. It creates/drops application tables and physical dataset tables; never point it at a database you need to preserve.

```bash
cd backend
source .venv/Scripts/activate

DATABASE_URL='postgresql+psycopg2://postgres:local-only-change-me@127.0.0.1:5433/souly' \
AUTH_REQUIRED=false \
ENVIRONMENT=test \
python -m pytest -q
```

Audit result: **694 passed, 12 skipped** in ~200.79s, exit 0. The 12 skips are opt-in live-AI tests without credentials.

Run one area:

```bash
python -m pytest tests/test_sql_validation.py -q
python -m pytest tests/test_datasets_api.py -q
```

### Frontend

```bash
cd frontend
npm test -- --run
npx tsc --noEmit
npm run lint
npm run build
```

Audit result: **174/174 tests passed**; typecheck, lint and production build all exit 0.

### Dependency checks

```bash
cd backend
python -m pip check
python -m pip_audit -r requirements.txt

cd ../frontend
npm audit --omit=dev --audit-level=high
```

Audit result: no known Python vulnerabilities; 0 Node production vulnerabilities.

---

## 13. Database and migration checks

```bash
cd backend
source .venv/Scripts/activate

# Verify model/schema alignment
python -m alembic check

# Inspect the test database after a test run (optional)
psql "postgresql://postgres:local-only-change-me@127.0.0.1:5433/souly" -c '\dt'
```

Do not run `alembic downgrade base` or drop the database unless it is disposable. The audit used an isolated container specifically to avoid touching existing data.

---

## 14. Docker Compose (production-style local stack)

```bash
cp .env.example .env
# edit placeholders: POSTGRES_PASSWORD, SOULY_API_KEY, AUTH_JWT_SECRET, AI key if desired
docker compose --env-file .env config -q
docker compose up --build
```

Endpoints:

- frontend: <http://localhost:3000>
- backend docs: <http://localhost:8000/docs>
- health: <http://localhost:8000/health>

The backend container applies migrations at start. Compose configuration validated with dummy values in this audit; the existing images (`souly-backend:latest`, `souly-frontend:latest`) were not rebuilt, and no full Compose stack run was performed during this audit.

For production-like behavior, set `ENVIRONMENT=production`; startup will fail closed unless API key, auth, `AUTH_JWT_SECRET` and explicit CORS are configured.

---

## 15. Useful commands

```bash
# backend
python -m uvicorn app.main:app --reload --port 8000
python -m pytest -q
python -m alembic upgrade head
python -m alembic check

# frontend
npm run dev -- --port 3000
npm test -- --run
npx tsc --noEmit
npm run lint
npm run build

# containers
docker compose --env-file .env config -q
docker compose up --build
docker compose logs -f backend
docker compose down
```

---

## 16. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `NETWORK_ERROR` in UI | Backend down, wrong `SOULY_BACKEND_URL`, CORS mismatch | Start backend; verify URL; include frontend origin in `CORS_ORIGINS` |
| 401 on every business call | API key mismatch | Set the same `SOULY_API_KEY` in backend and frontend server env |
| 403 cross-origin | Browser calling backend directly from another origin | Use `/api/backend/*` through the Next.js proxy |
| `AI_NOT_CONFIGURED` | No provider key/base/model | Configure a provider or run the mock; non-AI features still work |
| `DATABASE_URL` errors | PostgreSQL down or wrong port | `pg_isready`; check database/user/password |
| Test DB errors | `souly_test` missing or wrong server | Create it; use a disposable database only |
| Alembic drift | Models changed without migration | Generate/review a migration, never auto-apply blindly to production |
| Port 3000 in use | Another dev server | Use `--port 3001` and add that origin to CORS |
| Build corrupts dev server | `next build` while `next dev` runs | Stop dev, build, restart dev |
| Login redirects repeatedly | Session revoked, or Secure cookies over plain HTTP on a non-localhost host | Sign in again; set `SOULY_COOKIE_SECURE=false` for plain-HTTP test hosts |
| Signed out after backend restart | `AUTH_JWT_SECRET` empty (random per process) | Set a fixed `AUTH_JWT_SECRET` |
| Report export fails | Missing completed analyses or storage permission | Verify completed blocks, `EXPORT_STORAGE_DIR` writability |
| Scheduled email fails | No SMTP provider | Expected; configure `EMAIL_PROVIDER=smtp` and SMTP values |

---

## 17. What was actually verified

Verified in this audit:

- Python/Node/Docker/PostgreSQL versions;
- all 16 migrations + no drift;
- backend suite 694 passed / 12 skipped;
- frontend 174 tests, typecheck, lint, build;
- dependency checks;
- Compose config validation;
- local FastAPI and Next.js execution;
- browser smoke on home/analysis/report pages;
- CSV/XLSX upload, profile/preview, rename;
- verified analysis, two-turn conversation;
- CSV/XLSX analysis export;
- anomaly detection;
- report creation + PDF/PPTX export;
- cross-origin mutation rejection and SQL validator blocks.

Not verified here:

- live browser sign-in on a deployed origin/two-account isolation;
- live Groq/Gemini provider;
- public deployment/TLS/managed PostgreSQL;
- SMTP delivery or multi-worker scheduler;
- XLS upload specifically;
- dashboards, models, investigations, sharing/schedules in a live browser;
- load/performance, external penetration testing or CI execution.

See [RELEASE_READINESS_REPORT.md](../product/reports/RELEASE_READINESS_REPORT.md) for the complete status and blockers.
