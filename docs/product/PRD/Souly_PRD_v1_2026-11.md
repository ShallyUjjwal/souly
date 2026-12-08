# Souly AI — Product Requirements Document (PRD)

**Document owner:** Product Management  
**Version:** 1.0  
**Date:** 2026-11-22  
**Status:** Current product definition plus proposed future work  
**Companion documents:** [BRD.md](../BRD.md), [TDD.md](../../testing/TDD.md), [DEVELOPMENT_HISTORY.md](../../project-status/DEVELOPMENT_HISTORY.md), [RELEASE_READINESS_REPORT.md](../reports/RELEASE_READINESS_REPORT.md)

> **Truth rule:** a feature is described as implemented only when the code and relevant tests/checks exist. “Verified” means it was exercised in this audit or has explicit recorded evidence. Planned/proposed work is never presented as shipped.

---

## 1. Product overview

Souly is an AI-assisted analytics workspace for tabular business data.

A user uploads a CSV or Excel file, asks a question in plain language, and receives a result produced by SQL that the backend independently validates and executes read-only. The user can inspect the query, exact result, chart and evidence, then persist, export or reuse the analysis.

The product is designed around one trust boundary:

```text
AI proposes -> backend validates and executes -> database supplies numbers -> user decides
```

Souly is not:

- a general-purpose chatbot;
- an autonomous agent allowed to modify source data;
- a replacement for a data warehouse or enterprise BI governance;
- a guarantee that an analysis is business-correct merely because it is syntactically safe.

---

## 2. Product vision

Make a trustworthy AI analyst available wherever business data lives in spreadsheets: ask a question, see the verified result, inspect the evidence, and turn it into a durable report without losing the chain of custody.

---

## 3. Product mission

Reduce the distance between a business question and a defensible answer while keeping the model outside the trust boundary for data access and reported numbers.

---

## 4. Product positioning

| Positioning axis | Souly position |
|---|---|
| Compared with manual SQL/BI | Faster first pass; guided question flow; built-in evidence and AI assistance |
| Compared with a generic AI chatbot | SQL is validated and executed read-only; numbers come from the database; results persist |
| Compared with a full BI platform | Lightweight, file-first workspace; narrower governance and scale ambitions |
| Compared with autonomous data agents | No automatic source-data mutation; explicit user approval for AI suggestions |
| Core differentiator | Verification chain: planner → proposed SQL → AST validation → read-only execution → evidence-checked presentation |

---

## 5. Problem statement

A business user with a spreadsheet often cannot turn a question into a trustworthy answer quickly. Writing SQL requires specialist knowledge; a chatbot may invent tables, numbers or causes; and ad-hoc answers are difficult to review, reuse or distribute.

Souly must make the first answer fast **and** make its provenance inspectable.

---

## 6. Product goals

| ID | Goal | Product outcome |
|---|---|---|
| PG-01 | Make file onboarding simple | A supported file becomes a queryable dataset with profile/preview |
| PG-02 | Produce verified answers | Completed analyses use validated, executed SQL |
| PG-03 | Make trust visible | SQL, result, chart and evidence are available in the UI |
| PG-04 | Preserve work | Analyses can be reopened, exported and reused |
| PG-05 | Support team workflows | Workspace roles and access controls exist server-side |
| PG-06 | Degrade gracefully | Missing AI/identity/email produces explicit states |
| PG-07 | Keep the product operable | Local run, migrations, health and release docs are reproducible |

---

## 7. Non-goals

- Do not let the AI execute arbitrary SQL or modify source data.
- Do not promise causal conclusions from correlations or anomalies.
- Do not claim that a heuristic quality score guarantees correctness.
- Do not build real-time streaming, autonomous scheduling or automatic repair in the current release.
- Do not claim public production readiness without live identity, hosting and deployment verification.
- Do not build enterprise SSO, SCIM or industry compliance certification in this scope.
- Do not manufacture adoption, revenue, market or performance claims.

---

## 8. Target users

- **Founders/operators** with spreadsheet data and limited SQL time.
- **Business analysts** needing a faster first pass and inspectable SQL.
- **Small data teams** needing workspace separation, reviewable AI and repeatable reporting.
- **Consultants/fractional analysts** preparing client-ready outputs.

---

## 9. Personas

### Maya — founder/operator

- **Needs:** quick answer, low setup, exportable result.
- **Fears:** trusting a fabricated number.
- **Success:** asks “revenue by region?”, sees SQL and six rows, exports a report.

### Arjun — business analyst

- **Needs:** evidence, roles, reports, repeatability.
- **Fears:** rebuilding charts and narratives; accidental cross-team exposure.
- **Success:** reuses verified analyses in a report, exports PDF/PPTX, shares safely.

### Priya — data team lead

- **Needs:** SQL safety, workspace isolation, auditability, controlled deployment.
- **Fears:** opaque AI writes, unverified joins, production identity gaps.
- **Success:** can explain the validation path and see the release blockers explicitly.

---

## 10. User pain points

