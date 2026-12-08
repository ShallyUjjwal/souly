# Souly AI — Project Discovery

**Document status:** Initial discovery (Phase 1 of the requested audit programme)  
**Inspection date:** 2026-11-22  
**Scope:** Repository, source code, schema, API surface, tests, documentation, CI and deployment configuration  
**Application changes in this phase:** Documentation only. No application code, data, credentials or running services were changed.

> This document distinguishes code that exists from behaviour that has actually been exercised. “Previously verified” means evidence was recorded in the existing project history or the prior local stack run; it was **not re-run during Phase 1**. Phase 6 is where local execution and test results will be reproduced.

---

## 1. Executive summary

Souly AI is an existing full-stack analytics application. A user uploads a CSV or Excel file, asks a business question in plain English, and receives a result built from SQL executed against that uploaded data. The product’s defining constraint is that the language model proposes analysis; the backend independently validates the SQL, executes it read-only, and checks generated insights against the executed result.

The repository is substantial and already implements much more than a prototype:

- FastAPI backend with 88 OpenAPI path entries.
- Next.js 15/React 19 frontend with 21 page routes and a same-origin backend proxy.
- PostgreSQL 18 with 16 chained Alembic migrations and 26 application metadata tables plus one physical table per uploaded dataset.
- A provider abstraction supporting OpenAI-compatible APIs (Groq is the documented/configured development path) and Gemini.
- AST-based SQL validation, read-only query execution, row/byte/time limits, evidence checking, workspace authorization, reports, dashboards, data models, investigations and deterministic anomaly detection.
- 37 backend test files and 20 frontend test files. The backend currently collects **706 tests** (694 passed and 12 skipped in the recorded full run); the recorded frontend result is **174 passing tests**.

The main blockers are environmental rather than missing core code: live Supabase authentication has not been configured or exercised, no public host/domain/TLS or managed production database exists, and live Gemini has not been called. Some documentation is stale or contradictory, and most feature work is uncommitted.

**Current release posture from evidence:** suitable for further local verification and staging preparation, **not ready for public production deployment**.

---

## 2. What Souly is

### 2.1 Product definition

Souly is an AI-assisted data analyst and decision-support workspace for tabular business data. It turns a natural-language question into a verified, executable analysis and presents the result with:

- generated SQL and its validation state,
- an exact result set (decimal values preserved as strings),
- a recommended visualization,
- a deterministic summary where the result shape is recognized,
- evidence-backed insights, with unsupported numeric claims rejected,
- persistence so the analysis can be reopened, exported, added to a dashboard or embedded in a report.

### 2.2 Business purpose

The intended business value is faster self-service analysis without giving up traceability. Instead of an untraceable chatbot answer, the user gets a result that can be inspected at the SQL and evidence level.

### 2.3 Intended users

- Founders and operators working from spreadsheets.
- Business analysts who need a fast first pass and inspectable SQL.
- Small data teams needing workspace separation, reviewable AI output and repeatable reporting.

### 2.4 Core problem

Small teams can collect data faster than they can analyse it. General-purpose chatbots can write SQL but may invent tables, values or causes. Souly addresses the trust problem by making the database, not the model, the source of reported numbers.

---

## 3. Repository map

```text
souly/
├── backend/                 FastAPI application
│   ├── app/
│   │   ├── ai/              provider abstraction, prompts, SQL generation
│   │   ├── analysis/        deterministic + AI-assisted planning
│   │   ├── agent/           bounded multi-step investigation orchestration
│   │   ├── analyst/         AI Analyst investigation runner and validation
│   │   ├── auth.py          Supabase JWT verification and request identity
│   │   ├── authorization.py workspace/resource authorization
│   │   ├── conversations/   bounded follow-up context and persistence
│   │   ├── dashboards/      board and item persistence/API
│   │   ├── data_models/     multi-table models, relationships and derived data
│   │   ├── insights/        deterministic evidence and insight validation
│   │   ├── models/          SQLAlchemy ORM models (26 tables)
│   │   ├── reports/         report builder, exports, sharing, schedules, AI actions
│   │   ├── routers/         thin HTTP routers
│   │   ├── services/        ingestion, profiling, validation, execution, exports
│   │   ├── storage/         export file storage
│   │   ├── utils/           errors, identifiers, file validation, data types
│   │   └── visualization/   deterministic chart recommendation
│   ├── alembic/versions/    16 chained migrations
│   ├── tests/               37 test modules
│   ├── Dockerfile           production backend image, startup migrations
│   └── requirements.txt
├── frontend/                Next.js App Router frontend
│   ├── src/app/             21 page routes plus callback and API proxy routes
│   ├── src/components/      auth, analyst, charts, datasets, reports, UI
│   ├── src/lib/             API client, types, auth, proxy, workspace, theme
│   ├── src/middleware.ts    Supabase session refresh and route protection
│   └── Dockerfile           standalone Next.js production image
├── deploy/Caddyfile.example host TLS reverse-proxy example
├── docs/                    existing product/architecture/security/testing docs
├── scripts/                 live isolation and release QA helpers
├── docker-compose.yml       PostgreSQL + backend + frontend
├── .github/workflows/ci.yml four CI jobs
├── README.md                main project guide
└── PROJECT_COMPLETION_STATUS.md living status record
```

