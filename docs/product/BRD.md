# Souly AI — Business Requirements Document (BRD)

**Document owner:** Product / Business Analysis  
**Version:** 1.0  
**Date:** 2026-11-22  
**Status:** Current-state business requirements for the existing Souly application  
**Related documents:** [PROJECT_DISCOVERY.md](../project-status/PROJECT_DISCOVERY.md), [DEVELOPMENT_HISTORY.md](../project-status/DEVELOPMENT_HISTORY.md), [PRD.md](PRD/Souly_PRD_v1_2026-11.md), [TDD.md](../testing/TDD.md)

> **Evidence boundary:** This BRD describes the existing product and proposed business opportunities. It does **not** claim customer validation, revenue, adoption, market size, or commercial results. The repository contains no customer research or production analytics from which such claims could be made.

---

## 1. Document purpose

This document defines the business problem Souly addresses, the outcomes it is intended to create, the stakeholders and users it serves, the rules under which it must operate, and the criteria by which a business owner can accept the current release.

It is a business-level companion to:

- the **PRD**, which specifies product behaviour and feature acceptance criteria;
- the **TDD**, which describes how the current implementation works;
- the **Release Readiness Report**, which records what was actually executed and what remains blocked.

The BRD distinguishes:

1. **Existing business requirements** — capabilities the current application is built to satisfy.
2. **Current operational constraints** — things the business cannot yet rely on without further verification.
3. **Proposed opportunities** — ideas that are not implemented and require separate approval.

---

## 2. Executive summary

Souly is an AI-assisted analytics workspace for tabular business data. A user uploads a CSV or Excel file, asks a business question in natural language, and receives a result produced by a SQL query that the backend has independently validated and executed read-only against the uploaded data.

The business proposition is not “an AI that writes SQL.” It is **a faster first answer that remains defensible**. The model proposes an analysis; the database supplies the numbers; the user can inspect the SQL, result, chart and evidence before acting.

The current repository contains a broad product surface: ingestion and profiling, verified analysis, conversations, dashboards, multi-table models, reports with PDF/PPTX export, sharing and schedules, bounded AI investigations, workspace roles in code, dataset rename, persisted-result exports, quality scoring and anomaly detection.

The business case is currently strongest for a **controlled pilot or further testing stage**, not unrestricted production use:

- Core verified analytics, Excel/CSV ingestion, exports, reports and anomaly detection were locally exercised in this audit.
- Live Supabase identity, two-account isolation, public deployment, production PostgreSQL and live Gemini remain unverified or blocked.
- Business outcome metrics have not been measured. The repository supports instrumentation ideas, not commercial claims.

---

## 3. Business background

Small teams often collect operational data in spreadsheets before they have a data platform, an analyst, or a governed BI function. A CSV may contain the answer to a routine business question, but extracting it requires:

- knowing which metric and dimension answer the question;
- writing correct SQL;
- understanding joins and data quality;
- choosing an appropriate chart;
- interpreting the result without overstating causation;
- packaging the result for another person.

General-purpose AI chat tools reduce the SQL barrier but introduce a trust problem: a fluent answer may be based on an invented table, a wrong join, an unsupported number, or an unsafe statement. Souly’s design responds to that trust gap by placing deterministic controls between the model and the database.

Souly is therefore best understood as a **verified analytics workflow**, not a general chatbot and not a replacement for a full data warehouse or enterprise BI platform.

---

## 4. Business problem

**Business problem:** teams need faster self-service answers from business data without accepting untraceable AI-generated numbers or weakening control over source data.

The problem has four parts:

1. **Speed:** routine questions wait for analyst capacity or require manual SQL.
2. **Trust:** an answer is not useful if the business cannot inspect how it was produced.
3. **Safety:** generated SQL must not modify, delete, or expose data outside its intended scope.
4. **Continuity:** an answer must be persistable, exportable and reusable in reports or reviews rather than disappearing in a chat thread.

---

## 5. Current challenges

| Challenge | Business effect | Current response |
|---|---|---|
| Natural-language models can invent SQL, tables or numbers | Decisions based on unsupported claims | Server-resolved table scope, AST validation, read-only execution, evidence checks |
| Business users lack SQL skills | Analyst bottleneck | Planner + AI proposal + deterministic result presentation |
| Files arrive in inconsistent formats | Slow onboarding | CSV/XLSX/XLS validation and profiling |
| Results are scattered across chat and spreadsheets | Hard to review or reuse | Persisted analyses, conversations, dashboards, reports and exports |
| Multiple teams may share an instance | Data leakage risk | Workspace ownership and role authorization in code |
| AI providers can be unavailable or rate-limited | Workflow interruption | Clear unavailable state; non-AI features remain usable |
| Heuristic scores can be mistaken for truth | Misinformed decisions | Documented quality formula, statistical anomaly caveats, no causal claims |
| Deployment requires identity and infrastructure | Cannot yet go public safely | Local Docker/configuration exists; live identity and hosting remain blocked |

