# Souly — Complete Project History, Architecture and Product Audit

**Audit date:** 2026-11-22  
**Repository:** the repository root (`souly/`)  
**Scope:** current working tree, not a tagged release  
**Mode:** read-only investigation. No application code, schema, migration or data was changed. The only files created are this document and `docs/testing/SOULY_COMPLETE_UI_INTERACTION_AUDIT.md`.

> **Evidence rule used throughout:** a feature is not marked verified because a file or README says it exists. “Verified in this audit” means it was exercised or measured on 2026-11-22. “Recorded evidence” means an earlier project document or test log reports a result that this audit did not re-run. Those two are kept separate.

---

## 1. Executive summary

Souly is an AI-assisted analytics workspace for tabular business data. A user uploads a CSV or Excel file, asks a business question in plain language, and receives an answer produced by SQL that the backend independently parses, validates and executes read-only. The browser shows the executed SQL, the exact result rows, a chart, deterministic summary text and evidence-checked insights. Verified analyses can then be reused in conversations, dashboards, data models, reports, exports, share links and scheduled delivery.

The product’s defining contract is:

```text
AI proposes -> backend validates and executes -> database supplies the numbers -> user decides
```

Souly is not a general chatbot, an autonomous agent allowed to mutate source data, or a replacement for a governed warehouse/BI platform. It is a file-first analytical workspace with an unusually explicit evidence boundary.

### Current state in one paragraph

The repository contains a broad, coherent application rather than a scaffold: 21 rendered Next.js pages, 26 ORM tables, 17 Alembic migrations, 98 OpenAPI paths / 128 operations, 38 backend test modules (717 collected tests), and 20 frontend test files (176 passing tests). The core “AI proposes, backend verifies” design is real in code and is covered by SQL-validation, execution, authorization and report/dashboard tests. The largest blockers are not missing CRUD screens; they are **live identity, production deployment, release provenance and end-to-end verification of the newer AI/dashboard/report surfaces**.

### Report creation verdict

**Report creation works at the API and persistence layers. The reported “not working” symptom is a frontend completion/navigation defect.**

During this audit:

- `POST /api/backend/reports` returned `201` for a new dataset report.
- `GET /reports/{id}` returned `200`; the report was persisted and retrievable.
- A data-model report returned `201`.
- Analysis → “Add to Report” created a report and added the analysis (`201`).
- Dashboard → report (`/reports/from-dashboard`) returned `201`.
- Investigation → report (`/investigations/{id}/create-report`) returned `201`.
- PDF export reached `status: completed`; PPTX export reached `status: completed`.

The observed UI failure was different: on the first cold navigation, the “Create report” modal stayed open and disabled while the URL remained `/reports`, even though the POST had already saved the report. The dev log showed `Compiling /reports/[reportId] ... in 5.6s`; the detail `GET` returned `200` only after manual navigation. `handleCreate()` in `frontend/src/app/reports/page.tsx` calls `router.push()` but never clears `creating`, closes the modal or provides a fallback on success. A slow route compile therefore leaves the user staring at a stuck modal. Subsequent creations navigated normally once the route was warm.

This is a **partially working** interaction, not a backend failure. The exact code-level cause and recommended minimal fix are in §6.8 of the UI audit.

### Release verdict

**Suitable for controlled local demonstration and continued verification. Not ready for public production or real customer data.** Live Supabase authentication, two-account workspace isolation, public TLS/hosting, managed PostgreSQL, live Gemini, SMTP delivery and an external security review remain unverified or blocked.

### Measured repository facts

| Fact | Current value |
|---|---:|
| Git commits on `main` | 3 |
| Latest commit | `397de94`, 2026-11-10 23:09 +05:30 |
| Tags | none |
| Rendered pages | 21 |
| Additional route surfaces | `/auth/callback`, `/api/backend/[...path]`, `not-found` |
| Non-test frontend TSX files | 80 (17,348 lines) |
| ORM tables | 26 |
| Alembic migrations | 17; head `0017_dashboard_builder` |
| Schema drift | none (`alembic check`: “No new upgrade operations detected”) |
| OpenAPI paths / operations | 98 / 128 |
| Backend test modules | 38 |
| Backend tests collected | 717 |
| Frontend test files | 20 |
| Frontend tests passing (this audit) | 176 |
| Dashboard tests passing (this audit) | 33 |
| Report backend tests passing (this audit) | 29 |
| Report frontend tests passing (this audit) | 24 |
| Interactive controls indexed | 383 (see UI audit) |

---

## 2. Project overview

### 2.1 What Souly is

Souly is a web application with four connected layers:

1. **Data onboarding** — CSV/XLSX/XLS upload, schema detection, profiling, preview, quality flags, anomaly detection and rename/delete.
2. **Verified analysis** — natural-language question → planner → AI SQL proposal → SQLGlot AST validation → read-only PostgreSQL execution → persisted result → chart, summary and evidence.
3. **Workspace reuse** — conversations and follow-ups, dashboards, multi-table data models, bounded AI Analyst investigations.
4. **Deliverables** — document-style reports built from persisted analyses, PDF/PPTX export, share links, schedules/deliveries, AI report assistance.

### 2.2 Problem it solves

A business user with a spreadsheet often cannot turn a question into a defensible answer quickly. Hand-written SQL requires specialist knowledge. A generic chatbot can invent tables, numbers or causes. Ad-hoc answers are hard to review, reuse or distribute.

Souly’s value proposition is not merely “ask your data.” It is **the verification chain**: the model never supplies the displayed number, the backend resolves the table scope, SQL is parsed rather than substring-matched, execution is read-only and bounded, and the result plus evidence is persisted for later inspection.

### 2.3 Target users

- Founders/operators with spreadsheet data and limited SQL time.
- Business analysts who need a fast first pass and inspectable SQL.
- Small data teams needing workspace separation and reviewable AI behavior.
- Consultants/fractional analysts preparing client-ready outputs.

The PRD personas are Maya (founder/operator), Arjun (business analyst) and Priya (data team lead). These are product personas, not measured user segments.

### 2.4 Original vision and evolution

| Stage of vision | Product emphasis | Evidence |
|---|---|---|
| Verified single-table analyst | Upload a file, ask a question, inspect SQL/result/evidence | `docs/product/PRODUCT.md`, `docs/product/PRD/Souly_PRD_v1_2026-11.md`, initial schema |
| Workspace, not one answer | Conversations, dashboards, data models, investigations | migrations `0008`–`0010`, `0015` |
| Reviewable deliverables | Reports, PDF/PPTX, share links, schedules, AI report assistant | migrations `0011`, `0012`, `0014` |
| Multi-tenant product | Users, workspaces, roles, isolation | migration `0016`, auth code |
| Self-service dashboard builder | AI/manual widgets, templates, global filters, conversational editing | migration `0017`, dashboard builder docs dated 2026-11-22 |

The evolution is visible in the schema and documentation. Exact feature dates before the first Git snapshot are not recoverable; migration declarations and document dates are the best available chronology and are labelled accordingly in §3.

### 2.5 Current positioning

Souly sits between a lightweight BI tool and a generic AI analyst:

- Faster than hand-written SQL for a first pass.
- More defensible than a chatbot because numbers come from executed SQL.
- Lighter than a full BI platform; file-first rather than warehouse-first.
- Deliberately less autonomous than “AI data agents”: no source-data mutation and no auto-applied AI edits.

### 2.6 Long-term vision

The documented long-term direction is an AI/data platform with autonomous pipeline capabilities: multi-source ingestion, pipeline monitoring, automated detection of pipeline failures and supervised repair. Those capabilities are **not implemented**. The current product is a verified analytics and reporting workspace; the autonomous pipeline story is a future roadmap, not a present claim.

---

## 3. Development timeline

### 3.1 Evidence quality

Only three commits exist, all on 2026-11-10:

| Commit | Date | Subject | What it proves |
|---|---|---|---|
| `7c6227b` | 2026-11-10 22:34 +05:30 | Baseline snapshot (Phases 1–7A.2) | The whole monorepo was placed under Git at once |
| `d761239` | 2026-11-10 22:47 +05:30 | Phase 0: CI, security upgrade, config fixes | CI/security plumbing was added |
| `397de94` | 2026-11-10 23:09 +05:30 | Phase 7B/7C: evidence fix, follow-ups, SQL transparency, rename | Evidence/conversation fixes were committed |

