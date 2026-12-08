# Souly AI — Development History

**Document status:** Phase 2 reconstruction, based on repository evidence available on 2026-11-22.  
**Scope:** How the current Souly codebase appears to have been built, what is proven, what is inferred, and what remains incomplete.  
**Boundary:** This document is historical analysis only. No application code, database, environment file, migration or running service was changed or executed for Phase 2.

> **Evidence rule:** A Git commit proves that files existed at that commit. A migration's `Create Date` is a project-authored declaration, not independent proof of when work happened. A test result in an existing document is recorded evidence, not a result reproduced in this phase. Where only a document supplies a date, it is labelled **doc-recorded**. Where order or business intent is inferred, it is labelled **inferred**.

### Status vocabulary

- **Implemented and verified:** code exists and a recorded execution (tests or a documented live check) exercised the behavior. It does not mean this phase re-ran it.
- **Implemented but not verified:** code exists, but the relevant behavior was not exercised in the available evidence or this audit.
- **Partially implemented:** some required capability exists, but a material part is missing, externally blocked or unverified.
- **Planned but not implemented:** documented as future work with no working implementation found.
- **Broken:** known to fail.
- **Unknown:** insufficient evidence to classify.

---

## 1. Executive summary

Souly is a verified analytics workspace, not an unconstrained SQL chatbot. Its durable design is:

```text
question
  -> deterministic planning
  -> AI-proposed analysis/SQL
  -> independent AST validation
  -> read-only PostgreSQL execution with limits
  -> deterministic result processing and chart
  -> evidence-checked insights
  -> persisted analysis
  -> conversation / dashboard / report / export
```

The most important historical fact is that **most of the product existed before version control began**. The first commit is a 404-file snapshot containing the backend, frontend, scripts, 16 Alembic migrations, tests and a large feature surface. It is therefore not possible to reconstruct a normal feature-by-feature commit history for most of Souly.

What the repository does establish:

- The database evolution is recoverable in detail from the 16-migration chain.
- Three Git commits establish the repository-recovery, CI/security-upgrade and Phase 7B/7C work on **2026-11-10**.
- Migration declarations place the core schema on **2026-09-28**, the dashboards/models/reports expansion on **2026-09-30**, and distribution/AI extension work on **2026-10-01**.
- Identity/workspace migration **0016** is declared **2026-11-10**.
- Later release preparation, local Docker verification, security hardening, exports, anomaly detection and documentation are present in the working tree but are **not committed** and have no Git timestamp. Their dates come only from project documents: **2026-11-11**, **2026-11-13** and **2026-11-14**.
- The current feature set is broad, but live Supabase authentication, live Gemini, production PostgreSQL and a public deployment remain unverified or blocked.

The current status is therefore: **a substantial, locally exercised product with a strong repository-level safety design, still short of verified production identity and public deployment.**

---

## 2. Evidence inventory and confidence

### 2.1 What counts as evidence

| Evidence class | Meaning in this document | Confidence |
|---|---|---|
| Git commit / tree | Object stored in `.git`, with author and commit timestamps | High |
| Migration revision chain | Ordered Alembic revisions and operations in files | High for order and schema; medium for declared dates |
| Current source | Code and tests present in the working tree | High for existence; not proof of correct runtime behavior |
| Recorded test run | A result written in a commit message or project document, not re-run in Phase 2 | Medium; historical claim |
| Doc-recorded date | A date written in a project document, without a matching commit | Medium/low; not independent |
| Inferred order or reason | Reconstruction from product docs, naming and dependencies | Low; explicitly labelled |
| Unknown | No reliable evidence located | Not asserted |

### 2.2 Git facts

The repository has only one branch, `main`, and no tags. `git log --all` and the reflog show three commits:

| Commit | Author/commit time | Subject | Scale |
|---|---|---|---|
| `7c6227b` | 2026-11-10 22:34:06 +05:30 | `Baseline: Souly AI monorepo snapshot (Phases 1-7A.2)` | 404 files, 75,819 insertions |
| `d761239` | 2026-11-10 22:47:59 +05:30 | `Phase 0: CI, security upgrade, config fixes, progress record` | 5 files, 176 insertions, 5 deletions |
| `397de94` | 2026-11-10 23:09:13 +05:30 | `Phase 7B/7C: evidence fix, follow-ups, SQL transparency, rename` | 20 files, 581 insertions, 35 deletions |

The baseline commit message records that the frontend's former standalone `.git` (described as a single `create-next-app` commit) was moved to `../souly-git-backups/frontend-dot-git`. That external backup was not inspected in this phase. The message is evidence only of what the author recorded.

**Verified:** all three commits are on `main`; there are no other local branches or tags.  
**Inferred:** the project was developed in a largely uncommitted workspace before the baseline snapshot.  
**Unknown:** the actual calendar dates of most feature decisions and implementations before 2026-11-10.

### 2.3 Working-tree facts

At the start of Phase 2, the working tree contained:

- **44 modified tracked files**, including backend security/API/profiling changes, frontend auth/proxy/dataset/analysis changes, CI, Compose, README and the progress record.
- **Untracked implementation files**, including anomaly and analysis-export services, their tests, the anomaly panel, evaluation tests, deployment examples and the complete `docs/` package.
- **Untracked documentation and QA artifacts**, including screenshots and `docs/testing/qa/run-qa.mjs`.

The tracked diff reports 1,426 insertions and 349 deletions across 44 files. These are current working-tree facts, not dated commits. The later work is therefore described as **post-`397de94`, undated working-tree work**.

### 2.4 Migration facts

All 16 migrations are present in the baseline commit, but their declared dates and revision chain provide the clearest development sequence:

| Declared date | Revisions | Main schema movement |
|---|---|---|
| 2026-09-28 | `0001`–`0006` | datasets, columns, analyses, conversations, profiles, lifecycle, insights |
| 2026-09-30 | `0007`–`0011` | index alignment, investigations, dashboards, data models, reports |
| 2026-10-01 | `0012`–`0015` | report distribution, AI model suggestions, report AI actions, investigation workspace |
| 2026-11-10 | `0016` | users, workspaces, membership, root-resource ownership/backfill |

**Important limit:** a migration's `Create Date` is a comment written by the project author. It is useful corroboration when combined with the revision chain, but it is not an independent timestamp.

### 2.5 Documentation facts

The entire `docs/` directory is untracked. Existing documentation is therefore part of the current working tree, not the committed baseline. The main sources used here are:

- `README.md` — current product/setup/architecture guide; modified from the baseline.
- `PROJECT_COMPLETION_STATUS.md` — living progress record; modified, last updated 2026-11-14.
- `docs/project-status/PROJECT_DISCOVERY.md` — Phase 1 inventory.
- `docs/product/PRODUCT.md`, `docs/architecture/ARCHITECTURE.md`, `docs/architecture/AI.md`, `docs/security/SECURITY.md`, `docs/testing/TESTING.md`, `docs/deployment/DEPLOYMENT.md`, `docs/product/CASE_STUDY.md`.
- `docs/deployment/RELEASE_CHECKLIST.md`.
- `scripts/phase27_release_qa_checklist.md` — explicitly labelled a historical Phase 27 record.
- `backend/README.md` — older backend reference, with stale “Planned” labels.