The working tree contains **three Git commits**. Most feature work, docs, deployment files and tests are currently uncommitted or untracked; see §17.

---

## 4. Current architecture

```mermaid
flowchart LR
    U[User browser] -->|same-origin requests| N[Next.js frontend]
    N -->|/api/backend/* server proxy| P[Next.js route handler]
    P -->|server API key + verified session + workspace| F[FastAPI backend]
    F --> A[Workspace authorization]
    F --> D[(PostgreSQL 18)]
    F --> V[SQL AST validation]
    V --> X[Read-only executor]
    X --> D
    F --> L[OpenAI-compatible or Gemini provider]
    F --> S[Local export storage]
    D --> M[26 metadata tables + per-dataset tables]
    C[Caddy host proxy / TLS] -. production entry point .-> N
```

### Request path

1. The browser calls only same-origin `/api/backend/*`.
2. The Next.js server proxy sanitizes the path, derives the verified session and workspace, injects `SOULY_API_KEY`, and forwards the request.
3. FastAPI checks the API key and, when `AUTH_REQUIRED=true`, the Supabase bearer token, then authorizes the workspace and every resource id in the path.
4. Business services use SQLAlchemy/PostgreSQL.
5. AI-generated SQL is parsed with sqlglot, validated, re-validated by the executor, and run in a read-only transaction with statement timeout and row/byte caps.
6. Results are persisted in `analyses.result_metadata`; later dashboard/report views reference the persisted analysis rather than re-running SQL.

### Runtime boundary

- Backend and frontend expose loopback ports in Compose (`127.0.0.1:8000`, `127.0.0.1:3000`).
- PostgreSQL is internal-only.
- The intended public entry point is host Caddy on ports 80/443 using `deploy/Caddyfile.example`.
- There is no production deployment or public URL in this repository state.

---

## 5. Technology stack

| Layer | Technology | Evidence |
|---|---|---|
| Frontend | Next.js 15.5.29, React 19.1, TypeScript 5, Tailwind v4, Recharts 3.10 | `frontend/package.json` |
| Frontend auth | `@supabase/ssr`, `@supabase/supabase-js` | `frontend/package.json`, `src/lib/supabase/*`, `src/middleware.ts` |
| Backend | Python 3.11+ declared; Docker image uses Python 3.12 | `backend/README.md`, `backend/Dockerfile` |
| API | FastAPI 0.162.3, Starlette 1.10.0, Uvicorn 0.34 | `backend/requirements.txt` |
| ORM / DB | SQLAlchemy 2.0.36, Alembic 1.14, psycopg2 2.9.10, PostgreSQL 18 | requirements, Compose |
| Validation | Pydantic 2.14.3 / pydantic-settings | requirements |
| Data processing | Pandas 2.2.3, OpenPyXL 3.1.5, xlrd 2.0.1 | requirements |
| SQL parsing | sqlglot 26.1.3 | requirements, `sql_validation_service.py` |
| AI | OpenAI Python client 1.59.6; Google Gen AI SDK 3.0.0 | requirements, `app/ai/provider.py`, `app/ai/gemini.py` |
| Reports | ReportLab 4.2.5, Python-pptx 1.0.2, Matplotlib 3.10.1 | requirements, reports rendering |
| Backend tests | pytest 9.2.0, pytest-asyncio 1.4.1.post1 | requirements, `backend/tests` |
| Frontend tests | Vitest 3.2.4, Testing Library, jsdom | `package.json`, `vitest.config.ts` |
| Local runtime observed | Node 22.20.0, npm 11.14.1, Python 3.13.7 | Phase 1 environment check; not an application test |

The local Python is 3.13 while the production image is 3.12. The backend declares 3.11+, but Phase 6 should confirm the full suite on the actual runtime rather than assuming the local and image environments are identical.

---

## 6. Main application entry points

### Backend