Most dashboard, report, identity, distribution, anomaly, export, documentation and dashboard-builder work is **uncommitted**. Therefore:

- Commit dates prove only those three commits.
- Stages before the baseline are reconstructed from migration declaration dates and project docs; they are plausible chronology, not Git-verified release dates.
- Phase labels (“Phase 19”, “Phase 25”) are workstream labels, not a reliable calendar.
- Work after 2026-11-14, including the dashboard builder (`0017`), has no commit timestamp; its docs are dated 2026-11-22.

### 3.2 Chronological stages

#### Stage 1 — 2026-09-28 (declared): trusted single-table analytics foundation

**Intent:** make a spreadsheet question answerable without trusting the model’s memory.

**Implemented evidence:** datasets, columns, analyses, conversations and messages; profiling; planner; provider abstraction; SQLGlot validation; read-only executor; persisted result/evidence structures. Migrations `0001`–`0006`.

**Important decisions:** PostgreSQL as the analytical store; physical table per uploaded dataset; AI as untrusted proposal generator; parse SQL instead of string matching.

**Problems that shaped the product:** evidence checking initially did not handle single-row multi-column results, causing true insights to be rejected. This was fixed later in `397de94`.

**Remaining at this stage:** no reports, dashboards, models, investigations, identity or distribution.

#### Stage 2 — 2026-09-30 (declared): investigations, dashboards, models and reports

**Intent:** turn a single answer into a reusable workflow.

**Implemented evidence:** investigations, dashboard/items, data-model metadata and relationships, derived-dataset lineage, report sections/blocks. Migrations `0007`–`0011`.

**Key product decision:** report blocks reference persisted analyses instead of copying result rows. A deleted analysis renders an explicit unavailable state rather than silently substituting new data.

**Remaining:** distribution, AI assistance, live multi-user isolation.

#### Stage 3 — 2026-10-01 (declared): distribution, AI modeling and the AI Analyst workspace

**Intent:** make verified analysis distributable and let AI assist without auto-applying changes.

**Implemented evidence:** report shares/exports/schedules/deliveries, model suggestions, report AI actions, investigation steps. Migrations `0012`–`0015`.

**Key decisions:** capability-token sharing with hashed storage; suggestion-first AI; schedules and email optional; investigations bounded and user-initiated.

**Problems:** email/SMTP and live share/schedule behavior were never verified against an external provider. Scheduler and rate limiter are in-process.

#### Stage 4 — 2026-11-10 (Git-verified): repository recovery, identity/workspaces, CI and evidence fixes

This is the first date with strong commit evidence. It contains:

- **4a. Baseline snapshot** — whole monorepo committed, frontend’s former `.git` moved outside the repository.
- **4b. Identity/workspaces** — Supabase JWT verification, users/workspaces/members, roles, ownership/backfill. Migration `0016`.
- **4c. Phase 0** — CI jobs, dependency upgrades, persistent export volume, living status record.
- **4d. Phase 7B/7C** — single-row evidence fix, follow-ups for all analysis types, executed SQL separated from the proposal, rejection reasons, conversation rename.

**Status:** code and tests exist; live Supabase remains blocked. CI configuration exists but was not observed running on GitHub in this repository evidence.

#### Stage 5 — 2026-11-11 (doc-recorded): first-release preparation

**Intent:** make the single-VM Compose stack deployable and fail closed.

**Implemented evidence:** PostgreSQL 18 volume path correction, loopback-only ports, release checklist, auth callback, migration round trip, fail-closed production configuration, live isolation script (blocked without tokens). No schema change.

**Status:** partially implemented. No public host, TLS, domain or managed database. Docker images were not built during that pass because the daemon was unavailable.

#### Stage 6 — 2026-11-13 (doc-recorded): release audit, local Docker stack and security repairs

**Intent:** stop trusting completion labels and test the actual stack.

**Implemented/verified then:** production images built; all three Compose services healthy; migrations at `0016`; health/proxy/upload/analysis/conversation/report PDF; restart and volume persistence; dump/restore; role-escalation fix; SQL isolation hardening; same-origin proxy fix; responsive QA screenshots.

**Recorded results:** backend 694 passed / 12 skipped; frontend 174 passed; TypeScript, ESLint and production build passed; 101 targeted security regressions passed; OpenAPI 88 paths at that time.

**Status:** strong local evidence, still not a production deployment. The stack ran with `AUTH_REQUIRED=false`.

#### Stage 7 — 2026-11-14 / undated: documentation and remaining analytics additions

**Intent:** consolidate product/architecture/security/deployment evidence and add persisted-result export, anomaly detection and quality-score UI.

**Evidence:** docs and tests in the working tree; `PROJECT_COMPLETION_STATUS.md` last updated 2026-11-14. Most files remain untracked.

**Status:** implemented but not verified in this audit for the export/anomaly/quality additions. Several docs became stale as later work landed.

#### Stage 8 — 2026-11-22 (doc-recorded): dashboard builder

**Intent:** close the gap between “one analysis card at a time” and a real multi-widget dashboard.

**Implemented evidence:**

- `0017_dashboard_builder` adds `dashboards.filters` only (additive).
- Typed widget specifications (`kpi`, `line`, `bar`, `pie`, `donut`, `area`, `table`), metric/aggregation/dimension/time bucket, filters and layout.
- Deterministic `query_builder.py` compiles specs to SQL; generated SQL still passes the normal validator/executor.
- Manual widget builder, five dataset-adaptive templates, global filters, CSV/XLSX dashboard export.
- AI generation on an empty board; conversational edits returned as a proposal and explicitly applied.
- `DashboardStudio` UI with drag/arrow layout, settings, filters, templates, widget editor and AI panel.

**Current verification:** 11 builder tests + 22 regression tests = **33 passed** in this audit. Frontend suite **176 passed**. A real existing board (`Revenue Studio`, 5 items) was retrieved successfully during route checks. Live-provider AI generation/editing was **not** exercised; it is scripted-test verified.

**Known builder limitations:** one dataset per board; dataset switch creates a new board; no dashboard sharing; one grouping dimension per chart; no live-model quality benchmark; drag-and-drop is not a keyboard-only interaction (arrow controls are the accessible fallback).

### 3.3 Milestones and confidence

| # | Milestone | When | Confidence |
|---|---|---|---|
| 1 | Core analytics loop | 2026-09-28 declared | High schema order; medium date |
| 2 | Investigations/dashboards/models/reports | 2026-09-30 declared | High schema order; medium date |
| 3 | Distribution/AI assistance | 2026-10-01 declared | High schema order; medium date |
| 4 | Git baseline | 2026-11-10 22:34 | High |
| 5 | CI/security plumbing | 2026-11-10 22:47 | High |
| 6 | Evidence/SQL transparency fix | 2026-11-10 23:09 | High |
| 7 | Identity/workspaces | 2026-11-10 declared | High schema; live behavior unverified |
| 8 | Release prep/security audit | 2026-11-11 to 11-13 | Medium (doc-recorded) |
| 9 | Dashboard builder | 2026-11-22 docs; no commit | Medium-high code/tests; date doc-only |

---

## 4. Development decisions

Only decisions supported by code, schema, commits or project documents are listed. “Inferred” marks a rationale the repository does not state explicitly.

