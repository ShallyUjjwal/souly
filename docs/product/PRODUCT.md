# Souly AI - Product Definition

## Problem

Small teams can collect data faster than they can analyze it. A CSV or Excel
file often contains the answer, but getting it requires SQL, statistical
judgment, and a second tool for charts, narratives, dashboards and reports.
General-purpose chatbots can write SQL, but they can also invent tables,
numbers and causes. The product problem is therefore not "generate SQL"; it is
**deliver a useful answer that remains traceable to a safe, executed query.**

## Target users

- **Founders and operators** who need a defensible answer from a spreadsheet
  without waiting for an analyst.
- **Business analysts** who want a faster first pass while retaining SQL,
  evidence and export controls.
- **Small data teams** that need workspace separation, reviewable AI and
  repeatable reporting rather than an ungoverned chatbot.

## Product vision

Make a trustworthy AI analyst available wherever tabular business data lives:
ask a question, see the verified result, inspect the evidence, and turn it into
a dashboard or report without losing the chain of custody.

## Product principles

1. **AI proposes; the backend verifies; the user decides.** Generated SQL is
   untrusted until it passes validation.
2. **Every number is traceable.** Results come from executed queries, not from
   model memory.
3. **Uncertainty is visible.** Possible drivers are not causes; quality scores
   and anomalies are labeled as heuristics/statistics.
4. **Read-only by default.** Source datasets are not silently modified.
5. **Workspace isolation is server-enforced.** UI visibility is not a security
   control.
6. **Degrade honestly.** Missing AI, email or identity configuration produces a
   clear unavailable state, not fabricated success.

## Personas

### Maya - founder/operator
Uploads a monthly sales export, asks "revenue by region?", checks the SQL and
exports the result. She values speed but will not repeat a number she cannot
defend.

### Arjun - business analyst
Uses Souly for a first pass, then adds verified analyses to a report. He needs
workspace roles, evidence panels, refresh semantics and PDF/PPTX output.

### Priya - data team lead
Reviews data models, accepted relationships, SQL validation behavior and
workspace boundaries. She treats AI suggestions as proposals and requires an
audit trail for derived data.

## Core user journeys

### A. Dataset to verified answer
Upload CSV -> profile/preview -> ask a question -> planner chooses an analysis
-> SQL is proposed -> AST validation -> read-only execution -> result, chart,
insights and evidence -> persisted analysis -> reopen and export.

### B. Follow-up conversation
Create a conversation -> ask -> receive a verified turn -> ask a follow-up with
bounded history -> refresh -> history and analyses persist -> delete when done.

### C. Dashboard
Create a board -> add completed analyses as KPI/chart/table/insight blocks ->
edit layout -> save -> refresh -> persisted layout and verified content.

### D. Report
Create a report from a dataset/model -> add sections and analysis-backed blocks
-> edit/preview -> export PDF/PPTX -> optionally share or schedule delivery.

### E. Workspace security
User A in workspace A cannot read or mutate workspace B's datasets, analyses,
dashboards, reports, models or investigations, even with a known id. The
backend returns not-found without confirming existence.

### F. Anomaly review
Open a profiled dataset -> choose a numeric metric, date column, granularity
and method -> receive measured deviations with baseline, magnitude, period,
explanation and limitations. No source rows are changed.

## MVP scope

Included:
- CSV/XLSX/XLS ingestion, profiling, preview and deletion.
- Verified natural-language analysis with SQL, result, chart, insights and
  evidence.
- Conversations, dashboards, data models, reports, exports and workspace auth.
- Dataset rename, persisted-result CSV/XLSX export, quality score and
  deterministic anomaly detection.
- Deterministic evaluation suite and security-focused tests.

Deliberately not in v1.0:
- Token-by-token AI streaming (the current pipeline is a bounded synchronous
  request/response; adding streaming would require a new contract and recovery
  semantics).
- A controlled data-repair workflow (requires preview, approval, derived
  dataset and audit design; unsafe to bolt on).
- Autonomous background actions, automatic publishing or automatic repair.

## PRD - functional requirements

