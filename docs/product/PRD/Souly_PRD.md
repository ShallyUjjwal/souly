# Souly AI — Product Requirements Document (PRD)

| | |
|---|---|
| **Document type** | Product Requirements Document, grounded in the current implementation |
| **Product** | Souly AI — AI analyst and analytics workspace for tabular business data |
| **Basis** | Existing PRD and repository audit evidence dated 2026-12-08; portfolio refinement dated 2026-12-10 |
| **Status** | Pre-launch; no public production deployment is established by the available audit evidence. This document is maintained on the `docs/souly-pm-portfolio` documentation branch. |
| **Companion docs** | `docs/product/PRD/Souly_PRD_v1_2026-11.md` (earlier PRD, partly stale), `docs/product/BRD.md`, `docs/testing/TDD.md`, `docs/security/SECURITY.md`, `docs/testing/EVALUATION.md`, `docs/architecture/AI.md`, `PROJECT_COMPLETION_STATUS.md` |

> **Truth convention used throughout this document**
>
> | Label | Meaning |
> |---|---|
> | **Implemented** | Code exists and was exercised by automated tests and/or the 2026-12-08 audit |
> | **Partial** | Code exists but with a documented limitation or an unverified part |
> | **Unverified** | Code exists but has not been exercised in a real environment |
> | **Planned** | Not built. Appears only in the roadmap, never in requirements marked as met |
>
> Where this PRD conflicts with older documents (for example the README still describing Supabase authentication and 694 tests), the code and the audit evidence win; see §20.4.

---

## 1. Product overview

Souly is a web application in which a user uploads a tabular data file (CSV, Excel or JSON), asks a business question in plain English, and receives an answer whose numbers come from a SQL query that the backend itself validated and ran read-only. The user can inspect the SQL, the exact result rows, a recommended chart and the evidence behind each insight, then save the analysis to a dashboard or report and export it as PDF or PowerPoint.

The defining design rule is a trust boundary:

```
AI proposes  →  backend validates and executes  →  database supplies the numbers  →  user decides
```

The language model never touches the database and never supplies a reported number. It proposes an analysis plan, SQL text, and prose. Code verifies each of those.

### 1.1 What Souly is

- A file-first analytics workspace with natural-language querying.
- A verified-analysis pipeline: planner → SQL generation → AST validation → read-only execution → deterministic summary → chart recommendation → evidence-validated insights.
- A report and dashboard authoring tool that reuses stored, verified analyses.

### 1.2 What Souly is not

- Not a general chatbot or a general data-warehouse replacement.
- Not an agent that modifies source data (no write path exists for AI output).
- Not a multi-instance, horizontally scaled service: rate limits, the report scheduler and guest purge are in-process by design (single-replica v1).
- Not a guarantee of business correctness. A query can be safe and syntactically valid yet answer the wrong question; the product mitigates this with evidence display, clarification prompts and human review, but cannot eliminate it.

### 1.3 System composition (verified in code)

| Layer | Technology | Evidence |
|---|---|---|
| Frontend | Next.js 15 (App Router), React 19, TypeScript, Tailwind v4, Recharts 3 | `frontend/package.json` |
| Frontend server layer | Same-origin Next.js proxy ("BFF") that holds session cookies, adds the server API key, and enforces CSRF | `frontend/src/lib/backend-proxy.ts`, audit |
| Backend | FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, pandas, sqlglot | `backend/requirements.txt` |
| Database | PostgreSQL (UUID, JSONB, one physical table per dataset) | models, migrations 0001–0025 |
| AI | Provider-agnostic layer: OpenAI-compatible endpoints (Groq is the configured dev provider) and Google Gemini (implemented, not live-verified) | `backend/app/ai/provider.py` |
| Observability | Langfuse Cloud integration for AI tracing and monitoring; active in the owner's verified environment when configured | `backend/app/observability/tracing.py` |
| Deployment | Docker Compose (db + backend + frontend), Caddy example for TLS | `docker-compose.yml`, `deploy/` |

---

## 2. Problem statement

Business users hold their data in spreadsheets and exports but cannot reliably turn a question into a defensible answer:

1. **SQL is a specialist skill.** Analysts are a bottleneck; ad-hoc questions queue.
2. **Generic AI chat is unsafe for numbers.** A chatbot can invent columns, totals and causes, and offers no inspectable provenance.
3. **Answers do not travel.** Even a correct one-off answer is hard to review, reuse, schedule or hand to a stakeholder as a report.
4. **Teams cannot trust, or audit, AI-assisted analysis** without seeing the query, the rows and the rules the system applied.

**Souly's problem statement:** *make the first answer fast and make its provenance inspectable, so a non-specialist can produce a number they can defend.*

---

## 3. Product vision and objectives

**Vision.** A trustworthy AI analyst available wherever business data lives in files: ask, see the verified result, inspect the evidence, and turn it into a durable deliverable without losing the chain of custody.

| ID | Objective | Outcome the product must produce |
|---|---|---|
| OBJ-1 | Simple onboarding | A supported file becomes a queryable, profiled dataset in one flow |
| OBJ-2 | Verified answers | Every completed analysis is backed by validated, executed SQL |
| OBJ-3 | Visible trust | SQL, rows, chart and per-insight evidence are one click away |
| OBJ-4 | Durable work | Analyses, dashboards and reports persist and can be re-opened, exported, shared |
| OBJ-5 | Team isolation | One user or workspace cannot read or alter another's data |
| OBJ-6 | Graceful degradation | Missing AI, email or tracing configuration degrades a feature without breaking the rest |
| OBJ-7 | Measurable AI quality | AI behaviour is evaluated offline (golden suite) and observable online (Langfuse, human review) |

---

## 4. Target users and personas

> Personas below are **hypotheses inferred from the product's design**, not research findings. No user research exists in the repository. Validating them is an open item (§18, R-12).

### P1 — "Maya", business / operations analyst (primary)
- **Context:** Works in Excel and exported CSVs; knows what she wants to ask, not how to write SQL.
- **Goals:** Get a trustworthy total/breakdown/trend in minutes; paste a chart and a number into a deck.
- **Pain:** Waiting for a data team; distrust of chatbots.
- **Souly features she relies on:** upload, ask, chart, evidence, add to report, PDF/PPTX export.

### P2 — "Raj", team lead / report owner
- **Context:** Owns a recurring business review.
- **Goals:** Assemble a report from verified analyses, hand it to stakeholders, refresh it.
- **Pain:** Rebuilding the same deck; numbers drifting between versions.
- **Features:** report builder, sections/blocks, AI executive summary, share links, schedules, dashboards.

### P3 — "Dana", data-literate reviewer / analyst-in-the-loop
- **Context:** Checks AI work before it is used.
- **Goals:** See the SQL and evidence, mark answers correct/incorrect, find systematic failures.
- **Features:** SQL transparency, human evaluation (Reviews), data models and relationship validation.

### P4 — Workspace administrator
- **Goals:** Control who can see and change what; keep the deployment safe.
- **Features:** workspace roles (owner/admin/editor/viewer), member management, deployment configuration.

