# Souly — Feature Implementation & Verification Register

| | |
|---|---|
| **Document type** | Feature Implementation & Verification Register |
| **Product** | Souly — AI-assisted data analysis workspace |
| **Audience** | Product, engineering, QA, and portfolio reviewers |
| **Status** | Repository-audit snapshot; not a fresh test run |
| **Last reviewed** | 2026-12-10 |
| **Related documents** | [Product Overview](PRODUCT.md) · [Master PRD](PRD/Souly_PRD.md) |

## 1. Purpose

This register gives a clear view of what Souly contains and how much confidence the available evidence provides.

It deliberately tracks two different things:

- **Implementation status:** whether the capability exists in the product.
- **Verification status:** whether the available evidence demonstrates that it works.

A feature can be implemented but only partially verified. A code path or test existing does not automatically mean the complete user journey has been verified.

## 2. Status definitions

### Implementation

| Status | Meaning |
|---|---|
| **Implemented** | The capability exists in the application code. |
| **Partially implemented** | Some of the capability exists, but important parts are incomplete. |
| **Mocked / demo** | The capability is represented by a mock, scripted provider, or demonstration behavior rather than a complete live integration. |
| **Not implemented** | The capability is not currently available in the product. |

### Verification

| Status | Meaning |
|---|---|
| **Verified** | Available test or audit evidence confirms the stated behavior for the tested scope. |
| **Partially verified** | Some paths have evidence, but full end-to-end, browser, live-provider, or deployment verification is incomplete. |
| **Not verified** | There is not enough evidence to confirm the capability works in the intended environment. |

**Important:** This register is based on the repository inspection and audit evidence available for the 2026-12-08 review, together with project-owner confirmation where explicitly noted. Tests were not rerun as part of this documentation update. It is not a statement of current production health.

## 3. Feature register

| # | Feature area | Implementation status | Verification status | Evidence / notes |
|---:|---|---|---|---|
| 1 | CSV data ingestion | Implemented | Verified | Ingestion service and recorded test coverage |
| 2 | Excel / XLSX ingestion | Implemented | Verified | Workbook and sheet ingestion paths covered by recorded tests |
| 3 | JSON ingestion | Implemented | Verified | JSON ingestion support added and covered in recorded verification |
| 4 | Multi-sheet Excel ingestion | Implemented | Verified | Multi-sheet processing supported |
| 5 | Data profiling and schema detection | Implemented | Verified | Profiling and schema handling are part of ingestion workflow |
| 6 | Dataset preview and management | Implemented | Verified | Dataset management and preview paths present in application |
| 7 | Natural-language analysis | Implemented | Partially verified | Pipeline exists; live-model behavior has only limited recorded checks |
| 8 | Analysis planning | Implemented | Partially verified | Planner is part of the analysis pipeline; full intent coverage is not established |
| 9 | SQL generation | Implemented | Partially verified | Live Groq checks were performed on a small set of scenarios; not a broad benchmark |
| 10 | SQL AST validation and safety rules | Implemented | Verified | SQL parsing, allowlists, read-only constraints, and adversarial test cases |
| 11 | Read-only SQL execution | Implemented | Verified | Revalidation and execution safeguards are implemented; recorded tests/API checks |
| 12 | Evidence-backed insights | Implemented | Partially verified | Evidence validation exists; narrative quality and unsupported interpretation remain risks |
| 13 | Chart recommendations and visualizations | Implemented | Verified | Chart recommendation paths covered in recorded audit |
| 14 | Follow-up conversations | Implemented | Partially verified | Conversation functionality exists; not every browser journey was re-audited |
| 15 | Data models and relationships | Implemented | Partially verified | Data-modeling and relationship support exists; broad multi-dataset behavior needs continued verification |
| 16 | Multi-table analysis | Implemented | Partially verified | Multi-table golden cases exist; this does not establish coverage of every relationship scenario |
| 17 | Dashboards | Implemented | Partially verified | Dashboard functionality exists; complete browser verification is outstanding |
| 18 | AI-assisted dashboard builder | Partially implemented | Not verified end-to-end | Builder exists, but complete user workflow was not confirmed in the audit |
| 19 | Reports and report editor | Implemented | Partially verified | Report creation and editing code exists; report-generation reliability has required further work |
| 20 | PDF report export | Implemented | Verified | Recorded export checks and visual inspection |
| 21 | PPTX report export | Implemented | Verified | Recorded export checks and visual inspection |
| 22 | Statistical anomaly detection | Implemented | Partially verified | Statistical detection service exists; full user workflow and quality require further validation |
| 23 | AI investigations | Implemented | Partially verified | Functionality and tests exist; complete browser flow was not re-audited |
| 24 | Programmatic evaluation suite | Implemented | Verified for recorded suite | 60 deterministic golden cases: 33 core, 8 multi-table, 19 adversarial; scripted provider means this does not prove live-model quality |
| 25 | LLM-as-a-Judge evaluation | Implemented | Partially verified | Opt-in rubric-based scoring and deterministic safeguards; provider-dependent judge execution is separate from offline tests |
| 26 | Human evaluation and review queue | Implemented | Verified per project-owner confirmation | Review verdicts include correct, partially correct, incorrect, and cannot determine; owner confirmed API and Reviews UI working |
| 27 | Langfuse AI monitoring / tracing | Implemented | Working in owner's verified environment; deployment-specific verification remains | Owner confirms live monitoring. Langfuse requires environment configuration; Compose pass-through was not confirmed in the 2026-12-08 audit |
| 28 | Custom authentication and sessions | Implemented | Verified in recorded audit | App-owned authentication; password hashing, signed tokens, session checks, and CSRF controls |
| 29 | Workspace roles and authorization | Implemented | Partially verified | Backend authorization and workspace isolation audited; not every member-management UI path was audited |
| 30 | Guest access | Implemented, feature-flagged | Verified in recorded live checks | Feature flag controls availability |
| 31 | Share links | Implemented | Partially verified | Share-link functionality exists; complete sharing lifecycle needs further validation |
| 32 | Scheduled reports and delivery | Partially implemented | Not verified end-to-end | Scheduling/delivery code exists; real SMTP delivery was not confirmed |
| 33 | Gemini provider | Implemented | Not verified live | Provider adapter exists; no live provider verification was available in the audit |
| 34 | Docker / Compose deployment | Implemented | Partially verified | Local deployment was previously verified; not re-run in this documentation update |
| 35 | Caddy / production TLS | Partially implemented | Not verified in production | Configuration examples exist; public production TLS and deployment are outstanding |
| 36 | Public production deployment | Not implemented / not established | Not verified | No public production deployment was established by the repository audit |