| Decision | Evidence | Consequence / trade-off |
|---|---|---|
| Next.js App Router + React 19 + TypeScript | `frontend/package.json` (`next 15.5.29`, `react 19.1.0`) | Server/client split, BFF proxy, strong typing; larger framework surface |
| FastAPI + Pydantic v2 | `backend/requirements.txt` (`fastapi 0.162.3`, `pydantic 2.14.3`) | Typed API contracts and OpenAPI; Python 3.12 in the production image vs 3.13 locally |
| PostgreSQL 18 | `docker-compose.yml` | Real SQL semantics, transactions, `DATE_TRUNC`, read-only roles; per-dataset physical tables complicate scale/migration |
| SQLAlchemy 2.0.36 | models and `app.database` | ORM metadata and relationships; `alembic check` can detect drift |
| Alembic 1.14 | 17 chained migrations | Additive schema evolution; startup migration in the single-replica image |
| SQLGlot 26.1.3 | `sql_validation_service.py` | AST allow-listing, table/column/join checks, literal construction in the builder |
| Provider abstraction | `AIProvider.generate_structured_output`; OpenAI-compatible + Gemini | Vendor flexibility; live Gemini remains unverified |
| Server-only BFF proxy | `frontend/src/lib/backend-proxy.ts`, `app/api/backend/[...path]/route.ts` | Browser never holds backend API key or DB credentials; adds a server hop |
| Supabase identity | middleware, JWT verification, migration `0016` | Managed auth and JWKS; live project/policies unverified |
| One physical table per dataset | ingestion/profile/executor | Simple dataset isolation; DDL per upload and large-table operational cost |
| One source per report/board | XOR constraint in report model; dashboard `dataset_id` | Clear scope and authorization; cross-source reports need a data model/derived dataset |
| Reports reference analyses | `report_blocks.analysis_id` FK, `SET NULL` | No duplicated numbers; deleted analysis becomes unavailable |
| Suggestion-first AI | report AI actions, model suggestions, investigation approval | Preserves user control; more UI states and no “magic” auto-edit |
| Deterministic anomalies, no LLM | `anomaly_service.py` | Reproducible statistics; not causal explanation |
| PDF/PPTX via reportlab/python-pptx | `requirements.txt`, export service | Server-side deterministic documents; no report XLSX export |
| Recharts | `recharts ^3.10.1` | Reuse one renderer for analyses/dashboards; one grouping dimension |
| In-process rate limiter/scheduler | `http_security.py`, `main.py` | Simple single-worker deployment; unsafe assumption for multi-worker |
| Docker Compose + Caddy example | Compose, `deploy/Caddyfile.example`, release checklist | Reproducible single-VM path; no public deployment performed |
| No token streaming / controlled repair | `docs/architecture/AI.md` explicitly defers to v1.1 | Avoids unreliable partial persistence; slower perceived responses |
| No dashboard sharing | builder PRD explicitly excludes it | Avoids inventing a share contract; workflow gap for stakeholders |
| Preserve working tree | audit constraint | All uncommitted/untracked work remains; release provenance is still unresolved |

---

## 5. Complete feature inventory

Status vocabulary:

- **Implemented and verified** — exercised successfully, in this audit or by recorded evidence explicitly noted.
- **Implemented but unverified** — code exists; current runtime behavior not confirmed.
- **Partially implemented** — some paths work; a required user outcome does not.
- **Planned** — documented, not implemented.
- **Missing** — not found.

| # | Feature | Purpose / how it works | Frontend | Backend / service | Data | Status | Known limitations |
|---:|---|---|---|---|---|---|---|
| 1 | Authentication / registration | Supabase sign-up, email confirmation, callback code exchange | `/register`, `/login`, `/auth/callback`; `register-form.tsx` | Supabase SDK; `routers/auth.py` | `users`, `workspaces`, members | **Partially implemented** | Live Supabase project/callbacks blocked; no current live sign-up test |
| 2 | Login / logout | Password sign-in; account-menu sign-out; session expiry redirect | `login-form.tsx`, `user-menu.tsx` | Supabase session; middleware | users/workspaces | **Partially implemented** | Live login/logout/refresh unverified; local auth disabled |
| 3 | User management | Profile display name; member list/role changes | `/settings` | `PATCH /auth/me`, members endpoints | `users`, `workspace_members` | **Partially implemented** | No invite UI; no account deletion; email read-only |
| 4 | Workspaces / permissions | Workspace selection and roles owner/admin/editor/viewer; server-side checks | user menu, settings | `authorization.py`, `require_workspace_access` | `workspaces`, `workspace_members`, ownership columns | **Partially implemented** | Live two-account isolation not verified; workspace creation/invite UI absent |
| 5 | Main dashboard / home | Metrics, activity chart/feed, recent datasets/analyses/reports, Ask Souly | `/`; `app/page.tsx` | datasets/reports/analyses/me APIs | reads multiple tables | **Implemented but unverified** | Route/API load verified; visual/full interaction not re-run |
| 6 | Data upload / ingestion | File validation, parse, physical table creation, metadata, profile | upload button on home/datasets | `ingestion_service.py`, `/datasets/upload` | `datasets`, `data_columns`, physical table | **Implemented and verified (recorded)** | CSV verified previously; current audit did not upload; XLSX/XLS unverified live |
| 7 | CSV / Excel processing | CSV, XLSX, XLS parsing with size/type/binary checks | same uploader | pandas/openpyxl/xlrd | physical tables | **Partial** | CSV strong evidence; XLSX code/tests; legacy XLS least verified |
| 8 | Dataset listing / management | Search, filter, sort, open, rename, delete | `/datasets`, `/datasets/[id]` | `/datasets` CRUD | `datasets` | **Implemented but unverified** | List API/route verified; rename/delete UI not clicked this audit; delete confirmation is native |
| 9 | Dataset profiling | Column types/roles, nulls, uniques, samples, quality score | detail tabs | `profiling_service.py`, profile/preview endpoints | `dataset_profiles`, `data_columns` | **Implemented but unverified** | Quality score is a documented heuristic, not correctness |
| 10 | AI Analyst investigations | Bounded multi-step plan, approve/run/pause/resume/cancel, findings, create report/dashboard | `/analyst`, `/analyst/[id]` | `agent/`, `analyst/service.py`, investigations router | `investigations`, `investigation_steps`, `analyses` | **Implemented but unverified** | No live model workflow; step budget; synchronous user-initiated |
| 11 | Natural-language question input | Ask about selected dataset; suggested questions; follow-ups | home, dataset detail, analysis, conversations | `/analysis/query`; conversation messages | `analyses` | **Implemented and verified (recorded)** | Live provider results recorded; current audit did not call AI |
| 12 | LLM integration | OpenAI-compatible (Groq) or Gemini; structured outputs, retries, sanitized errors | none directly | `ai/` providers | no provider table | **Implemented; Groq recorded verified, Gemini unverified** | No live key check this audit; model quality not benchmarked |
| 13 | SQL generation | Planner + model propose SQL from schema/context | analysis pipeline | planner/analyst | `analyses.sql` | **Implemented and verified (recorded)** | Model output probabilistic; no semantic guarantee |
| 14 | SQLGlot validation | Parse AST; single read-only statement; schema/table/column/function/join checks | SQL/evidence UI | `sql_validation_service.py` | none | **Implemented and verified** | Current tests pass; no external adversarial pentest |
| 15 | Query execution | Re-validate; read-only transaction; timeout; row/byte caps | analysis | `sql_execution_service.py` | physical tables, `analyses` | **Implemented and verified (recorded)** | Current audit did not execute a new query |
| 16 | SQLAlchemy database operations | ORM models, sessions, transactions | — | `app.database`, models, services | 26 tables | **Implemented** | Nullable ownership for fixtures; production auth must enforce ownership |
| 17 | Alembic migrations | Chained additive schema changes | — | `backend/alembic` | schema | **Verified in this audit** | Head `0017`; no drift; production migration not run |
| 18 | Results and evidence | Persisted rows/columns, metadata, executed SQL, verification badges | `/analysis/[id]` | analysis response/evidence services | `analyses` | **Implemented and verified (recorded)** | Evidence verification is heuristic for large results |
| 19 | AI-generated insights | Insights checked against deterministic facts | analysis, reports | insight/evidence services | `analyses.insights` | **Implemented and verified (recorded)** | Unsupported claims rejected; causal language constrained |
| 20 | Charts / visualisations | KPI, line, bar, pie/donut, area, table; derived visualization | Recharts renderer | visualization recommendation | `analyses.visualization` | **Implemented and verified (recorded)** | One grouping dimension; no multi-series/dual-axis |
| 21 | Dashboard creation/management | Board CRUD, analysis cards, widget specs, layouts, filters, templates, AI | `/dashboard`, `/dashboard/[id]` | `dashboards/` service/router/query builder | `dashboards`, `dashboard_items`, `analyses` | **Implemented; 33 tests pass; live UI unverified** | No sharing; one dataset; live AI generation unverified |
| 22 | Report creation | Create draft from dataset/data model; add analyses/sections/blocks; edit; status | `/reports`, `/reports/[id]` | `reports/router.py`, `service.py` | `reports`, sections, blocks | **Partially implemented (frontend UX)** | Backend creates/retrieves; cold-route modal can stick |
| 23 | PDF / Excel exports | Report PDF/PPTX; analysis CSV/XLSX; dashboard CSV/XLSX | export menus | report export, analysis export, dashboard export | exports table + disk | **PDF/PPTX verified; analysis/dashboard export code-tested** | No report Excel export; report export files on local storage |
| 24 | Data pipelines | Automated ingestion/monitoring/repair | none | none | none | **Missing / future** | Data models and derived datasets exist, not pipeline automation |
| 25 | Notifications | In-app notices/toasts; scheduled email delivery | toasts/status text | SMTP abstraction, scheduler | report deliveries | **Partially implemented** | No notification center; SMTP live unverified; scheduler in-process |
| 26 | User settings | Profile, theme, workspace switch, members, security links | `/settings` | `/auth/me`, members | users/members | **Implemented but unverified** | No live auth; no invite UI |
| 27 | Other modules | Conversations, data models/joins, anomalies, quality, sharing, AI report assistant | routes/components | corresponding services | multiple | **Mostly implemented, mixed verification** | See detailed rows below |