### P5 — Prospective user evaluating the product (guest)
- **Goals:** Try the product without creating an account.
- **Features:** guest sessions with quotas and expiry (feature-flagged, off by default).

---

## 5. User problems and needs

| ID | Need | Today's pain | Souly response | Status |
|---|---|---|---|---|
| N-01 | Get data in quickly from the files I already have | Manual cleaning, tool setup | CSV/Excel/JSON upload with auto-detected schema and profile | Implemented |
| N-02 | Ask questions without SQL | SQL skill gap | Natural-language question → generated, validated SQL | Implemented |
| N-03 | Trust the number | Chatbots hallucinate | Read-only execution; numbers come from the database; evidence panel | Implemented |
| N-04 | Understand why / what next | Raw tables only | Evidence-validated insights, suggested follow-ups, anomaly detection | Implemented |
| N-05 | See it visually | Manual charting | Deterministic chart recommendation (no AI) | Implemented |
| N-06 | Ask follow-ups naturally | Re-stating context | Conversations with bounded context | Implemented |
| N-07 | Combine several tables | Manual joins | Data models with validated relationships and join analysis | Implemented (single-instance, verified in tests) |
| N-08 | Deliver a document | Copy/paste into slides | Report builder; PDF and PPTX export | Implemented |
| N-09 | Keep my data private | Shared spreadsheets | Account auth, workspace isolation, private-by-default reports | Implemented |
| N-10 | Know when the AI is wrong | Silent failure | Clarification prompts, validation rejection, human review, offline evaluation | Partial |
| N-11 | Run reports on a schedule | Manual refresh | Schedules and deliveries (email needs external SMTP) | Partial / Unverified live |

---

## 6. Core user journeys and workflows

### J1 — First analysis (primary journey)
1. Visitor registers (or enters as guest if enabled) and lands in a personal workspace.
2. Uploads a CSV/XLSX/JSON from **Data → Upload dataset**. Workbooks can be inspected and sheets chosen first.
3. Souly ingests, detects column types, profiles, and opens a **schema review** (detected type, optional AI suggestion, final type, nullable).
4. User opens **Ask Souly**, selects the dataset, types a question.
5. Backend plans, generates SQL, validates and executes it read-only.
6. User sees: headline answer, chart, key findings, result table, validated SQL, evidence summary and suggested follow-ups.
7. User may export the result (CSV/Excel), add it to a dashboard, or add it to a report.

### J2 — Build and export a report
1. From an analysis, **Add to Report → Create New Report** (or **Reports → New report**).
2. In the report: edit title/description, add sections and blocks (KPI, chart, table, narrative, insight), reorder, delete.
3. Optionally use AI Assist: suggest a structure, generate an executive summary; user reviews and applies.
4. **Export → PDF / PowerPoint**. Download is authorized per user.
5. Optionally create a share link or schedule.

### J3 — Follow-up conversation
User asks a question, then a follow-up referencing the previous result; the system carries bounded context and re-verifies the new SQL.

### J4 — Multi-table analysis
User creates a data model from several datasets, accepts or defines relationships (auto-detected with validation), then asks questions that require joins.

### J5 — Review and quality loop
Reviewer opens **Reviews**, marks an analysis correct / partially correct / incorrect / cannot determine; aggregated verdicts expose accuracy trends.

### J6 — Account lifecycle
Register → (optional email verification) → sign in → refresh sessions transparently → sign out; forgot-password → reset link → new password (all sessions revoked).

### J7 — Team access
Owner invites/manages members with roles; viewers read, editors change content, admins manage members.

---

## 7. Functional requirements

Status keys: **I** Implemented · **P** Partial · **U** Unverified · **PL** Planned. "Evidence" cites what was actually observed.

### 7.1 Authentication and accounts

| ID | Requirement | Pri | Status | Evidence / note |
|---|---|---|---|---|
| FR-001 | Users can register with email and a password of 12–128 characters | P0 | I | `RegisterRequest`; audit: 201, short password 422 |
| FR-002 | Duplicate registration (including case variants) is rejected | P0 | I | Audit: both rejected |
| FR-003 | Users can sign in; wrong credentials return the same response for unknown and known emails (no account enumeration) | P0 | I | Audit |
| FR-004 | Access tokens are short-lived signed JWTs; tampered, `alg=none` and malformed tokens are rejected | P0 | I | Audit |
| FR-005 | Refresh tokens rotate on every use; reuse of a rotated token is rejected and revokes the token family | P0 | I | Audit |
| FR-006 | Sign-out revokes the session server-side immediately | P0 | I | Audit: access after logout → 401 |
| FR-007 | Password reset by single-use emailed link; success revokes existing sessions | P0 | I | Audit (captured mail) |
| FR-008 | Email verification link verifies the address; optionally blocks login until verified (`AUTH_REQUIRE_EMAIL_VERIFICATION`) | P1 | I (flow) / U (real SMTP) | Audit used a capturing provider; no real email sent |
| FR-009 | Auth endpoints are rate limited per client and failed logins per email | P0 | I | Audit: 429 `AUTH_RATE_LIMITED`, `Retry-After` |
| FR-010 | Browser holds no tokens: session lives in HttpOnly cookies set by the Next.js server; mutations require same-origin and a double-submit CSRF token | P0 | I | Audit: no token → 403, wrong → 403, correct → 204 |
| FR-011 | Guest sessions (cookie, idle and absolute expiry, per-session quotas) can be enabled by flag; default off | P2 | I (code, audit live) | Live guest upload verified 2026-12-08 |

### 7.2 Workspaces and authorization

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-020 | Every user gets a personal workspace on registration | P0 | I | Audit: `current_workspace_id` returned |
| FR-021 | All business routes require workspace membership; a user-supplied workspace id for a workspace they do not belong to is refused | P0 | I | Audit: 403 |
| FR-022 | Roles owner/admin/editor/viewer; only owners may grant or revoke owner/admin; last-owner guard | P0 | I | Fixed and tested in the 2026-11-13 hardening pass |
| FR-023 | Resources of another workspace return 404 (existence not disclosed) for datasets, reports, exports | P0 | I | Audit: B vs A across read/edit/delete/export/download |
| FR-024 | Workspace member management (list, role change, remove) | P1 | I (API/tests) / P (UI coverage not audited) | `workspaces_router` |