1. “I know the question, but I don’t know SQL.”
2. “The chatbot gave me a number; I don’t know if it is real.”
3. “The answer is trapped in a chat and cannot become a report.”
4. “Our team data must not be visible to another account.”
5. “I need to know whether an unusual value is a data problem or a real change.”
6. “The AI is unavailable or misconfigured; I need a clear next step.”
7. “I need a repeatable local setup, not a one-off demo.”

---

## 11. User journeys

### J-01 — First verified answer

1. Open Datasets → upload CSV.
2. See detected schema, rows and profile.
3. Ask a business question.
4. Receive a completed analysis with SQL, result, chart and evidence.
5. Inspect the query and result.
6. Export or add to a report.

### J-02 — Follow-up

1. Create a conversation on a dataset.
2. Ask a question; receive a verified analysis.
3. Ask “what about by month?”.
4. Receive a new verified analysis; prior messages remain visible.
5. Rename or delete the conversation when done.

### J-03 — Report assembly

1. Open a completed analysis.
2. Add it to a new report.
3. Review the report block and source analysis.
4. Export PDF/PPTX.
5. Optionally share or schedule when configured.

### J-04 — Quality/anomaly review

1. Open dataset profile/quality.
2. Select numeric metric and date column.
3. Choose granularity/method.
4. Review baseline, anomalous period and limitations.
5. Do not treat the anomaly as a proven cause.

### J-05 — Workspace isolation

1. User signs in to workspace A.
2. Attempts a resource id from workspace B.
3. Receives denial/not-found without data leakage.
4. Viewer cannot mutate; editor can; admin/owner manage members.

### J-06 — Missing dependency

1. Open an AI action with no provider key.
2. See an explicit AI-unavailable state.
3. Continue using upload, profile, history, exports and reports that do not need AI.

---

## 12. User flows

```text
Upload -> Validate -> Parse -> Create physical table -> Profile -> Dataset ready
Question -> Plan -> Propose SQL -> Validate -> Execute -> Persist -> Present
Completed analysis -> Dashboard / Report / Export
Report -> PDF/PPTX -> Authorized download / Share link
```

Detailed flow diagrams are in [`diagrams/`](../../architecture/diagrams/) and the TDD.

---

## 13. Functional requirements

Statuses here use the feature-category keys in §16.

| ID | Requirement | Category |
|---|---|---|
| FR-01 | Accept CSV/XLSX/XLS files with extension, content, magic-byte and size validation | A (CSV/XLSX); B (XLS) |
| FR-02 | Create dataset metadata, system-named table, columns and profile | A |
| FR-03 | Show preview, column types, nulls, uniqueness, samples and quality observations | A |
| FR-04 | Rename display name without renaming the physical table | A |
| FR-05 | Delete a dataset and its owned data safely | A |
| FR-06 | Convert a natural-language question into a supported analysis shape or clarification | A |
| FR-07 | Generate structured SQL through the configured provider | A (scripted provider); B (live Groq/Gemini) |
| FR-08 | Validate one read-only statement against the selected scope | A |
| FR-09 | Execute with read-only transaction, timeout, row cap and byte cap | A |
| FR-10 | Persist result, SQL, evidence, summary, visualization and insights | A |
| FR-11 | Show exact result values, chart and evidence in the UI | A |
| FR-12 | Support bounded follow-up conversation turns | A |
| FR-13 | Add verified analyses to dashboards | B |
| FR-14 | Build multi-table models with accepted relationships and joins | B |
| FR-15 | Build reports from verified analyses and reorder blocks/sections | A |
| FR-16 | Export reports as PDF and PPTX | A |
| FR-17 | Share a sanitized report through a capability link | B |
| FR-18 | Schedule report delivery / email | B (requires SMTP) |
| FR-19 | Use AI suggestions for modeling/report editing with explicit apply | B |
| FR-20 | Run bounded AI Analyst investigations | B |
| FR-21 | Enforce workspace membership and roles | C (code/tests; live blocked) |
| FR-22 | Export persisted analysis result as CSV/XLSX | A |
| FR-23 | Show documented heuristic quality score | B |
| FR-24 | Detect statistical anomalies in numeric time series | A |
| FR-25 | Show explicit unavailable state when AI/email/identity is missing | A |
| FR-26 | Stream token-by-token responses | D |
| FR-27 | Propose and apply controlled data repair | D |

---

## 14. Non-functional requirements

| ID | Requirement | Acceptance intent |
|---|---|---|
| NFR-01 | Security | No generated SQL executes without AST validation; source data read-only; secrets server-side |
| NFR-02 | Workspace isolation | Foreign ids do not reveal data; roles enforced server-side |
| NFR-03 | Reliability | Controlled errors, health checks, graceful degradation |
| NFR-04 | Performance | Bounded query runtime, rows and bytes; UI loads local datasets efficiently |
| NFR-05 | Privacy | Bounded/redacted samples to AI; no credentials in prompts/logs/browser |
| NFR-06 | Auditability | Persist SQL/result/evidence pointers; AI actions recorded where implemented |
| NFR-07 | Usability | Clear empty, loading, error and unavailable states |
| NFR-08 | Accessibility/responsiveness | Keyboard-operable controls; usable desktop/tablet/mobile layouts |
| NFR-09 | Maintainability | Typed contracts, migrations, tests, documented architecture |
| NFR-10 | Operability | Config validation, health endpoints, backup/restore guidance, CI gates |
| NFR-11 | Compatibility | Node 22/Next 15; Python 3.12 image; PostgreSQL 18 |
| NFR-12 | Testability | Real PostgreSQL for DB behavior; scripted AI by default; live tests opt-in |