### 5.1 Feature notes that matter for release

**Conversations.** Two-turn conversations, follow-ups, rename and delete are implemented. Cross-workspace conversation access is covered by authorization tests. Live behavior was recorded earlier; not re-run.

**Data models.** Tables, roles, relationships, detection, graph, join-path analysis, derived datasets and AI suggestions exist. Fanout/cardinality checks mitigate but cannot prove business-correct joins. The model graph is visual, not a query editor.

**Anomalies.** Deterministic robust-z/IQR detection over a read-only aggregate. It flags statistical deviation, not a cause or confirmed business problem. It requires at least four periods.

**Quality score.** A heuristic composite from missing values, duplicates, constant/high-cardinality/mixed-type observations. It is explicitly not a business-correctness guarantee.

**Sharing.** Report share links are high-entropy capability tokens stored hashed. The public payload is presentation-only and excludes SQL/internals. Anyone with the token can view it. Dashboard sharing is not implemented.

**Schedules/deliveries.** Schedule CRUD and delivery records exist; email requires SMTP configuration. The scheduler runs in-process when enabled. No live delivery was verified.

**AI report assistant.** Suggestion-first: executive summary, structure proposal, rewrite by audience, missing-analysis suggestion, claims/evidence display. Applying a proposal is explicit. Live model behavior unverified.

---

## 6. Technical architecture

### 6.1 Stack

| Layer | Technology | Version / evidence |
|---|---|---|
| Frontend | Next.js App Router, React, TypeScript | Next 15.5.29, React 19.1.0, TS 5 |
| Styling | Tailwind CSS 4, custom design tokens | `@tailwindcss/postcss ^4`, `globals.css` |
| Charts | Recharts | `^3.10.1` |
| Icons | lucide-react | `^1.49.0` |
| Auth client | `@supabase/ssr`, `@supabase/supabase-js` | `^0.12.7`, `^2.119.0` |
| Backend | FastAPI, Pydantic v2, Uvicorn | FastAPI 0.162.3, Pydantic 2.14.3, Uvicorn 0.34.0 |
| ORM | SQLAlchemy | 2.0.36 |
| Migrations | Alembic | 1.14.0 |
| Database | PostgreSQL | 18 (Compose `postgres:18-alpine`; local 18.x) |
| SQL parser | SQLGlot | 26.1.3 |
| AI SDKs | OpenAI SDK, Google Gen AI SDK | openai 1.59.6, google-genai 3.0.0 |
| Documents | reportlab, python-pptx, matplotlib | 4.2.5, 1.0.2, 3.10.1 |
| Data files | pandas, openpyxl, xlrd | 2.2.3, 3.1.5, 2.0.1 |
| Container | Docker Compose, Caddy example | `docker-compose.yml`, `deploy/Caddyfile.example` |
| CI | GitHub Actions | `.github/workflows/ci.yml` |
| Frontend tests | Vitest, Testing Library, jsdom | vitest 3.2.4 |
| Backend tests | pytest, pytest-asyncio | pytest 9.2.0 |

### 6.2 System diagram

```mermaid
flowchart LR
  U[Browser / React 19] -->|same-origin fetch| N[Next.js 15 App Router]
  N -->|server BFF /api/backend| F[FastAPI 0.162]
  N -->|Supabase session cookies| S[(Supabase Auth)]
  F -->|JWT verify JWKS/HS256| S
  F -->|SQLAlchemy 2.0| P[(PostgreSQL 18)]
  F -->|structured prompts| A[OpenAI-compatible or Gemini]
  F -->|PDF/PPTX files| E[(Export storage volume)]
  F -->|hashed share token| P
  F -->|optional SMTP| M[Email provider]
  P -->|per-dataset physical tables| P
  C[GitHub Actions] -->|tests, build, audits| N
  C -->|migrations, pytest, pip-audit| F
  C -->|Compose build| D[Docker images]
```

### 6.3 Request path

1. Browser calls `/api/backend/...` on the Next.js origin.
2. `frontend/src/app/api/backend/[...path]/route.ts` delegates to `backend-proxy.ts`.
3. The proxy strips browser-supplied `Authorization`/API-key headers, derives the Supabase session and workspace, enforces same-origin mutations, and injects server credentials.
4. FastAPI applies request-ID, body-size and optional rate-limit middleware, then router-level API-key/workspace authorization.
5. Service layer enforces resource ownership, validates input, and accesses PostgreSQL through SQLAlchemy.
6. Errors are normalized to `{error: {code, message, details}}`; stack traces are not returned.

### 6.4 Why SQLAlchemy, Alembic and SQLGlot are used together

- **SQLAlchemy** maps Python objects to PostgreSQL tables and manages transactions. It is used for metadata and for executing the analytical SQL through a controlled session/transaction.
- **Alembic** versions the metadata schema. The chain is additive; CI applies it to an empty database, runs `alembic check`, then downgrades to base and upgrades again. This catches model/migration drift.
- **SQLGlot** is the security boundary for model-generated SQL. It parses the statement into an AST, allows only one read-only statement, checks the expected physical table/schema, verifies columns and joins, rejects dangerous functions/constructs, and normalizes the executed query. It is not a semantic correctness checker: valid SQL can still answer the wrong business question.

The three work together as: SQLAlchemy defines/reads the schema → Alembic proves the schema is deployable → SQLGlot constrains what SQL may run against it → SQLAlchemy executes that constrained SQL read-only.

### 6.5 Data processing and file handling

- Upload accepts `.csv`, `.xlsx`, `.xls`; validates extension, magic bytes, emptiness, binary content and size; reads with a hard cap.
- A system-generated physical table is created per dataset; AI/user input never becomes a physical identifier.
- Profiling computes types, roles, null/unique counts, samples, numeric statistics and quality flags.
- Preview is paginated (25 rows/page in the UI).
- Exports of persisted analysis rows neutralize spreadsheet formula prefixes.

### 6.6 Dashboard architecture

```text
typed DashboardWidgetSpec
  -> dashboard query_builder (profile validation, quoted identifiers, SQLGlot literals)
  -> SQLValidationService
  -> SQLExecutionService (read-only, bounded)
  -> persisted Analysis
  -> DashboardItem.configuration.widget + query_reference
  -> embedded AnalysisBrief in GET /dashboards/{id}
  -> Recharts renderer
```

Global filters are stored on `dashboards.filters` and applied when widgets are created or the board is refreshed. Legacy analysis cards without a spec are not rebuilt.

### 6.7 Report architecture

```text
Report (one dataset XOR one data model)
  -> ReportSection (ordered)
  -> ReportBlock (title/text/divider or analysis_id + block_type)
  -> rendered from persisted Analysis (result/chart/insight)
  -> PDF/PPTX export snapshot (report_exports + file storage)
  -> share token (report_shares, hashed lookup)
  -> schedule/delivery (report_schedules/report_deliveries)
```

Reports do not re-run SQL during rendering or export. Refresh explicitly re-runs the report’s analyses through the verified pipeline.

### 6.8 Background processing, Docker and CI