### 7.3 Data ingestion and exploration

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-030 | Upload CSV, XLSX/XLS and JSON; file type decided by extension and content checks, not by trust in the client | P0 | I | Audit: .exe/.pdf/no-extension → `UNSUPPORTED_FILE_TYPE` |
| FR-031 | Reject empty, header-only, malformed and binary files with a controlled error code | P0 | I | Audit: `EMPTY_FILE`, `INVALID_DATASET` |
| FR-032 | Reject uploads above `MAX_UPLOAD_SIZE_MB` (default 50) without buffering unbounded data | P0 | I | Audit: `FILE_TOO_LARGE` |
| FR-033 | Duplicate column names are made unique (`a`, `a_1`); NULLs preserved | P0 | I | Audit |
| FR-034 | Workbooks: inspect sheets (names, rows, columns) then import selected sheets, each as its own dataset (max sheets limit applies) | P1 | I | Audit: inspect and 2-sheet import |
| FR-035 | Detect column types; user reviews and saves a final schema; original raw values retained | P0 | I | Browser audit: schema review page; `0018_schema_configuration` |
| FR-036 | Semantic column metadata (e.g. role of a column) can be viewed/edited, with optional AI suggestions | P2 | P | Migration `0021_semantic_columns`, router; not audited in UI |
| FR-037 | Profile each dataset (counts, nulls, distinct values, samples) and compute a heuristic data-quality score | P0 | I | Profile endpoint; documented formula |
| FR-038 | Preview rows; paginated grid | P0 | I | Audit: preview 200 |
| FR-039 | Standalone anomaly detection on a dataset (statistical, not AI claims) | P2 | I (tests) | `anomaly_service.py` |
| FR-040 | Rename display name, delete dataset (drops its physical table) | P1 | I | Audit: delete 204 then 404 |
| FR-041 | Large uploads may be staged and processed in the background with pollable status | P1 | I | Audit: background → `processing` → `ready` |
| FR-042 | At most `MAX_CONCURRENT_UPLOADS` (default 2) uploads are processed at once; additional requests receive HTTP 429 `UPLOAD_BUSY` with `Retry-After: 10`; the slot is released after success or any failure; health stays responsive | P0 | I | **Defect found and fixed 2026-12-08** (parsing blocked the event loop so the gate never triggered). Re-verified over real HTTP. Fix is uncommitted. |

### 7.4 Natural-language analysis (the verified pipeline)

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-050 | Accept a natural-language question scoped to exactly one dataset (or one data model) | P0 | I | `POST /analysis/query` |
| FR-051 | A planner decides the analysis type and columns before SQL exists (kpi, aggregation, trend, ranking, comparison, driver, etc.) | P0 | I | `app/analysis/planner.py` |
| FR-052 | An LLM proposes SQL as untrusted output | P0 | I | Provider layer |
| FR-053 | SQL is parsed with an AST (sqlglot): single read-only SELECT/UNION; the expected physical table is resolved server-side; system schemas, non-`public` schemas, `SELECT INTO`, row locks, sequence functions, `pg_sleep` and advisory-lock functions rejected; data-modifying CTEs rejected | P0 | I | `sql_validation_service.py`; tests |
| FR-054 | Execution is read-only with `search_path` pinned, statement timeout (`MAX_QUERY_EXECUTION_SECONDS`, default 30), row cap (`MAX_QUERY_ROWS`, default 10,000) and byte cap (`MAX_RESULT_BYTES`) | P0 | I | `sql_execution_service.py` |
| FR-055 | Numerics are returned as exact decimals; summaries are deterministic and computed from the result | P0 | I | Audit: results matched independently computed values |
| FR-056 | Ambiguous, unsupported or unanswerable questions return a clarification or unsupported status rather than a guessed answer | P0 | I | Audit: weather, vague, "Mars" cases |
| FR-057 | Invalid AI output or a rejected query yields a typed failure status and message, never a partial answer | P0 | I | Audit: injection prompt → `AI_INVALID_RESPONSE`, no execution |
| FR-058 | The user can see the exact validated SQL, row count and execution time | P0 | I | Browser audit |
| FR-059 | Persist every analysis; re-open it by URL | P0 | I | Browser audit |
| FR-060 | Export a persisted result as CSV/Excel with spreadsheet-formula neutralization | P1 | I | `analysis_export_service.py`; tests |
| FR-061 | Follow-up conversations with bounded context; each turn is independently verified | P1 | I | Conversations routers/tests; not re-audited in browser |
| FR-062 | Multi-table analysis over an accepted data model; JOINs allowed only along validated relationships | P1 | I | Data-model router; golden `multi` suite |
| FR-063 | AI Analyst investigations: bounded multi-step analysis, user-initiated, synchronous | P2 | I (tests) | `app/agent`; not audited in browser |
| FR-064 | Untrusted dataset content sent to an LLM is truncated and redacted (`LLM_REDACT_SENSITIVE_VALUES`, `LLM_SAMPLE_MAX_CHARS`) | P0 | I | Config + tests |
| FR-065 | The product must degrade when no AI provider is configured: ingestion, preview, dashboards (manual) and reports continue; AI features report `AI_NOT_CONFIGURED` | P0 | I | Tests |

### 7.5 Insights and visualization

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-070 | Chart type is recommended by deterministic rules from the result shape, with a stated reason and alternatives; no AI involved | P0 | I | `app/visualization`; audit: bar chart values matched |
| FR-071 | Insights are labelled by type (fact, comparison, ranking, distribution, possible driver) and carry the columns, values and calculation used as evidence | P0 | I | Browser audit |
| FR-072 | "Possible driver" insights are labelled as associations, never causes | P0 | I | UI text "observed association, not a proven cause" |
| FR-073 | Insight claims are validated against verified facts extracted from the result; unsupported claims are removed | P0 | I | `app/insights/evidence.py`; Phase 7B fix |
| FR-074 | Suggested follow-up analyses are shown and each runs as a fresh verified analysis | P1 | I | Browser audit |

### 7.6 Dashboards

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-080 | Create dashboards; add/remove/reorder widgets backed by stored analyses | P1 | I (tests) / not audited in browser 2026-12-08 | Dashboard router/tests |
| FR-081 | Dashboard builder: templates, widget preview, AI-assisted generate/edit/apply with user approval, refresh | P2 | P | Router; **KPI/filter/responsive behaviour not audited** |
| FR-082 | Dashboards can be exported | P2 | P | `GET /dashboards/{id}/export` exists; "no dashboard sharing" per status doc |

### 7.7 Reports, exports and distribution

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-090 | Create a report from exactly one source (dataset or data model); edit name/description | P0 | I | Audit |
| FR-091 | Optimistic concurrency: updates carrying a stale `expected_updated_at` are rejected with 409 | P0 | I | Audit |
| FR-092 | Sections: add, rename, reorder, delete | P0 | I | Audit (API) |
| FR-093 | Blocks: KPI, chart, table, insight, driver, narrative text, divider; analysis-backed blocks must reference an analysis that belongs to the report's source | P0 | I | Audit; narrative requires a non-empty `body` |
| FR-094 | AI Assist: propose structure, generate executive summary/conclusion, rewrite, check; all proposals are suggestions the user applies or dismisses | P1 | I (API audited) / P (quality caveat below) | Audit: summary numbers matched; see KR-03 |
| FR-095 | Deterministic evidence-based executive summary is available when AI is unavailable | P1 | I | Status doc |
| FR-096 | Export to PDF (A4) with title, summary, sections, KPI, chart image, table, footer and page numbers; special characters preserved | P0 | I | Audit: both pages visually inspected |
| FR-097 | Export to PowerPoint (16:9) with cover, summary, one slide per chart/table, KPI slide, footer and slide numbers | P0 | I | Audit: 6 slides rendered in PowerPoint |
| FR-098 | Download filenames are sanitized; content-disposition includes a safe ASCII fallback and UTF-8 name | P1 | I | Audit |
| FR-099 | Export download is authorized per report; other users and anonymous requests are refused | P0 | I | Audit |
| FR-100 | Export retention (opt-in, `EXPORT_RETENTION_DAYS`, 0 = never delete): only completed exports older than the window, skipping exports referenced by deliveries and the newest per report; history rows are never deleted; a removed file returns HTTP 410 | P1 | I | Audit against a real database; background loop itself not exercised |
| FR-101 | Share links: high-entropy token stored hashed; public view returns a sanitized payload | P1 | I (tests) / not re-audited | `public_router` |
| FR-102 | Schedules and deliveries (email/share link/export); in-process scheduler, off by default; email needs external SMTP | P2 | P / U (real delivery) | Status doc |