## 4. AI evaluation and monitoring at a glance

Souly has four complementary quality and observability mechanisms. They must not be presented as interchangeable.

| Mechanism | What it does | What it does not prove |
|---|---|---|
| **Programmatic evaluation** | Checks defined expected behavior, SQL safety, result correctness against independent oracles, clarification, and adversarial cases | It does not establish live-model quality when the suite uses a scripted provider |
| **LLM-as-a-Judge** | Scores generated answers against a structured rubric; code-side safeguards recompute certain claims | It is not ground truth and must not be reported as a standalone accuracy rate |
| **Human evaluation** | Captures reviewer judgments using defined verdicts | Reviewed samples do not automatically represent all analyses |
| **Langfuse monitoring** | Provides traces and visibility into AI-related execution steps and provider calls | Monitoring does not itself establish that an answer is correct |

### Programmatic suite composition

| Case group | Number of cases |
|---|---:|
| Core analysis | 33 |
| Multi-table analysis | 8 |
| Adversarial scenarios | 19 |
| **Total** | **60** |

The offline suite uses a scripted provider for reproducibility. Live Groq testing has also been performed, but the small recorded sample is not a statistically meaningful accuracy benchmark.

## 5. Known gaps and follow-up verification

| Area | What remains to be confirmed |
|---|---|
| Live AI quality | Build and run a broader live-model benchmark with representative questions and reviewed expected answers |
| Multi-part questions | Confirm that requested dimensions are not silently omitted |
| AI-generated summaries | Prevent unsupported causal explanations or claims not backed by query evidence |
| Dashboard builder | Complete browser-based end-to-end verification |
| Reports | Verify the full report-generation and editing journey, including failure paths |
| Langfuse deployment | Confirm required environment variables and capture a live trace in the intended deployment topology |
| Scheduled delivery | Verify scheduling and real email delivery with configured SMTP |
| Deployment | Re-run full tests, build, deployment, TLS, backup/restore, and production-readiness checks before launch |
| Metrics | Add event instrumentation and establish baselines before setting KPI targets |

## 6. How to maintain this register

- Update implementation status only when code or product scope changes.
- Update verification status only when new test, browser, live-provider, or deployment evidence exists.
- Record the date, environment, test scope, and evidence link for important verification changes.
- Do not convert a feature to **Verified** solely because its code exists.
- Keep test-suite results, live-model evaluation results, and production metrics separate.
- Do not describe pre-launch or local checks as production validation.

## 7. Related documents

- [Product Overview](PRODUCT.md)
- [Master PRD](PRD/Souly_PRD.md)
- [Evaluation Framework](../testing/EVALUATION.md)
- [Testing Guide](../testing/TESTING.md)
- [AI Architecture](../architecture/AI.md)
- [Security Documentation](../security/SECURITY.md)