---

## 6. Business objectives

These are intended outcomes, not measured results.

| ID | Objective | Business outcome |
|---|---|---|
| BO-01 | Reduce time to a first defensible answer | A user can move from file to verified result without hand-writing SQL |
| BO-02 | Make analytical numbers traceable | Every displayed result is backed by an executed query and inspectable evidence |
| BO-03 | Prevent unsafe generated SQL | AI output cannot mutate source data or escape the selected dataset scope |
| BO-04 | Turn one-off answers into reusable assets | Analyses persist into conversations, dashboards, reports and exports |
| BO-05 | Support team separation | Workspace membership and roles are enforced server-side |
| BO-06 | Degrade honestly | Missing AI, identity or email configuration produces a controlled unavailable state |
| BO-07 | Provide a deployable operational shape | Docker, CI, migrations, health checks and release configuration exist |
| BO-08 | Make quality limitations visible | Heuristic quality and statistical anomaly outputs state their limits |

---

## 7. Business opportunities

The following are **proposed opportunities**, not committed or validated business cases:

1. **Operational reporting for small teams** — replace repetitive spreadsheet-to-slide reporting with verified analyses and reusable reports.
2. **Analyst leverage** — let analysts review a faster first pass, then spend time on judgment rather than routine SQL.
3. **Governed self-service** — offer business users a constrained question interface while the platform retains SQL and evidence.
4. **Report distribution** — combine verified analysis with PDF/PPTX output, links and scheduled delivery for recurring business reviews.
5. **Data-quality conversations** — use profiling and anomaly review to start discussions about data completeness and unusual periods.
6. **Multi-table business models** — allow related datasets to be analyzed through explicitly accepted relationships, with the same verification boundary.
7. **Pilot-to-production path** — use the existing workspace/role model as a foundation for a managed multi-tenant offering after live identity and hosting are verified.

No market size, willingness-to-pay, customer count or revenue projection is claimed.

---

## 8. Stakeholders

| Stakeholder | Interest | Responsibility / decision |
|---|---|---|
| Business owner / sponsor | Useful, defensible analysis; controlled risk | Approves pilot scope, budget and release gate |
| Product manager | User outcomes, scope and prioritization | Owns roadmap and acceptance decisions |
| Business analyst | Requirements clarity and process fit | Validates business rules, KPIs and acceptance criteria |
| End user / operator | Fast answers without SQL | Uses the workspace; decides whether to trust/export |
| Data analyst | SQL correctness, evidence and model review | Reviews analyses, relationships, reports |
| Data/security owner | Isolation, access, privacy and audit | Approves identity model, data handling and deployment |
| Engineering team | Safe implementation and operability | Maintains code, tests, migrations and deployment |
| Support/operations | Recoverability and clear failure states | Handles incidents, backups and configuration |
| Compliance/legal (future) | Data processing and retention obligations | Reviews terms, retention, sharing and regional requirements |

---

## 9. Target audience

### Primary

- Founders and operators working from spreadsheets who need a quick, defensible answer.
- Business analysts who want a faster first pass while retaining SQL and evidence.
- Small data teams that need workspace separation and repeatable reporting.

### Secondary

- Consultants or fractional analysts preparing client reports.
- Operations teams reviewing recurring metrics and anomalies.
- Internal platform teams evaluating a verified AI analytics pattern.

### Not the primary audience

- Enterprises requiring full data-warehouse governance, row-level security at massive scale, or regulated industry certification out of the box.
- Users who want the AI to modify source data automatically.
- Teams needing real-time streaming dashboards from event streams.

---

## 10. User personas

These personas are **illustrative product constructs**, not validated customer research.

### Maya — founder/operator

- **Context:** runs a small business from monthly CSV exports.
- **Goal:** answer “revenue by region?” and export a defensible result.
- **Pain:** cannot write SQL; distrusts chatbot numbers.
- **Success:** sees the query, verified rows, chart and export in one flow.
- **Constraint:** limited time; needs clear errors when a question is ambiguous.

### Arjun — business analyst