---

## 15. Feature specifications

### F-01 — Tabular ingestion and profiling

| Field | Specification |
|---|---|
| Feature ID | F-01 |
| Name | Tabular ingestion and profiling |
| Description | Validate and ingest CSV/XLSX/XLS files, create a physical table and dataset metadata, and profile columns. |
| User problem | Users need a fast path from a spreadsheet to a queryable dataset without engineering help. |
| User story | As a business user, I want to upload a supported file and see its schema and quality so that I can ask a question with confidence. |
| Expected behaviour | Validate extension/magic/size; reject empty/binary/invalid; parse; normalize identifiers; create system table; persist columns/profile; show preview. Failure rolls back. |
| Inputs | Multipart file, filename, size, optional title/name (rename later). |
| Outputs | Dataset id, table name, row/column counts, detected columns, status, profile/preview endpoints. |
| Business rules | Physical table name is system-generated; user/AI input never becomes an identifier; source rows are not modified. |
| Error scenarios | `UNSUPPORTED_FILE_TYPE`, `EMPTY_FILE`, too large, parse error, invalid magic bytes. |
| Acceptance criteria | CSV and XLSX uploads return 201 locally; invalid/empty return 422 with controlled envelopes; preview returns rows; profile returns columns. |
| Current status | **A. Implemented and verified** for CSV/XLSX; XLS parser exists but was not live-exercised. |
| API | `POST /datasets/upload`, `GET /datasets`, `GET /datasets/{id}`, `GET /datasets/{id}/profile`, `GET /datasets/{id}/preview` |
| Tables | `datasets`, `data_columns`, `dataset_profiles` |

### F-02 — Display-name rename and deletion

| Field | Specification |
|---|---|
| Feature ID | F-02 |
| Name | Dataset rename/delete |
| Description | Rename only the display name; delete a dataset with its owned metadata and physical table. |
| User problem | File names are often unclear; users need safe housekeeping. |
| User story | As an editor, I want to rename or delete a dataset without breaking analyses or stored references. |
| Expected behaviour | `PATCH` trims/validates name; physical table remains unchanged. Delete requires editor access and is idempotent-ish through controlled not-found. |
| Inputs | UUID, `{name}`. |
| Outputs | Updated dataset detail or 204. |
| Business rules | Display name max 255; blank rejected; physical table immutable; deletion cascades dependent data by schema. |
| Error scenarios | Blank name 422, not found 404, viewer 403. |
| Acceptance criteria | Rename returns updated name (local 200); delete behavior covered by tests; no physical rename. |
| Current status | **A. Implemented and verified** for rename; delete covered by automated tests. |
| API | `PATCH /datasets/{id}`, `DELETE /datasets/{id}` |
| Tables | `datasets`, dependent metadata |

### F-03 — Verified natural-language analysis

| Field | Specification |
|---|---|
| Feature ID | F-03 |
| Name | Verified analysis |
| Description | Plan a question, obtain proposed SQL from a provider, validate/execute it read-only, and persist the result. |
| User problem | Users need answers without writing SQL and without trusting model-generated numbers. |
| User story | As a business user, I want to ask a question and see the SQL, result, chart and evidence so that I can decide whether the answer is trustworthy. |
| Expected behaviour | Planner chooses analysis type; provider proposes SQL; validator accepts/rejects; executor runs; result persisted; UI renders exact values. Clarification stops before SQL. |
| Inputs | `dataset_id`, `question` (≤500 chars). |
| Outputs | Analysis id, status, plan, SQL evidence, result columns/rows, summary, visualization, insights, metadata. |
| Business rules | One read-only statement; expected table only; no dangerous functions/locks; result caps; numbers from DB; model may not name physical table. |
| Error scenarios | `AI_NOT_CONFIGURED`, `generation_failed`, `validation_failed`, `execution_failed`, clarification, invalid dataset. |
| Acceptance criteria | A supported question returns 201/completed with SQL and rows; direct tests reject DELETE/multiple statements/`pg_sleep`; full backend suite passes. |
| Current status | **A. Implemented and verified** with an OpenAI-compatible scripted provider; live Groq/Gemini not re-verified. |
| API | `POST /analysis/query`, `GET /analysis/{id}`, `GET /analyses` |
| Tables | `datasets`, `analyses`, `data_columns`, `dataset_profiles` |

### F-04 — Evidence and insights

