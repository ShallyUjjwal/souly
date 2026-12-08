# Souly AI — Technical Design Document (TDD)

**Document owner:** Engineering  
**Version:** 1.0  
**Date:** 2026-11-22  
**Status:** Current implementation design, with known limitations and future extensions marked  
**Repository:** the repository root (`souly/`)  
**Related:** [PROJECT_DISCOVERY.md](../project-status/PROJECT_DISCOVERY.md), [DEVELOPMENT_HISTORY.md](../project-status/DEVELOPMENT_HISTORY.md), [BRD.md](../product/BRD.md), [PRD.md](../product/PRD/Souly_PRD_v1_2026-11.md), [TESTING.md](TESTING.md)

> **Evidence boundary:** This TDD describes the repository as executed during the 2026-11-22 audit. “Verified” means the cited automated or live check was actually run. Blocked external integrations are labeled as such. Proposed mechanisms are labeled future work and are not implied to exist.

---

## 1. Architecture

### 1.1 System context

```text
Browser
  -> Next.js 15 / React 19 (UI + server-side BFF proxy)
      -> FastAPI (business API)
          -> PostgreSQL 18 (metadata + one physical table per dataset)
          -> AI provider (OpenAI-compatible or Gemini)
          -> File storage (generated exports)
          -> Supabase Auth/JWKS (intended production identity)
```

The architecture has three execution zones:

1. **Browser zone:** React UI. No database password, AI key or backend API key is exposed here.
2. **Next.js server zone:** page rendering, session handling, middleware and `/api/backend/*` proxy. It injects the server API key and forwards the verified bearer token.
3. **FastAPI/PostgreSQL zone:** authorization, dataset scope resolution, AI orchestration, SQL validation, read-only execution, persistence and exports.

### 1.2 Architectural principles

- **Server-authoritative trust:** the AI and browser are untrusted inputs.
- **Defense in depth:** prompt guidance, AST validation, executor re-validation, read-only transaction, schema pinning, timeout and result caps are independent controls.
- **Dataset isolation:** a client supplies a dataset/model id, never a physical table name; the backend maps it to a verified table.
- **Numbers from data, not prose:** persisted rows come from executed SQL; narrative claims are checked against those rows.
- **Persistence before presentation:** completed results and report references are stored so exports do not require re-running AI or SQL.
- **Controlled degradation:** missing AI/identity/email produces explicit errors or disabled features, never fabricated success.
- **Bounded work:** upload, prompt context, query rows/bytes, investigation steps, reports and dashboard items have hard limits.

### 1.3 Runtime topology

- Local development: Uvicorn on `127.0.0.1:8000`, Next.js on `127.0.0.1:3000`, PostgreSQL on `127.0.0.1:5432` or an isolated audit instance on `5433`.
- Container topology: `db` (PostgreSQL 18), `backend` (Python 3.12 image), `frontend` (Node 22 multi-stage image), optional `caddy` TLS edge.
- The Next.js BFF is the browser-facing origin; the backend is intended to be private in production.

### 1.4 Component diagram

See [`diagrams/system_architecture.mmd`](../architecture/diagrams/system_architecture.mmd), [`data_flow.mmd`](../architecture/diagrams/data_flow.mmd), [`authentication_flow.mmd`](../architecture/diagrams/authentication_flow.mmd) and [`workspace_authorization.mmd`](../architecture/diagrams/workspace_authorization.mmd).

---

## 2. Modules

### 2.1 Backend modules

| Module | Responsibility |
|---|---|
| `app/main.py` | FastAPI construction, middleware, exception handlers, router registration, optional scheduler |
| `app/config.py` | Pydantic settings, environment configuration, production fail-closed checks |
| `app/database.py` | SQLAlchemy engine/session factory and `get_db` dependency |
| `app/security.py` | Server API-key dependency and token/auth helpers |
| `app/auth.py` | Supabase token verification and application user resolution |
| `app/authorization.py` | Workspace membership/role checks and resource scoping |
| `app/middleware.py` | Request ID, redacted access logging |
| `app/http_security.py` | Body-size limit and in-process sliding-window rate limiter |
| `app/routers/datasets.py` | Upload, list/detail, rename/delete, profile/preview, anomalies |
| `app/routers/analysis.py` | Verified analysis query, retrieval, exports, recent analyses |
| `app/routers/conversations.py` | Conversation CRUD and messages |
| `app/routers/auth.py` | `/auth/me` and workspace/member management |
| `app/routers/health.py` | Liveness/readiness |
| `app/routers/investigations.py` | Bounded AI Analyst endpoints |
| `app/services/ingestion_service.py` | File validation, parsing, physical-table creation |
| `app/services/profiling_service.py` | Column profiles, samples, quality observations/score |
| `app/services/dataset_service.py` | Dataset metadata operations and scoping |
| `app/services/analysis_*` | Response assembly, calculations, exports |
| `app/services/sql_validation_service.py` | Authoritative SQL AST security boundary |
| `app/services/sql_execution_service.py` | Read-only execution, timeout, caps |
| `app/services/result_processing_service.py` | Row/byte limiting and serialization |
| `app/services/anomaly_service.py` | Deterministic time-series anomaly analysis |
| `app/services/identity_service.py` | User/workspace/member lifecycle |
| `app/analysis/` | Planner, context, analysis schemas/types |
| `app/ai/` | Provider abstraction, OpenAI-compatible/Gemini adapters, prompts, SQL generator |
| `app/insights/` | Evidence checking and insight generation |
| `app/visualization/` | Deterministic chart recommendation rules |
| `app/dashboards/` | Dashboard persistence and API |
| `app/data_models/` | Models, relationships, join paths, fanout checks, AI modeling |
| `app/reports/` | Reports, AI assistant, distribution, PDF/PPTX rendering |
| `app/analyst/` | Bounded investigation planner/runner/validation |
| `app/models/` | SQLAlchemy ORM models (26 application tables) |
| `app/schemas/` | Pydantic request/response/domain schemas |
| `app/storage/files.py` | Export file storage abstraction |
| `app/notifications/email.py` | Logging/SMTP email providers |
| `alembic/` | 16 schema migrations |

### 2.2 Frontend modules

| Path | Responsibility |
|---|---|
| `frontend/src/app/` | App Router pages: home, datasets, analysis, conversations, dashboards, models, reports, investigations, login/register/reset |
| `frontend/src/app/api/backend/[...path]/route.ts` | Same-origin BFF proxy; server API key/bearer forwarding; error normalization |
| `frontend/src/middleware.ts` | Protected-route session check and redirect |
| `frontend/src/components/` | Upload, profile, analysis, evidence, chart, report, workspace UI |
| `frontend/src/lib/` | Typed API clients, Supabase browser/server clients, formatting utilities |
| `frontend/src/**/*.test.ts(x)` | Vitest/Testing Library tests (176 passing) |

### 2.3 Separation of concerns

- Routers handle HTTP concerns and dependencies; services own business logic.
- ORM models are persistence records; Pydantic schemas define external contracts.
- The AI layer returns structured proposals; it never receives a database session or executes SQL.
- The validator/executor are the only path from proposed SQL to data.
- Report rendering reads persisted payloads; it does not call the AI or execute analysis SQL.

---

## 3. Request lifecycle

### 3.1 Browser request

1. Browser calls the Next.js origin, normally `/api/backend/<path>`.
2. Next.js middleware/session helper checks the Supabase session for protected pages/routes.
3. The proxy removes browser-supplied privilege headers, adds the server API key and a verified `Authorization` header, and forwards to FastAPI.
4. The proxy validates the backend response shape and returns JSON or a streamed file with safe headers.

### 3.2 FastAPI request

1. `RequestContextMiddleware` assigns/sanitizes `X-Request-ID`, records timing, echoes the ID.
2. `BodySizeLimitMiddleware` rejects an oversized declared body with `413`.
3. `RateLimitMiddleware` (when enabled) checks the client key and returns `429` with `Retry-After`.
4. CORS applies to configured origins only; credentials are disabled.
5. Dependencies validate the server API key, resolve the DB session and, when enabled, authenticate the bearer token.
6. Routers validate request schemas and resource ids.
7. Workspace authorization resolves the application user and role, then scopes the resource lookup.
8. A service performs the operation in a DB transaction.
9. `SoulyError`, validation errors, HTTP exceptions and unexpected exceptions are converted to the uniform error envelope.
10. The response is returned with `X-Request-ID`; sensitive no-store responses are marked accordingly.