- **Context:** prepares recurring business reviews.
- **Goal:** assemble verified analyses into a report, export PDF/PPTX and share with stakeholders.
- **Pain:** rebuilding the same narrative and charts manually.
- **Success:** reuses persisted analyses, reviews evidence, distributes a report.
- **Constraint:** needs workspace roles and consistent numbers.

### Priya — data team lead

- **Context:** responsible for data boundaries and analytical quality.
- **Goal:** ensure AI cannot bypass SQL controls or cross workspace boundaries.
- **Pain:** opaque AI pipelines and silent data mutations.
- **Success:** read-only execution, explicit AST validation, accepted relationships and auditable reports.
- **Constraint:** will not approve production without live identity and deployment verification.

---

## 11. Business requirements

Status uses: **existing**, **blocked/needs verification**, **proposed**.

| ID | Business requirement | Status | Acceptance intent |
|---|---|---|---|
| BR-01 | Accept supported tabular business files with type, size and content validation | Existing | Invalid or empty files are rejected with a controlled error |
| BR-02 | Create a dataset and profile its columns for analysis context | Existing | Uploaded data is queryable and profile/preview are available |
| BR-03 | Convert a business question into a structured analysis and proposed SQL | Existing | A supported question produces a result or a clear clarification |
| BR-04 | Independently validate generated SQL before execution | Existing | Unsafe, multi-statement, out-of-scope or dangerous queries are rejected |
| BR-05 | Execute only read-only queries with timeout and result caps | Existing | Source data cannot be modified through analysis |
| BR-06 | Present numbers from the executed result, not model memory | Existing | Result, chart and evidence are available for inspection |
| BR-07 | Persist analyses for later review and reuse | Existing | A completed analysis can be reopened |
| BR-08 | Support follow-up questions with bounded context | Existing | A second turn creates a new verified analysis |
| BR-09 | Organize results into dashboards and reports | Existing | Verified analyses can be referenced without copying numbers |
| BR-10 | Export completed analyses and reports | Existing | CSV/XLSX and PDF/PPTX downloads work for completed content |
| BR-11 | Enforce workspace membership and roles | Blocked/needs live verification | A user cannot access another workspace’s resources |
| BR-12 | Make missing AI/email/identity configuration explicit | Existing | Controlled unavailable state, never fabricated success |
| BR-13 | Provide dataset quality and deterministic anomaly views | Existing | Limitations are visible; source data remains unchanged |
| BR-14 | Provide a reproducible local and deployment configuration | Existing locally | Health, migrations and configuration validate; public deployment is separate |
| BR-15 | Provide token streaming and controlled data repair | Proposed | Requires new contracts, approval and audit design |

---

## 12. Business rules

1. **The model is not the source of truth.** AI may propose analysis and SQL; only an independently validated, executed query supplies reported numbers.
2. **One read-only statement only.** Generated SQL must be a single `SELECT`/`UNION`; DDL, DML, multiple statements, unsafe functions and unverified joins are rejected.
3. **Dataset scope is server-derived.** The client/model cannot choose an arbitrary physical table; the backend resolves it from a verified dataset id.
4. **Source data is immutable through analysis.** No automatic repair, update or delete occurs. Controlled repair is a future, approval-based workflow.
5. **Every result is scoped to a workspace.** Foreign resource ids must not reveal existence.
6. **Roles are enforced server-side.** Owner/admin/editor/viewer permissions govern reads and mutations.
7. **Missing dependencies degrade honestly.** No AI key, email provider or identity provider produces an explicit unavailable state, not fake output.
8. **Shared reports expose presentation data only.** Capability links must not expose credentials, SQL, or other workspace resources.
9. **Quality and anomaly outputs are labeled.** A heuristic score is not a correctness guarantee; an anomaly is not a proven cause.
10. **A clarification is preferable to a guess.** Ambiguous questions may stop before SQL generation.

---

## 13. Business processes

### 13.1 Dataset onboarding

1. User uploads a business file.
2. System validates type, magic bytes, size and content.
3. System creates a system-named table and dataset metadata.
4. Profiling produces column facts, samples and quality observations.
5. User reviews preview/profile before asking a question.

### 13.2 Ask → verify → decide

1. User asks a business question.
2. Planner determines a supported analysis shape or requests clarification.
3. Provider proposes structured SQL.
4. Validator rejects unsafe or out-of-scope SQL.
5. Executor runs accepted SQL read-only with limits.
6. System presents result, chart and evidence; user decides whether to rely on or export it.