| Field | Specification |
|---|---|
| Feature ID | F-04 |
| Name | Evidence-backed presentation |
| Description | Derive deterministic summary, chart recommendation and claims that are checked against the executed result. |
| User problem | A fluent narrative can contain unsupported numbers or causal claims. |
| User story | As a reviewer, I want to see which claims are supported by the result and which are only suggestions. |
| Expected behaviour | Summary/chart derive from result; insight numeric claims checked against facts; unsupported claims rejected; possible drivers labeled associations; limitations shown. |
| Inputs | Executed result, question, analysis type. |
| Outputs | Summary, visualization, insights, evidence flags, warnings/limitations. |
| Business rules | Model cannot create a fact without a result anchor; no causal claim from correlation; chart choice deterministic. |
| Error scenarios | Insight generation failure does not fail a completed execution; no narrative is shown. |
| Acceptance criteria | Analysis response includes SQL/result/chart/evidence; frontend renders evidence; tests cover claim rejection. |
| Current status | **A. Implemented and verified** at pipeline/evidence level; live model quality not benchmarked. |
| API | Analysis response; evidence panel |
| Tables | `analyses` (`result_metadata`, `insights`) |

### F-05 — Conversations and follow-ups

| Field | Specification |
|---|---|
| Feature ID | F-05 |
| Name | Conversations |
| Description | Persist user/assistant turns, create a new verified analysis per analytical answer, and support rename/delete. |
| User problem | Analysis is iterative; users need context without losing the evidence trail. |
| User story | As a user, I want to ask a follow-up in context and still receive a newly verified answer. |
| Expected behaviour | Create conversation for dataset; each user message triggers a bounded pipeline; assistant reply links to analysis; history persists; rename/delete work. |
| Inputs | Dataset id/title; message content ≤500. |
| Outputs | Conversation detail/list; message pair; analysis brief. |
| Business rules | Conversation provides context only, never evidence; every assistant analytical claim links to a new analysis; history bounded. |
| Error scenarios | Invalid/foreign conversation 404; blank content 422; viewer mutation 403; AI unavailable controlled. |
| Acceptance criteria | Local two-turn conversation returned completed analyses with 3 and 2 rows; history had 4 messages; rename tested in backend suite. |
| Current status | **A. Implemented and verified** locally with scripted provider. |
| API | `/conversations`, `/conversations/{id}`, `/conversations/{id}/messages` |
| Tables | `conversations`, `conversation_messages`, `analyses` |

### F-06 — Dashboards

| Field | Specification |
|---|---|
| Feature ID | F-06 |
| Name | Dashboards |
| Description | Persistent boards of verified analyses with bounded grid layout. |
| User problem | Users need a reusable view of key results. |
| User story | As an analyst, I want to add completed analyses to a board and arrange them. |
| Expected behaviour | Create board per dataset; add/update/remove items; bounds enforced; items reference analyses. |
| Inputs | dataset_id/name/description; analysis id; layout fields. |
| Outputs | Board/item records; UI canvas. |
| Business rules | Max 24 items; references only; no copied analytical data; workspace scoped. |
| Error scenarios | Invalid bounds, foreign analysis, missing board, viewer mutation. |
| Acceptance criteria | Automated dashboard tests pass; no live dashboard flow executed in this audit. |
| Current status | **B. Implemented but not verified in this audit.** |
| API | `/dashboards`, `/dashboards/{id}/items` |
| Tables | `dashboards`, `dashboard_items` |

### F-07 — Data models and multi-table joins

| Field | Specification |
|---|---|
| Feature ID | F-07 |
| Name | Data models and relationships |
| Description | Logical metadata over related datasets, accepted relationships and verified join paths. |
| User problem | Important questions span multiple files. |
| User story | As an analyst, I want to model related datasets and ask cross-table questions without unsafe joins. |
| Expected behaviour | Create model; add tables/roles; detect/manual suggestions; accept/reject; validate joins; cross-table analysis; derived dataset lineage. |
| Inputs | Dataset ids, aliases, roles, relationship endpoints, join type. |
| Outputs | Model graph, relationship records, analyses, derived dataset. |
| Business rules | Only accepted relationships route SQL; columns/cardinality verified; ambiguity produces clarification; no physical merges. |
| Error scenarios | Invalid role/columns, duplicate table, unknown relationship, incompatible columns, fanout. |
| Acceptance criteria | Backend model tests pass; live model/join workflow not executed here. |
| Current status | **B. Implemented but not verified in this audit.** |
| API | `/data-models/*` (17 paths) |
| Tables | `data_models`, `data_model_tables`, `data_relationships`, `derived_dataset_lineage`, `model_suggestions` |

### F-08 — Reports and report distribution

| Field | Specification |
|---|---|
| Feature ID | F-08 |
| Name | Reports, exports, sharing and schedules |
| Description | Compose verified analyses into document-style reports, export PDF/PPTX, share/sanitize, schedule delivery. |
| User problem | Analytical work must become a reviewable business document. |
| User story | As an analyst, I want to create a report from verified analyses and export or share it. |
| Expected behaviour | Create report; add sections/blocks referencing analyses; edit/reorder; export PDF/PPTX; share token; schedule/deliver if SMTP configured. |
| Inputs | Report name/source, block types/content, analysis ids, format, schedule fields. |
| Outputs | Report/section/block records; export records/files; share token; delivery records. |
| Business rules | Blocks reference persisted analyses; deleted analysis renders unavailable; export snapshot; share payload sanitized; capability token protected. |
| Error scenarios | Missing analysis 404/409; invalid block; export failure; email unavailable; revoked share. |
| Acceptance criteria | Local report creation, PDF export (2-page, 30,986 bytes) and PPTX export (42,985 bytes) passed; share/schedule tests exist but were not live-tested. |
| Current status | **A. Implemented and verified** for report creation, PDF/PPTX export; **B** for sharing/schedules/email. |
| API | `/reports/*`, `/shared/reports/{token}` |
| Tables | `reports`, `report_sections`, `report_blocks`, `report_shares`, `report_exports`, `report_schedules`, `report_deliveries` |