Documentation is useful for intent and recorded verification. It is not proof that a feature works today.

---

## 3. Chronological development stages

The stages below follow the strongest available chronology: migration declarations for the schema work, then Git timestamps, then document-recorded release work. The stage boundaries are an analytical reconstruction, not a claim that work stopped and started on those dates.

### Stage 1 — 2026-09-28: trusted single-table analytics foundation

**Feature/capability developed**

The initial product loop: upload tabular data, persist dataset metadata and columns, profile the data, ask a question, generate/validate/execute SQL, persist an analysis, and support a conversation around the dataset.

**Business reason**

*Inferred from `docs/product/PRODUCT.md`, `docs/product/CASE_STUDY.md` and the code:* business users need answers without hand-writing SQL, but the answer must be defensible. The design therefore separates AI proposal from independent validation and execution.

**Technical implementation**

- FastAPI application with versioned `/api/v1` routing.
- SQLAlchemy models for datasets, columns, analyses, profiles, conversations and messages.
- Ingestion and profiling services for tabular uploads.
- Deterministic planner plus an AI SQL proposal step.
- `sqlglot` AST validation and a read-only PostgreSQL executor.
- Persisted result metadata, deterministic summaries and evidence-oriented response structures.
- Alembic migration chain beginning at `0001_initial_schema`.

**Relevant files**

- `backend/app/main.py`
- `backend/app/models/`
- `backend/app/services/ingestion_service.py`
- `backend/app/services/profiling_service.py`
- `backend/app/analysis/planner.py`
- `backend/app/services/sql_validation_service.py`
- `backend/app/services/sql_execution_service.py`
- `backend/app/services/analysis_response_service.py`
- `backend/app/routers/datasets.py`, `backend/app/routers/analysis.py`
- `backend/app/conversations/`
- Tests: `test_ingestion.py`, `test_profiling.py`, `test_analysis.py`, `test_analysis_planner.py`, `test_sql_validation.py`, `test_sql_execution.py`, `test_result_processing.py`, `test_visualization.py`, `test_conversations.py`

**Database changes**

- `0001_initial_schema`: `datasets`, `data_columns`, `analyses`, `conversations`, `conversation_messages`; indexes for dataset table name/status, columns, analyses, conversations and messages.
- `0002_dataset_profiles`: `dataset_profiles`.
- `0003_analysis_lifecycle_statuses`: replaces the placeholder lifecycle with generation/validation statuses.
- `0004_analysis_execution_statuses`: adds execution lifecycle (`validated -> executing -> completed/execution_failed`).
- `0005_add_driver_analysis_type`: widens `analyses.analysis_type` for driver analysis.
- `0006_add_analysis_insights`: nullable `analyses.insights` JSONB.

**Tests associated with the feature**

Current tests in the working tree include the files listed above. `test_sql_validation.py` is the largest single backend test module (45 `def test_` functions), reflecting the importance of the SQL safety boundary. The current suite is collected as 706 tests; the recorded current result is 694 passed and 12 skipped. Those counts are current evidence, not proof of the test suite's size on 2026-09-28.

**Evidence of completion**

- Migration files `0001`–`0006` exist and form a valid revision chain.
- The baseline commit contains the corresponding models, services, routers and tests.
- `PROJECT_COMPLETION_STATUS.md` records a later verified upload/analysis journey and a 694-test backend suite.
- The local Docker run on 2026-11-13 recorded CSV upload, analysis, SQL, four rows, insights and a chart.

**Current implementation status**

**Implemented and verified** for the core CSV/single-table path. XLSX/XLS ingestion and some profile details are **implemented but not verified in this audit**.

**Outstanding issues**

- The planner and model remain probabilistic; deterministic validation limits damage but does not guarantee business correctness.
- XLSX/XLS and edge-case ingestion were not reproduced in Phase 2.
- Live model quality is not benchmarked.
- The current full suite was not run in this phase.

---

### Stage 2 — 2026-09-30: investigations, dashboards, models and reports

**Feature/capability developed**

A broader analytics workspace: bounded investigations, persistent dashboards, optional multi-table data models with relationships/derived lineage, and document-style business reports built from verified analyses.

**Business reason**

*Inferred:* a single answer is not a workflow. Teams need to organize findings, revisit them, combine related datasets and turn verified results into shareable business documents.

**Technical implementation**

- Investigation records and bounded agentic steps.
- Dashboard and dashboard-item persistence, with items referencing existing analyses.
- Data-model metadata, table roles, accepted relationships and derived-dataset lineage.
- Report sections and blocks, with analysis references rather than copied result rows.
- Service-layer rules for which block types require an analysis.
- Frontend libraries and detail pages for dashboards, models and reports.

**Relevant files**

- `backend/app/models/` (dashboard, data model, report and investigation models)
- `backend/app/dashboards/`
- `backend/app/data_models/`
- `backend/app/reports/`
- `backend/app/agent/` / investigation services
- `backend/app/services/` for join-path and analysis retrieval
- Frontend routes under `frontend/src/app/dashboards/`, `models/`, `reports/`, `analyst/`
- Tests: `test_dashboards.py`, `test_data_models.py`, `test_reports.py`, `test_investigations.py`, `test_agent.py`, `test_analysis_retrieval.py`

**Database changes**

- `0007_align_unique_indexes`: consolidates duplicate unique constraints/plain indexes into the unique indexes expected by ORM metadata; no semantic uniqueness change.
- `0008_add_investigations`: `investigations`.
- `0009_dashboards`: `dashboards`, `dashboard_items`; items reference analyses with `RESTRICT`; boards belong to one dataset and cascade from it.
- `0010_data_models`: `data_models`, `data_model_tables`, `data_relationships`, `derived_dataset_lineage`; metadata only, no physical table merges.
- `0011_reports`: `reports`, `report_sections`, `report_blocks`; analysis FK is `SET NULL` so a report survives deletion of a referenced analysis and renders “Analysis unavailable.”

**Tests associated with the feature**

- Dashboard persistence/reorder/limits in `test_dashboards.py` (22 test functions).
- Relationship, join-path and derived-data behavior in `test_data_models.py` (36 test functions).
- Report building, block rules and exports in `test_reports.py` (29 test functions).
- Investigation lifecycle and bounded-agent behavior in `test_investigations.py` (21) and `test_agent.py` (13).
- Frontend component tests under `components/dashboards/`, `models/`, `reports/`, `analyst/`.

**Evidence of completion**