- **Background processing:** report scheduler is an asyncio task started on FastAPI startup when enabled. There is no general job queue, worker pool, Celery/RQ or durable background execution.
- **Docker:** Compose has `db`, `backend`, `frontend`; loopback ports; named `pgdata` and `exports` volumes; backend healthcheck `/health`; frontend healthcheck `/login`; backend starts with `alembic upgrade head`.
- **CI:** backend job (PostgreSQL service, migrations, `alembic check`, downgrade/upgrade, pytest, pip-audit); frontend job (`npm ci`, Vitest, tsc, ESLint, build, npm audit); containers job (Compose config + image builds); gitleaks secret scan.
- **CI limitation:** configuration exists; this audit did not observe a GitHub Actions run. It does not start the stack, run browser tests or deploy.

---

## 7. Database architecture

### 7.1 Current schema

26 ORM tables. The audit imported `Base.metadata` and enumerated them; this is not a substitute for inspecting production data, which was not done.

| Domain | Tables | Purpose |
|---|---|---|
| Identity | `users`, `workspaces`, `workspace_members` | Application user mapping, tenant, roles |
| Datasets | `datasets`, `data_columns`, `dataset_profiles` | Dataset metadata, column metadata, profile/quality facts |
| Analysis | `analyses` | Question, SQL, status, result, visualization, insights, evidence/metadata |
| Conversations | `conversations`, `conversation_messages` | Threads and messages linked to analyses |
| Dashboards | `dashboards`, `dashboard_items` | Board metadata/filters; item layout/spec/analysis reference |
| Data models | `data_models`, `data_model_tables`, `data_relationships`, `derived_dataset_lineage`, `model_suggestions` | Multi-table metadata, joins, derived lineage, AI proposals |
| Investigations | `investigations`, `investigation_steps` | Bounded agent state and step/analysis links |
| Reports | `reports`, `report_sections`, `report_blocks` | Document structure and analysis references |
| Distribution | `report_shares`, `report_exports`, `report_schedules`, `report_deliveries` | Capability links, exported files, schedules, delivery outcomes |
| AI audit | `report_ai_actions` | Proposed/applied/dismissed report AI actions |

Each uploaded dataset also owns a physical PostgreSQL table with a system-generated name. Those physical tables are not represented as ORM metadata tables.

### 7.2 Key relationships and constraints

- `Dataset.workspace_id` and `Dataset.created_by_user_id` establish root ownership; same for `DataModel`.
- `WorkspaceMember` is unique on `(workspace_id, user_id)`; roles are owner/admin/editor/viewer.
- `Report` requires exactly one source: `dataset_id` XOR `data_model_id`.
- `ReportBlock.analysis_id` is nullable with `SET NULL`; a deleted analysis leaves an explicit unavailable block rather than copied data.
- `DashboardItem.analysis_id` references an analysis with restrictive deletion; boards cascade from datasets.
- `Investigation.dataset_id` became nullable in `0015` to allow a data-model source, with a one-source check.
- `ReportShare` stores a hash of the capability token, not the raw token.
- `Dashboard.filters` is nullable JSONB added by `0017`.

### 7.3 Migration history

| Revision | Purpose |
|---|---|
| `0001_initial_schema` | datasets, columns, analyses, conversations, messages |
| `0002_dataset_profiles` | profiles |
| `0003_analysis_lifecycle_statuses` | generation/validation statuses |
| `0004_analysis_execution_statuses` | execution lifecycle |
| `0005_add_driver_analysis_type` | driver-analysis type |
| `0006_add_analysis_insights` | insights JSONB |
| `0007_align_unique_indexes` | unique-index alignment |
| `0008_add_investigations` | investigations |
| `0009_dashboards` | dashboards/items |
| `0010_data_models` | models/tables/relationships/derived lineage |
| `0011_reports` | reports/sections/blocks |
| `0012_report_distribution` | shares/exports/schedules/deliveries |
| `0013_ai_model_suggestions` | model suggestions and provenance |
| `0014_report_ai_actions` | report AI audit |
| `0015_investigation_workspace` | steps, model source, lifecycle |
| `0016_identity_workspaces` | users/workspaces/members, ownership/backfill |
| `0017_dashboard_builder` | `dashboards.filters` |

**Current head:** `0017_dashboard_builder`. `alembic current` confirmed it; `alembic check` reported no new upgrade operations. No migration was applied or changed during this audit.

### 7.4 Tenant isolation and storage

- Authorization resolves path/body roots (dataset, model, report, conversation, dashboard, investigation) to a workspace and checks the minimum role: viewer for reads, editor for mutations.
- Foreign resource IDs return 404 rather than confirming existence.
- Query execution is scoped to the dataset’s physical table; model queries require accepted relationships.
- Report/analysis exports are files in `EXPORT_STORAGE_DIR`/the `exports` volume, not PostgreSQL blobs.
- Uploaded raw files are not retained as the query source; the physical table is authoritative.

### 7.5 Inconsistencies and caveats

1. **Documentation drift:** `docs/project-status/PROJECT_DISCOVERY.md` and older release docs say 88 paths / 16 migrations / head `0016`. Current measured values are **98 paths / 17 migrations / head `0017`**. Those docs are historical, not current.
2. **Path drift:** `docs/project-status/DEVELOPMENT_HISTORY.md` cites `backend/app/db`; the actual module is `backend/app/database.py`. This is a documentation error, not a runtime error.
3. **Nullable ownership:** `datasets.workspace_id`/`data_models.workspace_id` remain nullable for test fixtures. The application must refuse unowned rows when `AUTH_REQUIRED=true`; this is an authorization invariant, not a DB `NOT NULL` guarantee.
4. **Physical tables not in ORM metadata:** Alembic cannot manage per-dataset tables; backup/restore and schema evolution must account for them separately.
5. **No production DB inspection:** schema/table names were verified from ORM metadata and Alembic. Live production row counts, indexes under load and managed-PostgreSQL behavior were not inspected.
6. **Filters JSONB:** global filters are validated by the service, not by a relational constraint; invalid historical JSON could exist if written outside the service.

---

## 8. AI architecture and validation

### 8.1 End-to-end flow

```mermaid
sequenceDiagram
  participant User
  participant UI as Next.js UI
  participant API as FastAPI
  participant Plan as Planner
  participant LLM as AI provider
  participant Val as SQLGlot validator
  participant DB as PostgreSQL
  participant Res as Result/evidence services
  User->>UI: Ask a business question
  UI->>API: POST /analysis/query {dataset_id, question}
  API->>Plan: Build analysis shape (type/metrics/dimensions/time/limits)
  Plan->>LLM: Metadata + bounded/redacted samples + strict schema
  LLM-->>Plan: Structured SQL proposal / narrative
  Plan->>Val: Parse and validate SQL (single read-only statement, table/columns/joins/functions)
  alt rejected
    Val-->>API: Rejection reasons
    API-->>UI: validation_failed / blocked SQL (not executed)
  else accepted
    Val->>DB: Read-only transaction, timeout, row/byte caps
    DB-->>Res: Rows/columns
    Res->>Res: Deterministic summary, chart recommendation, evidence-checked insights
    Res-->>API: Persisted Analysis
    API-->>UI: Result + SQL + evidence + insights
  end
```

### 8.2 Providers and models

- **OpenAI-compatible provider:** uses the OpenAI SDK with configurable `AI_BASE_URL`, `AI_MODEL`, `AI_API_KEY`. Groq is the documented development configuration, not a separate code path.
- **Gemini provider:** official Google Gen AI SDK, configured by `GEMINI_API_KEY`/`GEMINI_MODEL`.
- `AI_PROVIDER=auto` prefers Gemini only when a Gemini key exists; otherwise the OpenAI-compatible path.
- Missing configuration returns controlled `503 AI_NOT_CONFIGURED`; non-AI functionality remains available.
- Live Groq behavior has recorded evidence. Live Gemini is **unverified/blocked** because no key is configured. This audit made no live model call.

### 8.3 Prompt and context construction

- The model receives dataset schema, column roles, a bounded/redacted sample and the user question.
- User text, report content and conversation text are framed as untrusted data.
- The model cannot choose a physical table; the backend resolves it from the verified dataset/model ID.
- Provider output is validated against Pydantic response models; malformed output, timeouts, rate limits and provider errors are mapped to sanitized Souly errors.

### 8.4 The six different “validations”

These must not be conflated:

| Layer | What it checks | Implemented? | What it does not prove |
|---|---|---|---|
| 1. SQL syntax | Statement parses | Yes, SQLGlot | Meaning or business intent |
| 2. SQL security | Single read-only statement; schema/table/function/join allow-lists; no DDL/DML/multiple statements | Yes, validator + executor re-validation | That the query is authorized for a human’s intent beyond dataset scope |
| 3. Dataset/schema | Columns/tables exist in the selected dataset/model; joins are verified | Yes | Correct join cardinality/business definition |
| 4. Business logic | Metric/aggregation/dimension semantics; e.g. profit requires revenue and cost | Partial; dashboard builder validates derived metrics deterministically | That the user’s KPI definition matches company policy |
| 5. Analytical correctness | Does the answer actually answer the question? | **Not guaranteed** | A valid SQL query can be semantically wrong |
| 6. Insight/evidence | Are stated numbers supported by the executed result? | Yes, deterministic checks reject unsupported claims | Causal truth or completeness of interpretation |

**Do not claim that syntactically valid SQL is analytically correct.** The product’s trust boundary protects data access and reported numbers; it does not prove business meaning.

### 8.5 Execution safety and limits

- Expected table is resolved server-side; AI/user input never becomes an identifier.
- Only one read-only `SELECT`/`UNION`; non-public schemas, DDL/DML, `SELECT INTO`, row locks, sequence functions, `pg_sleep*`, advisory locks and data-modifying CTEs are rejected.
- Executor re-validates, pins `search_path` to `public`, uses a read-only transaction, sets a statement timeout and enforces row/byte caps.
- Multi-table queries require model membership and verified joins.
- Dataset and workspace restrictions are enforced before execution.

### 8.6 Evidence and insight grounding

- Summaries and charts are produced deterministically from executed rows.
- Insights are checked against deterministic facts; unsupported claims are rejected or flagged.
- The UI distinguishes “AI proposes” from “verified”, exposes executed SQL separately from the proposal, and shows limitations.
- Confidence is presented as evidence strength, not probability of truth.

### 8.7 What remains for AI correctness

- A live, repeatable model-quality benchmark across question types.
- Business-semantic evaluation with domain users (are the KPIs defined correctly?).
- Adversarial prompt/SQL testing beyond the current regression suite.
- Provider rate-limit/outage behavior under load.
- Human review workflow for high-stakes analyses.
- Streaming and controlled repair remain planned, not implemented.

---

## 9. Testing status

### 9.1 Measured in this audit (2026-11-22)

| Check | Command / evidence | Result |
|---|---|---|
| Backend collection | `pytest --collect-only -q` | **717 tests collected** |
| Backend test modules | `backend/tests/test_*.py` | 38 |
| Report backend suite | `pytest tests/test_reports.py -q` | **29 passed** |
| Dashboard builder + regression | `pytest tests/test_dashboard_builder.py tests/test_dashboards.py -q` | **33 passed** |
| Frontend suite | `npm test -- --run` | **176 passed / 20 files** |
| Report frontend suite | `vitest` report file | **24 passed / 1 file** |
| Migrations | `alembic current` | `0017_dashboard_builder (head)` |
| Schema drift | `alembic check` | no new upgrade operations |
| Static routes | `curl` 15 routes | 14×200, 1×404 for intentionally missing route |
| Detail routes | dataset/analysis/report/dashboard/model/conversation/investigation | all 200 |

The 717 collected tests are not all passing in this audit; the full backend suite was **not run** because it takes several minutes and the audit’s scope was read-only verification. The last recorded full run was 694 passed / 12 skipped on 2026-11-13. That is historical evidence, not a current result.

### 9.2 Recorded historical results

| Evidence point | Backend | Frontend |
|---|---|---|
| Phase 27 checklist | 519 passed | 129 passed |
| Phase 0 commit | 595 passed, 8 skipped | 164 passed (18 files) |
| Phase 7B/7C commit | 606 passed, 12 skipped | 167 passed |
| 2026-11-13 audit | 694 passed, 12 skipped | 174 passed (20 files) |
| Current collection | 717 collected | 176 passing (20 files) |

The 12 skipped tests are opt-in live-AI tests; they are not passes. The difference between 694 and 717 collected is consistent with tests added for dashboard builder/export/anomaly work, but the exact delta was not audited test-by-test.

### 9.3 Test coverage by area

- Backend: ingestion, profiling, planner, SQL validation/execution, result processing, visualization, insights/evidence, conversations, dashboards, data models, reports, exports, sharing/schedules, AI modeling/assistant, investigations, anomalies, auth/workspaces, hardening, full-journey E2E, 50-case evaluation suite.
- Frontend: API client/error mapping, proxy same-origin behavior, auth helpers, dataset states, analysis states, charts, insights, reports, dashboards, AI modeling, analyst, conversation rename.
- Browser QA: previously 15 screenshots at 1440/1280/768/390; no page-level horizontal overflow observed. `docs/testing/qa/run-qa.mjs` uses hard-coded local URLs/IDs and is not a portable CI suite.

### 9.4 Not tested / gaps

- Full backend suite on the current tree.
- Live Supabase registration, confirmation, login, refresh, logout, password recovery.
- Two-account workspace isolation in a live environment.
- Live Groq/Gemini quality and rate-limit behavior.
- SMTP/scheduled delivery.
- Dashboard AI generation/edit with a live provider.
- Report share link in a separate browser/account.
- Authenticated role matrix (viewer/editor/admin/owner) in the browser.
- Cross-browser, screen-reader and exhaustive responsive coverage.
- Load/soak/performance and backup restore in production.
- External penetration test.

---

## 10. Security and reliability

### 10.1 Controls present

| Area | Implementation | Evidence |
|---|---|---|
| Identity | Supabase JWT signature/issuer/audience/expiry verification | auth code/tests; live unverified |
| API gate | Constant-time server-to-server API key; not user identity | proxy/config |
| Authorization | Workspace-aware resource checks; viewer/editor/admin/owner; 404 for foreign IDs | `authorization.py`, tests |
| SQL safety | AST allow-list, single read-only statement, schema/function/join checks, re-validation | validator/executor tests |
| Execution limits | Read-only transaction, pinned `search_path`, timeout, row/byte caps | executor |
| Uploads | Extension, magic bytes, binary/empty checks, size/read caps | ingestion/security |
| HTTP abuse | Body caps, in-process sliding-window rate limiter, explicit CORS | middleware |
| Proxy | Strips browser auth, injects server credentials, same-origin mutation check | proxy tests |
| Output | Uniform error envelope, no stack traces, formula-injection neutralization | services/tests |
| Logs | Request IDs, method/path/status/duration, share-token path redaction | middleware/logging |
| Sharing | High-entropy capability token, hashed storage, sanitized public payload | distribution |
| Secrets | Server-only env; no backend/DB/AI keys in browser | config/proxy/build |

### 10.2 Findings by severity

#### Critical (release-blocking)

1. **Live authentication and workspace isolation are not verified.**
   - Evidence: current dev backend runs with `AUTH_REQUIRED=false`; no verified Supabase project/JWKS/callback; no two-account run.
   - Impact: cannot claim multi-tenant security or onboard real customer data.
   - Affected: `frontend/src/middleware.ts`, `backend/app/auth.py`, `backend/app/authorization.py`, `0016_identity_workspaces`.
   - Required: configure Supabase, run registration/login/refresh/logout/recovery, two-account isolation and role matrix; review RLS/policies if used.

2. **No public deployment or production operations.**
   - Evidence: no host/domain/TLS/managed PostgreSQL/public URL; Compose/Caddy are examples.
   - Impact: no public launch, no production TLS/header/proxy verification, no operational backup/monitoring.
   - Required: deploy to a controlled environment, verify TLS/headers/CORS, managed DB, backups, monitoring, load behavior.

#### High

3. **Report creation modal can stick on a cold route compile.**
   - Evidence: POST 201 but modal stayed disabled; `/reports/[reportId]` compiled 5.6s; no success cleanup in `handleCreate()`.
   - Impact: users believe report creation failed and may retry, creating duplicates.
   - Fix: clear `creating`, close modal, then navigate; fallback/retry; test delayed navigation.

4. **Report deletion has no confirmation.**
   - Evidence: `app/reports/page.tsx::handleDelete` calls `api.deleteReport` immediately; dataset/dashboard/model/conversation deletes use `window.confirm`.
   - Impact: accidental irreversible loss of report structure (referenced analyses remain).
   - Fix: confirm dialog or undo; align destructive-action pattern.