### 13.3 Review and distribution

1. A completed analysis is persisted.
2. User adds it to a dashboard or report.
3. Report blocks reference the analysis rather than copying rows.
4. User exports PDF/PPTX; an authorized user may share a sanitized report.
5. Optional schedules/delivery require external email configuration.

### 13.4 Access control

1. User authenticates through Supabase in the intended production flow.
2. Next.js maintains the session and proxies requests.
3. FastAPI verifies the token and resolves the application user.
4. Workspace membership and role determine access.
5. Foreign resources return not-found/denied without leaking data.

### 13.5 Operational incident / blocked dependency

1. Missing AI configuration returns `AI_NOT_CONFIGURED`; non-AI functions continue.
2. Database unavailability is reported by health checks and controlled errors.
3. Identity unavailability fails closed for protected routes.
4. External deployment/identity blockers are recorded rather than hidden.

---

## 14. Scope

### In scope for the current product/business review

- CSV/XLSX/XLS ingestion, profiling, preview, rename and deletion.
- Verified single-dataset analysis with SQL, result, chart, insights and evidence.
- Conversations and follow-up analysis.
- Dashboards, data models/relationships, reports and report distribution features that exist in code.
- Workspace/role model and backend authorization.
- Persisted-result CSV/XLSX export, quality score and deterministic anomalies.
- Local development, Docker/CI configuration and release documentation.
- Automated backend/frontend tests and local functional verification.

### Out of scope for this task

- Public deployment or DNS/TLS provisioning.
- Creating or changing a production Supabase project.
- Migrating production data to Supabase.
- Destructive database operations.
- Customer research, pricing validation, market sizing or revenue forecasting.
- Claiming measured adoption, performance or commercial outcomes.

---

## 15. Out of scope

The following are explicitly outside the current business commitment:

- Automatic modification or repair of source data.
- Autonomous publication, sharing or email without a user action.
- Token-by-token streaming as a production contract.
- Real-time event-stream analytics.
- Enterprise SSO, SCIM, fine-grained row-level security at arbitrary scale.
- Regulatory certification (HIPAA, SOC 2, GDPR certification, etc.).
- Guaranteed model accuracy or statistical correctness.
- Public production availability until identity, hosting, TLS and managed database are verified.

---

## 16. Functional business expectations

| Expectation | Business meaning | Current status |
|---|---|---|
| Fast onboarding of tabular data | A business user can start without engineering work | CSV/XLSX locally verified; XLS parser exists but not live-verified |
| Traceable answer | A reviewer can inspect SQL/evidence | Locally verified with a scripted provider; live Groq not re-run |
| Safe SQL boundary | Unsafe statements never reach execution | Automated suite + direct validator checks pass |
| Persisted reuse | Answers become durable business assets | Locally verified via analysis/report flow |
| Distribution | Results can leave the app | CSV/XLSX/PDF/PPTX locally verified; sharing/email not live-tested |
| Team separation | One team cannot read another’s data | Code/tests exist; live Supabase/two-account acceptance blocked |
| Honest failure | Missing dependencies are visible | AI-unconfigured behavior covered by tests; local run used mock provider |
| Operational readiness | Health/migrations/config are reproducible | Health, 16 migrations, Compose config and build checks pass locally |

---

## 17. Non-functional business expectations

- **Trust and auditability:** every reported number must have an executed-query trail.
- **Security:** read-only execution, least-privilege workspace access, no browser-held server secrets, no capability tokens in logs.
- **Privacy:** only bounded/redacted samples may reach an external model; data stays within the selected workspace.
- **Reliability:** controlled envelopes, health checks, graceful degradation, bounded request/query sizes.
- **Performance:** interactive local analysis was approximately 130 ms for the tested query; this is not a production load result.
- **Usability:** clear empty/loading/error states, beginner-readable limitations, keyboard-accessible dialogs.
- **Responsiveness:** usable layouts at desktop/tablet/mobile widths; prior QA found no page-level overflow on captured pages.
- **Maintainability:** documented architecture, 16 migrations, test suites, CI jobs and release documentation.
- **Operability:** explicit environment configuration, backup/restore guidance, no destructive migration requirement.
- **Compliance readiness (not certification):** retention/export/share behavior is documented; formal compliance review is future work.

---

## 18. Success metrics

These are **proposed business measures**, not measured production results. No baseline customer data exists in the repository.