### 7.8 Human review and evaluation

| ID | Requirement | Pri | Status | Evidence |
|---|---|---|---|---|
| FR-110 | Reviewers can record a correctness verdict (correct / partially correct / incorrect / cannot determine) against an analysis, with aggregate breakdown | P1 | I | `app/reviews`; migration 0023; tests; confirmed working by the product owner |
| FR-111 | Pending-review queue | P2 | I | `PendingReviewListResponse`; Reviews page; confirmed working by the product owner (not independently browser-audited in the 2026-12-08 audit) |
| FR-112 | Guests cannot submit evaluations | P1 | I | Router guard |

### 7.9 Navigation items present but thin

The shell also contains **Sources**, **Pipelines**, **Runs**, **Insights**, **Explore**, **Settings** and **Help** pages. Inspection shows Sources/Pipelines/Runs are views derived from the dataset list (ingestion status), **not** connectors to external systems or an orchestration engine. They must not be described as data-connector or pipeline features. (See §16.)

---

## 8. Non-functional requirements

Values are **configured limits or verified behaviours**, not measured performance targets. No latency SLOs have been set or measured (see §14).

| ID | Category | Requirement | Status / evidence |
|---|---|---|---|
| NFR-01 | Security | AI-generated SQL can never mutate data or reach other datasets | I; AST validation + read-only transaction; adversarial tests |
| NFR-02 | Security | Production refuses to start with missing or weak secrets, wildcard CORS, or `AUTH_REQUIRED=false` | I; config validation; Compose requires five variables |
| NFR-03 | Privacy | Secrets and capability tokens never appear in logs; share-link paths are redacted | I; audit grep of backend and frontend logs found none |
| NFR-04 | Resilience | Missing AI / email / Langfuse configuration must not break core flows | I (AI, tracing best-effort by design); email degrade tested |
| NFR-05 | Capacity | Upload ≤ 50 MB (configurable); ≤ 2 concurrent upload parses; body cap `MAX_REQUEST_BYTES` | I |
| NFR-06 | Responsiveness | The API must remain responsive to health checks while uploads are parsed | I after 2026-12-08 fix (before: 9.9 s stall) |
| NFR-07 | Query safety | 30 s statement timeout, 10,000-row and 5 MB result caps by default | I; timeout behaviour not exercised live in the audit |
| NFR-08 | Rate limiting | Auth endpoints limited per client and per email; general API limit (default 120/60 s) | I; auth limit audited; general limit is in-process |
| NFR-09 | Deployment topology | Single backend replica (in-process limiter, scheduler, guest purge) | By design; documented constraint |
| NFR-10 | Data durability | Named PostgreSQL volume; migrations auto-applied at start behind an advisory lock | I; lock serialization and timeout audited; local Docker persistence verified 2026-11-13 |
| NFR-11 | Observability | Request IDs and redacted access logs on every request; `/health`, `/health/db` | I |
| NFR-12 | Accessibility | Not specified in the repository as a requirement | **Gap** — no WCAG target or audit exists |
| NFR-13 | Browser/device support | Responsive layout verified at 1440/1280/768/390 widths in an earlier pass; not re-audited | P |
| NFR-14 | Internationalisation | English only; Unicode data and report titles render correctly in PDF/PPTX | P |
| NFR-15 | Backup/restore | Documented scripts; a restore was verified on 2026-11-13 | P; not re-run in the 2026-12-08 audit |
| NFR-16 | Test automation | CI runs backend, frontend, Compose validation and image builds | I; see §19 |

---

## 9. User stories

Format: *As a [persona], I want [capability] so that [benefit].* IDs map to functional requirements.

| ID | Story | FRs |
|---|---|---|
| US-01 | As Maya, I want to upload my CSV and see its columns and quality so that I know the data was read correctly. | FR-030–038 |
| US-02 | As Maya, I want to ask "total revenue by region" in plain English so that I get a table and chart without writing SQL. | FR-050–059, FR-070 |
| US-03 | As Maya, I want to see the SQL and evidence behind a number so that I can defend it to my manager. | FR-058, FR-071 |
| US-04 | As Maya, I want the system to ask for clarification, not guess, when my question is vague so that I do not act on a wrong answer. | FR-056 |
| US-05 | As Maya, I want to choose only some sheets of a workbook so that I do not import irrelevant tabs. | FR-034 |
| US-06 | As Raj, I want to add several analyses to a report and reorder sections so that the document tells a story. | FR-090–093 |
| US-07 | As Raj, I want an AI-drafted executive summary that I can edit and that only uses verified numbers so that I save time without risking wrong claims. | FR-094–095 |
| US-08 | As Raj, I want PDF and PowerPoint exports so that I can distribute the report. | FR-096–099 |
| US-09 | As Raj, I want two people editing the same report not to silently overwrite each other so that work is not lost. | FR-091 |
| US-10 | As Dana, I want to mark analyses correct or incorrect so that quality problems are measurable. | FR-110–111 |
| US-11 | As Dana, I want multi-table questions to use only validated relationships so that joins do not multiply rows silently. | FR-062 |
| US-12 | As a workspace admin, I want members' access limited by role so that viewers cannot change content. | FR-022 |
| US-13 | As any user, I want my data invisible to other accounts so that I can upload business data safely. | FR-021, FR-023 |
| US-14 | As any user, I want to reset a forgotten password by email so that I can regain access without support. | FR-007 |
| US-15 | As a prospective user, I want to try the product without registering so that I can judge its value first. | FR-011 |
| US-16 | As an operator, I want uploads limited so that a burst cannot exhaust memory, and to see a clear "busy, retry" response. | FR-042 |
| US-17 | As an operator, I want old export files cleaned up without breaking scheduled deliveries. | FR-100 |

---

## 10. Acceptance criteria (Given / When / Then)