### 3.3 Analysis request (representative)

```text
POST /analysis/query
  -> API key + workspace auth
  -> dataset lookup scoped to workspace
  -> planner (deterministic/hybrid)
  -> AI SQL generation (structured output)
  -> parse + validate AST
  -> execute read-only on a dedicated connection
  -> cap/process rows
  -> deterministic chart + evidence-checked insights
  -> persist Analysis
  -> return result
```

The AI is never given an ORM session and never receives a connection string.

---

## 4. Data model

### 4.1 Core domain concepts

- **User:** application identity mapped to an external Supabase subject.
- **Workspace:** tenant boundary owning datasets, models, reports and memberships.
- **Workspace member:** user-role assignment.
- **Dataset:** uploaded tabular source plus a system-generated physical table.
- **Data column / profile:** detected schema facts, samples, quality observations.
- **Analysis:** one question, plan, SQL, result and evidence record.
- **Conversation / message:** bounded follow-up context; messages reference analyses.
- **Dashboard / item:** presentation layout referencing analyses.
- **Data model / table / relationship:** logical multi-table layer over datasets.
- **Derived dataset lineage:** provenance of a model-generated derived dataset.
- **Investigation / step:** bounded multi-step analyst run, each step linked to an analysis.
- **Report / section / block:** document composition referencing persisted analyses.
- **Report share / export / schedule / delivery:** distribution and output lifecycle.

### 4.2 Entity relationships

```mermaid
erDiagram
    USERS ||--o{ WORKSPACE_MEMBERS : joins
    WORKSPACES ||--o{ WORKSPACE_MEMBERS : has
    WORKSPACES ||--o{ DATASETS : owns
    WORKSPACES ||--o{ DATA_MODELS : owns
    DATASETS ||--|| DATASET_PROFILES : profiles
    DATASETS ||--o{ DATA_COLUMNS : contains
    DATASETS ||--o{ ANALYSES : produces
    CONVERSATIONS ||--o{ CONVERSATION_MESSAGES : contains
    ANALYSES ||--o{ CONVERSATION_MESSAGES : answers
    DATA_MODELS ||--o{ DATA_MODEL_TABLES : contains
    DATA_MODELS ||--o{ DATA_RELATIONSHIPS : defines
    DATA_MODELS ||--o{ DERIVED_DATASET_LINEAGE : records
    INVESTIGATIONS ||--o{ INVESTIGATION_STEPS : contains
    ANALYSES ||--o{ INVESTIGATION_STEPS : backs
    DASHBOARDS ||--o{ DASHBOARD_ITEMS : contains
    ANALYSES ||--o{ DASHBOARD_ITEMS : referenced_by
    REPORTS ||--o{ REPORT_SECTIONS : contains
    REPORTS ||--o{ REPORT_BLOCKS : contains
    ANALYSES ||--o{ REPORT_BLOCKS : referenced_by
    REPORTS ||--o{ REPORT_SHARES : shares
    REPORTS ||--o{ REPORT_EXPORTS : exports
    REPORTS ||--o{ REPORT_SCHEDULES : schedules
    REPORT_SCHEDULES ||--o{ REPORT_DELIVERIES : delivers
```

The full 26-table view is in [`diagrams/database_er.mmd`](../architecture/diagrams/database_er.mmd).

### 4.3 Ownership and tenancy

Workspace ownership is propagated through `workspace_id` on datasets, models and reports; dependent rows inherit scope through their parent. Workspace checks are performed before returning a resource; foreign ids are presented as not found where confirmation would leak existence.

### 4.4 Dataset physical tables

Each dataset gets a separate table named with the configured prefix and a server-generated identifier. User text never becomes a SQL identifier. Column names are normalized to safe unique identifiers, while display names preserve the original labels.

### 4.5 JSON payload fields

Analysis result rows, chart specs, insights, execution metadata and report block content are stored as JSON where their shape varies by analysis. The database enforces referential integrity and bounded layout; Pydantic validates external shapes.

---

## 5. Database schema

The migrations are authoritative. The table inventory below describes the 26 application tables and their key columns.

| Table | Purpose | Key columns / notes |
|---|---|---|
| `users` | Application identity | `id`, external subject, email, display name, timestamps |
| `workspaces` | Tenant/workspace | `id`, name, slug, owner, timestamps |
| `workspace_members` | Membership/role | workspace/user, role, unique membership |
| `datasets` | Dataset metadata | workspace/owner, name, original filename, physical table, row/column counts, status |
| `data_columns` | Detected columns | dataset, name, data type, position, null/uniqueness facts, samples |
| `dataset_profiles` | Profile summary | dataset (one-to-one), counts, quality score/band, issues, profiled time |
| `analyses` | Verified analysis | dataset, conversation, question, type, plan, SQL, status, result JSON, metadata, insights, evidence, error |
| `conversations` | Follow-up thread | dataset, title, timestamps |
| `conversation_messages` | Thread messages | conversation, role, content, analysis reference, sequence/time |
| `dashboards` | Analysis board | dataset, name, description, timestamps |
| `dashboard_items` | Board tile | dashboard, analysis, title, grid position/size; bounded by checks |
| `data_models` | Multi-table model | workspace, anchor dataset, name, description |
| `data_model_tables` | Model membership | model, dataset, alias, role; uniqueness |
| `data_relationships` | Accepted/proposed joins | model, endpoint table/column pairs, join type, status, confidence/provenance |
| `derived_dataset_lineage` | Derived-data provenance | model, derived dataset, source description |
| `model_suggestions` | AI relationship suggestions | model, proposal payload, confidence, status |
| `investigations` | Bounded analyst run | dataset/model, workspace, question, status, plan, budgets |
| `investigation_steps` | Step record | investigation, sequence, type, status, analysis reference, output/error |
| `reports` | Report document | workspace, optional dataset/model source, name, description |
| `report_sections` | Section/grouping | report, title, sequence |
| `report_blocks` | Content block | report, optional section, type, title/content/config, analysis reference, sequence |
| `report_ai_actions` | AI edit audit | report, action type, proposal, status, application metadata |
| `report_shares` | Capability sharing | report, token hash, expiry/revocation |
| `report_exports` | Generated file record | report, format, status, storage key, size, error |
| `report_schedules` | Recurring delivery | report, cadence, recipients, timezone, enabled, next run |
| `report_deliveries` | Delivery attempt | schedule, export, status, error, delivered time |

### 5.1 Integrity constraints

- Foreign keys use explicit on-delete behavior appropriate to ownership (cascade for owned children).
- Unique constraints cover memberships, model table aliases, report ordering where required and share token hashes.
- Check constraints bound dashboard grid values; application limits bound investigation/report sizes.
- Indexed foreign keys support list/detail and workspace-scoped queries.

### 5.2 Physical-table lifecycle

Upload creates the physical table and metadata in one logical operation. Parse or metadata failure rolls back and records a failed dataset where appropriate. Dataset deletion removes the physical table and cascading metadata through the service path; direct SQL deletion is not exposed to users.

### 5.3 Schema conventions

- UUID primary keys for application entities.
- UTC timestamps; server-generated created/updated values.
- Explicit enum/status strings rather than free-form lifecycle text.
- JSON columns only for variable analytical/document payloads, not for authoritative relational links.
- `alembic/env.py` excludes physical dataset tables from autogenerate drift so dynamic tables do not appear as dropped schema.

---

## 6. Migrations

The audit applied 16 migrations to a fresh isolated PostgreSQL container; head is `0016_identity_workspaces`, and `alembic check` reported **“No new upgrade operations detected.”**