| Metric | Definition | Current evidence |
|---|---|---|
| Time to first verified answer | Upload-to-completed-analysis elapsed time for a supported question | Not measured across users; one local query executed in ~130 ms engine time |
| Analysis completion rate | Completed analyses ÷ requested analyses | Not measured |
| Safe-query rejection rate | Rejected generated queries ÷ generated queries | Automated suite includes rejection cases; production rate unknown |
| Reuse rate | Completed analyses later exported or added to a report/dashboard | One local report reuse verified; no aggregate rate |
| Workspace isolation failures | Confirmed cross-workspace reads/mutations | Zero in automated tests; live two-account test blocked |
| Export success rate | Successful CSV/XLSX/PDF/PPTX downloads ÷ attempts | Local happy-path checks passed; no production rate |
| AI unavailable rate | Requests receiving `AI_NOT_CONFIGURED`/provider errors | Not measured |
| Review engagement | Users who open SQL/evidence before export | Not instrumented |
| Quality/anomaly comprehension | Users who correctly interpret limitations | Not measured; needs user research |
| Support incidents per workflow | Operational failures requiring support | Not measured |

---

## 19. KPIs

Proposed KPIs for a future pilot:

1. **Activation:** percentage of invited users who upload a dataset and complete one verified analysis.
2. **Defensibility:** percentage of completed analyses where the user opens SQL/evidence before exporting.
3. **Reuse:** percentage of completed analyses reused in a report or dashboard.
4. **Safety:** count of confirmed cross-workspace or unsafe-SQL incidents (target: zero).
5. **Reliability:** successful analysis requests ÷ attempted analysis requests, excluding explicit user clarification.
6. **Export reliability:** successful exports ÷ requested exports.
7. **Time to answer:** median and 90th-percentile upload-to-result time.
8. **Support burden:** incidents per 100 analyses.
9. **Data-quality engagement:** percentage of datasets where a user reviews the quality profile or anomaly result.
10. **Release confidence:** automated suite pass rate and unresolved release-blocking defects.

**No target values are asserted without a pilot and baseline.**

---

## 20. Assumptions

1. Users have tabular data in CSV/XLSX/XLS form and a business question expressible in natural language.
2. A server-side AI provider can be configured; the product still works without AI for ingestion/history/exports.
3. PostgreSQL is available and migrations can be applied before serving traffic.
4. Supabase (or a compatible JWT issuer) will be configured for real multi-user production.
5. Users accept that AI proposals may require clarification and that some questions are unsupported.
6. The business will review and approve data handling, retention and sharing policies.
7. The intended first deployment is a single-node Compose stack behind TLS, not a high-availability cluster.
8. External email, if required, will be supplied by the customer.
9. No production data was used in this audit; all functional testing used disposable audit data.
10. Public deployment is a separate approval and operational step.

---

## 21. Constraints

- **Identity blocker:** no live Supabase project credentials were available; live registration/login/logout and two-account isolation cannot be accepted yet.
- **Deployment blocker:** no host, domain, TLS certificate, managed PostgreSQL or public URL exists.
- **AI provider:** the local audit used a scripted OpenAI-compatible mock; live Groq/Gemini behavior was not re-verified.
- **Email:** SMTP delivery is optional and unverified.
- **Single-process services:** rate limiting and report scheduling are in-process; multi-worker production needs shared infrastructure.
- **Heuristic outputs:** quality scores and anomalies are not guarantees of business correctness.
- **Repository state:** most work is uncommitted; the docs directory is untracked.
- **No customer validation:** personas, KPIs and opportunities are proposed constructs.
- **No destructive operations:** this audit did not reset existing databases or migrate production data.

---

## 22. Dependencies

| Dependency | Why it matters | Current state |
|---|---|---|
| PostgreSQL 18 | Metadata, dataset tables, analyses and reports | Local service and isolated audit container available; migrations pass |
| Python runtime + dependencies | FastAPI/SQLAlchemy/AI/report libraries | Python 3.13.7 venv; production image targets 3.12; tests pass |
| Node.js 22 + npm | Next.js build/test/runtime | Node 22.20.0/npm 11.14.1; tests/typecheck/lint/build pass |
| Supabase Auth | Real user identity and session | Code exists; live project blocked |
| AI provider (Groq/OpenAI-compatible/Gemini) | Natural-language analysis | Mock provider used locally; live key not available |
| SMTP provider | Scheduled report email | Optional; not configured |
| Hosting/domain/TLS | Public access | Not provisioned |
| SMTP/email and shared rate limiter | Production operations | Not configured |
| Browser for UI QA | Rendering and interaction | Chromium/local preview used for smoke checks |