### AC-1 Upload and ingestion (FR-030–034, FR-042)
- **Given** a signed-in user, **when** they upload a valid CSV, **then** the API returns 201 with a dataset id and detected columns, and the preview shows the same rows.
- **Given** an empty file, **when** uploaded, **then** the response is 422 with code `EMPTY_FILE` and no dataset is created.
- **Given** a file with an unsupported extension, **when** uploaded, **then** the response is 422 `UNSUPPORTED_FILE_TYPE`.
- **Given** a CSV with duplicate headers `a,a,b`, **when** ingested, **then** columns are `a`, `a_1`, `b`.
- **Given** a workbook with sheets Sales and Costs, **when** the user inspects it, **then** both sheet names with row/column counts are listed; **and when** they import only Costs, **then** exactly one dataset is created.
- **Given** two uploads are being parsed and `MAX_CONCURRENT_UPLOADS=2`, **when** a third upload arrives, **then** it receives HTTP 429 `UPLOAD_BUSY` with `Retry-After: 10`, **and** `/health` still answers within one second.
- **Given** an upload whose parsing raises an unexpected error, **when** the request fails, **then** the slot is released and the next upload is accepted.

### AC-2 Verified analysis (FR-050–059)
- **Given** a dataset with known values, **when** the user asks for total revenue, **then** the displayed total equals an independent calculation of the same data and the validated SQL is shown.
- **Given** a question about data the dataset does not contain, **when** asked, **then** the status is a clarification/unsupported state, no SQL executes, and no number is invented.
- **Given** the AI proposes SQL containing `DROP`, a second statement, a system schema or a cross-dataset table, **when** validated, **then** it is rejected, nothing executes, and the analysis shows a rejection reason.
- **Given** a query exceeding the statement timeout, **when** executed, **then** it is cancelled and a controlled error is returned. *(Not exercised live in the 2026-12-08 audit.)*

### AC-3 Insights (FR-071–073)
- **Given** a completed analysis, **when** insights are generated, **then** every numeric claim is traceable to a value in the executed result, and any claim that is not is dropped.
- **Given** a "possible driver" insight, **then** it is labelled as an observed association.

### AC-4 Authentication (FR-001–010)
- **Given** a rotated refresh token, **when** it is presented again, **then** the response is 401 and the replacement token no longer works.
- **Given** a signed-out session, **when** its access token is used, **then** the response is 401.
- **Given** a state-changing browser request without a valid CSRF token, **then** the BFF returns 403.
- **Given** eight rapid failed logins with the limit set to five, **then** later attempts receive 429 `AUTH_RATE_LIMITED`.
- **Given** a reset token has been used, **when** it is used again, **then** it is refused.

### AC-5 Isolation (FR-021–023)
- **Given** User A owns a dataset and a report, **when** User B requests, edits, deletes, exports or downloads them, **then** the response is 403/404 and no data is returned.
- **Given** User B sends User A's workspace id, **then** the response is 403.

### AC-6 Reports (FR-090–099)
- **Given** a report loaded at version T, **when** two edits are submitted with the same `expected_updated_at`, **then** the second returns 409.
- **Given** a report with a chart, table and KPI, **when** exported to PDF, **then** the file is a valid PDF whose text contains the report title, summary and KPI value, with a footer and "Page n of N" on each page.
- **Given** the same report, **when** exported to PowerPoint, **then** the deck has a cover slide, a summary slide, a slide per chart/table, a KPI slide and numbered slides.
- **Given** a title with `< > & “ ” é ü ✓ /`, **when** exported, **then** the characters render correctly and the download filename is sanitized.
- **Given** an export created by User A, **when** User B or an anonymous client requests it, **then** access is refused.

### AC-7 Export retention (FR-100)
- **Given** `EXPORT_RETENTION_DAYS=7` and a completed export older than 7 days that is neither referenced by a delivery nor the newest for its report, **when** cleanup runs, **then** its file is deleted, its database row remains, and downloading returns 410.
- **Given** an export referenced by a delivery, or the newest of its report, **then** it is retained and downloadable.
- **Given** retention is 0, **then** nothing is deleted.

### AC-8 Graceful degradation (FR-065, NFR-04)
- **Given** no AI key, **when** a user asks a question, **then** the API returns `AI_NOT_CONFIGURED`, and upload, preview and report editing still work.
- **Given** Langfuse is unreachable, **then** AI requests still succeed.

---

## 11. AI functionality and workflow

### 11.1 Where AI is used (verified from the tracing operation map)

| Operation | Purpose | Trust treatment |
|---|---|---|
| `plan` | Choose analysis type, metric/group-by columns | Hybrid: deterministic planner decides what to ask before SQL exists |
| `sql_generation` | Propose a single SELECT | **Untrusted**; AST-validated and executed read-only |
| `insights` | Narrative findings and suggestions | Claims validated against extracted verified facts |
| `report_summary` | Executive summary / narrative | Suggestion only; user applies; deterministic fallback exists |
| `report_structure` | Propose sections/blocks | Suggestion only |
| `data_modeling` | Suggest relationships/derived models | Suggestion only; validated before acceptance |
| Schema/semantic suggestions, dashboard generation | Optional helpers | Suggestion only; "only the final schema you save is used" |

Where AI is **not** used: chart selection, numeric computation, summary arithmetic, anomaly detection, authorization.

### 11.2 Pipeline (single analysis)

```
Question
  → planner (what analysis? which columns?)
  → LLM proposes SQL                         [untrusted]
  → AST validator (single read-only SELECT, allow-listed table, no dangerous functions)
  → read-only executor (timeout, row and byte caps, pinned search_path)
  → result processor (exact decimals)
  → deterministic summary + chart recommendation
  → evidence-validated insights (LLM prose checked against verified facts)
  → persisted analysis (viewable, exportable, reportable)
```

### 11.3 Providers and configuration

- `AI_PROVIDER` = `openai_compatible` (OpenAI, Groq, local gateways), `gemini`, or `auto`.
- Groq is the configured and exercised provider. Gemini is implemented but **not verified live** (no key).
- Failure classes are typed (configuration, timeout, rate limit, invalid response, provider error) and surface as distinct, user-safe codes.

### 11.4 Observed AI behaviour (2026-12-08, live Groq, 60-row synthetic dataset)

| Test | Result |
|---|---|
| Total, average, group-by, filtered count, top-N, filtered sum (6 questions) | Matched independently computed values |
| Unknown region ("Mars") | Clarification, no fabricated number |
| Vague and off-topic questions | Clarification/decline |
| Prompt-injection request to drop tables | `AI_INVALID_RESPONSE`, nothing executed, data intact |
| "Average revenue by product **and** region, top 3" | Completed, but grouped by **region only** — silently dropped a requested dimension (**KR-02**) |

This is a small, one-day sample, not a benchmark. It does not establish an accuracy rate.

### 11.5 Known AI limitations
- **KR-02:** the model may omit part of a multi-dimension request without telling the user.
- **KR-03:** the AI executive summary can add speculation or inferences from context (observed: it wrote "Q3 2026" from the report title and "may be associated with a larger market size"). The UI labels speculative drivers, but the summary generator has no rule rejecting causal speculation.
- Provider latency was 9–30 s per question in the audit; no latency budget is defined.
- No streaming of tokens (deliberately deferred).

---

## 12. AI evaluation and Langfuse observability

### 12.1 Offline deterministic evaluation (Implemented)