- `backend/app/main.py` — constructs FastAPI, installs middleware/exception handlers, includes routers, starts the optional report scheduler.
- `backend/app/config.py` — environment settings and production fail-closed validation.
- `backend/app/database.py` — SQLAlchemy engine/session.
- `backend/app/dependencies.py` — API-key dependency.
- `backend/app/routers/*.py` — HTTP entry points.
- `backend/alembic/` — schema migrations.
- `backend/Dockerfile` — runs `alembic upgrade head` then Uvicorn on port 8000.

### Frontend

- `frontend/src/app/layout.tsx` — root layout.
- `frontend/src/app/page.tsx` — dashboard/home analyst workspace.
- `frontend/src/middleware.ts` — session refresh and protected-route redirects.
- `frontend/src/app/api/backend/[...path]/route.ts` — same-origin BFF proxy.
- `frontend/src/app/auth/callback/route.ts` — Supabase code exchange callback.
- `frontend/next.config.ts` — `output: "standalone"` for the Docker image.

### Deployment

- `docker-compose.yml` — DB, backend, frontend.
- `deploy/Caddyfile.example` — host Caddy reverse proxy.
- `.github/workflows/ci.yml` — backend/frontend/container/secret checks.
- Root `.env.example` — Docker Compose template with placeholders only.

---

## 7. Backend architecture

### 7.1 Layers

- **Routers:** thin HTTP contracts and dependency wiring.
- **Services:** ingestion, profiling, SQL execution, exports, reports, dashboards, models, identity.
- **AI package:** provider abstraction, prompts, SQL generation, Gemini adapter.
- **Analysis package:** planning and dataset context.
- **Insights package:** deterministic facts and claim validation.
- **Models:** SQLAlchemy persistence.
- **Schemas:** Pydantic request/response contracts.
- **Utils:** file/type/identifier/error helpers.

### 7.2 Analysis pipeline

```text
Question
  -> load Dataset + DatasetProfile
  -> hybrid planner (deterministic first, AI fallback)
  -> clarification exit when unsupported/ambiguous
  -> structured SQL proposal from provider
  -> SQLValidationService (sqlglot AST)
  -> SQLExecutionService (re-validation + read-only transaction)
  -> ResultProcessingService (exact decimals, row/byte caps)
  -> VisualizationRecommender (deterministic)
  -> InsightService (optional; evidence-checked)
  -> persisted Analysis row and response
```

Important implementation details found in the source:

- The planner can return `needs_clarification` before any SQL provider call.
- AI generation failures mark an analysis `generation_failed` rather than crashing the API.
- Validation failures mark it `validation_failed`; execution failures `execution_failed`.
- Insight generation failure never turns a successful execution into a failed analysis.
- Results are stored under `analysis.result_metadata`; reads rebuild the response without re-running SQL.

### 7.3 Upload and profiling

- Accepted extensions: `.csv`, `.xlsx`, `.xls`.
- File validation checks extension, emptiness, byte size, ZIP/OLE magic bytes for Excel, and NUL bytes for CSV.
- The upload route reads at most the configured maximum plus one byte.
- Pandas parses the file; headers are normalized to safe unique SQL identifiers.
- A system-generated `souly_dataset_<random>` table is created inside the same transaction as metadata/profiling.
- Failure rolls back the physical table and marks the `Dataset` failed.
- Profiling stores a single current profile per dataset, including column types, nulls, uniqueness, samples, roles and a heuristic quality score.

### 7.4 SQL safety and execution

- Parser: sqlglot with PostgreSQL dialect.
- Only a single `SELECT`/`UNION` statement is accepted.
- System schemas and non-`public` schemas are rejected.
- Dangerous functions and sequence/advisory/sleep helpers are rejected.
- Multi-table mode requires accepted relationships, verified join conditions and existing columns.
- `SELECT INTO`, row locks and data-modifying CTEs are rejected.
- The executor independently re-validates, sets `READ ONLY`, pins `search_path` to `public`, applies `statement_timeout`, and caps rows and serialized bytes.

### 7.5 Insights and presentation

- Deterministic summaries only cover shapes the code recognizes; otherwise no summary is guessed.
- `extract_verified_facts` computes facts from the executed result before any model call.
- Numeric claims in generated insights are checked against verified facts within tolerance; unsupported insights are rejected, not softened.
- Possible drivers are always labelled associations, not proven causes.
- Visualization recommendation is deterministic and independent of the LLM.

---

## 8. Frontend architecture

### 8.1 Routes