---

## 23. Risks and mitigation

| Risk | Likelihood/impact | Mitigation | Residual status |
|---|---|---|---|
| Model generates unsafe SQL | Medium / Critical | AST allow-list, read-only transaction, re-validation, limits | Controlled; external pentest absent |
| Model invents numbers | Medium / High | Results from executed query; evidence checking rejects unsupported claims | Automated tests; live model quality unbenchmarked |
| Cross-workspace leak | Low / Critical | Server-derived identity, membership checks, 404 for foreign ids | Automated tests; live Supabase blocked |
| Incorrect business interpretation | Medium / High | Show SQL/result/evidence, label associations/anomalies, user decides | Human review still required |
| AI outage/rate limiting | High / Medium | Explicit unavailable state; non-AI features continue | Live rate behavior not load-tested |
| Large uploads/results exhaust resources | Medium / High | Byte caps, timeout, row/result limits, bounded samples | Automated tests; production tuning pending |
| Quality score misread as truth | Medium / Medium | Formula documented, heuristic label in UI/docs | Communication risk remains |
| Anomaly misread as cause | Medium / High | Statistical wording, limitations, no AI in detection | User education needed |
| Live identity misconfiguration | Medium / Critical | Fail-closed production config, JWKS verification, roles | Not yet live-verified |
| Report/share token leakage | Low / High | Hash lookup, sanitized payload, log redaction | Automated tests; deployed headers untested |
| Data loss during migrations | Low / Critical | Additive migrations, backups, temp-DB round trip | Production backup policy unverified |
| Uncommitted work lost | Medium / High | Preserve working tree; no reset/clean; deliberate commit later | Current work remains uncommitted |
| Documentation drift | High / Medium | Phase 5.1 cross-check; release report records evidence | Some historical docs remain stale |

---

## 24. Business acceptance criteria

The current release can be accepted for **further testing/pilot preparation** only when:

1. A supported CSV/XLSX file can be uploaded, profiled and previewed.
2. A supported business question returns a persisted result whose numbers come from an executed query.
3. Unsafe or multi-statement SQL is rejected by the validator.
4. Invalid/empty uploads return controlled errors.
5. A completed analysis can be exported as CSV/XLSX.
6. A report can be created from a verified analysis and exported as PDF/PPTX.
7. A deterministic anomaly result includes baseline, period and limitations.
8. Cross-origin mutations are rejected through the same-origin proxy.
9. The backend and frontend test suites, typecheck, lint and production build pass.
10. Database migrations reach the current head without drift.
11. The local UI renders and its backend proxy calls succeed without critical console errors.
12. Every remaining production blocker is explicitly recorded, not hidden.

**Not accepted for unrestricted production use until:** live Supabase authentication/two-account isolation, public TLS/hosting, managed PostgreSQL, production backup/restore policy, and deployment smoke tests are completed.

---

## 25. Future opportunities

Clearly marked **proposed**; none is implemented by this BRD:

1. **Controlled data repair:** detect, explain, preview, approve, create a derived dataset, audit; source remains immutable.
2. **Token streaming:** bounded partial responses with cancellation, timeout and exactly-once-enough persistence.
3. **Pilot instrumentation:** privacy-respecting analysis completion, reuse and evidence-engagement metrics.
4. **Scheduled refresh:** refresh derived datasets and reports with explicit freshness labels.
5. **Shared operational infrastructure:** Redis-backed rate limiting, durable scheduler, multi-worker deployment.
6. **Enterprise identity:** SSO/SCIM and richer workspace governance after the basic Supabase model is verified.
7. **Expanded anomaly methods:** seasonal decomposition or configurable thresholds, with the same statistical caveats.
8. **Deeper audit history:** who viewed/exported/shared which analysis, with retention controls.
9. **Deployment hardening:** managed PostgreSQL, TLS/header verification, backup automation and incident runbooks.
10. **Customer research:** validate personas, willingness to use, workflow fit and KPI baselines before commercial claims.

---

## 26. Approval and next decision

**Business recommendation:** proceed to **further testing / controlled pilot preparation**, not public production deployment.

The next approval decision should cover:

- whether to provision a Supabase project and run live identity/two-account acceptance;
- whether to approve a staging host and managed PostgreSQL;
- whether live Groq/Gemini verification is required for the pilot;
- whether email/scheduling is in pilot scope;
- which KPIs will be baselined and how analytics will be collected.

**This BRD does not authorize deployment, production data migration or external account changes.**