- Migration chain through `0011` exists.
- `scripts/phase27_release_qa_checklist.md` records an E2E journey through investigation, report and dashboard, but it is a historical checklist with a different test count.
- Current `PROJECT_COMPLETION_STATUS.md` marks these features COMPLETE with repo tests.
- Current `docs/testing/TESTING.md` lists the relevant coverage.

**Current implementation status**

**Implemented but not verified in this audit.** The code and tests exist; the current audit did not re-run the flows.

**Outstanding issues**

- Multi-table joins carry fanout/cardinality risk; the code mitigates but cannot eliminate incorrect business modeling.
- Dashboard sharing/export is not implemented.
- Reports rely on persisted analyses; deleted-analysis behavior is an explicit “unavailable” state, not a recovered result.
- PPTX/PDF rendering and share/schedule paths were not re-executed in Phase 2.

---

### Stage 3 — 2026-10-01: distribution, AI modeling, report assistance and the AI Analyst workspace

**Feature/capability developed**

Report distribution (exports, share links, schedules, deliveries), AI-assisted data-model suggestions, a suggestion-first AI Report Assistant, and the expanded AI Analyst investigation workspace with persisted steps.

**Business reason**

*Inferred:* verified analysis becomes more valuable when it can be distributed, reused and acted on. AI assistance is constrained to proposals that a user must explicitly accept, preserving the “AI proposes, backend verifies, user decides” rule.

**Technical implementation**

- Report share tokens hashed for lookup; raw capability token retained for the owner's copy-link flow.
- Export metadata and storage-relative paths; binaries live in file storage, not PostgreSQL.
- Schedule rows and delivery outcome records; external email remains optional.
- `model_suggestions` as untrusted proposals; accepted suggestions become explicit model relationships with provenance.
- `report_ai_actions`: one row per structured AI proposal, recording approval and application.
- `investigation_steps`: queryable step progress, dependencies, analysis links and pause/resume state, mirrored into JSONB state for compatibility.
- Expanded investigation lifecycle: draft, awaiting approval, paused, plus data-model or dataset source constraints.

**Relevant files**

- `backend/app/reports/distribution*`
- `backend/app/reports/` (AI summary/assistant services)
- `backend/app/data_models/` and AI modeling services
- `backend/app/agent/` and investigation workspace services
- `backend/app/routers/investigations.py`
- Frontend report distribution, AI assistant, model suggestion and analyst workspace components
- Tests: `test_report_distribution.py`, `test_report_ai_assistant.py`, `test_ai_modeling.py`, `test_investigations.py`, `test_agent.py`

**Database changes**

- `0012_report_distribution`: `report_shares`, `report_exports`, `report_schedules`, `report_deliveries`; all cascade from reports; schedule-next-run index.
- `0013_ai_model_suggestions`: `model_suggestions`; nullable `data_relationships.provenance`; widens table roles for bridge/lookup.
- `0014_report_ai_actions`: `report_ai_actions`.
- `0015_investigation_workspace`: `investigation_steps`; nullable `investigations.data_model_id` and `title`; `dataset_id` becomes nullable with a one-source check; expanded status lifecycle and indexes.

**Tests associated with the feature**

- `test_report_distribution.py` (22 functions) for share tokens, exports, schedules and deliveries.
- `test_report_ai_assistant.py` (23) for proposal/apply/audit behavior.
- `test_ai_modeling.py` (27) for suggestions, validation and acceptance.
- `test_investigations.py` (21) and `test_agent.py` (13) for bounded investigation behavior.
- Frontend tests under `app/reports/distribution.test.tsx`, `app/reports/reports.test.tsx`, `app/models/ai-modeling.test.tsx`, `app/analyst/analyst.test.tsx`, `components/reports/ai-assistant.test.tsx`, `components/analyst/analysis-states.test.tsx`.

**Evidence of completion**

- Migrations `0012`–`0015` exist in a continuous chain.
- Baseline commit includes the corresponding services and tests.
- `scripts/phase27_release_qa_checklist.md` records report share/schedule/export and AI Analyst E2E coverage, but explicitly says AI was scripted/fake there.
- Current documentation marks reports, distribution and AI Analyst as complete at repository scope.

**Current implementation status**

**Implemented but not verified in this audit.** Some subfeatures are **partially implemented** in operational terms: email delivery requires external SMTP, schedules are in-process, and no live external distribution was tested.

**Outstanding issues**

- Email/SMTP is not verified.
- Share-link and schedule behavior were not live-tested in Phase 2.
- AI report/model assistance is suggestion-first, but its live model quality is not benchmarked.
- Investigation execution is synchronous and user-initiated; no streaming.
- The scheduler/rate limiter are single-process concerns for multi-worker deployment.

---

### Stage 4 — 2026-11-10: repository recovery, identity/workspaces, CI and Phase 7B/7C

This date is the best-evidenced development date because it has Git commits. It contains three distinct pieces of work.

#### 4a. Baseline snapshot and repository recovery

**Feature/capability:** bring the whole project under one Git repository and preserve the frontend's former history elsewhere.

**Business reason:** *inferred:* a single auditable repository is a prerequisite for CI, code review, release pinning and a coherent project history.

**Technical implementation:** initialize the Git monorepo, move the frontend's former standalone `.git` to an external backup location, add repository ignore/attribute rules and commit the complete working snapshot.

**Relevant files:** the 404-file baseline, including `backend/`, `frontend/`, `scripts/`, `screenshots/`, `docker-compose.yml`, `.gitignore` and `.gitattributes`. No application behavior was intentionally changed by the snapshot itself.

**Database changes:** none; the baseline includes the then-current 16-migration schema.

**Tests associated:** all baseline backend/frontend test files were included; no test execution is evidenced by the commit itself.

**Evidence:** baseline commit `7c6227b`, 404 files, 75,819 insertions, message “First version-controlled snapshot of the whole project.” The commit records the frontend `.git` being moved to `../souly-git-backups/frontend-dot-git`.

**Current status:** **Implemented and verified** at the repository level: the baseline exists. The external frontend backup was not inspected and its integrity is **unknown**.

**Outstanding issue:** the baseline cannot substitute for feature-level history. Most code has no earlier commit.

#### 4b. Identity and workspace isolation

**Feature/capability:** users, workspaces, roles (owner/admin/editor/viewer), root-resource ownership and cross-workspace denial.

**Business reason:** *inferred and stated in `README.md`/`docs/product/PRODUCT.md`:* teams need separation before putting real business data into a shared analytics tool. The product needs multi-tenant boundaries, not only a single API key.

**Technical implementation:**

- Supabase JWT verification and a request identity context.
- Workspace membership dependencies and deny-by-default authorization.
- Root ownership on datasets and data models.
- Legacy owner/workspace bootstrap and backfill.
- Frontend middleware/session refresh, login/register/recovery pages and `/auth/callback`.
- Same-origin Next.js proxy that keeps server credentials out of the browser.