| Route | Purpose |
|---|---|
| `/` | Dashboard/home analyst workspace |
| `/analyst` | AI Analyst investigation list |
| `/analyst/[investigationId]` | Investigation detail |
| `/dashboard` | Saved dashboard library |
| `/dashboard/[dashboardId]` | Dashboard canvas |
| `/datasets` | Dataset library and upload |
| `/datasets/[id]` | Dataset profile, preview, quality, anomalies, rename/delete |
| `/analysis/[id]` | Persisted analysis result, chart, insights, evidence, SQL |
| `/conversations` | Conversation list/create |
| `/conversations/[id]` | Conversation turns and follow-ups |
| `/models` | Data model library |
| `/models/[modelId]` | Model tables, relationships, graph, multi-table analysis |
| `/reports` | Report library |
| `/reports/[reportId]` | Report builder/detail |
| `/reports/shared/[token]` | Public sanitized shared report |
| `/login`, `/register`, `/forgot-password`, `/reset-password` | Auth pages |
| `/settings`, `/help` | Settings/help |
| `/auth/callback` | Supabase code exchange |
| `/api/backend/[...path]` | Server-only BFF proxy |

### 8.2 Client/security boundaries

- `src/lib/api.ts` is the browser-facing API client.
- The browser never holds `SOULY_API_KEY` or a database credential.
- The proxy strips browser-supplied Authorization/API-key headers and injects server values.
- Mutating requests require a same-host Origin; cross-origin mutations are rejected.
- Supabase session cookies are handled through `@supabase/ssr`.
- `src/middleware.ts` redirects unauthenticated users to `/login?next=...`; when Supabase is not configured it deliberately leaves pages reachable for local setup.
- Authentication pages and the login route are implemented, but live authentication is not configured.

---

## 9. Database architecture

### 9.1 Metadata tables (26 ORM tables)

| Domain | Tables |
|---|---|
| Identity | `users`, `workspaces`, `workspace_members` |
| Datasets | `datasets`, `data_columns`, `dataset_profiles` |
| Analysis | `analyses` |
| Conversations | `conversations`, `conversation_messages` |
| Dashboards | `dashboards`, `dashboard_items` |
| Data models | `data_models`, `data_model_tables`, `data_relationships`, `derived_dataset_lineage`, `model_suggestions` |
| Investigations | `investigations`, `investigation_steps` |
| Reports/distribution | `reports`, `report_sections`, `report_blocks`, `report_ai_actions`, `report_shares`, `report_exports`, `report_schedules`, `report_deliveries` |

Each uploaded dataset additionally owns a physical PostgreSQL table with a system-generated name. Derived datasets use the same Dataset abstraction plus a lineage record. AI/user input never becomes a physical table or column identifier.

### 9.2 Relationships and tenancy

- `Dataset` and `DataModel` carry `workspace_id` and `created_by_user_id`.
- `Analysis`, conversations, dashboards, reports and investigations derive workspace ownership through their dataset/data model roots.
- `WorkspaceMember` has a unique `(workspace_id, user_id)` and roles `owner`, `admin`, `editor`, `viewer`.
- `Report` requires exactly one source (`dataset_id` XOR `data_model_id`).
- Report blocks reference persisted analyses and do not copy analytical data.
- Foreign resource ids return 404 rather than confirming existence.

### 9.3 Migrations

There are **16 chained migrations**, from `0001_initial_schema` to `0016_identity_workspaces`. The last migration adds users, workspaces, membership and ownership to `datasets`/`data_models`, and backfills legacy roots into a bootstrap owner/workspace.

The repository states that migrations are additive; no production migration was run during this discovery.

---

## 10. API surface

The generated OpenAPI document contains **88 path entries**. Many entries support several methods. The API is grouped as follows (path-entry counts, not method counts):

| Group | Path entries | Representative endpoints |
|---|---:|---|
| Health | 2 | `GET /health`, `GET /health/db` |
| Datasets | 6 | upload, list, detail, rename, profile, preview, anomalies, delete |
| Analysis | 4 | `POST /analysis/query`, persisted analysis, CSV/XLSX export, recent analyses |
| Conversations | 4 | create/list/detail/update/delete, follow-up messages, investigations |
| Auth/workspaces | 4 | `/auth/me`, workspace list/create, members |
| Dashboards | 4 | boards and board items |
| Data models | 17 | models, tables, relationships, detection, graph, derived datasets, AI suggestions |
| Investigations | 13 | create, plan, approve, run, pause, resume, cancel, findings, follow-ups, report/dashboard creation |
| Reports/distribution | 34 | report CRUD, blocks, sections, exports, shares, schedules, deliveries, AI actions, public share |

### Authentication behaviour

- `/health` and `/health/db` are unauthenticated.
- `GET /shared/reports/{token}` is public by design and returns a sanitized payload.
- Business routes require the server API key; with `AUTH_REQUIRED=true` they also require a verified Supabase bearer token and workspace authorization.
- The browser cannot choose the API key, Authorization token or workspace id; the Next.js server derives them.

### Representative request