| Revision | Purpose |
|---|---|
| `0001_initial_schema` | Datasets, columns, analyses base schema |
| `0002_dataset_profiles` | Profile table |
| `0003_analysis_lifecycle_statuses` | Analysis lifecycle statuses |
| `0004_analysis_execution_statuses` | Execution status fields |
| `0005_add_driver_analysis_type` | Driver analysis type |
| `0006_add_analysis_insights` | Insights JSON |
| `0007_align_unique_indexes` | Unique-index alignment |
| `0008_add_investigations` | Investigations and steps |
| `0009_dashboards` | Dashboards and items |
| `0010_data_models` | Models, tables, relationships |
| `0011_reports` | Reports, sections, blocks |
| `0012_report_distribution` | Shares, exports, schedules, deliveries |
| `0013_ai_model_suggestions` | AI modeling suggestions |
| `0014_report_ai_actions` | Report AI action audit |
| `0015_investigation_workspace` | Workspace scoping for investigations |
| `0016_identity_workspaces` | Users, workspaces, memberships, ownership backfill |

### 6.1 Migration safety

- Migrations are additive/backfill-oriented; no destructive production operation was performed in this audit.
- Identity migration creates a legacy owner mapping for pre-identity data using the configured bootstrap email.
- Migration test strategy: apply all upgrades to a disposable database, run the suite, optionally downgrade/upgrade a temp database, then verify `alembic check`.
- Production requires a verified backup and a maintenance/rollback plan before applying.

### 6.2 Known migration caveat

The identity migration’s legacy mapping must be reviewed against the real pre-production dataset. A placeholder bootstrap owner is suitable for local migration verification, not an authorization decision for a real customer environment.

---

## 7. APIs

The OpenAPI document exposes **88 paths** across the groups below. FastAPI generates the schema at `/openapi.json` and interactive docs at `/docs`.

| Group | Prefix | Representative operations |
|---|---|---|
| Health | `/health` | Liveness, readiness/DB check |
| Auth | `/auth` | Current user/profile |
| Workspaces | `/workspaces` | List/create/get/update; members list/add/update/remove |
| Datasets | `/datasets` | Upload, list, detail, rename, delete, profile, preview, anomaly detection |
| Analysis | `/analysis` | Query, list recent/recent router, detail, CSV/XLSX export |
| Conversations | `/conversations` | Create/list/detail/rename/delete; list/add messages |
| Dashboards | `/dashboards` | Create/list/detail/update/delete; item create/update/delete |
| Data models | `/data-models` | CRUD; tables; relationships; detection/suggestions; AI suggestions; multi-table query |
| Investigations | `/investigations` | Create/list/detail; approve/pause/resume/cancel; steps; report/dashboard creation |
| Reports | `/reports` | CRUD; sections; blocks; reorder; AI actions; export; share; schedules |
| Public reports | `/shared/reports/{token}` | Presentation-only shared report |
| Distribution | `/reports/{id}/...` | Share/revoke, exports, schedules, deliveries |

### 7.1 API conventions

- JSON for business resources; multipart for uploads; binary attachment for exports.
- UUID path identifiers.
- Stable machine-readable error codes.
- Server API key required for business endpoints; public share route uses a capability token instead.
- Same-origin mutation enforcement is applied through the Next.js proxy/backend checks.
- List endpoints are workspace-scoped and bounded.
- Exports set `Cache-Control: no-store` and content-disposition filenames.

### 7.2 Status codes

| Code | Meaning |
|---|---|
| 200 | Successful read/update/export |
| 201 | Created resource/analysis |
| 204 | Deleted/no content |
| 400 | Domain request error |
| 401 | Missing/invalid API key or bearer |
| 403 | Role/origin/permission denial |
| 404 | Missing or foreign resource |
| 409 | State conflict (e.g. incomplete export, duplicate relationship) |
| 413 | Request body too large |
| 422 | Schema/SQL/domain validation |
| 429 | Rate limited |
| 502 | Provider/query execution upstream failure |
| 504 | Query timeout |
| 500 | Controlled unexpected error with request id |

---

## 8. Request schemas

### 8.1 Dataset and analysis

| Schema | Fields | Bounds/notes |
|---|---|---|
| Upload | multipart file | Extension + magic + size; 50 MB default |
| Dataset rename | `name` | Trimmed, 1–255 |
| Analysis query | `dataset_id`, `question` | UUID; question ≤500 |
| Anomaly request | `metric_column`, `date_column`, `granularity`, `method` | Validated against dataset columns; ≥4 periods |
| Export query | `format=csv|xlsx` | Allow-listed format |

### 8.2 Conversations

- Create: dataset id, optional title.
- Rename: title bounded.
- Message create: content ≤500 characters.
- IDs are UUIDs; message role is server-generated (`user`/`assistant`).

### 8.3 Dashboards

- Board create: dataset id, name, optional description.
- Item create/update: analysis id, optional title, bounded `x/y/w/h`.
- Grid bounds mirror configuration and DB checks.

### 8.4 Data models

- Model create: optional anchor dataset, name/description.
- Table add: dataset id, alias, role (`base`/`lookup`/`fact`/etc. as supported).
- Relationship: endpoint dataset/column pairs, join type; status transitions explicit.
- Detection/suggestion requests bounded by configured probe/result limits.
- Multi-table query carries model id plus question; server derives allowed tables/joins.

### 8.5 Reports

- Report create: workspace-scoped source dataset/model, name/description.
- Section/block create/update: type, title/content/config, optional analysis id, order.
- Reorder payloads contain bounded id lists belonging to the report.
- AI action request: bounded instruction plus optional selection; response is a proposal.
- Export request: `format=pdf|pptx`.
- Share request: optional expiry; response includes capability URL/token once.
- Schedule request: cadence/timezone/recipients/enabled; recipient list bounded.

### 8.6 Auth/workspace

- Workspace create/update: name/slug.
- Member add: email/user reference + role.
- Member update: role.
- Authentication itself is delegated to Supabase; the backend consumes a bearer token, not a password.

### 8.7 Validation rules

- Pydantic enforces types, UUIDs, string lengths and required fields.
- Cross-resource ownership is checked in services, not trusted from the body.
- Unknown/extra fields are rejected where practical; sensitive values are not echoed in validation errors.
- File content validation is separate from filename/extension validation.

---

## 9. Response schemas

### 9.1 Success envelopes

Most business endpoints return a typed resource or a list object directly, for example:

```json
{
  "id": "uuid",
  "dataset_id": "uuid",
  "status": "completed",
  "question": "revenue by region",
  "sql": "SELECT ...",
  "result": {"columns": ["region", "revenue"], "rows": [["North", 1200.0]]},
  "summary": "North has the highest revenue in the returned rows.",
  "visualization": {"type": "bar", "x": "region", "y": "revenue"},
  "insights": [],
  "evidence": {"verified": true}
}
```

Exact fields are defined by Pydantic schemas and the generated OpenAPI document; the example is illustrative, not a contract substitute.

### 9.2 Error envelope

All client-visible failures use:

```json
{
  "error": {
    "code": "STABLE_MACHINE_CODE",
    "message": "Safe user-facing explanation.",
    "details": {}
  }
}
```

`details` is optional and must not contain secrets, stack traces or raw database errors. Unhandled errors include a request id, never an internal exception message.

### 9.3 Analysis result

- `result.columns` preserves SQL output order.
- `result.rows` contains serialized values; truncation is explicit in metadata.
- `execution_metadata` includes row/column counts, time and `truncated`.
- `sql` is the normalized validated SQL; evidence may contain the proposed/validated details.
- `visualization` is a deterministic spec, not arbitrary executable frontend code.
- `insights` are bounded and carry confidence/evidence flags.

### 9.4 Export response

- Binary attachment, correct content type and filename.
- CSV uses stable quoting/encoding; cells beginning with formula sigils are neutralized.
- XLSX is generated from persisted values, not by re-running SQL.
- PDF/PPTX exports are server-rendered bytes with metadata records.

### 9.5 Pagination/bounds

List endpoints apply sensible limits; high-cardinality data is previewed or sampled. No endpoint returns an unbounded full table by default.

---

## 10. Validation

### 10.1 Layers