**Relevant files:**

- `backend/app/auth.py`
- `backend/app/authorization.py`
- `backend/app/services/identity_service.py`
- `backend/app/routers/auth.py`
- `backend/app/models/identity.py`
- `frontend/src/middleware.ts`
- `frontend/src/lib/auth.ts`
- `frontend/src/lib/backend-proxy.ts`
- `frontend/src/app/auth/callback/route.ts`
- `frontend/src/app/login/`, `register/`, `forgot-password/`, `reset-password/`
- Tests: `test_auth_workspaces.py`, `test_security.py`, `test_phase3_security.py`, `test_hardening.py`, `lib/auth.test.ts`, `lib/backend-proxy.test.ts`

**Database changes:** `0016_identity_workspaces`:

- Creates `users`, `workspaces`, `workspace_members`.
- Adds nullable `workspace_id` and `created_by_user_id` to `datasets` and `data_models`.
- Creates one legacy owner/workspace and backfills every existing root row.
- Verifies that no dataset or data model remains unowned.
- Keeps columns nullable for fixtures, while the application refuses unowned rows when `AUTH_REQUIRED=true`.

**Evidence of completion:**

- Migration `0016` exists; current docs record a successful migration round trip and head `0016_identity_workspaces`.
- Auth/workspace tests exist.
- The 2026-11-13 local stack ran with `AUTH_REQUIRED=false` so non-auth flows could be exercised.
- `scripts/live_workspace_isolation.py` exists for a two-user live check, but exits `2`/`BLOCKED` without real tokens.

**Current implementation status:** **Partially implemented.** Code, schema and automated tests exist; **live Supabase sign-in and two-account isolation are not verified**.

**Outstanding issues:** no live Supabase project URL/JWKS/anon key; no completed registration/confirmation/login/refresh/logout matrix; no two-account isolation run; no production identity policy review; no authenticated browser role matrix.

#### 4c. Phase 0: CI, dependency security and release plumbing

**Feature/capability:** repeatable CI, dependency vulnerability cleanup, persistent export storage and a living progress record.

**Business reason:** *recorded in the commit message:* the project needed a reproducible quality gate and a way to resume interrupted work.

**Technical implementation:**

- FastAPI upgraded `0.115.6 -> 0.162.3`; Starlette pinned `1.10.0`; pytest `9.2.0`; pytest-asyncio `1.4.1.post1`.
- GitHub Actions jobs: backend/migrations/pytest/pip-audit; frontend/vitest/tsc/lint/build/npm-audit; Compose config + production image builds; gitleaks secret scan.
- Compose persistent `exports` volume.
- `backend/.env.example` cleanup and Groq setup documentation.
- `PROJECT_COMPLETION_STATUS.md` created as a living record.

**Relevant files:** `.github/workflows/ci.yml`, `backend/requirements.txt`, `docker-compose.yml`, `backend/.env.example`, `PROJECT_COMPLETION_STATUS.md`.

**Database changes:** none.

**Tests/evidence:** commit says full suite unchanged at **595 passed, 8 skipped**, pip-audit clean, migration round trip verified. CI was **not run on GitHub** at that time because there was no remote, per the same status record.

**Current status:** **Implemented and verified locally**, but **CI has not been observed running on GitHub** in this repository evidence. **Unknown** as an external GitHub execution.

**Outstanding issues:** no GitHub remote/run evidence; CI is a configuration gate, not proof that all jobs have executed successfully.

#### 4d. Phase 7B/7C: evidence correctness, SQL transparency and conversation rename

**Feature/capability:** fix a real correctness failure in evidence verification, add follow-up questions for every analysis type, expose the executed SQL separately from the AI proposal, return user-facing validation/generation errors, and add conversation rename.

**Business reason:** *recorded in commit `397de94` and `PROJECT_COMPLETION_STATUS.md`:* single-row multi-column results produced zero verified facts, so correct insights such as “top region” were rejected. A verified analytics product cannot reject true answers because its evidence checker only understands aggregate rows. Conversation rename and grouped counting improve ordinary workspace usability/performance.

**Technical implementation:**

- Single-row columns become facts; numeric cells of small results (≤10 rows) are verified values; large results still verify against aggregates.
- Deterministic follow-up suggestions for all analysis types, limited to profile-verified columns.
- `SQLEvidence.executed_query` records validator-normalized SQL that actually ran, separate from the AI proposal.
- `rejection_reasons` on blocked queries; user-facing errors for `validation_failed` and `generation_failed`.
- UI displays why a query was blocked.
- `PATCH /conversations/{id}` with editor authorization; cross-workspace 404 and viewer 403.
- `list_conversations` uses one grouped count instead of a query per row.
- Live suite extended for filter, date range, top-N sort and executed SQL.

**Relevant files:** `backend/app/insights/evidence.py`, `insight_service.py`, `backend/app/ai/analyst.py`, `backend/app/routers/conversations.py`, `backend/app/conversations/service.py`, `frontend/src/app/conversations/[id]/page.tsx`, `frontend/src/components/evidence/evidence-panel.tsx`, `backend/tests/test_insights_evidence.py`, `test_insights_service.py`, `test_conversations.py`, `test_live_ai_smoke.py`.

**Database changes:** none.

**Evidence of completion:** commit `397de94` records backend **606 passed / 12 skipped** and frontend **167 passed**; it explicitly says the evidence bug was seen live on Groq and fixed.

**Current status:** **Implemented and verified** by the recorded commit and tests; **not re-run in Phase 2**.

**Outstanding issues:** live model behavior remains variable; the evidence rules are heuristic around small/large result sets; no current test rerun.

---

### Stage 5 — 2026-11-11 (doc-recorded): first-release preparation

**Feature/capability:** make the single-VM Compose stack deployable and safe to start: correct PostgreSQL 18 persistence, loopback-only application ports, release environment completion, auth callback review, migration round trip and fail-closed security checks.

**Business reason:** *inferred from `docs/deployment/RELEASE_CHECKLIST.md` and `PROJECT_COMPLETION_STATUS.md`:* the product needed a repeatable first-release path, not only a development setup.

**Technical implementation:**

- Compose mounts `pgdata` at `/var/lib/postgresql`, matching PostgreSQL 18's `/var/lib/postgresql/18/docker` data layout.
- Backend/frontend published only on `127.0.0.1`; Caddy is the only intended public listener.
- Compose passes `PUBLIC_BASE_URL` and `TRUST_PROXY_HEADERS`.
- Release checklist documents Supabase callbacks, secrets, TLS, backups and rollback.
- Auth callback path `/auth/callback` handles code exchange and `next` targets.
- Migration round trip: upgrade → `alembic check` → downgrade → upgrade on a temporary database, then drop.
- Fail-closed/auth isolation focused suite: 25 tests; frontend auth helpers: 2 tests.
- `scripts/live_workspace_isolation.py` added as a repeatable live two-user check, with a BLOCKED exit when tokens are absent.