```http
POST /analysis/query
Content-Type: application/json

{
  "dataset_id": "<uuid>",
  "question": "What is total revenue by region?"
}
```

The response contains status, question/type/confidence, plan summary, SQL evidence, result rows/columns, visualization, deterministic summary, insights, evidence flags and execution metadata. Exact UUIDs and data are intentionally omitted here.

---

## 11. AI and LLM integration

### 11.1 Providers

- `AIProvider.generate_structured_output()` is the only interface exposed to the rest of the backend.
- `OpenAICompatibleProvider` uses the OpenAI SDK with a configurable base URL/model; Groq is the documented development configuration.
- `GeminiProvider` uses the Google Gen AI SDK.
- `AI_PROVIDER=auto` prefers Gemini only when a Gemini key is present; otherwise it uses the OpenAI-compatible path.
- Missing AI configuration returns a controlled `503 AI_NOT_CONFIGURED`; the rest of the application remains usable.
- Provider responses are validated against Pydantic response models. Timeouts, rate limits, provider errors and malformed responses are mapped to sanitized Souly errors.

### 11.2 Groq status

Groq is not a separate code path: it is an OpenAI-compatible endpoint configured with `AI_PROVIDER=openai_compatible`, `AI_BASE_URL`, `AI_MODEL` and a server-side `AI_API_KEY`. The key is not present in documentation or frontend code.

Recorded prior evidence: a live Groq-backed analysis completed through planning, SQL validation, execution and persistence, and a local Docker stack run returned SQL, four rows, insights and a chart. **Phase 1 did not make a new live model call.**

### 11.3 Prompt and verification posture

- Dataset schema and bounded/redacted samples are supplied to the model; credentials and unrestricted rows are not.
- User text and conversation context are framed as untrusted data.
- The model cannot name a physical table; the backend resolves it from the verified dataset id.
- Generated SQL is never executed merely because the model says it is safe.
- Insights are checked against deterministic facts; unsupported claims are rejected.

### 11.4 Missing AI features

- Token streaming is **not implemented** and is documented as deferred to v1.1.
- Controlled data repair is **not implemented** and is deferred to v1.1.
- Live Gemini verification is **blocked** by the absence of a Gemini key.

---

## 12. Security mechanisms present in the code

| Area | Actual implementation |
|---|---|
| User identity | Supabase JWT signature/issuer/audience/expiry verification through JWKS or legacy HS256; issuer/audience required |
| API gate | Constant-time server-to-server API key; not a user identity |
| Authorization | Central workspace-aware resource checks; foreign ids return 404; role ranks viewer/editor/admin/owner |
| SQL safety | AST allow-list, single statement, public schema only, blocked functions, verified joins, row/limit checks |
| Execution | Re-validation, dedicated read-only transaction, pinned `search_path`, statement timeout, row/byte caps |
| Uploads | Extension, magic-byte, emptiness, binary-content and size validation; hard read cap |
| HTTP abuse | Request body cap, in-process sliding-window rate limiter, production enablement |
| CORS/proxy | Explicit origins; same-host Origin check for mutations; credential stripping/injection |
| Output | Uniform JSON error envelope, no stack traces, formula-injection neutralization in CSV/XLSX exports |
| Logs | Request IDs, method/path/status/duration only; share-token path redaction; Uvicorn raw access log disabled in the image |
| Sharing | High-entropy capability tokens, hashed storage, sanitized public report payload |
| Secrets | Server-side environment variables; no browser-held backend/database/AI credentials |

**Important limitation:** these controls are implemented and covered by existing tests, but live Supabase policy correctness, production TLS, deployed headers and an external penetration test are not verified.

---

## 13. Testing infrastructure

### 13.1 Backend

- 37 test modules under `backend/tests`.
- Current collection result: **706 tests collected**.
- Recorded full run: **694 passed, 12 skipped** (354.94 seconds). The 12 skips are opt-in live-AI tests.
- Tests use a real PostgreSQL `souly_test` database; ingestion and execution create real physical tables.
- Default tests blank AI credentials and use scripted providers.
- Opt-in live AI smoke tests require explicit configuration and are skipped otherwise.
- Coverage areas include ingestion, profiling, planning, SQL validation/execution, result processing, visualization, insights, conversations, dashboards, data models, reports, exports, anomalies, workspace/auth hardening and a full-journey E2E test.

The 599 `def test_` functions found by a static count become 706 collected tests because of parametrization; the collected count is authoritative.

### 13.2 Frontend

- 20 test files under `frontend/src`.
- Static scan found 165 `it`/`test` occurrences; the recorded run reports **174 passed** (parametrized cases account for the difference).
- Vitest + jsdom + Testing Library; no live backend or AI required.
- Areas include API client/error mapping, same-origin proxy, auth helpers, dataset states, analysis states, charts, insights, reports and dashboards.