### F-09 — AI Report Assistant and AI modeling

| Field | Specification |
|---|---|
| Feature ID | F-09 |
| Name | Suggestion-first AI assistance |
| Description | AI proposes report edits/model suggestions; user explicitly applies; actions are recorded. |
| User problem | AI can speed composition, but automatic edits reduce trust. |
| User story | As an analyst, I want AI suggestions that I can review and apply, with a record of what changed. |
| Expected behaviour | Generate suggestions/actions; show confidence/reason; accept/reject/apply through existing services; no auto-apply. |
| Inputs | Report/model id, request, selected blocks/relationships. |
| Outputs | Proposed changes, validation score, audit action. |
| Business rules | Suggestion-first; no auto-accept; report edits use existing validation; model suggestions untrusted until accepted. |
| Error scenarios | AI unavailable, invalid proposal, stale report, missing source. |
| Acceptance criteria | Automated AI report/model tests pass; no live provider/UI exercise in this audit. |
| Current status | **B. Implemented but not verified in this audit.** |
| API | `/reports/{id}/ai/*`, `/data-models/{id}/ai/*` |
| Tables | `report_ai_actions`, `model_suggestions` |

### F-10 — AI Analyst investigations

| Field | Specification |
|---|---|
| Feature ID | F-10 |
| Name | Bounded AI Analyst |
| Description | Plan and run a bounded multi-step investigation where every step uses the verified pipeline. |
| User problem | Complex questions need several related analyses, but autonomy must remain bounded. |
| User story | As an analyst, I want an investigation plan I can approve, pause or resume. |
| Expected behaviour | Create plan, approve, run steps, persist steps/findings, pause/resume/cancel, create report/dashboard. |
| Inputs | Dataset/model, goal/question, plan approval. |
| Outputs | Investigation state, steps, findings, linked analyses. |
| Business rules | Max 12 steps/5 adaptive/2 parallel/600s; all SQL through validator/executor; user-initiated. |
| Error scenarios | Budget exceeded, step failure, pause/cancel, AI unavailable, foreign id. |
| Acceptance criteria | Investigation tests pass; live workflow not executed here. |
| Current status | **B. Implemented but not verified in this audit.** |
| API | `/investigations/*` (13 paths) |
| Tables | `investigations`, `investigation_steps` |

### F-11 — Identity and workspace isolation

| Field | Specification |
|---|---|
| Feature ID | F-11 |
| Name | Authentication, roles and workspace isolation |
| Description | Supabase-backed identity verification, application user mapping and workspace roles. |
| User problem | Shared analytics must not leak data across accounts. |
| User story | As a workspace owner, I want to invite members with roles and prevent foreign access. |
| Expected behaviour | Login/register/recovery/callback; middleware session; backend JWT verification; memberships; server-side role checks; 404 for foreign ids. |
| Inputs | Supabase session/token, workspace id, member role. |
| Outputs | Session, profile, workspace list, members, authorized resources. |
| Business rules | Auth required in production; owner/admin/editor/viewer; only owners manage owner/admin roles; last-owner guard. |
| Error scenarios | Invalid/expired token 401; foreign resource 404/403; missing Supabase config; role escalation blocked. |
| Acceptance criteria | Auth/workspace automated tests pass; login page renders; **live registration/login/logout/two-account acceptance blocked**. |
| Current status | **C. Partially implemented** — code/schema/tests present; live identity unverified. |
| API | `/auth/me`, `/workspaces`, `/workspaces/{id}/members` |
| Tables | `users`, `workspaces`, `workspace_members`; ownership columns on datasets/models |

### F-12 — Persisted-result analysis export

| Field | Specification |
|---|---|
| Feature ID | F-12 |
| Name | CSV/XLSX analysis export |
| Description | Serialize the persisted result without re-running SQL; neutralize spreadsheet formulas. |
| User problem | Users need exact results outside the UI. |
| User story | As a user, I want to download the same rows I reviewed. |
| Expected behaviour | GET with format csv/xlsx; completed-only; column order; exact decimals as text; formula prefixes escaped. |
| Inputs | Analysis id, format. |
| Outputs | File attachment with no-store. |
| Business rules | No SQL re-execution; no export for incomplete analysis; no formula execution. |
| Error scenarios | Not found, not exportable 409, invalid format 422. |
| Acceptance criteria | Local CSV 51 bytes and XLSX 4,984 bytes downloaded with correct headers; automated export tests pass. |
| Current status | **A. Implemented and verified.** |
| API | `GET /analysis/{id}/export?format=csv|xlsx` |
| Tables | `analyses` |

### F-13 — Quality score