**Relevant files:** `docker-compose.yml`, `README.md`, `docs/deployment/RELEASE_CHECKLIST.md`, `docs/deployment/DEPLOYMENT.md`, `backend/app/config.py`, `backend/app/routers/auth.py`, `frontend/src/lib/auth.ts`, `scripts/live_workspace_isolation.py`, `.github/workflows/ci.yml`.

**Database changes:** none; verification only, against a temporary database.

**Evidence of completion:** `PROJECT_COMPLETION_STATUS.md` records the 2026-11-11 pass and its results. The same record says the Docker daemon was unavailable during that pass, so the images were **not** built then.

**Current status:** **Partially implemented.** Configuration and local checks are recorded; public deployment and live identity remain blocked.

**Outstanding issues:** no actual deployment; no production PostgreSQL; no live Supabase; no SMTP/shared rate-limit infrastructure; Docker image execution was still pending on that date.

---

### Stage 6 — 2026-11-13 (doc-recorded): release audit, local Docker stack and security repairs

**Feature/capability:** audit the repository against actual code/test behavior, fix release-blocking defects, build and run the production images locally, verify persistence/backup/restore, and capture browser QA.

**Business reason:** *recorded in `PROJECT_COMPLETION_STATUS.md`:* prior completion labels were not treated as evidence. The project needed a concrete local production-stack run and a security review before any public release.

**Technical implementation:**

- Fixed workspace role escalation: only owners may grant/revoke owner or admin or modify existing owner/admin; last-owner guard retained.
- Hardened SQL isolation: reject non-`public` schemas, `SELECT INTO`, row-locking selects, sequence functions, `pg_sleep*`, advisory locks and data-modifying CTEs; pin executor `search_path` to `public`.
- Repaired report endpoints: fixed malformed `prepare-summary`; removed broken/unreferenced `analysis-summary` and `conclusion`; deterministic verified-evidence summary instead of async AI in a sync read.
- Redacted capability-token paths in logs; disabled raw uvicorn access logging in the production image.
- Frontend production configuration fails closed when `SOULY_BACKEND_URL` is missing; generic auth error messages; redirect path rejects backslashes/control characters.
- Added backend/frontend `.dockerignore`, root `.env.example`; CI validates Compose and builds images.
- Fixed real same-origin proxy bug found in browser QA: Next.js canonicalized the internal host, causing a legitimate mutation to be rejected; compare `Origin` to forwarded `Host` instead.
- Captured responsive screenshots at 1440, 1280, 768 and 390 widths.

*Also present in the uncommitted tree but not dated by the 2026-11-13 record: persisted-result export, anomaly detection and the quality-score UI. They are treated as undated in Stage 7.*

**Relevant files:**

- `backend/app/services/sql_validation_service.py`, `sql_execution_service.py`
- `backend/app/services/identity_service.py`, `routers/auth.py`
- `backend/app/reports/router.py`, `service.py`, `ai_summary.py`
- `backend/app/middleware.py`, `main.py`, `logging_config.py`
- `frontend/src/lib/backend-proxy.ts`, `lib/auth.ts`, `app/api/backend/[...path]/route.ts`
- `backend/tests/test_sql_validation.py`, `test_sql_execution.py`, `test_auth_workspaces.py`, `test_hardening.py`
- `frontend/src/lib/backend-proxy.test.ts`
- `docs/testing/TESTING.md`, `docs/deployment/DEPLOYMENT.md`, `docs/security/SECURITY.md`, `docs/testing/qa/`

**Database changes:** none in this stage. Schema remained at `0016_identity_workspaces`; migration verification used a temporary database and did not change the development database.

**Tests and recorded results:**

- Backend: **694 passed, 12 skipped** in 354.94s (recorded 2026-11-13 audit rerun).
- Frontend: **174 passed** across 20 files.
- TypeScript, ESLint and production build: pass.
- Targeted auth/SQL/report/hardening regressions: **101 passed**.
- OpenAPI: **88 paths**; `prepare-summary` present; broken `analysis-summary`/`conclusion` removed.
- Docker: backend image 778 MB, frontend 332 MB; all three services healthy.
- Local Compose: migrations at `0016`; health/DB health 200; proxy 200; CSV upload 201; persistence across restart/down-up; 81,436-byte dump restored into a fresh DB; live Groq analysis with SQL, four rows, insights and chart; two-turn conversation; 22,914-byte PDF.
- Browser QA: 15 rendered captures; no page-level horizontal overflow; one medium origin bug found and fixed.

**Current implementation status:** **Implemented and verified locally** for the audited repository scope. **Partially implemented** for production readiness because public deployment and live identity are blocked.

**Outstanding issues:**

- No public host/domain/TLS/managed PostgreSQL.
- No live Supabase registration/login/logout or two-account isolation.
- No live Gemini.
- No external penetration test.
- Browser QA is not exhaustive; no authenticated role matrix.
- Scheduler/rate limiter are in-process/single-worker.
- Export and anomaly flows rely on current tests/recorded checks, not a new Phase 2 run.

---

### Stage 7 — 2026-11-14 (doc-recorded) / undated working tree: documentation and remaining product additions

**Feature/capability:** consolidate product, architecture, AI, security, testing, deployment, case-study and discovery documentation; record the final evidence state; preserve all uncommitted work. The same uncommitted tree also contains persisted-result analysis export, deterministic anomaly detection and the quality-score UI; their exact dates are not recorded.

**Business reason:** *inferred:* the project needs a defensible handover and portfolio record that does not overclaim live production behavior, and the later product additions close visible gaps in day-to-day analytics use without changing the AI trust boundary.

**Technical implementation:** documentation and status updates; plus the undated working-tree additions: CSV/XLSX export of the persisted analysis result with formula-injection neutralization, statistical anomaly detection over a read-only aggregate query, and display of the documented quality score. The exact order of these additions cannot be established from Git.

**Relevant files:** `README.md`, `PROJECT_COMPLETION_STATUS.md`, `docs/*.md`, `docs/testing/qa/run-qa.mjs`, `docs/testing/qa/*.png`, `scripts/phase27_release_qa_checklist.md` (historical note added); `backend/app/services/analysis_export_service.py`, `backend/app/services/anomaly_service.py`, `backend/app/schemas/anomaly.py`, `backend/app/routers/datasets.py`, `frontend/src/components/datasets/anomaly-panel.tsx`.

**Database changes:** none.

**Tests associated:** `backend/tests/test_analysis_export.py` (7 test functions), `backend/tests/test_anomalies.py` (8), `frontend/src/components/datasets/anomaly-panel.test.tsx`; documentation references the 694/174 results and targeted checks.

**Evidence of completion:** docs and the additional implementation/tests exist in the working tree; `PROJECT_COMPLETION_STATUS.md` last updated 2026-11-14. All docs remain untracked; the exact addition dates are **unknown**.