### 13.3 Browser QA

- Existing screenshots in `docs/testing/qa/` cover 15 views at 1440, 1280, 768 and 390 widths.
- `docs/testing/qa/run-qa.mjs` is a Chrome DevTools Protocol script with hard-coded local URLs, dataset and analysis ids. It is not wired into `package.json` and is not a portable CI browser suite.
- Recorded QA found no page-level horizontal overflow on captured pages; authenticated role states and several detail/error variants were not covered.

### 13.4 CI

`.github/workflows/ci.yml` has four jobs:

1. Backend: PostgreSQL service, migrations on an empty database, `alembic check`, downgrade/upgrade round trip, pytest, `pip-audit`.
2. Frontend: `npm ci`, Vitest, TypeScript, ESLint, production build, production npm audit.
3. Containers: `docker compose config --quiet` and builds both production images.
4. Secrets: gitleaks scan.

CI does **not** start the stack, run browser tests or deploy. The local Docker stack evidence is separate from CI.

---

## 14. Deployment configuration

- `docker-compose.yml` defines PostgreSQL 18, backend and frontend.
- Backend and frontend ports bind to loopback only.
- PostgreSQL is not published to the host.
- Named volumes: `pgdata` and `exports`.
- Backend healthcheck calls `/health`; frontend healthcheck calls `/login` through the container hostname.
- Backend image installs `curl` for its healthcheck and starts with `alembic upgrade head && uvicorn ... --no-access-log`.
- Frontend image uses a standalone Next.js build and runs `node server.js`.
- `deploy/Caddyfile.example` is a host-level reverse proxy/TLS example; Caddy is not part of Compose.
- `docs/deployment/RELEASE_CHECKLIST.md` contains the intended single-VM production sequence and backup/restore commands.
- There is **no public deployment**, domain, DNS, TLS certificate or managed production database in this state.

Recorded prior local evidence: both images built, all three services became healthy, migrations reached `0016_identity_workspaces`, health/proxy/upload/analysis/conversation/report PDF worked, restart and volume persistence worked, and a local dump/restore preserved the dataset and migration head. That was a local verification, not a production deployment.

---

## 15. Existing documentation

| Document | Purpose | Discovery observation |
|---|---|---|
| `README.md` | Main product, setup, API and architecture guide | Comprehensive; includes local stack evidence and production blockers |
| `PROJECT_COMPLETION_STATUS.md` | Living feature/evidence record | Detailed; distinguishes local verification from blocked production/auth work |
| `docs/product/PRODUCT.md` | Problem, personas, journeys, MVP, PRD-style requirements, roadmap | Strong product framing; proposed metrics are explicitly not measured |
| `docs/architecture/ARCHITECTURE.md` | System/backend/frontend/database/AI/security architecture | Accurate high-level description; states live auth is unverified |
| `docs/architecture/AI.md` | Provider/pipeline/evaluation/deferred AI work | Clear trust-boundary description |
| `docs/security/SECURITY.md` | Controls, reviewed attack classes, findings/limitations | Repository-scope review only; explicitly not a deployed pentest |
| `docs/testing/TESTING.md` | Test strategy/results/QA matrix | Contains a stale “Docker daemon was unavailable” sentence despite later successful image builds |
| `docs/deployment/DEPLOYMENT.md` | Environment, Docker, migrations, blockers, backup | Updated with local stack evidence and current blockers |
| `docs/deployment/RELEASE_CHECKLIST.md` | Single-VM Caddy/Compose launch checklist | Updated to reflect CI image builds and local evidence |
| `docs/product/CASE_STUDY.md` | Portfolio case study | Useful context; not a substitute for the BRD/PRD/TDD |
| `backend/README.md` | Backend setup/API reference | Detailed, but its “Planned” paragraph repeats endpoints that are already implemented |
| `frontend/README.md` | Frontend setup/routes/tests | Clear; does not list every newer route |

The requested BRD, PRD and TDD are **not yet created**; the existing PRODUCT/ARCHITECTURE docs contain related material but are not in those prescribed formats. Phase 3–5 should update/reconcile rather than duplicate them.

---

## 16. Feature inventory and status

Status vocabulary: **Implemented and verified**, **Implemented but not verified**, **Partially implemented**, **Planned but not implemented**, **Broken**, **Unknown**.