5. **AI analytical correctness is not established.**
   - Evidence: validator secures SQL, but there is no live semantic benchmark; evaluation suite is deterministic/scripted.
   - Impact: a safe query can answer the wrong business question.
   - Fix: domain-labeled evaluation, live provider benchmark, reviewer workflow.

6. **Release provenance is unresolved.**
   - Evidence: 3 commits; most feature work uncommitted/untracked.
   - Impact: cannot reproduce or audit the exact release artifact.
   - Fix: review and commit the intended tree, tag a release, record migrations/tests.

#### Medium

7. **No report Excel/XLSX export.**
   - Analysis and dashboard exports support CSV/XLSX; reports support PDF/PPTX only. If Excel is a requirement, it is missing.

8. **No workspace creation/invitation UI.**
   - APIs exist; settings explicitly says invitations are unavailable. Team onboarding is API-only.

9. **No dashboard sharing UI and no “create report from dashboard” UI.**
   - Backend `/reports/from-dashboard` exists; the studio does not expose it. Dashboard sharing is explicitly out of scope.

10. **Report blocks cannot be edited after creation.**
    - Title/text blocks can be added/removed; no edit path. Analysis blocks can be moved/resized/removed, not re-pointed.

11. **Dataset analysis history is browser-session only.**
    - `getCachedAnalysisEntries()` is a session cache, not a backend history query; refreshing/another browser loses it. Recent analyses still exist globally.

12. **In-process rate limiter and scheduler.**
    - Multiple workers would each have their own limiter/scheduler; no shared queue.

13. **Monitoring/alerting/load testing are absent.**
    - Health endpoints exist; no metrics/tracing/alerting/load evidence.

14. **Documentation drift.**
    - 16 vs 17 migrations; 88 vs 98 paths; stale “Docker daemon unavailable” statement; `app/db` path error; BRD/PRD/TDD format claims not reconciled.

#### Low

15. **Destructive section/block removal has no confirmation or undo.**
16. **Report block/section icon controls are dense on small screens.**
17. **No global notification center; only toasts/status text.**
18. **List pages have no pagination** (datasets/reports/dashboards/models/conversations); acceptable at current scale, not at large scale.
19. **`components/ui` contains two aliased Button imports in the analysis page** (`Button` and `UIButton`), a maintainability smell, not a runtime bug.

### 10.3 Reliability posture

- Error envelopes and request IDs are implemented.
- Health and DB-health endpoints exist.
- Read-only SQL and caps reduce blast radius.
- Export storage is a volume, not ephemeral container storage.
- Single-replica assumptions (startup migration, scheduler, limiter) are documented but not production-hardened.
- No circuit breaker for AI provider outages; missing AI config degrades to 503 and non-AI flows remain usable.
- No retry/backoff evidence for export or email delivery beyond code paths.

---

## 11. Current issues and incomplete work

Ordered by severity. “Evidence” points to the actual code or measured behavior; no fixes were applied.

| ID | Severity | Issue | Evidence | User impact | Recommended fix | Dependencies |
|---|---|---|---|---|---|---|
| C1 | Critical | Live auth/isolation unverified | `AUTH_REQUIRED=false`; no Supabase run; tests only | Cannot safely onboard tenants | Configure Supabase; run live auth/role/two-account matrix | Supabase project, callbacks, JWKS |
| C2 | Critical | No public deployment/production ops | No host/TLS/managed DB; Compose only | No launch; unknown production behavior | Deploy to staging/controlled VM; TLS, backups, monitoring, load test | Hosting, domain, DB, secrets |
| H1 | High | Report modal sticks on slow navigation | POST 201; modal disabled; `handleCreate` no cleanup; 5.6s compile | False failure, duplicate reports | Reset state/close modal before push; fallback link/retry; test | Frontend |
| H2 | High | Report delete has no confirmation | `reports/page.tsx::handleDelete` | Accidental loss | Confirm/undo pattern | Frontend |
| H3 | High | AI semantic correctness unproven | Scripted evaluation; no live benchmark | Wrong but safe answers | Domain eval set; live quality/rate tests; review workflow | AI key, domain labels |
| H4 | High | Release tree uncommitted | 3 commits; most work untracked | Irreproducible release | Review/commit/tag; record artifact | Git ownership |
| M1 | Medium | No report XLSX export | Report export supports PDF/PPTX only | Excel workflow gap | Add XLSX or explicitly document non-goal | Export service |
| M2 | Medium | No invite/workspace-create UI | Settings says invitations unavailable | Team onboarding requires API | Invite/create flows + permissions | Auth/email |
| M3 | Medium | No dashboard share / report-from-dashboard UI | Builder PRD excludes sharing; report API unused by studio | Stakeholder sharing/reporting gap | Design share contract; add “Create report” action | Product decision |
| M4 | Medium | Report blocks not editable | `ReportBlockView` remove-only for text/title | Users must delete/recreate | Inline edit/save | Report service already supports updates? verify |
| M5 | Medium | Dataset history session-only | `getCachedAnalysisEntries` | History disappears across browsers | Backend recent-by-dataset query | API addition |
| M6 | Medium | In-process limiter/scheduler | `main.py`, `http_security.py` | Multi-worker inconsistency | Redis/queue/shared scheduler | Infrastructure |
| M7 | Medium | No monitoring/load evidence | No metrics/tracing/load tests | Unknown production capacity | Add observability + load test | Deployment |
| M8 | Medium | Docs drift | 16/17 migrations; 88/98 paths; stale Docker statement | Misleads release decisions | Reconcile docs after release | Documentation |
| L1 | Low | Section/block delete no confirm/undo | report builder icon buttons | Minor accidental loss | Confirmation/undo | Frontend |
| L2 | Low | List pagination absent | list pages | Scale/performance | Server pagination | API/UI |
| L3 | Low | No notification center | toasts only | Missed async outcomes | Notification model/UI | Product |

### 11.1 What is genuinely working (not just present)

- Report API creation/retrieval across dataset, data model, analysis, dashboard and investigation sources.
- PDF and PPTX export completion (recorded and repeated in this audit’s evidence set).
- All 21 page routes and all sampled detail routes load under the local auth-disabled stack.
- Dashboard builder widget compilation/execution/export and 33 focused tests.
- 176 frontend tests, 29 report backend tests, SQL/report/dashboard regression suites.
- Migration chain at `0017` with no drift.
- BFF proxy and same-origin protections are implemented and tested.

### 11.2 What is not safe to claim

- “Production-ready.”
- “Multi-tenant secure” (live isolation unverified).
- “AI answers are correct” (safe SQL ≠ correct analysis).
- “Reports work end-to-end in the browser” (backend works; cold-route UI bug).
- “Excel report export exists.”
- “Dashboards can be shared.”
- “Email scheduling works” (SMTP unverified).
- “CI is green” (no observed GitHub run).
- “Live Gemini works.”
- “Autonomous pipeline monitoring/repair exists.”

---

## 12. Release readiness

| Area | Classification | Reasoning |
|---|---|---|
| Core functionality | **Needs verification** | Core paths exist and were locally exercised in prior evidence; current audit re-verified routes/report APIs, not the full upload→analysis journey. |
| AI accuracy | **Incomplete** | Safety is implemented; semantic quality/live benchmark is not. |
| UI/UX | **Needs verification** | 383 controls indexed; many implemented; only a small subset exercised now. Report creation has a known UX defect. |
| Authentication | **Blocked** | No live Supabase project/credentials; login page renders only. |
| Authorization | **Needs verification** | Strong code/tests; live role matrix and two-account isolation absent. |
| Security | **Needs verification** | Repository controls look substantive; no deployed TLS/header/pentest verification. |
| Database | **Needs verification** | 17 migrations, no drift locally; production managed DB/backup/restore not verified. |
| Reports | **Needs verification** | Backend creation/persistence and exports work; frontend cold-route modal is partial; sharing/schedules unverified. |
| Dashboards | **Needs verification** | 33 tests pass; real board GET works; live AI/manual UI interaction not exhaustively tested. |
| Testing | **Needs verification** | 717 collected / 176 frontend; full backend suite not run now; historical 694 pass. |
| Error handling | **Ready in code; needs deployed verification** | Uniform envelope, request IDs, sanitized errors; production behavior not observed. |
| Deployment | **Blocked** | No host/domain/TLS/managed DB; Compose/Caddy only. |
| Monitoring | **Incomplete** | Health endpoints only; no metrics/alerting/tracing. |
| Documentation | **Incomplete** | Extensive docs exist but are stale in places and largely untracked. |

