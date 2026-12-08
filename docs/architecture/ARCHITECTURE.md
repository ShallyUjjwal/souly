# Souly AI - Technical Architecture

## System shape

```text
Browser (Next.js/React)
  |  same-origin /api/backend/*
  v
Next.js server proxy  -- adds server API key, verified session, workspace id
  |
  v
FastAPI backend
  |-- auth/workspace authorization
  |-- ingestion + profiling
  |-- planner -> AI SQL proposal -> AST validation -> read-only execution
  |-- result processing -> visualization -> evidence-validated insights
  |-- conversations, dashboards, reports, models, investigations
  |
  +--> PostgreSQL (metadata + one physical table per dataset)
  +--> AI provider (OpenAI-compatible or Gemini; server-side key only)
  +--> file storage (report exports)
```

## Frontend

- Next.js 15 App Router, React 19, TypeScript, Tailwind v4 and Recharts 3.
- `src/lib/api.ts` is the only browser module that calls the backend. It uses
  `/api/backend/*` and never holds the server API key.
- The server route `app/api/backend/[...path]/route.ts` sanitizes path segments,
  derives identity/workspace, injects credentials server-side and enforces
  same-origin mutation checks.
- `src/lib/types.ts` mirrors backend response contracts. Numeric values are
  treated as exact strings where the API supplies them.
- The analysis renderer consumes persisted results; it does not execute SQL.
- Dataset detail exposes overview, preview, columns, quality, anomalies,
  profiling and session analysis history.
- The anomaly panel is a thin client over `POST /datasets/{id}/anomalies`; it
  offers metric/date/granularity/method selection and renders measured
  deviations with explicit limitations.

## Backend

- FastAPI with thin routers and service-layer logic.
- SQLAlchemy 2 models; Alembic migrations (16 chained migrations at this
  snapshot).
- Ingestion validates extension, magic bytes, size and content; it creates a
  system-named physical table and profiles it.
- Planner decides the analysis shape before SQL exists.
- AI proposes structured SQL; the provider is replaceable.
- `SQLValidationService` uses sqlglot to parse PostgreSQL SQL and validate
  statement type, table scope, functions, joins and limits.
- `SQLExecutionService` re-validates, opens a dedicated connection, sets a
  read-only transaction and statement timeout, and caps rows/bytes.
- Deterministic services build summaries, visualization recommendations and
  evidence-checked insights.

## Database

- PostgreSQL stores users, workspaces, memberships, datasets, profiles,
  analyses, conversations, dashboards, reports, data models, relationships,
  derived lineage, investigations, schedules and exports.
- Each dataset owns a physical table with a system-generated name. User/AI
  input never becomes an identifier.
- Workspace ownership is on root resources; dependent resources inherit it
  through those roots.
- Migrations are additive and applied with `alembic upgrade head`. The Docker
  backend applies them at startup.
- Result rows are not duplicated into report/dashboard records; those features
  reference the persisted analysis.

## AI architecture

```text
question
  -> hybrid planner (analysis intent, metric/dimension/time)
  -> provider request (metadata/redacted samples only)
  -> strict structured response / SQL proposal
  -> deterministic validation and execution
  -> deterministic summary/visualization
  -> evidence verification of insight claims
```

The provider never receives database credentials or unrestricted rows, and its
output is never executed without validation. If no provider is configured, AI
endpoints return `AI_NOT_CONFIGURED` while upload, profile, preview and history
remain available. See [AI.md](AI.md).

## SQL security architecture

Layers, independently enforced:

1. Prompt guidance is advisory only.
2. AST validation: one read-only `SELECT`/`UNION`, expected table only (or
   verified model tables), no system schemas, no dangerous functions, size
   limits, verified JOIN conditions and columns in multi-table mode.
3. Executor re-validation: no public route from a SQL string to execution that
   skips validation.
4. Dedicated read-only transaction plus PostgreSQL `statement_timeout`.
5. Result processing row/byte caps.
6. Workspace authorization before a dataset is resolved.

See [SECURITY.md](../security/SECURITY.md) for attack classes and test evidence.

## Authentication and workspace isolation

- Souly authenticates users itself. FastAPI stores Argon2id password hashes,
  issues 15-minute HS256 access tokens (`iss`, `aud`, `typ`, `sid` pinned and
  checked, plus an active-session lookup) and opaque 30-day refresh tokens
  stored only as hashes, rotated on use, with reuse detection that revokes the
  session family.
- The Next.js server keeps the tokens in HttpOnly cookies, refreshes them when
  needed, enforces same-origin + double-submit CSRF on mutations, and forwards
  the access token; browser supplied `Authorization`, `X-API-Key` and workspace
  values are discarded.
- Membership roles: owner, admin, editor, viewer. Reads require membership;
  mutations require editor/appropriate role; member management requires admin.
- Foreign resource ids return 404 rather than confirming existence.
- `AUTH_REQUIRED=false` exists for local/hermetic tests only; production startup
  validates that authentication is required.

Authentication is covered by backend tests against PostgreSQL and frontend
route/component tests. A live browser run on a deployed origin has not been
done yet.

## Standalone anomaly detection

- Input: one numeric column, one date/datetime column, granularity
  (day/week/month), method (`robust_zscore` or `iqr`).
- Aggregates `SUM(metric)` per period through the existing read-only executor.
- Requires at least four periods.
- Robust method uses median and MAD (falling back to standard deviation when
  MAD is zero); IQR uses quartile bounds.
- Returns period, observed value, baseline, deviation, percentage, direction,
  score, explanation and limitations.
- It never modifies source data, creates an analysis row, calls an LLM or claims
  causation.

## Deliberately deferred architecture

- **Streaming:** requires a streaming endpoint, cancellation protocol,
  idempotent persistence and partial/error recovery; adding it without those
  guarantees would weaken the existing reliable flow.
- **Controlled repair:** requires a correction proposal model, preview,
  approval state, derived dataset creation and audit trail while preserving the
  immutable source. It is a v1.1 feature, not an unsafe automatic mutation.