| Layer | Validates | Failure behavior |
|---|---|---|
| HTTP body limit | Declared content length | `413 REQUEST_TOO_LARGE` |
| Multipart/upload | Extension, magic, byte size, non-empty | `422` controlled code |
| Pydantic | Types, UUIDs, lengths, enums | `422 REQUEST_VALIDATION_FAILED` with safe locations/messages |
| Domain service | Dataset state, column existence, period count, role | `SoulyError` 4xx |
| Authorization | API key, token, workspace membership, role | 401/403/404 |
| AI output | Structured schema/parse | Controlled generation failure |
| SQL AST | One read-only statement, table/schema/function/join/column/limit policy | `validation_failed`; no execution |
| Executor | Re-validates SQL before execution | `QUERY_EXECUTION_BLOCKED` |
| Result processing | Row/byte caps, serialization | Truncated result or bounded error |
| Report/export | Completed analyses, block/order ownership, format | 404/409/422 |
| Share token | Hash lookup, revocation/expiry | 404 without detail |

### 10.2 Upload validation

- Allow-listed extensions: `.csv`, `.xlsx`, `.xls`.
- Reject empty files and invalid magic bytes.
- Enforce configured byte limit while reading, not only from `Content-Length`.
- Parse with Pandas; normalize column identifiers; reject unusable/zero-column data.
- No formula evaluation; spreadsheet cells are read as data.

### 10.3 SQL scope validation

- Expected physical table is resolved from the dataset record, never from the request.
- Multi-table mode requires a model id and accepted relationships; allowed tables and join pairs come from server metadata.
- A validator rejection is a first-class analysis failure and never reaches execution.

### 10.4 State validation

- Analysis must be completed before export.
- Report blocks must belong to the report; analysis references must be workspace-scoped.
- Dashboard items must reference a workspace analysis and satisfy grid bounds.
- Schedule/export operations require a completed report and valid format.

### 10.5 Validation evidence

The backend suite covers malformed uploads, invalid SQL, foreign resources, role failures, export state and report/block ownership. Direct local checks additionally rejected `DELETE`, multiple statements and `pg_sleep` through the validator.

---

## 11. AI pipeline

### 11.1 Stages

```text
Question
  -> analysis planner (shape/type)
  -> context builder (verified schema, bounded/redacted samples)
  -> provider (structured SQL proposal)
  -> SQL parser/validator
  -> executor
  -> deterministic result processing
  -> chart recommendation
  -> evidence-checked insight generation
  -> persistence and response
```

### 11.2 Provider abstraction

- `app/ai/provider.py` defines the provider interface and error/response types.
- `app/ai/sql_generator.py` builds prompts and parses structured output.
- OpenAI-compatible adapter uses the configured base URL/model/key.
- Gemini adapter uses the official Google Gen AI SDK and server-side key.
- Provider selection supports explicit `openai_compatible`, `gemini`, or `auto`.
- Transient failures (429/5xx/timeout/transport) get bounded retries with backoff; non-retryable client errors fail promptly.

### 11.3 Context hygiene

- The model receives only the selected dataset/model scope.
- Sample values are bounded and truncated.
- Email/phone/card/SSN-like values and sensitive columns are redacted by default.
- Conversation history is bounded by message count and character budget.
- No credentials, connection strings, raw full tables or other workspaces are included.

### 11.4 Structured output

- The SQL proposal is expected as a structured object, not free-form code.
- Missing/unparseable output is a controlled `generation_failed` state.
- The model never receives a database handle and cannot execute its own proposal.

### 11.5 Degradation

- No key/config: `AI_NOT_CONFIGURED` and no fabricated analysis.
- Provider timeout/rate limit: controlled failure with retry guidance.
- Clarification required: return a clarification rather than risking a wrong query.
- Non-AI features (upload, history, exports of existing results) remain usable.

### 11.6 Audit evidence

Local end-to-end analysis used `scripts/mock_ai_server.py` on port 8971, an OpenAI-compatible deterministic provider created for this audit. That verifies orchestration and contracts, **not** live model quality. Live Groq/Gemini was not re-run because no credentials were available.

---

## 12. SQL generation

### 12.1 Planner

The planner classifies the question into a supported analysis shape (for example aggregate, breakdown, time series, comparison, detail, driver) and decides whether clarification is required. It uses deterministic rules and verified context; it does not invent table names.

### 12.2 Prompt construction

- Includes the business question, supported analysis shape, verified physical table, typed columns, bounded samples and hard constraints.
- Explicitly forbids multiple statements, writes, system schemas, other datasets and dangerous functions.
- Asks for a single PostgreSQL-compatible read-only query and a short rationale.
- Prompt text is advisory only; enforcement happens after parsing.

### 12.3 Generated SQL handling

1. Extract the SQL from the structured provider response.
2. Parse with `sqlglot` using the PostgreSQL dialect.
3. Normalize only after successful validation.
4. Reject empty, unparseable, multiple-statement, non-read-only, out-of-scope, dangerous, oversized or unsafe-join SQL.
5. Pass accepted SQL to the executor, which validates independently again.

### 12.4 Failure taxonomy

`EMPTY_QUERY`, `PARSE_ERROR`, `MULTIPLE_STATEMENTS`, `NON_READ_ONLY`, `SYSTEM_TABLE_ACCESS`, `INVALID_TABLE`, `DANGEROUS_FUNCTION`, `QUERY_TOO_LARGE`, `UNSAFE_JOIN`, `INVALID_COLUMN`.

### 12.5 Non-goals

- No automatic “fix the SQL until it works” loop that bypasses validation.
- No arbitrary schema exploration.
- No query execution by the model.
- No guarantee that valid SQL answers the intended business question.

---

## 13. SQL validation

### 13.1 Authoritative boundary

`app/services/sql_validation_service.py` is the security boundary. It parses SQL into an AST with `sqlglot` in the `postgres` dialect and makes decisions from the tree, not substring matching. This avoids both comment/string evasion and false positives on column names such as `dropdown_rate`.

### 13.2 Checks

| Check | Rule |
|---|---|
| Empty | Reject blank/whitespace |
| Parse | Reject malformed SQL |
| Statement count | Exactly one statement |
| Statement type | Allow-list `SELECT`/`UNION` only |
| Read-only semantics | Reject `SELECT INTO`, row locks, data-modifying CTEs, INSERT/UPDATE/DELETE/MERGE |
| Schemas | Reject `pg_catalog`, `information_schema`, `pg_toast`, non-`public` schemas |
| Tables | Single-table: exactly the expected physical table. Multi-table: only model-verified tables/aliases |
| Functions | Reject documented filesystem/admin/session/DoS functions (`pg_read_file`, `dblink`, `pg_sleep`, `set_config`, sequence functions, advisory locks, etc.) |
| Limit | Reject an explicit LIMIT above `MAX_QUERY_ROWS`; executor caps unbounded results |
| Joins | Multi-table: every `ON` equality must exactly match an accepted relationship pair; comma joins/`ON TRUE`/extra boolean logic rejected |
| Columns | Multi-table: qualified columns must exist in profiling metadata; unqualified columns must match at least one verified table |
| CTEs | CTE aliases are not treated as external tables |

### 13.3 Output

`SQLValidationResult` returns `valid`, a safe reason, normalized SQL when valid, referenced tables and stable validation error codes.

### 13.4 Defense in depth

Validation is not the only control: the executor re-validates, opens a read-only transaction, pins `search_path`, sets a statement timeout and applies row/byte caps. The read-only transaction is a backstop, not a replacement for rejecting unsafe SQL with a clear user-facing reason.

### 13.5 Residual limitation

The dangerous-function list is documented but cannot be a closed set in PostgreSQL. Unknown functions are not automatically dangerous by name, but schema/table/read-only controls still constrain access. A production security review should test the deployed PostgreSQL role privileges and consider a database role limited to SELECT on approved tables.

---

## 14. SQL execution

### 14.1 Execution path

`SQLExecutionService.execute` (single table) and `execute_multi_table` both funnel into `_execute_validated`, so no public method skips validation.

### 14.2 Controls

1. Re-validate the normalized SQL against the dataset/model policy.
2. Check out a dedicated SQLAlchemy connection from the application engine.
3. Open a transaction and `SET TRANSACTION READ ONLY`.
4. `SET LOCAL search_path TO public`.
5. `SET LOCAL statement_timeout = <configured ms>`.
6. Execute exactly one validated statement.
7. Fetch at most `MAX_QUERY_ROWS + 1` rows to detect truncation.
8. Process rows/bytes through `ResultProcessingService`.
9. Commit the read-only transaction and return the connection to the pool.