**Current status:** **Implemented but not verified** in this audit for the export/anomaly/quality additions and documentation accuracy. Several stale claims remain (see contradictions).

**Outstanding issues:** docs are untracked; index and cross-document consistency need a later documentation phase; no commit or publication; export/anomaly flows were not re-run in Phase 2.

---

## 4. Capability histories

This section answers the specific inspection areas in the Phase 2 request. It complements, rather than repeats, the stage narratives.

### 4.1 Backend feature history

| Capability | Earliest schema evidence | Main implementation | Current status |
|---|---|---|---|
| Dataset ingestion/metadata | `0001` (2026-09-28) | `ingestion_service.py`, `dataset_service.py`, dataset router | Implemented and verified for CSV; XLSX/XLS unverified in this phase |
| Profiling/preview/quality | `0002`, current quality fields | `profiling_service.py`, profile/preview routes | Implemented but not verified in this phase; heuristic quality score documented |
| Analysis lifecycle | `0003`/`0004` | analysis models/services, response service | Implemented and verified in recorded runs |
| Driver analysis | `0005` | planner/analysis types | Implemented but not verified in this phase |
| Insights/evidence | `0006` | `insights/`, evidence services | Implemented and verified in recorded Phase 7B evidence fix |
| Conversations | `0001` | conversation service/router, follow-ups, rename | Implemented; rename verified in commit tests; live not re-run |
| Investigations | `0008`, `0015` | agent/investigation services | Implemented but not verified in this phase |
| Dashboards | `0009` | dashboard services/UI | Implemented but not verified in this phase |
| Data models/joins | `0010`, `0013` | model/relationship/join services | Implemented but not verified in this phase |
| Reports | `0011`, `0012`, `0014` | report services, distribution, AI actions | Implemented but not verified in this phase |
| Identity/workspaces | `0016` | auth/authorization/identity services | Partially implemented; live Supabase blocked |
| Export/anomaly | No schema change | `analysis_export_service.py`, `anomaly_service.py` | Implemented but not verified in this phase |

### 4.2 Frontend feature history

The frontend began as a Next.js application and is now a 21-page workspace plus auth callback and backend proxy. The historical sequence is only partly visible:

- **Baseline commit:** a complete Next.js app already existed, including the navigation shell, datasets, analysis, conversations, dashboards, models, reports, investigations, auth and design-system components.
- **Commit `397de94`:** added the evidence/blocked-query UI, conversation rename and API/type updates; commit records frontend **167 passed**.
- **Post-commit working tree:** added anomaly panel, analysis export controls, dataset rename UI, quality/anomaly displays, auth/proxy hardening, dataset/analysis page updates and additional tests.
- **Documentation:** README labels design system as Phase 5 and advanced surfaces as Phases 20–25, but these labels are product-phase labels, not reliable chronology.

**Current frontend status:** **Implemented but not verified in this audit.** Recorded result: 174 tests across 20 files; browser QA at four widths; no exhaustive authenticated/detail-state coverage.

**Outstanding:** no live authenticated browser journey, no two-account UI isolation test, no cross-browser/screen-reader audit, no report/model detail variants at every width.

### 4.3 API development

- Current OpenAPI surface: **88 path entries**, measured in Phase 1 from `app.openapi()`.
- The baseline already exposed the core dataset/analysis/conversation/dashboard/model/report/investigation APIs.
- Commit `397de94` added `PATCH /conversations/{id}` and changed conversation listing to a grouped count.
- The release audit added:
  - `PATCH /datasets/{id}` — display-name rename; physical table unchanged.
  - `POST /datasets/{id}/anomalies` — deterministic statistical detection.
  - `GET /analysis/{id}/export?format=csv|xlsx` — export persisted result without SQL re-execution.
  - Repaired `prepare-summary`; removed broken `analysis-summary` and `conclusion`.
- **Not proven:** the exact historical path count at each earlier stage. No per-stage OpenAPI snapshots exist.

### 4.4 Authentication and workspace history

**Verified facts:**

- Migration `0016` (declared 2026-11-10) created users/workspaces/membership and backfilled root ownership.
- `auth.py`, `authorization.py`, identity services, frontend middleware, login/register/recovery pages and `/auth/callback` exist in the baseline/tree.
- Automated auth/workspace and security tests exist.
- Release audit fixed a real privilege-escalation path in member-role updates.
- The local Docker stack explicitly ran with `AUTH_REQUIRED=false`; this is not an auth verification.

**Current status:** **Partially implemented.** The code path is substantial; live Supabase is **blocked/not verified**.

**Why it matters:** without live identity, the product cannot be called multi-tenant-ready even if unit/integration authorization tests pass.

### 4.5 AI pipeline history

**Pipeline:**

```text
planner (deterministic intent/analysis type)
  -> provider (OpenAI-compatible default; Gemini alternative)
  -> proposed SQL + narrative
  -> AST validation
  -> read-only execution
  -> deterministic result processing
  -> evidence checking
  -> persisted insight/response
```

**Historical evidence:**

- Baseline includes provider abstraction, planner, analyst, insight/evidence services and scripted-provider tests.
- Phase 7A.1 (recorded in the Phase 0 status): live Groq smoke tests passed for KPI/region/monthly values and injection blocking.
- Phase 7A.2: `AI_MAX_RETRIES`, persistent 429 mapping, client closure; 17 mocked tests plus live re-run.
- Commit `397de94` (2026-11-10): fixed zero-fact evidence on single-row results, added follow-ups/SQL transparency/rejection reasons.
- Later AI features: model suggestions, report assistant, bounded AI Analyst; all proposal-first.
- Recorded local Docker run (2026-11-13): live Groq analysis with SQL, four rows, insights and chart.
- Gemini: implemented and mocked-tested; **live blocked** by missing key.

**Current status:** **Implemented and verified** for the configured Groq path by prior recorded evidence; **implemented but not verified** for Gemini; **not re-run in Phase 2**.

**Outstanding:** live model quality/benchmarking, provider rate limits, no streaming, no controlled repair, prompt/evaluation drift.

### 4.6 SQL validation and execution history

**Design:** AI output is untrusted. The backend resolves table scope server-side, parses SQL, allows one read-only statement, validates table/column references and rejects dangerous constructs; execution repeats validation, uses a read-only transaction, timeout, row cap and byte cap.

**Historical evidence:**

- Baseline includes the validator and executor plus extensive tests.
- Commit `397de94` exposed the normalized executed SQL and rejection reasons without treating the AI proposal as the executed query.
- Release audit added rejects for non-public schemas, `SELECT INTO`, row locks, sequence functions, `pg_sleep*`, advisory locks and data-modifying CTEs; pinned `search_path` to `public`.
- Current test files: `test_sql_validation.py` (45 functions), `test_sql_execution.py` (13), `test_security.py` (9), `test_phase3_security.py` (18), plus hardening tests.