| Field | Specification |
|---|---|
| Feature ID | F-13 |
| Name | Data-quality score |
| Description | Heuristic composite score from missing, duplicate, constant, high-null and mixed-type observations. |
| User problem | Users need a quick quality signal and caveats. |
| User story | As a user, I want to see obvious data-quality issues before trusting an analysis. |
| Expected behaviour | Compute documented penalties; show score/band; state heuristic limitation. |
| Inputs | Profile facts. |
| Outputs | Score 0–100, band, quality observations. |
| Business rules | Score is not a correctness/compliance guarantee. |
| Error scenarios | Empty/zero-column data handled without division errors. |
| Acceptance criteria | Profile tests pass; local profile fetched; exact quality value not separately inspected. |
| Current status | **B. Implemented but not verified in this audit.** |
| API | `GET /datasets/{id}/profile` |
| Tables | `dataset_profiles`, `data_columns` |

### F-14 — Anomaly detection

| Field | Specification |
|---|---|
| Feature ID | F-14 |
| Name | Deterministic anomaly detection |
| Description | Aggregate one numeric metric by time period and detect robust-z/IQR deviations. |
| User problem | Users need to spot unusual periods without an AI claim. |
| User story | As an analyst, I want measured deviations with baseline and limitations. |
| Expected behaviour | Validate metric/date; aggregate through read-only executor; require ≥4 periods; return points/baseline/deviation/limitations. |
| Inputs | Dataset id, metric, time column, granularity, method. |
| Outputs | Baseline, threshold, anomalies, points analyzed, limitations. |
| Business rules | No AI; no source mutation; no causal claim; at least four periods. |
| Error scenarios | Invalid column 422, insufficient history 422, missing dataset 404. |
| Acceptance criteria | Local six-period dataset returned 1 anomaly (2024-05, 500.0 vs baseline 103.5) with limitations; automated tests pass. |
| Current status | **A. Implemented and verified.** |
| API | `POST /datasets/{id}/anomalies` |
| Tables | `datasets`, `data_columns`; reads physical table |

### F-15 — Public shared report

| Field | Specification |
|---|---|
| Feature ID | F-15 |
| Name | Sanitized report sharing |
| Description | Public capability link to a presentation-only report snapshot. |
| User problem | Stakeholders need to view reports without an account. |
| User story | As an owner, I want to share a report while keeping workspace data private. |
| Expected behaviour | Create/revoke token; hash for lookup; public payload excludes SQL/credentials/analysis internals. |
| Inputs | Report id; share action. |
| Outputs | Token/URL; public report payload. |
| Business rules | Token high entropy; no listing other resources; revocation supported. |
| Error scenarios | Invalid/revoked token 404; no SQL exposure. |
| Acceptance criteria | Automated distribution/share tests pass; no live browser share test in this audit. |
| Current status | **B. Implemented but not verified in this audit.** |
| API | `/reports/{id}/share`, `/shared/reports/{token}` |
| Tables | `report_shares`, reports/blocks/exports |

### F-16 — AI provider integrations

| Field | Specification |
|---|---|
| Feature ID | F-16 |
| Name | OpenAI-compatible and Gemini providers |
| Description | Server-side provider abstraction with retries, structured output and controlled errors. |
| User problem | The product should not be tied to one vendor or fail opaquely. |
| User story | As an operator, I want to select a provider without exposing the key to the browser. |
| Expected behaviour | Configure OpenAI-compatible base URL/model or Gemini key; retries; AI_NOT_CONFIGURED; sanitized errors. |
| Inputs | Server env variables. |
| Outputs | Structured proposal/insight/report action. |
| Business rules | Key server-side only; no provider call without config; no credential logging. |
| Error scenarios | 429/timeout/malformed response mapped to controlled errors. |
| Acceptance criteria | Mock provider pipeline works locally; provider tests pass; live Groq prior evidence, live Gemini blocked. |
| Current status | **A** for scripted/local pipeline; **B/blocked** for live provider verification. |
| API | Analysis/conversation/model/report AI paths |
| Tables | no provider-specific table |

### F-17 — Streaming and controlled repair

| Field | Specification |
|---|---|
| Feature ID | F-17 |
| Name | Deferred v1.1 capabilities |
| Description | Token streaming and approval-based data repair. |
| User problem | Long responses feel slow; data quality issues may need correction. |
| User story | As a user, I want streaming and safe correction proposals without risking source data. |
| Expected behaviour | Not implemented. Streaming requires cancellation/recovery/idempotency; repair requires preview/approval/derived data/audit. |
| Inputs/Outputs | Not applicable currently. |
| Business rules | No automatic repair; no unreliable partial persistence. |
| Error scenarios | Not applicable. |
| Acceptance criteria | None until designed and approved. |
| Current status | **D. Planned but not implemented.** |
| API | none |
| Tables | none |

---

## 16. Feature status categories

### A. Implemented and verified