### 14.3 Why a separate connection

The caller’s ORM session may need to write the Analysis row after execution. Putting that session into a read-only transaction would block its legitimate writes. A dedicated connection provides isolation without introducing a second database system.

### 14.4 Error mapping

- PostgreSQL `57014` (query canceled by timeout) -> `504 QUERY_TIMEOUT`.
- Other operational/SQLAlchemy errors -> `502 QUERY_EXECUTION_FAILED` with a safe message.
- Validation failure before execution -> `422 QUERY_EXECUTION_BLOCKED`.
- No SQL text or database detail is included in the client error.

### 14.5 Result limits

- Row cap default 10,000.
- Result byte cap default 5,000,000.
- The extra fetched row detects truncation; the processor marks `truncated`.
- Executor time default 30 seconds.

### 14.6 Explicitly not allowed

DDL, DML, multiple statements, `SELECT INTO`, row locks, data-modifying CTEs, system schemas, other datasets, unverified joins and dangerous functions.

---

## 15. Result processing

`ResultProcessingService` receives column names and raw rows, then:

- preserves SQL column order;
- serializes values safely (dates, decimals, nulls, binary/unsupported values);
- limits rows and total serialized bytes;
- reports truncation explicitly;
- produces `AnalysisResult` and `ExecutionMetadata` records.

Execution metadata includes row count, column count, columns, elapsed milliseconds and `truncated`. Persisted results are the source for UI rendering and CSV/XLSX export; export does not re-run SQL.

---

## 16. Calculations

`app/services/analysis_calculations.py` provides deterministic result calculations used by evidence and KPI-style outputs. Design rules:

- Calculations operate on the executed rows, not model prose.
- Numeric conversion handles nulls/non-numeric values conservatively.
- Aggregates, deltas, shares and comparisons are derived from result columns.
- The same values feed the UI, evidence checks and exports.
- No business calculation is hidden inside a prompt.

Analysis types and calculation choices are selected by the planner; the model proposes SQL but does not compute the final displayed totals.

---

## 17. Visualization

`app/visualization/` deterministically recommends a chart from result shape and configuration thresholds:

- line for time series with sufficient points;
- bar for categorical comparison;
- pie only for small category counts and non-negative parts;
- table fallback for high cardinality or unsupported shapes.

Thresholds include max categories (20), max pie categories (8) and max series (8). The recommendation yields a declarative spec consumed by the frontend; it is not arbitrary executable chart code. Charts for PDF export are rendered server-side from the same persisted result.

---

## 18. Insights

### 18.1 Generation

`app/insights/` builds bounded insight context from persisted results and asks the provider for structured observations. If insight generation fails, the verified analysis remains completed and usable without narrative claims.

### 18.2 Evidence checking

The evidence layer (`app/insights/evidence.py`) verifies numeric claims against result facts. Unsupported claims are rejected or omitted. Summary language is constrained to what the rows support; associations are labeled as associations, not causes.

### 18.3 Persistence

Insights are stored on the Analysis record with confidence/evidence metadata so they can be reviewed and exported consistently. Limits include minimum confidence and bounded context rows.

### 18.4 Known limitation

Evidence checking reduces unsupported numeric claims but does not prove business meaning, statistical significance or causality. Live model behavior was not benchmarked in this audit.

---

## 19. Conversations

- A conversation belongs to a dataset and carries a title.
- Each user message creates a user turn and a new analysis via the verified pipeline.
- The assistant turn references the resulting analysis; it never reuses prior numbers as new evidence.
- Context is bounded by recent message count (20) and total characters (30,000).
- Rename/delete are scoped and role-checked; deleting a conversation does not silently delete unrelated analyses.
- Local audit verified a two-turn conversation with four messages and two completed analyses (3 and 2 rows).

Conversation context is guidance only; every analytical answer must have its own persisted analysis and executed SQL.

---

## 20. Dashboards

- A dashboard belongs to a dataset and workspace.
- Items reference analyses; analysis content is not copied into the dashboard.
- Grid position/size is bounded by configuration and DB checks.
- Maximum 24 items per board by default.
- Create/update/delete item operations validate ownership and bounds.
- The board is a presentation surface; it does not re-execute SQL on load.

Status: implemented and covered by backend tests, not exercised in the local browser audit.

---

## 21. Datasets

- A dataset is the workspace-scoped unit of upload, profiling, analysis and reporting.
- Display name is user-editable; the physical table name is immutable and system-generated.
- `row_count`, `column_count`, status and file metadata are persisted.
- Profile/preview endpoints read metadata and bounded data.
- Dataset deletion is an owned operation; direct SQL deletion is not exposed.
- Analysis, conversation, dashboard, model and report references enforce their own state/ownership rules.
- Local audit verified CSV/XLSX upload, profile/preview, rename and anomaly detection.

---

## 22. Attachments and uploads

### 22.1 Pipeline

```text
multipart file
  -> extension/size/magic validation
  -> read with upload cap
  -> pandas parse (CSV/XLSX/XLS)
  -> normalize columns
  -> create system physical table
  -> insert rows
  -> profile
  -> persist metadata
  -> commit
```

### 22.2 Safety

- User filename is metadata, not a filesystem path.
- No formula evaluation; CSV formula injection is neutralized on export.
- Uploads are bounded before multipart parsing and while reading.
- Parse/table failures roll back and return controlled errors.
- Dataset identifiers are UUIDs; physical names use a configured prefix.

### 22.3 Limits

- Default maximum upload: 50 MB.
- Default request body: 60 MB.
- Allowed formats: CSV, XLSX, XLS.
- Empty/invalid/unsupported files return 422.

### 22.4 Verified evidence

Local: CSV 201 (3 rows), XLSX 201 (3 rows), invalid extension 422, empty file 422. XLS parsing exists but was not separately live-exercised.

---

## 23. Multi-table data models

### 23.1 Model objects

- `data_models` groups related datasets within a workspace.
- `data_model_tables` assigns datasets an alias and analytical role.
- `data_relationships` stores endpoint columns, join type and status (`suggested`/`accepted`/`rejected`).
- `derived_dataset_lineage` records datasets produced from a model.
- `model_suggestions` stores AI proposals; nothing is auto-accepted.

### 23.2 Relationship discovery

- Deterministic detection probes at most 50 distinct values per column; it does not scan full tables.
- Candidates are ranked by type compatibility, naming and overlap.
- Suggestions are bounded (25 by default) and require explicit acceptance.
- AI modeling may add suggestions with confidence labels but cannot accept them.

### 23.3 Join planning and validation

- Only accepted relationships contribute allowed tables and join pairs.
- The join-path resolver builds a path from the anchor table to required tables.
- Fanout analysis warns when a join can multiply rows.
- Measure validation checks aggregation compatibility.
- The SQL validator enforces exact `ON` equalities from accepted relationships; altered/missing conditions are `UNSAFE_JOIN`.
- Column existence is checked against profiling metadata for multi-table queries.

### 23.4 Derived datasets

A model can produce a derived dataset with lineage. The source datasets remain immutable; lineage records provenance. Derived creation is an explicit operation, not an autonomous repair.

### 23.5 Status

Implemented with backend tests for models, relationships, detection, join paths and fanout. The local audit did not exercise a full multi-table browser flow.

---

## 24. Reports

### 24.1 Composition model

- A report belongs to a workspace and may reference a dataset/model source.
- Sections group blocks; blocks have type, content/config, order and optional analysis reference.
- Block types include narrative/summary, KPI, analysis table, chart and insight content.
- Verified analytical content is referenced by analysis id, not copied into free text as authoritative data.
- Ordering fields provide deterministic rendering; reorder operations validate report ownership.

### 24.2 Lifecycle

1. Create report.
2. Add sections/blocks.
3. Reference completed analyses.
4. Edit/reorder; optionally request AI proposals.
5. Export PDF/PPTX or share.
6. Schedule delivery if configured.

### 24.3 Source deletion

If a referenced analysis is deleted, report rendering shows an unavailable block rather than failing the entire document. Export payloads distinguish unavailable sources.

### 24.4 AI report assistant