**Current status:** **Implemented and verified** by recorded tests and local execution; **not re-run in Phase 2**. External adversarial/pentest validation is absent.

### 4.7 Security improvement history

| Improvement | Evidence | Status |
|---|---|---|
| Dependency/security upgrade (FastAPI/Starlette) | Phase 0 commit; pip-audit recorded clean | Implemented; not re-run |
| CI secret scan (gitleaks) | `.github/workflows/ci.yml` | Configured; GitHub execution unknown |
| JWT/workspace authorization | auth/authorization code + tests | Implemented; live identity blocked |
| SQL AST/read-only/limits | validator/executor + tests | Implemented; recorded verified |
| Role-escalation fix | release audit diff/tests | Implemented and recorded verified |
| Log token redaction | `middleware.py`, `main.py` | Implemented; tests recorded |
| Production fail-closed proxy/auth | frontend diff, tests | Implemented; tests recorded |
| Formula-injection defense | export service/tests | Implemented; tests recorded |
| Same-origin proxy fix | browser QA + regression test | Implemented and recorded verified |
| Upload validation/size limits | ingestion/security tests | Implemented; not re-run |

**Current status:** **Implemented and verified in repository scope** according to recorded evidence; **not externally penetration-tested** and **not verified on a public deployment**.

### 4.8 Testing infrastructure history

**Test architecture:**

- Real PostgreSQL test database, created/reset by fixtures.
- Hermetic default AI via scripted providers; live AI tests opt-in with `SOULY_LIVE_AI=1`.
- Backend unit/service/API/integration/E2E tests.
- Frontend Vitest/component tests.
- Deterministic 50-case evaluation suite (`test_evaluation_suite.py`).
- Browser QA script and screenshots; not CI-portable because `docs/testing/qa/run-qa.mjs` uses a hard-coded CDP browser endpoint.

**Recorded count progression:**

| Evidence point | Backend | Frontend |
|---|---|---|
| Historical Phase 27 checklist | 519 passed | 129 passed |
| Phase 0 commit | 595 passed, 8 skipped | 164 passed (18 files) |
| Phase 7B/7C commit | 606 passed, 12 skipped | 167 passed |
| Current recorded audit (2026-11-13) | 694 passed, 12 skipped | 174 passed (20 files) |
| Current collection (Phase 1) | 706 collected | 165 static `it/test` occurrences |

**Interpretation:** the progression is consistent with tests being added alongside features, but the counts are not a complete history: the migration/feature work before baseline has no commit-level test evidence. The 706 collected vs 694 passed difference is the 12 opt-in live-AI tests.

**Current status:** **Implemented and verified by recorded runs**; **not executed in Phase 1 or Phase 2**.

### 4.9 Docker and deployment history

| Step | Evidence | Status |
|---|---|---|
| Initial Compose/Dockerfiles | baseline commit | Present |
| Persistent export volume | Phase 0 commit | Present |
| PostgreSQL 18 volume path fix | release prep doc | Present |
| Loopback-only backend/frontend ports | release prep doc/Compose | Present |
| Frontend healthcheck | current Compose | Present |
| CI Compose validation + image build | Phase 0/later CI | Configured; GitHub run unknown |
| Local image build/run | 2026-11-13 doc record | Recorded verified locally |
| Migration/health/persistence/backup | 2026-11-13 doc record | Recorded verified locally |
| Public host/TLS/domain | none | Blocked/not implemented |

**Current status:** **Partially implemented.** Local production-style stack is verified by recorded evidence; public deployment is **not done**.

---

## 5. Major development milestones

| # | Milestone | When | Evidence strength |
|---|---|---|---|
| 1 | Core schema and single-table analytics loop | 2026-09-28 (declared) | High for schema order; medium for date |
| 2 | Investigations, dashboards, multi-table models, reports | 2026-09-30 (declared) | High for schema order; medium for date |
| 3 | Report distribution, AI suggestions, report assistant, analyst workspace | 2026-10-01 (declared) | High for schema order; medium for date |
| 4 | First Git baseline and repository recovery | 2026-11-10 22:34 +05:30 | High |
| 5 | CI, dependency security, export persistence | 2026-11-10 22:47 +05:30 | High |
| 6 | Evidence fix, follow-ups, SQL transparency, conversation rename | 2026-11-10 23:09 +05:30 | High |
| 7 | Identity/workspace migration and code | 2026-11-10 (declared) | High for schema; date declared |
| 8 | Release preparation and fail-closed checks | 2026-11-11 (doc-recorded) | Medium |
| 9 | Security audit, local images/stack, export/anomaly, QA | 2026-11-13 (doc-recorded) | Medium |
| 10 | Documentation/evidence consolidation | 2026-11-14 (doc-recorded) | Medium/low |

**Do not read the phase numbers as a calendar.** “Phase 4” identity work is declared on the same date as the baseline commit whose message names “Phases 1-7A.2,” and dashboard/report work is labelled Phases 19–25 in README while appearing in 2026-09-30/10-01 migrations. Phase labels are product/workstream labels, not a reliable sequence.

---

## 6. What Souly currently does

Based on the current code and recorded evidence:

1. An authenticated user (in the intended production mode) can upload CSV/XLSX/XLS tabular data.
2. Souly stores dataset metadata/columns, profiles the data, detects basic quality issues and previews rows.
3. A user asks a natural-language question. A deterministic planner plus AI provider proposes an analysis/SQL.
4. The backend validates the SQL with `sqlglot`, restricts it to the selected dataset/model scope and executes it read-only with timeout and size limits.
5. Results are persisted with columns/rows and visualized; insights are checked against the executed result rather than accepted from the model.
6. The user can hold a bounded conversation, rename it, and use persisted analyses in dashboards, data models, reports, exports and investigations.
7. Reports can be built from verified analyses, exported to PDF (recorded) or PPTX (implemented, not re-verified), shared through capability links, scheduled, and optionally delivered by email if configured.
8. AI assistance for data modeling and report editing is suggestion-first and requires explicit user application.
9. The AI Analyst can plan/run a bounded investigation with persisted steps and findings.
10. The system supports workspace roles (owner/admin/editor/viewer) and cross-workspace denial in code.
11. The current tree adds persisted-result CSV/XLSX analysis export, a documented quality score and deterministic anomaly detection.
12. The app can be built and run locally with Docker Compose; the recorded local stack passed health, upload, analysis, conversation, PDF export, persistence and backup/restore checks.

**Not currently proven:** live Supabase sign-in, two-account isolation, live Gemini, public deployment, production PostgreSQL, exhaustive browser/role coverage.

---

## 7. What remains incomplete

### Release-blocking / external