| ID | Requirement | Status |
|---|---|---|
| FR-1 | Ingest supported tabular files with size/type validation | Implemented |
| FR-2 | Profile columns and expose measured quality observations | Implemented |
| FR-3 | Generate, validate and execute read-only SQL against one dataset | Implemented |
| FR-4 | Show result, chart, insights and evidence; persist the analysis | Implemented |
| FR-5 | Support follow-up conversation turns with bounded context | Implemented |
| FR-6 | Build persistent dashboards from verified analyses | Implemented |
| FR-7 | Build multi-table models with accepted relationships | Implemented |
| FR-8 | Build, export, share and schedule reports | Implemented |
| FR-9 | Enforce workspace membership and viewer/editor/admin/owner roles | Implemented; live identity not verified |
| FR-10 | Rename a dataset without renaming its physical table | Implemented |
| FR-11 | Export a completed analysis as CSV/XLSX without re-running SQL | Implemented |
| FR-12 | Show a documented heuristic quality score | Implemented |
| FR-13 | Detect statistical anomalies in a numeric time series | Implemented |
| FR-14 | Stream partial AI responses with cancellation/recovery | Not started (v1.1) |
| FR-15 | Propose, preview and approve data repairs into a derived dataset | Not started (v1.1) |

## Non-functional requirements

- **Security:** read-only SQL, single statement, dataset/table isolation,
  dangerous-function blocking, row/byte/time limits, formula-injection defense,
  same-origin mutation checks, no browser-held server secrets.
- **Reliability:** clean error envelope, no stack traces, deterministic
  degradation when AI/email is unavailable, bounded requests.
- **Privacy:** only bounded/redacted samples may reach an LLM; workspace-scoped
  queries; no secrets in logs.
- **Accessibility/responsiveness:** semantic controls, keyboard dialogs, mobile
  navigation, stacked layouts and readable tables at 390px.
- **Testability:** deterministic tests use real PostgreSQL where behavior
  depends on SQL, and scripted AI providers rather than live calls.

## Prioritization and scope decisions

| Priority | Decision | Reason |
|---|---|---|
| Must | Verified SQL pipeline and evidence | The product's differentiator and trust boundary |
| Must | Workspace authorization | Multi-tenant data cannot rely on UI hiding |
| Must | Exports and reports | Analytical work must leave the app |
| Should | Quality score and anomaly detection | High user value, deterministic and bounded |
| Could | Streaming and repair | Valuable but materially larger/riskier |
| Won't (v1.0) | Autonomous AI writes/publishing | Violates the approval principle |

## Success metrics

These are proposed measures, not measured production results:

- Analysis completion rate (completed / requested) and validation-rejection rate.
- Median time from upload to first verified answer.
- Fraction of analyses reopened, exported or added to a dashboard/report.
- Unauthorized-resource attempts rejected without data leakage.
- Deterministic suite pass rate and live-provider error rate.
- Anomaly review rate (how often a user inspects the explanation/limitations).

No customer counts, revenue, traffic or performance-improvement claims are made.

## Risks and trade-offs

| Risk | Mitigation |
|---|---|
| Model proposes unsafe SQL | Parse the AST, allow-list read-only selects, re-validate before execution, run read-only with limits |
| Model hallucinates numbers | Derive summaries/insights from results and verify numeric claims |
| Cross-workspace data leak | Central resource authorization, 404 for foreign ids, server-derived user/workspace |
| Large uploads/results exhaust resources | Byte caps, query timeout, row/result limits, bounded samples |
| AI outage blocks the app | Non-AI features keep working; AI endpoints return a clear 503 |
| Heuristic score misread as truth | Document formula and label it as a heuristic in UI and docs |
| Anomaly misread as causation | Explain the baseline, label it statistical, include limitations, no AI in detection |
| Streaming adds duplicate/persisted-message bugs | Deferred to v1.1 rather than weakening the verified pipeline |

## Roadmap

### v1.0 (this repository)
Verified analysis, workspace foundation, reporting, quality score, anomaly
detection, evaluation suite and production-ready configuration.

### v1.1
- Token streaming with explicit cancellation, timeout, idempotency and
  persistence semantics, behind the same provider abstraction.
- Controlled data repair: detection -> proposed correction -> explanation ->
  preview -> explicit approval -> derived dataset -> audit trail; source data
  immutable.
- More browser E2E coverage with authenticated accounts.
- Live Gemini parity verification and production deployment.

### Later
Shared rate limiting/scheduler infrastructure, richer anomaly methods and
alerting, scheduled refresh for derived data, and organization-level governance.