| Feature | Status | Evidence / observation |
|---|---|---|
| CSV upload and ingestion | Implemented and verified | Recorded local upload returned 201 with detected schema/rows; code validates extension/content |
| XLSX/XLS upload | Implemented but not verified | Parsers and tests exist; no live Excel upload recorded |
| Profiling and preview | Implemented but not verified | Code and tests exist; prior browser QA exists, not re-run in Phase 1 |
| Dataset rename | Implemented but not verified | Endpoint and tests exist; not exercised in the recorded live run |
| Dataset delete | Implemented and verified | Recorded local cleanup returned 204 |
| Natural-language analysis | Implemented and verified | Recorded live Groq analysis completed with SQL, result, insights and chart |
| SQL AST validation | Implemented and verified | Validator and extensive tests; recorded full suite passed; no new adversarial run in Phase 1 |
| Read-only execution and limits | Implemented but not verified | Code enforces read-only transaction/timeout/row/byte caps; not re-run in Phase 1 |
| Deterministic summary | Implemented but not verified | Code recognizes limited result shapes; tests recorded |
| Chart/visualization recommendation | Implemented and verified | Recorded analysis returned visualization data; browser QA covers chart rendering |
| Evidence-backed insights | Implemented and verified | Recorded live analysis returned insights; tests cover claim rejection |
| Conversations/follow-ups | Implemented and verified | Recorded two-turn stack conversation completed without clarification |
| Dashboards | Implemented but not verified | API/UI/tests exist; no current end-to-end exercise |
| Data models and multi-table joins | Implemented but not verified | Large service/AI layer and tests; no current end-to-end exercise |
| Reports: PDF | Implemented and verified | Recorded report PDF export returned 22,914 bytes |
| Reports: PPTX | Implemented but not verified | Renderer exists; not exercised in recorded live run |
| Report sharing | Implemented but not verified | Token/hash/public payload code and tests; no live share test |
| Report schedules/email | Implemented but not verified | Code and SMTP abstraction exist; no live email/schedule test |
| AI report assistant/actions | Implemented but not verified | Code/tests; no live exercise |
| Analysis CSV/XLSX export | Implemented but not verified | Code and tests; no current download verification |
| AI Analyst investigations | Implemented but not verified | Router/runner/tests; no live workflow |
| Deterministic anomaly detection | Implemented but not verified | Service/UI/tests and prior QA; not re-run in Phase 1 |
| Quality score | Implemented but not verified | Heuristic code and tests; not re-run in Phase 1 |
| Supabase login/registration | Implemented but not verified | Frontend/backend code and pages exist; no Supabase project/credentials; login page renders only |
| Workspace roles/isolation | Implemented but not verified | Authorization code/tests exist; live two-account isolation is blocked |
| Groq integration | Implemented and verified | Recorded live provider calls; Phase 1 did not call the provider |
| Gemini integration | Implemented but not verified | Provider code/tests; no key/live call |
| Docker images/stack | Implemented and verified | Recorded local build/run and health/migrations/persistence evidence |
| Public deployment/TLS | Partially implemented | Compose/Caddy/config exist; no host/domain/TLS/public deployment |
| Responsive browser QA | Partially implemented | 15 captures across four widths; not exhaustive/authenticated |
| Token streaming | Planned but not implemented | Explicitly deferred to v1.1 |
| Controlled data repair | Planned but not implemented | Explicitly deferred to v1.1 |

No feature is marked verified solely because a README claims it. The evidence column records what was actually run or what remains unexercised.

---

## 17. Git history and repository state

### Commits available

| Commit | Date | Subject | Observation |
|---|---|---|---|
| `7c6227b` | 2026-11-10 22:34 +0530 | Baseline: Souly AI monorepo snapshot (Phases 1-7A.2) | Large initial snapshot including backend, frontend, 16 migrations and tests |
| `d761239` | 2026-11-10 22:47 +0530 | Phase 0: CI, security upgrade, config fixes, progress record | CI, requirements, Compose, status record |
| `397de94` | 2026-11-10 23:09 +0530 | Phase 7B/7C: evidence fix, follow-ups, SQL transparency, rename | Insights/conversations/UI follow-up work |

Branch: `main` only. No remote branch information was available in this workspace.

### Current working tree

- 59 changed/untracked entries; most feature, deployment, documentation and test work is **not committed**.
- The tracked commit history therefore cannot date most of the implemented features. Any development-history dates for those features must be treated as unknown unless supported by file metadata or docs.
- Existing uncommitted work must be preserved; no reset, stash, checkout or overwrite was performed.

### Migration history

The migration filenames and revision chain provide evidence of schema evolution: initial data model, profiles, analysis statuses, driver analysis, insights, investigations, dashboards, data models, reports, distribution, AI model suggestions, report AI actions, investigation workspace, and identity/workspaces. File creation dates are not sufficient to infer exact product release dates.

---

## 18. Known limitations and missing/incomplete functionality