- Generates proposed actions (add/edit/summary/insight) with bounded context.
- Proposals require explicit application.
- Applied actions are recorded in `report_ai_actions` with status/provenance.
- AI cannot publish, share or email a report.

### 24.5 Status

Report creation and PDF/PPTX export verified locally. AI assistant, sharing, schedules and email covered by automated tests but not live-exercised.

---

## 25. PDF/PPTX generation

### 25.1 Shared input

Both renderers consume a persisted report payload: report metadata, sections, blocks, analysis snapshots, charts and limitations. They do not call the AI or execute SQL.

### 25.2 PDF

`ReportPdfRenderer` uses ReportLab Platypus with:

- a cover page;
- executive summary;
- grouped section flow;
- KPI cards;
- analysis tables/charts;
- unavailable-source placeholders;
- page decoration/footer and conclusion.

Charts are rendered server-side with matplotlib from persisted result data. Tables are bounded by configured row limits.

### 25.3 PPTX

`ReportPptxRenderer` uses `python-pptx` to produce:

- cover slide;
- executive summary slide;
- KPI slides;
- block slides (narrative/table/chart/insight);
- verified markers and source footer;
- closing slide.

### 25.4 Storage and records

Exports are written through the storage abstraction and recorded in `report_exports` with format, status, key, size and error. Download is authenticated/authorized; generated files are not public by default.

### 25.5 Verified evidence

Local PDF: 30,986 bytes, 2 pages, valid `%PDF` content. PPTX: 42,985 bytes, valid PowerPoint package. Both downloaded through the Next.js proxy with 200.

---

## 26. Sharing, schedules and delivery

### 26.1 Capability sharing

- A share creates a high-entropy token; only a hash is stored in `report_shares`.
- The public route looks up the hash, checks revocation/expiry and returns a sanitized presentation payload.
- The payload excludes SQL, credentials, analysis internals and workspace data beyond the report.
- Logs redact capability-token paths.
- Revocation is supported; deleted/revoked tokens return 404.

### 26.2 Exports

- PDF/PPTX generation is explicit; failures are recorded with safe status.
- Stored exports are served only through authorized paths.
- Retention cleanup is configurable and off by default.

### 26.3 Schedules

- A schedule stores cadence, timezone, recipients and next-run state.
- The in-process scheduler is disabled by default and runs only when `SOULY_SCHEDULER_ENABLED=true`.
- A due schedule generates an export and attempts delivery through the configured email provider.
- `report_deliveries` records each attempt/status/error.

### 26.4 Email

- Providers: disabled (`""`), logging (development), or SMTP.
- No vendor SDK required for SMTP.
- Missing configuration produces a controlled failure, not a fake success.
- No live SMTP delivery was verified in this audit.

### 26.5 Known limitation

The scheduler and rate limiter are per-process. Multi-worker deployments need a shared scheduler/lock and shared limiter.

---

## 27. Authentication

### 27.1 Intended production flow

1. Browser signs in through Supabase Auth.
2. Supabase issues a session/access token.
3. Next.js middleware/`getUser` refreshes and verifies the session for protected routes.
4. The BFF forwards the bearer token to FastAPI.
5. FastAPI verifies signature/issuer/audience/expiry using JWKS (or legacy secret where configured).
6. The external subject is mapped to an application user; client-supplied user ids are ignored.

### 27.2 Fail-closed production

Production refuses to start unless:

- `SOULY_API_KEY` is at least 32 characters;
- `AUTH_REQUIRED=true`;
- `SUPABASE_URL` or `SUPABASE_JWKS_URL` is set;
- CORS origins are explicit (no wildcard);
- upload/request/rate-limit values are positive and consistent.

### 27.3 Local mode

`AUTH_REQUIRED=false` is a local/test escape hatch and is rejected in production. Local audit used it because no Supabase project was available.

### 27.4 Verification evidence

Auth/workspace tests pass in the backend suite. The login page renders. Live registration/login/logout, callback, session refresh and two-account isolation are **blocked** without credentials and are not claimed as verified.

### 27.5 RLS

Supabase row-level security policies are an external configuration concern. The repository’s backend authorization is verified in tests, but live RLS was not inspected or applied in this audit.

---

## 28. Workspace isolation

### 28.1 Scope resolution

- The authenticated application user is derived server-side.
- Workspace context comes from the route/membership, not a client-supplied user id.
- Resource queries include workspace scope through the owning dataset/model/report.
- Foreign resources return 404/denied without confirming existence.

### 28.2 Mutation isolation

Every create operation assigns the server-resolved workspace/owner. Update/delete operations resolve and authorize the resource first. Client payloads cannot reassign ownership.

### 28.3 Cross-origin protection

The browser talks to the Next.js BFF. Mutations through the proxy enforce same-origin checks; a direct foreign-origin mutation was rejected locally with 403. The backend CORS policy allows only configured origins and disables credentials.

### 28.4 Evidence

The backend suite includes identity/workspace tests, foreign-resource and role checks. Live two-account isolation remains blocked, so workspace isolation is category C overall.

---

## 29. Roles

| Role | Read | Create/edit analyses/reports | Manage content | Manage members |
|---|---|---|---|---|
| Viewer | Yes | No | No | No |
| Editor | Yes | Yes | Yes | No |
| Admin | Yes | Yes | Yes | Add/remove/update non-owner roles; cannot unilaterally manage owners |
| Owner | Yes | Yes | Yes | Full role management; last-owner guard |

Role checks are server-side. UI hiding is not the security boundary. Admin promotion/demotion of owners is restricted; the final owner cannot be removed. Tests cover role escalation and last-owner behavior.

---

## 30. Security

### 30.1 Controls

- Server API key on business endpoints; compared in constant time.
- Supabase JWT verification in production; no client-supplied identity.
- Workspace/role authorization on every scoped resource.
- SQL AST allow-list and executor re-validation.
- Read-only transaction, pinned schema, timeout, row/byte caps.
- Upload extension/magic/size/content validation.
- Same-origin proxy mutations; explicit CORS.
- Request body cap and in-process rate limiting.
- Uniform safe errors; request-id correlation.
- Sensitive share paths redacted from logs.
- Formula-injection neutralization in CSV/XLSX exports.
- Secrets only server-side; no backend/AI/database keys in `NEXT_PUBLIC_*`.

### 30.2 Credential handling

- No credentials in prompts.
- No keys in browser bundles, logs, docs or test fixtures.
- `.env` values were never read/printed in this audit; only example placeholders were used for configuration validation.
- Local audit used disposable, non-production credentials.

### 30.3 Residual risks

- No external penetration test or production database-role review.
- Dangerous SQL functions are block-listed, not proven exhaustive.
- In-process limiter is bypassable across workers.
- Live Supabase/RLS/header/TLS behavior is unverified.
- Report/share token handling is tested but not deployed.

---

## 31. Configuration

Configuration is Pydantic settings sourced from environment variables/`.env`, with `hide_input_in_errors=True`.