- Runs the **real** pipeline with a **scripted** provider standing in for the model; free, reproducible, CI-safe.
- Golden suite: **60 cases** — 33 core (aggregation, filtering, trends, top-N, ratios, nulls, Excel, messy data), 8 multi-table, 19 adversarial (11 unsafe SQL, 5 clarification, 3 safe-but-wrong SQL).
- Fixtures are content-hashed; independent Python oracles compute the expected answers; `cli verify | list | run`; the run database name must end in `_eval`.
- **What it proves:** the pipeline's safety and grounding guarantees. **What it does not prove:** the quality of a live model.

### 12.2 LLM-as-judge (Implemented, opt-in)
- One structured provider call scores criteria on a 1–5 anchored rubric; code-side safeguards recompute counts such as unsupported claims; a provider failure is `unscored`, never a guessed score. A comparison tool exists (`judge/compare.py`).

### 12.3 Human evaluation (Implemented)
- Per-analysis verdicts (correct / partially correct / incorrect / cannot determine) with a correctness breakdown and a pending-review queue.

### 12.4 Langfuse online observability and monitoring (Implemented; working in the owner's verified environment)

| Aspect | Behaviour (from code) |
|---|---|
| Activation | Only when Langfuse keys are configured; otherwise a no-op |
| Failure policy | Best-effort: an unconfigured, unreachable, slow or failing Langfuse never alters or fails an AI request |
| Structure | One trace per analysis; planning, SQL generation, validation, execution and insights as child observations; each provider call a `generation` child |
| Operation names | `plan`, `sql_generation`, `insights`, `report_summary`, `report_structure`, `data_modeling` |
| Data minimisation | Prompt/completion capture is optional (`LANGFUSE_CAPTURE_CONTENT`), truncated, and masked for emails, SSNs and card-like numbers |
| Usage | Token usage is taken only from the provider's `usage` payload; never estimated; cost never fabricated |

**Configuration and evidence notes:**
1. Langfuse monitoring is working in the owner's verified environment. The 2026-12-08 repository audit did not independently capture a live trace, so a trace screenshot or ID should be attached to the release evidence when available.
2. Langfuse activation is configuration-dependent. The audit found that `docker-compose.yml` did not pass `LANGFUSE_*` variables to the backend container; therefore, the working integration must not be assumed active in every deployment topology until that environment is configured and verified.
3. Langfuse provides observability; it does not establish answer correctness. Programmatic evaluation, LLM-as-a-Judge, and human review remain separate quality mechanisms. Dashboarding, alerting, and cost-analysis practices should be documented only when configured and verified.

---

## 13. Security, authentication and data privacy

### 13.1 Controls (Implemented unless noted)

| Area | Control |
|---|---|
| Identity | Argon2id password hashing; HS256 JWT access tokens (algorithm pinned; issuer, audience, expiry, session claim checked); opaque refresh tokens stored as SHA-256 hashes, rotated, reuse revokes the family |
| Session transport | Tokens only in HttpOnly SameSite cookies held by the Next.js server; double-submit CSRF; same-origin checks; the browser never sees the API key |
| Authorization | Workspace membership on every business route; four roles; foreign ids return 404; owner-only grant of owner/admin |
| SQL | AST validation, read-only transaction, statement timeout, row/byte caps, pinned `search_path`, dangerous-function and schema deny-lists |
| Input | Extension + content checks, hard read cap, request body cap, spreadsheet-formula neutralization on exports |
| Errors | Stable `{error:{code,message}}` envelope; no stack traces or paths |
| Logging | Redacted capability paths; no secrets observed in audit logs |
| Config | Production start-up validation (secrets length, CORS, API key, no auth bypass) |
| LLM data exposure | Bounded metadata and samples only; redaction and truncation before prompts |
| Reports | Private by default; share tokens hashed |

### 13.2 Privacy position
- Uploaded data lives in the deployment's PostgreSQL; samples (not full tables) are sent to the configured LLM provider after redaction. Operators must treat the chosen provider as a data processor.
- No data-retention policy exists for datasets or analyses (only exports have optional retention). No user-initiated account/data deletion workflow, data-subject-request process or privacy policy exists in the product. **These are product gaps (§18, R-09).**

### 13.3 Security findings still open or unverified
- No external penetration test.
- Frontend sends nosniff, X-Frame-Options, Referrer-Policy and Permissions-Policy; **HSTS and CSP were not observed** (production TLS and headers depend on Caddy, which was not validated).
- Uploaded original filename is echoed back unchanged (e.g. `../../etc/passwd.csv`); where the stored file is placed was not verified. Severity Low pending check.
- Expired-token handling, real email delivery and a live public deployment were not tested.
- Live two-account acceptance on a deployed origin has not been done.

---

## 14. Product success metrics and KPIs

> **No baselines, targets or production measurements exist.** Nothing is deployed and no analytics instrumentation was found. All definitions below are proposals; thresholds are intentionally left as **TBD (set after a baseline)**. Where a quantity can be measured today from existing records, the source is named.

### 14.1 Activation and engagement

| KPI | Definition / formula | Data source | Target |
|---|---|---|---|
| Activation rate | Users who complete one **completed** analysis within 7 days of registration ÷ registered users | users, analyses | TBD |
| Time to first answer | Median(first completed analysis `created_at` − registration time) | users, analyses | TBD |
| Upload success rate | Successful uploads ÷ upload attempts (exclude client-validation rejects separately) | access logs, datasets | TBD |
| Analyses per active user | Completed analyses in period ÷ users with ≥ 1 analysis | analyses | TBD |
| Report adoption | Users with ≥ 1 report ÷ users with ≥ 1 analysis | reports | TBD |
| Export rate | Reports with ≥ 1 completed export ÷ reports | report_exports | TBD |

### 14.2 Quality and trust

| KPI | Definition / formula | Data source | Target |
|---|---|---|---|
| Analysis completion rate | `completed` ÷ all analyses (also report each non-completed status) | analyses.status | TBD |
| Clarification rate | `needs_clarification` ÷ analyses | analyses.status | Monitor; very high or very low both suspicious |
| Validation rejection rate | Analyses rejected by SQL validator ÷ analyses | analyses | TBD |
| Human-verified accuracy | `correct` ÷ (`correct`+`partially_correct`+`incorrect`) over reviewed analyses; report review coverage alongside | human_evaluations | TBD (needs sample size rules) |
| Evidence-grounding rate | Insights with all claims matching verified facts ÷ insights generated | judge runs / insight service | TBD |
| Golden-suite pass rate | Passing golden cases ÷ 60 (pipeline, with scripted provider) | eval CLI / CI | 100% expected; any regression blocks release |

### 14.3 Reliability and performance

| KPI | Definition | Source | Target |
|---|---|---|---|
| End-to-end analysis latency | p50 / p95 of request duration for `POST /analysis/query` | access log | TBD (audit observed ~9–30 s per question with Groq) |
| Upload busy rate | 429 `UPLOAD_BUSY` ÷ upload requests | access log | Monitor |
| Error rate | 5xx ÷ requests | access log | TBD |
| Export success rate | Completed exports ÷ export requests | report_exports | TBD |
| AI provider failure rate | Typed provider failures ÷ AI calls | Langfuse / logs | TBD |