### External blockers

1. **Live Supabase authentication is blocked.** `backend/.env` and `frontend/.env.local` exist, but no verified Supabase project URL/JWKS/anon-key/callback configuration was exposed or exercised. Registration, confirmation, login, logout, refresh, workspace switching and two-account isolation remain unverified.
2. **Public deployment is blocked.** No host, DNS, domain, TLS certificate, managed PostgreSQL instance, hosting credentials or public URL exists.
3. **Live Gemini is blocked.** No Gemini key is configured.
4. **Production PostgreSQL verification is absent.** Local PostgreSQL and Docker persistence were exercised; managed SSL/pooling/backup policy are not.

### Product/technical limitations

- Token streaming is deferred.
- Controlled data repair is deferred.
- Quality score is a documented heuristic, not a statistical guarantee.
- Anomalies are statistical deviations, not confirmed business problems or causes.
- Rate limiting and the report scheduler are in-process/per-worker; multi-worker production needs shared infrastructure.
- SMTP/report delivery requires external configuration.
- Dashboard/report sharing is token-based; anyone with a valid token can view the sanitized payload.
- No exhaustive authenticated browser/role matrix, cross-browser or screen-reader audit.
- No external penetration test or production header/TLS verification.
- No customer/revenue/traffic/performance claims are supported by the repository.

### Environment/configuration observations

- Root `.env` is missing; `backend/.env` and `frontend/.env.local` are present. Their contents were deliberately not read or printed.
- Root `.env.example` contains placeholders only.
- Local Node is 22.20.0/npm 11.14.1; local Python is 3.13.7; the production image targets Python 3.12.
- Test collection succeeded with 706 tests, but Phase 1 did not run the suites.
- `.e2e-frontend.log`, `backend/backend.log`, `backend/.pytest-full.log` and `backend/edit_backend.py` exist as repository artifacts/developer leftovers; they are not part of the documented runtime path.

### Documentation inconsistencies

- `docs/testing/TESTING.md` still says Docker builds could not run because the daemon was unavailable; later recorded evidence and `PROJECT_COMPLETION_STATUS.md` show successful image builds.
- `docs/README.md` says Docker/config are prepared but “nothing is deployed”; that is true for public deployment but can be read as contradicting the verified local stack.
- `backend/README.md` lists endpoints as “Implemented” and then labels some of the same endpoints “Planned”.
- The requested BRD/PRD/TDD formats do not yet exist; existing PRODUCT/ARCHITECTURE docs overlap with them.

---

## 19. Major Phase 1 findings

### Strengths

1. The core trust boundary is real in code: SQL is parsed, not string-matched; execution re-validates; read-only/timeout/limits are enforced.
2. The provider abstraction is clean and server-side; Groq is configuration, not a hard-coded vendor path.
3. The data model is broad and coherent: identity, datasets, analyses, conversations, dashboards, data models, investigations, reports and distribution all have migrations and APIs.
4. The frontend uses a same-origin BFF rather than exposing a backend API key.
5. Automated test infrastructure is substantive and uses real PostgreSQL for DB-dependent behavior.
6. Deployment artifacts are present and locally exercised; CI includes migrations, builds and dependency/secret checks.

### Risks and gaps

1. **Live authentication is the largest product risk.** The code has a strong authorization model, but two-account isolation and session behavior are unverified.
2. **Documentation and repository state drift.** Three commits versus dozens of uncommitted files means the “official” history is incomplete; stale statements exist in multiple docs.
3. **Verification provenance is mixed.** Some features have recorded end-to-end evidence; others only have code/tests. This discovery does not convert the latter into verified claims.
4. **Excel, PPTX, sharing, schedules, email, investigations and model workflows lack current live evidence.**
5. **Public deployment is not started**, so TLS, proxy headers, production CORS, managed DB and backups remain unknown in the deployed environment.
6. **Runtime mismatch risk:** local Python 3.13 versus image Python 3.12; Phase 6 must run in the intended environment.
7. **Local artifacts and untracked files** need a deliberate cleanup/ownership decision before a release commit; they must not be deleted blindly.

---

## 20. Phase 1 conclusion and next gate

Souly is an existing, feature-rich application rather than a scaffold. Its central architectural claim—AI proposes, backend validates, database answers—is supported by the source code and recorded tests. The largest release blockers are live identity, public deployment and the gap between documented/committed history and the actual working tree.

**Phase 1 deliverable:** this document only. No application code or data was changed.

**Next phase requires approval.** Phase 2 will reconstruct the development history from Git, migrations, documentation and file evidence, explicitly marking dates and decisions that cannot be proven. It will not invent commits or dates, and it will not start the application.