| Area | Variables / defaults |
|---|---|
| App | `ENVIRONMENT`, `LOG_LEVEL` |
| Database | `DATABASE_URL` (required) |
| Server API | `SOULY_API_KEY` (local default empty; production ≥32 chars) |
| Identity | `AUTH_REQUIRED`, `SUPABASE_URL`, `SUPABASE_JWKS_URL`, `SUPABASE_JWT_ISSUER`, `SUPABASE_JWT_AUDIENCE`, legacy `SUPABASE_JWT_SECRET`, cache seconds, bootstrap owner email |
| CORS | `CORS_ORIGINS` (explicit list in production) |
| Transport | `MAX_REQUEST_BYTES`, upload size, rate-limit enable/limit/window, `TRUST_PROXY_HEADERS` |
| AI | `AI_PROVIDER`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`, timeout/tokens, retries/backoff |
| Gemini | `GEMINI_API_KEY`, `GEMINI_MODEL` |
| Context hygiene | redaction flag, sample character cap |
| Query limits | `MAX_QUERY_ROWS`, `MAX_QUERY_EXECUTION_SECONDS`, `MAX_RESULT_BYTES`, chart thresholds |
| Conversation | max messages, max context chars |
| Investigations | max steps/adaptive/parallel/runtime |
| Dashboards | max items and grid bounds |
| Data models | max tables, probe values, max suggestions |
| AI confidence | high/medium thresholds (labels only) |
| Exports | storage dir, retention days, max report blocks |
| Email | provider, from, SMTP host/port/user/password/TLS |
| Public links | `PUBLIC_BASE_URL` |
| Scheduler | enabled, interval seconds |

Production validation occurs at settings construction. No secret value is echoed in a startup error.

---

## 32. Secrets

- Backend API key, database URL, AI keys, SMTP password and Supabase service material stay server-side.
- Next.js public variables are limited to Supabase URL/anon key; the anon key is designed for browser use but RLS must be correct.
- `.env` files are untracked/ignored; `.env.example` contains placeholders only.
- Runtime secrets should be injected by the deployment platform, not baked into images.
- The browser never receives `SOULY_API_KEY`, `AI_API_KEY`, `GEMINI_API_KEY`, `DATABASE_URL`, SMTP credentials or JWT secrets.
- Capability share tokens are generated server-side, stored hashed and redacted from logs.
- Audit logs must not include headers, query strings, bodies or credentials.

---

## 33. Logging

- Structured/standard Python logging configured at startup.
- Access log: client, method, redacted path, status, duration.
- `X-Request-ID` is sanitized, echoed, attached to logs and returned with unhandled errors.
- Capability token paths are redacted.
- Domain errors log code/message; unexpected errors log a stack trace server-side only.
- The client receives a safe message and request id, never a traceback or DB detail.
- No auth headers, API keys, prompt data or uploaded content are logged intentionally.

Frontend console errors were inspected during local smoke tests; no critical errors were reported on the pages exercised.

---

## 34. Error handling

### 34.1 Envelope

`SoulyError` carries a stable code, safe message and optional details; the handler emits `{"error": {...}}`. Framework validation and HTTP exceptions are normalized. Unhandled exceptions return `INTERNAL_SERVER_ERROR` with a request id.

### 34.2 Representative codes

`REQUEST_VALIDATION_FAILED`, `REQUEST_TOO_LARGE`, `RATE_LIMITED`, `UNSUPPORTED_FILE_TYPE`, `EMPTY_FILE`, `AI_NOT_CONFIGURED`, `generation_failed`, `validation_failed`, `QUERY_EXECUTION_BLOCKED`, `QUERY_TIMEOUT`, `QUERY_EXECUTION_FAILED`, `NOT_FOUND`, `FORBIDDEN`, role/auth errors, report/export state errors.

### 34.3 Failure principles

- Fail closed for identity and SQL safety.
- Fail visibly for missing optional providers.
- Do not persist a successful analysis unless execution succeeded.
- Do not export incomplete results.
- Do not let insight/report-assistant failure invalidate already verified data.
- Do not retry non-retryable provider errors indefinitely.

---

## 35. Rate limiting

### 35.1 Current mechanism

`SlidingWindowRateLimiter` keeps a per-key deque of timestamps with a lock. `RateLimitMiddleware` keys by client IP (or trusted `X-Forwarded-For` only when explicitly enabled), skips `OPTIONS` and `/health`, and returns `429 RATE_LIMITED` with `Retry-After`.

### 35.2 Defaults

- Production: enabled automatically unless explicitly overridden.
- 120 requests per 60-second window by default.
- Body-size cap: 60 MB default, separate from rate limiting.

### 35.3 Limitations

- In-process and per-worker; not shared across replicas.
- IP-based; NAT/proxy behavior affects fairness.
- No per-user quota or AI-cost budget.
- Multi-worker production should use Redis/API-gateway or edge rate limiting.

### 35.4 Verification

Hardening/security tests exercise limiter behavior and headers. No production load or distributed limiter test was run.

---

## 36. Performance

### 36.1 Bounds

| Area | Bound |
|---|---|
| Upload | 50 MB default; body 60 MB |
| AI | 60s timeout; 4,000 max tokens; bounded retries |
| Conversation | 20 messages / 30,000 chars |
| Query | 30s; 10,000 rows; 5 MB serialized result |
| Investigation | 12 steps; 5 adaptive; 2 parallel; 600s |
| Dashboard | 24 items; grid 2–12 × 1–12 |
| Data model | 25 tables; 50 probe values; 25 suggestions |
| Report | 400 export blocks default |
| Export | Bounded report table rows |

### 36.2 Local observations

- One analysis completed in ~130 ms engine execution time on the audit dataset.
- Backend suite completed in ~200.79s; frontend 174 tests passed.
- Next.js production build succeeded.

These are functional/local observations, not load, concurrency or production benchmarks.

### 36.3 Known performance gaps

- No k6/Locust/load test, no p95/p99 latency, no concurrent-user capacity result.
- No EXPLAIN-based plan tuning for arbitrary generated queries.
- In-process scheduler/limiter do not scale horizontally.
- Large reports/charts may need further streaming/memory optimization.

---

## 37. Testing

### 37.1 Automated evidence

| Check | Command | Result |
|---|---|---|
| Backend tests | `cd backend && DATABASE_URL=<audit-db> AUTH_REQUIRED=false ENVIRONMENT=test .venv/Scripts/python.exe -m pytest -q` | **694 passed, 12 skipped**, exit 0, ~200.79s |
| Frontend tests | `cd frontend && npm test -- --run` (Vitest) | **176/176 passed**, 20 files |
| TypeScript | `cd frontend && npx tsc --noEmit` | Exit 0 |
| Lint | `cd frontend && npm run lint` | Exit 0 |
| Production build | `cd frontend && npm run build` | Exit 0 |
| Migrations | `alembic upgrade head` + `alembic check` | 16 applied; no new operations |
| Python dependencies | `pip check`; `pip-audit -r requirements.txt` | Pass; no known vulnerabilities |
| Node production dependencies | `npm audit --omit=dev --audit-level=high` | 0 vulnerabilities |
| Compose config | `docker compose --env-file <temp> config -q` | Exit 0 |
| Local API/UI | FastAPI + Next.js + browser smoke | Pages/API 200; no critical console errors |

### 37.2 Test architecture

- `backend/tests/conftest.py` uses the real PostgreSQL `souly_test` database and creates/drops application tables per fixture; physical dataset tables are cleaned up too.
- Live AI tests are opt-in and skipped without credentials (12 skips).
- Frontend tests use Vitest/Testing Library; no browser E2E suite was run.
- The evaluation suite is deterministic and independent of a live provider by default.

### 37.3 Coverage themes

Uploads, validation, execution, calculations, visualization, insights/evidence, conversations, dashboards, models/joins, reports, distribution, AI actions, investigations, auth/workspaces, hardening/security, health and end-to-end journey.

### 37.4 Gaps

- No live Supabase two-account test.
- No live Groq/Gemini test in this audit.
- No public-deployment smoke test.
- No external penetration test or sustained load test.
- XLS and some authenticated UI flows were not live-exercised.

---

## 38. Deployment

### 38.1 Docker

- `backend/Dockerfile`: Python 3.12 slim, installs pinned requirements, runs Uvicorn.
- `frontend/Dockerfile`: Node 22 multi-stage install/build/standalone runtime.
- Existing images: `souly-backend:latest` (778 MB), `souly-frontend:latest` (332 MB). They were not rebuilt in this audit.
- `docker-compose.yml` defines PostgreSQL, backend, frontend and optional Caddy; health checks and dependencies are configured.
- Compose configuration validated with dummy env values; no stack deployment was performed.

### 38.2 Configuration

Production requires API key, auth, Supabase issuer/JWKS, explicit CORS and consistent limits. The app fails closed if these are missing.

### 38.3 Migrations/backups

Apply migrations before serving. Take a verified backup and test restore; the local audit applied migrations to an isolated database but did not test production backup/restore.

### 38.4 Execution environments

- Local native audit: FastAPI + Next.js + isolated PostgreSQL on 5433; scripted AI on 8971.
- Intended production: Next.js/BFF + private FastAPI + managed PostgreSQL + Supabase + TLS edge + object storage/SMTP as configured.

### 38.5 Blocked deployment items

No host, domain, TLS certificate, managed database, Supabase project or SMTP provider was available. Public deployment is **not verified** and was not attempted.

---

## 39. Observability

### 39.1 Present

- Health endpoints for liveness/readiness (DB check).
- Request IDs and access logs with durations.
- Safe error codes correlated to request ids.
- Scheduler/startup logs; provider failures logged by class without secrets.
- Report delivery/export status records.

### 39.2 Not present in this audit

- No metrics backend (Prometheus/OpenTelemetry), tracing or dashboards.
- No alerting rules, SLOs or error-budget policy.
- No centralized log aggregation/retention configuration verified.
- No AI cost/latency telemetry.
- No production monitoring has been exercised.

### 39.3 Recommended production minimum

Metrics for request rate/errors/latency, DB health/pool, AI failure/retry/latency, query timeout/block counts, export failures, scheduler ticks/deliveries and auth failures; tracing across the BFF/API/database boundary; alerts for 5xx, DB down, repeated provider failures and delivery failures.

---

## 40. Tradeoffs

| Decision | Benefit | Cost/residual risk |
|---|---|---|
| Next.js BFF proxy | Keeps API key server-side; same-origin UX | Extra hop; proxy behavior must be tested |
| FastAPI + SQLAlchemy sync | Mature, straightforward DB semantics | No async DB scalability; separate connection for read-only query |
| PostgreSQL physical table per dataset | Natural SQL, isolation by table | Dynamic DDL; metadata/migration complexity |
| AST validation + read-only execution | Strong safety boundary | Still not a semantic correctness proof |
| AI proposes, backend executes | Traceable numbers | Extra pipeline complexity and latency |
| Deterministic charting/calculations | Reproducible outputs | Less flexible than model-generated visuals |
| Heuristic quality score | Simple, explainable | Not a correctness guarantee |
| Deterministic anomaly detection | No AI dependency, explainable | Limited methods; not causal/seasonal by default |
| Report references instead of copies | Consistent source of truth | Deleted/unavailable sources need handling |
| Capability share links | Account-free viewing | Token leakage/revocation must be handled |
| In-process limiter/scheduler | No extra infrastructure for local/single node | Not safe for multi-worker scale |
| Scripted AI for audit | Reproducible local verification | Does not validate live model quality |
| No streaming | Simpler persistence/idempotency | Perceived latency for long responses |
| No automatic repair | Source data safety | Users must fix data separately |

---

## 41. Known limitations

1. **Live identity is unverified.** No Supabase project means no live registration/login/logout/callback/session/two-account isolation test.
2. **Public deployment is unverified.** No host/domain/TLS/managed PostgreSQL.
3. **Live AI is unverified in this audit.** A scripted provider was used; live Groq/Gemini quality and rate behavior were not re-tested.
4. **RLS is external.** Supabase policies were not configured or inspected.
5. **Security validation is not a semantic proof.** Safe SQL can still answer the wrong business question; human review remains necessary.
6. **Dangerous-function block-list may be incomplete.** Database-role least privilege is still required.
7. **No load/performance test.** No capacity, p95/p99, concurrency or soak result.
8. **No external penetration test.** Internal tests are not a substitute.
9. **In-process rate limit/scheduler.** Not suitable for multiple workers without shared infrastructure.
10. **No streaming.** Long AI requests wait for a complete response.
11. **No controlled repair.** Data-quality problems are surfaced, not fixed.
12. **XLS not live-verified.** CSV/XLSX were.
13. **Quality score is heuristic.** Missing/duplicate/constant/mixed-type penalties are not a business-correctness measure.
14. **Anomalies are statistical, not causal.** Minimum four periods; robust-z/IQR defaults.
15. **Some features lack live UI verification.** Dashboards, models, investigations, sharing/schedules, AI assistant and quality score are code/test verified only.
16. **No product analytics.** No measured adoption, engagement or KPI baselines.
17. **Most work is uncommitted.** Repository state must be reviewed before release.
18. **Existing Docker images were not rebuilt.** Image freshness is not established by this audit.
19. **Email is unverified.** SMTP credentials/provider were unavailable.
20. **CI execution is unverified.** Workflow files exist, but no remote CI run was confirmed.

---

## 42. Future extensions

### 42.1 Approved-for-design candidates

- Token streaming with cancellation, timeout, partial-response safety and exactly-once-enough persistence.
- Controlled data repair: detect → explain → preview → explicit approval → derived dataset → audit; source remains immutable.
- Distributed rate limiting/scheduler using shared infrastructure.
- Production observability and load testing.
- Live Supabase/RLS and deployment acceptance.
- Expanded authenticated E2E and live-provider evaluation.

### 42.2 Proposed enhancements

- SSO/SCIM and richer governance.
- Seasonal/STL anomaly options and alerting.
- Scheduled derived-data refresh with freshness labels.
- Audit/retention controls for views, exports and shares.
- Object storage for exports and signed downloads.
- Query plan/cost guardrails.
- Per-user AI budgets and usage reporting.

### 42.3 Extension rules

Any extension must preserve: server-authoritative scope, read-only SQL boundary, workspace isolation, explicit user approval for mutations, bounded work and honest unavailable states.

---

## 43. Appendix

### 43.1 Glossary

- **Analysis:** persisted question/plan/SQL/result/evidence record.
- **BFF:** backend-for-frontend proxy in Next.js.
- **Capability token:** high-entropy share secret granting report-view access.
- **Dataset:** uploaded tabular source plus physical table and profile.
- **Derived dataset:** dataset produced from a model, with lineage.
- **Evidence:** checks/pointers showing how a result supports displayed claims.
- **Physical table:** system-named PostgreSQL table holding dataset rows.
- **Planner:** deterministic/hybrid layer selecting analysis shape and clarification.
- **Read-only transaction:** PostgreSQL transaction that cannot write.
- **RLS:** PostgreSQL/Supabase row-level security.
- **Workspace:** tenant boundary for users, datasets, models and reports.

### 43.2 Endpoint groups

`/health`, `/auth`, `/workspaces`, `/datasets`, `/analysis`, `/conversations`, `/dashboards`, `/data-models`, `/investigations`, `/reports`, `/shared/reports/{token}`. See `/openapi.json` for the authoritative 88-path contract.

### 43.3 Security invariants

1. No SQL executes without validation and re-validation.
2. Only one read-only statement; no writes/DDL/locks/dangerous functions.
3. Table scope comes from server metadata.
4. Multi-table joins come only from accepted relationships.
5. Numbers come from executed rows.
6. Workspace identity/role is server-derived.
7. Secrets never reach the browser or logs.
8. Missing providers fail visibly, not fictitiously.

### 43.4 Evidence commands

```bash
# Backend tests (audit database)
cd backend
DATABASE_URL='postgresql+psycopg2://postgres:<audit-password>@127.0.0.1:5433/souly' \
AUTH_REQUIRED=false ENVIRONMENT=test \
.venv/Scripts/python.exe -m pytest -q