- F-01 CSV/XLSX ingestion and profiling (XLS not separately live-verified).
- F-02 display-name rename and deletion (delete via tests).
- F-03 verified analysis pipeline with a scripted OpenAI-compatible provider.
- F-04 evidence-backed analysis presentation.
- F-05 two-turn conversations.
- F-08 report creation + PDF/PPTX export.
- F-12 persisted-result CSV/XLSX export.
- F-14 deterministic anomaly detection.
- Invalid/empty upload rejection, SQL validator rejection, cross-origin mutation rejection, health/proxy checks.

### B. Implemented but not verified in this audit

- Dashboards, data models/joins, sharing/schedules/email, AI report assistant, AI modeling, AI Analyst investigations, quality score, XLS upload, Google Gemini, live Groq re-check, public shared report, full authenticated UI.

### C. Partially implemented

- Workspace identity/roles: code/schema/tests but live Supabase and two-account isolation blocked.
- Public deployment/TLS/managed PostgreSQL.
- Responsive browser QA beyond the captured local pages.

### D. Planned

- Token streaming.
- Controlled data repair.

### E. Proposed future enhancements

- SSO/SCIM, durable scheduler/shared limiter, seasonal anomaly methods, audit/retention controls, deployment hardening, customer research and KPI baselining.

---

## 17. MoSCoW prioritization

| Priority | Features |
|---|---|
| **Must** | Verified analysis; SQL validation/read-only execution; dataset ingestion/profile; evidence presentation; persisted analysis; workspace authorization; controlled failure |
| **Should** | Conversations; CSV/XLSX export; reports PDF/PPTX; quality score; anomaly detection; data models |
| **Could** | Dashboards; sharing/schedules/email; AI report/model assistance; AI Analyst; XLS support |
| **Won't (v1.0)** | Token streaming; controlled repair; autonomous writes; enterprise SSO/compliance certification |
| **Future** | SSO, shared infrastructure, scheduled derived refresh, expanded audit/governance |

---

## 18. User stories

| ID | Story | Related feature |
|---|---|---|
| US-01 | As a business user, I want to upload a CSV/XLSX file and see its schema so that I know it is ready to query. | F-01 |
| US-02 | As an analyst, I want to ask a question and inspect the SQL, result, chart and evidence so that I can defend the answer. | F-03/F-04 |
| US-03 | As a reviewer, I want unsafe generated SQL rejected so that source data cannot be changed. | F-03 |
| US-04 | As an analyst, I want to ask a follow-up and get a newly verified analysis so that context does not become unsupported evidence. | F-05 |
| US-05 | As a report author, I want to add a verified analysis to a report and export PDF/PPTX. | F-08 |
| US-06 | As a data owner, I want foreign workspace ids denied without data leakage. | F-11 |
| US-07 | As an operator, I want a clear AI-unavailable state rather than a fabricated result. | F-16 |
| US-08 | As an analyst, I want a measured anomaly with baseline and limitations, not a causal claim. | F-14 |
| US-09 | As a user, I want to download exactly the persisted result without a second SQL run. | F-12 |
| US-10 | As a data lead, I want AI report/model edits to require explicit application and leave an audit record. | F-09 |

---

## 19. Acceptance criteria

### Release-level

1. Backend test suite passes; skips are only documented opt-in live tests.
2. Frontend tests, TypeScript, ESLint and production build pass.
3. Migrations reach head and `alembic check` has no drift.
4. CSV and XLSX uploads work; invalid/empty files are rejected.
5. A question produces a completed persisted result with SQL and rows.
6. Unsafe SQL is rejected.
7. CSV/XLSX analysis export downloads valid files.
8. Report PDF and PPTX export download valid files.
9. Anomaly result includes baseline and limitations.
10. UI/proxy loads without critical browser errors.
11. Auth/deployment blockers are reported, not hidden.

### Feature-level

Feature-level acceptance criteria are in §15. A feature in category B is **not** accepted as verified merely because code exists.

---

## 20. Edge cases

- Empty file, unsupported extension, binary masquerading as CSV.
- Duplicate column names after normalization.
- Nulls in metric/date columns.
- Fewer than four periods for anomaly detection.
- Zero variance / MAD = 0.
- Large result exceeding row/byte caps.
- Ambiguous question requiring clarification.
- SQL referencing another dataset/system table.
- Data-modifying CTE or multiple statements.
- Deleted analysis referenced by a report.
- Viewer trying to mutate; admin attempting owner promotion; last owner.
- AI timeout/429/malformed output.
- Missing Supabase/email/AI configuration.
- Share token revoked or invalid.
- Report/model source deleted or foreign.
- Browser refresh during a long analysis (no streaming; persisted result remains).

---

## 21. Error states

| State | User-facing expectation |
|---|---|
| `AI_NOT_CONFIGURED` | Explain AI is unavailable; offer non-AI actions; do not fabricate |
| `generation_failed` | Explain the provider failed; allow retry with a new request |
| `validation_failed` | Show why the query was blocked; no execution |
| `execution_failed` | Explain query failure/timeout; no partial claim of success |
| `needs_clarification` | Ask a specific follow-up; no analysis row/result |
| `UNSUPPORTED_FILE_TYPE` / `EMPTY_FILE` | State allowed formats and the actual problem |
| `404` foreign resource | Do not confirm existence or leak names |
| `403` role/origin | Explain permission/origin denial without secrets |
| Export failure | Keep report/analysis intact; show retry path |
| Email unavailable | Record failed delivery, explain configuration requirement |