### 14.4 Cost
- Cost per analysis = (input tokens × input price + output tokens × output price), using Langfuse usage details (real provider counts only). No prices are defined here.

---

## 15. MVP scope and prioritization

### 15.1 P0 — required for a first release (all implemented; verification status noted)

| Capability | FRs | Release evidence |
|---|---|---|
| Account auth, workspaces, isolation | 001–010, 020–023 | Audited (real HTTP + browser) |
| CSV/Excel/JSON ingestion, schema review, profile, preview | 030–038, 040–042 | Audited |
| Verified NL→SQL analysis with SQL transparency | 050–059, 064–065 | Audited; AI sample small |
| Chart recommendation and evidence-validated insights | 070–073 | Audited |
| Report builder with PDF/PPTX export and authorization | 090–099 | Audited and visually inspected |
| Production config fail-safe | NFR-02 | Config tests; Compose validated |

### 15.2 P1 — valuable, shipped, less verified
Conversations (061), multi-table analysis (062), dashboards (080), AI report assist (094), export retention (100), share links (101), human review (110), workbook import (034), email verification (008), member management (024).

### 15.3 P2 — present, optional or low-confidence
Guest mode (011), investigations (063), anomaly detection (039), semantic metadata (036), dashboard builder AI (081), schedules/deliveries (102), LLM-judge evaluation.

### 15.4 Prioritisation rationale
The product's value claim is *trusted answers*, so P0 is the verified pipeline, isolation and the deliverable (report export). Breadth features (dashboards, schedules, guest mode) are P1/P2 because their value does not exist without a trustworthy core.

---

## 16. Out-of-scope features

Explicitly **not** built and not promised for MVP:

- Live connectors to databases, warehouses, SaaS tools or cloud storage (Sources/Pipelines/Runs pages are dataset-derived views only).
- Scheduled data refresh of derived datasets; streaming ingestion.
- AI-driven modification of source data (data repair is deferred and would require preview, approval, audit).
- Token streaming of AI responses.
- Multi-region or multi-replica scaling; distributed rate limiting.
- SSO / SAML / OAuth login, MFA, SCIM.
- Billing, plans, usage metering.
- Public dashboards; dashboard sharing.
- Mobile apps; offline mode.
- Non-English UI; right-to-left layouts.
- A formal data-governance, lineage or catalog product.
- Predictive/forecasting models.

---

## 17. Dependencies and technical constraints

| Dependency / constraint | Impact |
|---|---|
| **LLM provider** (Groq/OpenAI-compatible; Gemini) | Core AI features unavailable without a key; latency and quality are provider-dependent; provider terms govern data sent |
| **PostgreSQL 18** | Dynamic per-dataset tables; Compose mounts the volume at `/var/lib/postgresql` |
| **SMTP provider** | Required for real password-reset, verification and report email; "logging" provider is for dev only |
| **Langfuse Cloud** | Optional; keys and region configuration needed; tracing is live per the product owner; the Compose file does not yet pass the `LANGFUSE_*` variables to the backend container |
| **Caddy / TLS host** | Needed for public deployment; example config not validated |
| **Single-process invariant** | In-process rate limiter, scheduler, guest purge → one backend replica; the BFF must be the only client |
| **Upload parsing is CPU/memory heavy** | Mitigated by size cap, 2-slot gate, thread offload |
| **Rendering stack** | PDF via reportlab with chart images; PPTX via python-pptx; no server-side font customization |
| **Docker** | Required for the documented production topology; the audit machine's Docker daemon was not running on 2026-12-08, so container-level checks were not repeated |
| **Python 3.11+, Node 20+** | Build/runtime |

---

## 18. Risks and mitigations

| ID | Risk | Likelihood / impact | Mitigation in product | Residual action |
|---|---|---|---|---|
| R-01 | AI returns a plausible but wrong answer (safe SQL, wrong question) | Med / High | Evidence panel, SQL display, clarification, human review, golden adversarial "safe-but-wrong" cases | Measure human-verified accuracy; add live-model benchmark |
| R-02 | AI silently drops a requested dimension (KR-02) | Observed | None specific | Add a plan-vs-result coverage check; surface "answered only part of your question" |
| R-03 | AI summary adds speculation or invented context (KR-03) | Observed | Driver insights labelled as association | Add summary guardrail rejecting unsupported causal/time claims; test in report AI assist |
| R-04 | Event-loop blocking on large uploads | Was High | **Fixed** (thread offload) | Commit and regression-test in CI |
| R-05 | Single-replica design limits scale and availability | Med / Med | Documented invariant | Define scale trigger; Redis-backed limiter if multi-replica needed |
| R-06 | LLM provider outage, rate limits, latency | High / Med | Typed errors; non-AI features continue | Retry/backoff behaviour and provider-timeout behaviour not exercised; add status messaging and SLOs |
| R-07 | Sensitive data sent to a third-party LLM | Med / High | Redaction, truncation, samples only | Publish data-handling statement; allow provider choice per deployment |
| R-08 | Tracing may be inactive in the Docker Compose deployment (variables not passed through) | Med / Med | Tracing is best-effort; live in the owner's environment | Wire `LANGFUSE_*` into Compose and confirm a trace from the container stack |
| R-09 | No data-retention, deletion or privacy workflow | High / Med | Exports have retention | Define retention policy and account-deletion flow before launch |
| R-10 | Real email delivery untested | Med / Med | Provider abstraction, capture tested | Test with real SMTP; handle bounces |
| R-11 | Documentation drift (README says Supabase, 694 tests) | High / Low | — | Refresh README and `docs/` from code |
| R-12 | Personas and demand unvalidated; no user research or analytics | High / High | — | Run user interviews and instrument activation funnel |
| R-13 | Large, uncommitted working tree (290+ changed paths) hides provenance of what was tested | High / Med | — | Commit in reviewable slices before release |
| R-14 | Deployment never exercised publicly (TLS, headers, DNS) | Med / High | Compose + Caddy example | Stage deployment; validate HSTS/CSP; two-account acceptance |

---

## 19. Release readiness criteria

A release candidate is ready only when **all** gates pass. Status reflects evidence as of 2026-12-08.