# Migrations and drift
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe -m alembic check

# Frontend checks
cd ../frontend
npm test -- --run
npx tsc --noEmit
npm run lint
npm run build

# Dependency checks
cd ../backend
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m pip_audit -r requirements.txt
cd ../frontend
npm audit --omit=dev --audit-level=high
```

The audit database password is a disposable local test value, not a project secret. Production credentials must never be placed in documentation or committed.

### 43.5 Design references

- [system_architecture.mmd](../architecture/diagrams/system_architecture.mmd)
- [data_flow.mmd](../architecture/diagrams/data_flow.mmd)
- [database_er.mmd](../architecture/diagrams/database_er.mmd)
- [authentication_flow.mmd](../architecture/diagrams/authentication_flow.mmd)
- [workspace_authorization.mmd](../architecture/diagrams/workspace_authorization.mmd)
- [file_ingestion.mmd](../architecture/diagrams/file_ingestion.mmd)
- [sql_generation.mmd](../architecture/diagrams/sql_generation.mmd)
- [sql_execution.mmd](../architecture/diagrams/sql_execution.mmd)
- [report_generation.mmd](../architecture/diagrams/report_generation.mmd)

### 43.6 Document conclusion

The design’s central claim is deliberately narrow: **Souly can produce a persisted, inspectable analysis whose numbers come from validated, read-only SQL.** That claim was locally verified for the exercised paths. Claims about live multi-user identity, external provider quality and public production availability remain pending the blocked checks listed in §41.