**Overall:** **NOT READY FOR PUBLIC PRODUCTION.** Ready for controlled local demos and a structured pilot-preparation phase, provided no real customer data is used until C1/C2 are closed.

---

## 13. Product roadmap

### 13.1 Completed (verified, with evidence level)

| Capability | Evidence level |
|---|---|
| CSV ingestion/profiling/analysis/evidence/chart | Recorded verified; not re-run now |
| SQLGlot validation and read-only execution | Tests + recorded live execution |
| Report API creation from all five sources | Verified in this audit |
| PDF/PPTX report export | Verified in this audit’s evidence set |
| Dashboard builder (manual widgets, filters, templates, export, AI contracts) | 33 tests; live board retrieval; live AI unverified |
| 17-migration schema and no drift | Verified in this audit |
| 176 frontend tests / 29 report / 33 dashboard | Verified in this audit |
| BFF proxy/same-origin/auth helper behavior | Tests; live auth not verified |

### 13.2 Next (release blockers and existing incomplete work)

1. Configure and verify live Supabase auth, callbacks, session refresh, logout and password recovery.
2. Run a two-account/two-workspace isolation matrix across datasets, reports, dashboards, models, conversations and exports.
3. Fix report-creation modal cleanup and add a delayed-navigation regression test.
4. Add report delete confirmation and section/block undo/confirmation.
5. Run the full backend suite on the current tree; record pass/skip/duration.
6. Commit the intended working tree and tag a release candidate.
7. Deploy to a controlled staging environment; verify TLS, headers, CORS, managed DB, backups and monitoring.
8. Verify live Groq/Gemini behavior, rate limits and a domain-labeled quality set.
9. Verify SMTP/scheduled delivery or explicitly disable the feature in the release UI.
10. Decide and document report XLSX export, dashboard sharing and workspace invitations; do not leave API-only or dead-end workflows ambiguous.

### 13.3 Future (documented vision, not current implementation)

- AI-powered dashboard builder with richer multi-series/dual-axis widgets (basic builder exists; multi-series is not implemented).
- Conversational dashboard editing beyond the current typed proposal/apply flow.
- Advanced reporting: richer layouts, cross-source reports, Excel output, collaboration/review.
- Data pipeline automation: scheduled ingestion, multi-source connectors, transformation graphs.
- Autonomous pipeline monitoring and alerting.
- Automated pipeline repair with approval, lineage and audit.
- Multi-source ingestion beyond file upload.
- Token streaming and controlled data repair (explicitly deferred to v1.1).
- Shared rate limiting/scheduler, observability, SSO/enterprise governance.

**Do not present these future capabilities as built.** The current product is file-first, single-dataset-per-board/report, user-initiated, and suggestion-first.

---

## 14. Portfolio and product positioning

### 14.1 As an AI product

**Strongest story:** a verifiable AI analyst, not a chatbot. The model proposes; the backend parses SQL, constrains scope, executes read-only and checks claims against results. The UI makes the trust boundary visible (executed SQL, evidence badges, “AI proposes” vs “verified”). This is a mature AI-product narrative: capability plus containment.

**Demo:** upload a small CSV, ask a question, open the SQL drawer, show the exact rows/chart/insights, then add the analysis to a report. The “wow” is the evidence trail, not the prose.

### 14.2 As an AI-powered data analytics platform

**Demonstrable:** ingestion/profiling, natural-language analysis, dashboards with manual/AI widgets and filters, reports with PDF/PPTX, share links, schedules (configuration-dependent), data models/joins, anomalies, quality score.

**Technical achievements:** 26-table domain model, 98-path API, 17 migrations, real PostgreSQL test database, AST-based SQL boundary, BFF security boundary, 717 collected backend tests, 176 frontend tests.

**Claims to avoid:** “replaces BI,” “guarantees correct answers,” “handles any data source,” “production multi-tenant,” “autonomous pipelines.”

### 14.3 As a Technical Product Management case study

**Strong PM artifacts:** problem framing, personas, PRD with status categories, explicit non-goals, trust-boundary principle, feature acceptance criteria, release readiness with blockers, decision log, roadmap separating completed/next/future.

**Best PM narrative:** the product repeatedly chooses containment over magic — suggestion-first AI, no source mutation, deterministic evidence, explicit “not yet” list. The report-creation bug is also a useful case study in distinguishing backend success from user-perceived failure and in instrumenting slow navigation.

**Gaps to close before presenting:** reconcile stale docs, show a real user journey with live auth, quantify task time/accuracy, and avoid invented adoption/revenue metrics.

### 14.4 As a full-stack engineering project

**Architecture decisions worth explaining:**

- Next.js BFF so the browser never holds server secrets.
- SQLAlchemy + Alembic + SQLGlot as three distinct responsibilities.
- Per-dataset physical tables and server-resolved identifiers.
- Report blocks referencing analyses instead of copying data.
- Typed dashboard widget specs compiled deterministically, not model-generated SQL.
- Provider abstraction and structured-output validation.
- Read-only execution with timeout/row/byte caps.

**Engineering gaps to acknowledge:** uncommitted tree, no production deployment, in-process scheduler/limiter, no load test, no external pentest, full suite not run in the latest audit.

### 14.5 As an AI/data platform with long-term autonomous pipeline capabilities

**Current foundation:** lineage, data models, investigations, schedules, dashboards, reports, verified execution. These are plausible primitives for pipeline monitoring/repair.

**Not built:** connectors, orchestration, dependency graphs across sources, failure detection, repair proposals, approval/audit for repairs, multi-source lineage. Present this as a roadmap direction with explicit distance, not as an existing platform capability.

### 14.6 Features suitable for demonstration

1. CSV upload → profile → ask → SQL/evidence → chart.
2. Report creation from an analysis and PDF/PPTX export.
3. Dashboard builder: add KPI/bar widget, apply a global filter, export CSV/XLSX.
4. Data model: detect relationships, preview a derived dataset.
5. Anomaly detection with explicit statistical limitations.
6. Blocked-query explanation (safe failure) instead of a hallucinated answer.

### 14.7 Claims that should not yet be made

- Public production availability, uptime, SLAs, customer counts, revenue or performance benchmarks.
- Live enterprise identity/SSO/RLS assurance.
- “Correct for any business question.”
- “Supports all Excel variants at scale.”
- “Automated pipeline repair/monitoring.”
- “Secure” as a certification; say “security controls implemented and repository-tested; external verification pending.”

### 14.8 Gaps to close before interviews or public launch

1. A live, recorded auth + two-account isolation demo.
2. A clean release commit/tag and reproducible setup.
3. A fixed report-creation flow with a regression test.
4. A staged deployment with TLS and monitoring.
5. A live AI quality/rate-limit demo with disclaimers.
6. Reconciled documentation and a one-page “what is verified vs not” sheet.
7. A short demo dataset and scripted journeys that do not depend on local secrets.

---

## Appendix A — Evidence commands used

These were read-only or test commands; no application source or schema was modified.

```bash
# Git/state
git log --oneline --decorate
git status --short

# Backend schema/routes
cd backend
./.venv/Scripts/python.exe -c "from app.main import app; print(len(app.openapi()['paths']))"
./.venv/Scripts/python.exe -m alembic current
./.venv/Scripts/python.exe -m alembic check
./.venv/Scripts/python.exe -m pytest --collect-only -q

# Focused tests
./.venv/Scripts/python.exe -m pytest tests/test_reports.py -q
./.venv/Scripts/python.exe -m pytest tests/test_dashboard_builder.py tests/test_dashboards.py -q

# Frontend
cd ../frontend
npm test -- --run

# Route checks (local, auth disabled)
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:3000/
```

### Appendix B — Explicit limitations of this audit

- No application code, database schema, migration or data was changed.
- The full backend suite was not run; only focused report/dashboard suites were re-run.
- Live AI, live Supabase, SMTP, public deployment and two-account isolation were not exercised.
- Browser screenshots/interaction click-through were not performed for every page; controls were inventoried from source and route destinations were checked.
- Control counts are static source-instance counts, not runtime counts; dynamic lists are counted once per template. See the UI audit methodology.
- Historical dates and results are labelled as recorded evidence; they are not re-dated or invented.