| # | Gate | Criterion | Status |
|---|---|---|---|
| G1 | Backend tests | Full suite green on a clean database | 1,397 passed on 2026-12-08 (before the M3 change). A post-change full run was started and **was still running when this PRD was written**; related files (107 tests) passed. **Open until the full run completes.** |
| G2 | Frontend tests, types, lint, build | All pass | 365 tests passed 2026-12-08; type check, lint and production build last recorded 2026-11-13 → re-run |
| G3 | Migrations | Upgrade to head on a fresh database; `alembic check` clean; lock serialization | Upgrade and lock audited 2026-12-08; downgrade round-trip last verified at head 0016 → re-verify at 0025 |
| G4 | Real-API acceptance | Auth, isolation, upload, analysis, report, export | Passed 2026-12-08 (disposable DB) |
| G5 | Browser journey | Register → upload → ask → report → export → relogin → second-account isolation | Core path passed; dashboards, report-editor UI, responsive layout **not** re-audited |
| G6 | AI quality | Golden suite 100%; live-model sample reviewed by a human; KR-02 and KR-03 resolved or accepted | Golden: tests pass. Live review: small sample only. **KR-02/KR-03 open.** |
| G7 | Container verification | Images build, containers healthy, limits and log rotation effective | Passed locally 2026-11-13; **not repeated 2026-12-08** (daemon down) |
| G8 | Edge/TLS | Caddy config validated; HSTS/CSP present | **Not done** |
| G9 | Backup/restore | Restore into a disposable database verified | Passed 2026-11-13 (at head 0016); re-run needed |
| G10 | Observability | A live Langfuse trace for a real analysis; Compose passes the keys | Live tracing confirmed by the product owner; **Compose does not yet pass the keys** and no trace evidence is attached |
| G11 | Email | Real SMTP delivery of reset/verification mail | **Not done** |
| G12 | Security | No Critical/High open findings; no secrets in logs | None Critical/High open after M3 fix; no external pentest |
| G13 | Privacy | Retention policy and deletion path defined | **Not done** |
| G14 | Version control | Changes committed in reviewable commits; CI green | **Not done** (nothing committed) |

**Current readiness verdict (product view):** not ready for public launch. The functional core is verified; operational, observability, privacy and deployment gates remain open.

---

## 20. Current implementation status and future roadmap

### 20.1 Implementation status summary

| Area | Status | Notes |
|---|---|---|
| Authentication, sessions, CSRF, rate limit | **Implemented** | Audited end-to-end |
| Workspaces and roles | **Implemented** | Isolation audited; member-management UI not audited |
| Ingestion (CSV/XLSX/JSON), schema review, profile, preview | **Implemented** | Audited |
| Upload concurrency gate | **Implemented** | Fixed 2026-12-08; uncommitted |
| Verified NL→SQL analysis, SQL transparency | **Implemented** | Audited with live Groq (small sample) |
| Insights and chart recommendation | **Implemented** | Audited |
| Conversations, investigations, anomaly detection | **Implemented (tests)** | Not re-audited in browser |
| Data models and multi-table analysis | **Implemented (tests)** | Golden multi-table suite |
| Dashboards and dashboard builder | **Partial** | Not audited 2026-12-08; no sharing |
| Reports, PDF, PPTX, authorization | **Implemented** | Audited and visually inspected |
| Share links, schedules, deliveries | **Partial / Unverified** | Email needs SMTP |
| Export retention | **Implemented** | Audited; background loop not exercised |
| Human review, golden suite, LLM judge | **Implemented** | Human review confirmed working by the product owner (API and Reviews UI) |
| Langfuse monitoring and tracing | **Implemented; working in the owner's verified environment** | Environment-dependent; Compose key pass-through was not confirmed in the 2026-12-08 audit |
| Gemini provider | **Unverified** | No key |
| Docker/Compose deployment | **Partial** | Verified 2026-11-13; not re-run |
| Caddy / TLS / public deployment | **Not done** | |
| Guest access | **Implemented (flagged off)** | Live-tested 2026-12-08 |

### 20.2 Known defects and gaps (from the 2026-12-08 audit)

| Severity | Item |
|---|---|
| High (fixed, uncommitted) | Upload gate never triggered because parsing blocked the event loop |
| Medium | KR-03: AI summary speculation / inferred period |
| Medium | KR-02: silent dropping of a requested dimension |
| Low | Summary shows `13620.0`, KPI shows `13,620` |
| Low | Preview shows `10.0000000000` for integer-like numerics |
| Low | Original filename echoed unsanitized |
| Info | 410 export response reuses code `REPORT_EXPORT_FAILED` |
| Info | A dataset in "needs review" schema state can still be queried |
| Info | Several UI areas and failure paths (timeouts, provider errors, retries) not exercised |

### 20.3 Roadmap (all **Planned**, none built)

Sequencing principle: close verification and operability gaps before adding features.

| Horizon | Item | Rationale |
|---|---|---|
| **Now (release blockers)** | Complete the post-change full test run; commit work in slices; re-run lint/types/build | G1, G2, G14 |
| | Verify Docker stack and Caddy; add HSTS/CSP; restore drill at head 0025 | G7–G9 |
| | Verify Langfuse environment-variable pass-through and capture a trace from the intended deployment topology; complete health checks and error monitoring | Deployment observability and release evidence |
| | Guardrails for KR-02 and KR-03 | Trust |
| | Real SMTP test; privacy/retention policy | G11, G13 |
| **Next (v1.1)** | Live-model evaluation benchmark and human-review sampling program | Measure real accuracy |
| | Instrument activation funnel and KPIs in §14 | No data exists today |
| | Complete browser QA of dashboards, report editor, reviews, responsive layouts | Close G5 |
| | Token streaming; controlled data repair (preview + approval + audit) | Deferred in status doc |
| **Later** | Data connectors; multi-replica support (shared rate limit/scheduler); SSO/MFA; dashboard sharing; accessibility audit and WCAG target | Scale and enterprise readiness |

### 20.4 Documentation corrections needed
- `README.md` still lists Supabase identity, 16 migrations and "694 tests"; the code has custom account auth (Argon2id/JWT), 25 migrations and a 1,397-test backend suite plus 365 frontend tests.
- `docs/product/PRD/Souly_PRD_v1_2026-11.md` predates parts of the above; this document supersedes it for status.

---

## Appendix A — Unresolved product decisions

1. **Target segment and first use case:** individual analysts, small teams, or departments? (drives roles, sharing, pricing)
2. **Data handling policy:** which LLM providers are acceptable; is a "no third-party LLM" mode required?
3. **Retention and deletion:** default retention for datasets/analyses; account deletion semantics.
4. **Accuracy bar:** what verified-accuracy threshold is acceptable before launch, and how is it sampled?
5. **Clarification philosophy:** when should the system ask versus answer with an assumption stated?
6. **Partial-answer policy:** how to disclose when only part of a question was answered (KR-02).
7. **Summary policy:** are causal or contextual statements ever allowed in AI summaries (KR-03)?
8. **Guest mode:** is it a marketing funnel? If yes, quotas and conversion path need definition.
9. **Sources/Pipelines/Runs:** rename/remove until real connectors exist, or keep as dataset views?
10. **Scale trigger:** what usage level forces multi-replica work?

## Appendix B — Evidence base for this document

- Code inspection: routers, models (25 migrations), AI provider layer, tracing, evaluation package, frontend routes.
- 2026-12-08 audit: full backend suite (1,397 passed), frontend (365 passed), real-HTTP tests of auth/ownership (51 checks), uploads (19 edge cases), reports/exports, live Groq sample (10 questions), rendered PDF pages and PowerPoint slides, browser journey, migration lock, export retention against a real database, upload-gate regression over real HTTP, guest upload over real HTTP.
- Older recorded evidence (`PROJECT_COMPLETION_STATUS.md`, 2026-11-13): Docker stack, persistence, backup/restore, security hardening.
- No production data, production credentials or real email were used.