---

## 22. Permissions

| Role | Read workspace | Create/edit analyses & reports | Manage model/report content | Manage members/roles |
|---|---|---|---|---|
| Viewer | Yes | No | No | No |
| Editor | Yes | Yes | Yes | No |
| Admin | Yes | Yes | Yes | Member management, but only owner can grant/revoke owner/admin |
| Owner | Yes | Yes | Yes | Full role management with last-owner guard |

Public shared report access is capability-token based and returns presentation-only content, not workspace APIs.

---

## 23. Security expectations

- No SQL execution without AST validation and executor re-validation.
- Only single read-only statements; no DDL/DML/locks/dangerous functions.
- Read-only transaction, `search_path` pinned, statement timeout, row/byte caps.
- Server-derived workspace and user; browser cannot choose another user/workspace id.
- Same-origin mutation checks; credential stripping/injection at proxy.
- Secrets server-side; no `NEXT_PUBLIC_*` backend/AI/database secrets.
- Upload validation and request body limits.
- Formula-injection neutralization in exports.
- Capability tokens hashed and redacted from logs.
- Controlled error envelopes; no stack traces.
- RLS policies are a Supabase configuration concern and are **not verified live** in this audit.

---

## 24. UX requirements

- Clear hierarchy: question -> answer -> evidence -> SQL -> result.
- Persistent navigation; upload accessible from home/datasets.
- Empty/loading/error states.
- Exact decimal display; no silent rounding into model prose.
- Evidence/SQL visible but secondary to the answer.
- Quality/anomaly caveats visible.
- Keyboard-operable dialogs and controls; mobile stacking at 390px.
- Report builder shows source analysis and unavailable state for deleted sources.
- Login/setup page explains missing identity configuration rather than pretending to work.

---

## 25. Product analytics

**Not currently implemented as a production analytics pipeline.** The repository does not contain a product-analytics SDK or measured user dataset.

For a future pilot, proposed privacy-respecting events:

- `dataset_uploaded` (format, success/failure category, duration; no file content).
- `analysis_requested` / `analysis_completed` / `analysis_blocked` (analysis type, validation reason category, duration; no question text by default).
- `evidence_opened`.
- `analysis_exported` (format).
- `report_created` / `report_exported`.
- `anomaly_viewed` / limitations opened.
- `workspace_access_denied` (resource type/role; no ids in analytics).
- `ai_unavailable` (provider category, error class).

Analytics must avoid credentials, raw data, SQL with sensitive literals, and share tokens.

---

## 26. Success metrics

Proposed (not measured): time to first verified result; completion rate; safe-query rejection rate; reuse/export rate; evidence engagement; zero confirmed cross-workspace incidents; export success; AI-unavailable rate; support incidents; quality/anomaly comprehension. See BRD §18–19 for definitions and baseline caveats.

---

## 27. Dependencies

- PostgreSQL 18, Python 3.12 image/runtime, Node 22, Next.js 15/React 19.
- Supabase for real identity (blocked in this environment).
- AI provider key for live analysis (mock used locally).
- SMTP for scheduled email (optional/not configured).
- Hosting/domain/TLS/managed PostgreSQL (not configured).
- Chromium/browser for UI verification.

---

## 28. Risks

Key risks: unsafe SQL, hallucinated numbers, cross-workspace leakage, business misinterpretation, AI outage/rate limiting, resource exhaustion, quality/anomaly misreading, identity misconfiguration, share-token leakage, migration/data-loss risk, uncommitted work, documentation drift. Mitigations and residual status are in BRD §23 and TDD §43.

---

## 29. MVP scope

### In v1.0 repository scope

- CSV/XLSX/XLS ingestion, profile, preview, rename/delete.
- Verified single-table analysis with SQL/result/chart/evidence.
- Conversations, dashboards, models, reports, distribution.
- Workspace/role code and migrations.
- Persisted-result CSV/XLSX export, quality score, anomaly detection.
- Local Docker/CI/release documentation.
- Automated tests and evaluation suite.

### Deferred

- Token streaming.
- Controlled data repair.
- Public deployment and live Supabase acceptance (blocked, not merely deferred).

---

## 30. Future roadmap

### v1.1

- Streaming with cancellation/recovery/idempotent persistence.
- Controlled repair with preview/approval/derived data/audit.
- Live Gemini parity and broader authenticated E2E.
- Production deployment hardening: managed PostgreSQL, TLS, backups, shared limiter/scheduler.

### Later

- SSO/SCIM and richer governance.
- Seasonal anomaly methods and alerting.
- Scheduled derived-data refresh.
- Expanded audit/retention controls.
- Customer research and KPI baselining.

---

## 31. Current product conclusion

**Current status: Ready for further testing / controlled pilot preparation, not production deployment.**

The verified local product is substantial: ingestion, trusted analysis, evidence, exports, reports, conversations and anomalies work. The remaining release-critical gap is not UI polish; it is **live identity/workspace acceptance and deployment infrastructure**, plus live-provider verification and broader authenticated E2E coverage.