1. **Live Supabase verification:** registration, email confirmation, login, refresh, logout, workspace switching and cross-account isolation. No project URL/JWKS/anon key is recorded in the repository evidence.
2. **Public deployment:** no host, domain, DNS, TLS, managed PostgreSQL or hosting credentials.
3. **Production database verification:** local PostgreSQL 18 only; no managed instance, production backup policy or SSL/pooling check.
4. **Live Gemini:** implemented and mocked-tested, but no key and no live call.
5. **Email/SMTP:** report delivery exists in code but no external mail service is verified.
6. **GitHub CI execution:** workflow is configured, but no remote/GitHub run is evidenced in this clone.

### Product/engineering limitations

- Token streaming: **planned but not implemented** (deferred to v1.1).
- Controlled data repair: **planned but not implemented** (deferred to v1.1).
- Quality score is a documented heuristic, not a correctness/compliance guarantee.
- Anomaly detection is statistical deviation, not cause or confirmed business problem.
- In-process rate limiting/scheduler are not suitable for multi-worker production without shared infrastructure.
- No external penetration test.
- Browser QA is partial: not all 21 pages, authenticated roles, loading/error states, Firefox/Safari or screen readers.
- No live model-quality benchmark; evaluation suite tests invariants, not model accuracy.
- Most work is uncommitted; docs are entirely untracked.
- There is no committed feature-level history before 2026-11-10.

---

## 8. Documentation contradictions and stale claims

These are current or historical inconsistencies found while reconstructing the history. Phase 2 did not change application behavior or resolve documentation beyond this history document.

> **Phase 5/6 resolution note (2026-11-22):** the two current stale statements below were corrected. `docs/testing/TESTING.md` now records the Docker-unavailable sentence as applying only to the 2026-11-11 pass, and `backend/README.md` no longer labels implemented analysis/conversation/SQL-execution paths as “Planned.” Items 4–5 remain historical/precision caveats, not current capability claims. See [RELEASE_READINESS_REPORT.md](../product/reports/RELEASE_READINESS_REPORT.md).

| # | Contradiction / stale claim | Evidence | Assessment |
|---|---|---|---|
| 1 | `docs/testing/TESTING.md` ends its release-prep paragraph with “Docker image builds could not be run because the local Docker daemon was unavailable,” while `docs/deployment/DEPLOYMENT.md` and `PROJECT_COMPLETION_STATUS.md` describe a built/run local stack. | `docs/testing/TESTING.md`; `docs/deployment/DEPLOYMENT.md`; `PROJECT_COMPLETION_STATUS.md` 2026-11-13 record | **Stale sentence.** The local Docker stack was later built and run. The Docker-unavailable statement applies only to the earlier 2026-11-11 pass. |
| 2 | `backend/README.md` labels `GET /analysis/{id}`, `POST /conversations`, `GET /conversations/{id}`, `POST /conversations/{id}/messages` and “actual SQL execution” as “Planned.” | `backend/README.md` lines 163–164; routers/tests | **Stale/directly false.** These endpoints and SQL execution are implemented in the current code. |
| 3 | `scripts/phase27_release_qa_checklist.md` declares “READY FOR v1.0.0” and says the product is feature-complete; current status blocks live auth/deployment and lists post-Phase-27 fixes. | `scripts/phase27_release_qa_checklist.md`; `PROJECT_COMPLETION_STATUS.md` | **Historical, superseded.** The checklist itself now says it is historical; the status record says it predates Phase 4 and used scripted AI. “Ready” was a repository-scope claim, not a production-readiness claim. |
| 4 | The committed `PROJECT_COMPLETION_STATUS.md` at Phase 0 says Phase 7B/7C are `NOT STARTED` and reports 595/8, while the next commit implements 7B/7C and reports 606/12. | `git show d761239:PROJECT_COMPLETION_STATUS.md`; commit `397de94` | **Historical snapshot staleness.** The status file was not updated in the 7B/7C commit; the current modified file supersedes it. Do not cite the old snapshot as current. |
| 5 | README/docs describe an implemented authentication/workspace system, while deployment docs explicitly say the verified local stack ran with `AUTH_REQUIRED=false`. | `README.md`; `docs/deployment/DEPLOYMENT.md`; `PROJECT_COMPLETION_STATUS.md` | **Not a contradiction if read precisely.** Code and schema exist; live Supabase acceptance does not. “Implemented” must not be read as “live-verified.” |
| 6 | `docs/project-status/PROJECT_DISCOVERY.md` records some features as “Implemented and verified” from prior evidence while Phase 1 did not execute the suites. | `docs/project-status/PROJECT_DISCOVERY.md` evidence labels | **Qualified claim.** “Previously verified” means recorded evidence, not a Phase 1/2 rerun. The discovery document states this. |

### Historical vs current

The committed Phase 0 status file is a snapshot, not a current contradiction. The current uncommitted `PROJECT_COMPLETION_STATUS.md` contains later evidence and explicitly marks external blockers. For release decisions, use the current status plus a fresh execution in Phase 6, not the old committed snapshot.

---

## 9. Reconstruction limits

1. **No pre-baseline commit history.** Only three commits exist; most feature work has no commit-level author/date evidence.
2. **Migration dates are declarations.** The revision order is strong evidence of dependency order; the `Create Date` comments are not independent timestamps.
3. **Phase labels are not chronology.** The same product uses Phase 4, 5, 7A–7E, 19–25 and 27 labels across different workstreams and dates.
4. **Uncommitted work is undated.** Release-prep/audit dates are doc-recorded. The exact order of export, anomaly, proxy-fix, documentation and QA work cannot be proven from Git.
5. **Tests named in a stage are current tests.** Their existence now does not prove they were written on the migration date. Counts in commit messages are stronger evidence for the dates they name.
6. **No remote history was inspected.** The repository has no evidenced remote; the commit message refers to an external frontend `.git` backup outside this workspace, which was not opened.
7. **No runtime evidence was produced in Phase 2.** All runtime claims are “recorded,” not re-verified.

---

## 10. Phase 2 conclusion

Souly's development history is best understood as **pre-version-control product construction followed by a short, intense repository-recovery/release-hardening period**:

- **2026-09-28:** core schema, ingestion, profiling, analysis, SQL safety, conversations.
- **2026-09-30:** investigations, dashboards, data models and reports.
- **2026-10-01:** report distribution, AI modeling suggestions, report AI actions and investigation workspace.
- **2026-11-10:** Git baseline, CI/dependency security, evidence/transcript fixes, identity/workspace migration.
- **2026-11-11 to 2026-11-14 (doc-recorded):** release preparation, security repairs, local Docker verification, exports, anomalies, browser QA and documentation.

The strongest engineering theme is consistent across the history: **AI output is untrusted; validation/execution/evidence are separate; the user decides.** The strongest release gap is equally consistent: **live identity and public deployment have never been verified.**

**Phase 2 did not run the application, tests, migrations or database operations, and did not modify application code or environment files. Phase 3 has not started.**
