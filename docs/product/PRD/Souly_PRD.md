# Souly — Product Requirements Document

| | |
|---|---|
| **Product** | Souly — AI-assisted data analysis workspace |
| **Document type** | Master Product Requirements Document |
| **Audience** | Product, engineering, design, QA, and portfolio reviewers |
| **Status** | Pre-launch; no public production deployment is established |
| **Last reviewed** | 2026-12-10 |
| **Product Overview** | [PRODUCT.md](../PRODUCT.md) |

## 1. Product summary

Souly helps people turn structured business data into useful analysis without writing SQL for every question.

Users upload CSV, Excel, or JSON files, ask questions in natural language, and receive results calculated from their data. They can inspect the generated SQL, query results, charts, and supporting evidence, then reuse analyses in dashboards and reports.

**Product principle: AI proposes the analysis; the backend validates and executes it; the database supplies the numbers; the user reviews the result.**

## 2. Problem

Business users often have data in spreadsheets but cannot easily answer questions from it. They may need SQL expertise, spend time preparing reports manually, or receive answers from generic AI tools that are difficult to verify.

Souly aims to make analysis easier while keeping the calculations inspectable and the execution controlled.

## 3. Product goals

1. Make common structured business files easy to upload and explore.
2. Let users ask business questions in natural language.
3. Ensure generated SQL is validated before read-only execution.
4. Make results, SQL, charts, and evidence available for review.
5. Help users reuse completed analyses in dashboards and reports.
6. Monitor and evaluate AI-assisted analysis quality.

## 4. Target users

These audiences are product hypotheses based on the product's intended workflows. They have not yet been validated through formal customer interviews.

| User | Need |
|---|---|
| **Primary: Business analysts** | Answer questions, explore data, and prepare findings for stakeholders |
| **Secondary: Founders and business operators** | Understand business performance without writing SQL for every question |
| **Reviewers** | Inspect SQL, results, evidence, and evaluate answer quality |
| **Workspace administrators** | Manage users, roles, and access |

## 5. Main user journey

1. **Upload:** User uploads a CSV, Excel, or JSON file.
2. **Explore:** Souly profiles the dataset and identifies its structure.
3. **Ask:** User submits a question in natural language.
4. **Generate:** The AI-assisted pipeline proposes an analysis plan and SQL.
5. **Validate:** Backend checks the SQL against the application's safety rules.
6. **Execute:** Accepted SQL runs through a read-only database path with execution limits.
7. **Review:** User sees the answer, result data, SQL, chart, and supporting evidence.
8. **Reuse:** User can continue the conversation or use the analysis in dashboards and reports.

## 6. Product requirements

| ID | Requirement | Priority |
|---|---|---|
| PR-01 | Support CSV, Excel, and JSON dataset ingestion | Must |
| PR-02 | Profile datasets and provide schema and data previews | Must |
| PR-03 | Allow natural-language questions about uploaded data | Must |
| PR-04 | Generate SQL and validate it independently before execution | Must |
| PR-05 | Execute accepted analysis queries as read-only operations with safety limits | Must |
| PR-06 | Show results, SQL, charts, and evidence for review | Must |
| PR-07 | Support follow-up questions and analysis conversations | Should |
| PR-08 | Support related datasets and validated multi-table analysis | Should |
| PR-09 | Allow users to create dashboards from analyses | Should |
| PR-10 | Allow users to create reports and export supported PDF/PPTX formats | Should |
| PR-11 | Provide statistical anomaly detection | Could |
| PR-12 | Support human review and AI evaluation workflows | Should |
| PR-13 | Support workspace roles and enforce access boundaries | Must |
| PR-14 | Provide AI monitoring through Langfuse when configured | Should |

Priority indicates product importance, not a claim that every item is fully verified. Implementation and verification are tracked separately in the Feature Implementation & Verification Register.

## 7. AI quality, evaluation, and monitoring

Souly uses several complementary mechanisms:

| Mechanism | Purpose | Current status |
|---|---|---|
| **Programmatic evaluation** | Run deterministic test cases for expected behavior, SQL safety, and evidence grounding | Implemented; 60-case golden suite |
| **LLM-as-a-Judge** | Assess generated answers against a structured quality rubric, with code-side safeguards | Implemented |
| **Human evaluation** | Let reviewers classify answers as correct, partially correct, incorrect, or cannot determine | Implemented |
| **Langfuse monitoring** | Inspect AI traces and model-related execution steps | Working in the owner's verified environment |

These mechanisms serve different purposes. Programmatic tests check defined behavior; the judge provides an additional automated assessment; human review captures reviewer judgment; Langfuse provides observability. Monitoring does not by itself prove answer correctness.

Langfuse activation depends on environment configuration. Its availability in one verified environment should not be assumed for every deployment configuration.

## 8. Non-functional requirements

- **Security:** Validate generated SQL independently; reject unsafe operations.
- **Data protection:** Execute analysis through a read-only path with query limits.
- **Authorization:** Enforce authentication and workspace permissions on the backend.
- **Reliability:** Return clear errors when providers or optional integrations are unavailable.
- **Traceability:** Keep analysis results and supporting evidence available for review.
- **Privacy:** Minimize and redact sensitive information sent to AI providers; configure prompt capture deliberately.
- **Performance:** Monitor query and model latency; define production targets after collecting baselines.

## 9. Scope

### Included in the current product

- Structured-file ingestion: CSV, Excel, JSON.
- Dataset profiling, schema handling, and previews.
- Natural-language analysis with SQL generation, validation, and read-only execution.
- Results, charts, insights, and evidence.
- Follow-up conversations and multi-table analysis.
- Dashboards, reports, and supported exports.
- Statistical anomaly detection.
- Programmatic evaluation, LLM-as-a-Judge, human review, and Langfuse monitoring.

### Not included in the current architecture

- RAG or a vector database.
- LangChain or LangGraph orchestration.
- AI-driven modification of original source data.
- Live external data connectors.
- Multi-replica or horizontally scaled deployment.
- A claim of public production availability.

## 10. Success measures

The following are proposed metrics. Production baselines and targets have not yet been established.

| Metric | What it measures |
|---|---|
| **Weekly Successfully Completed Analyses** | Candidate North Star: number of analyses successfully completed each week |
| Analysis completion rate | Share of analysis requests that complete successfully |
| Time to first verified answer | Time from a user's first question to a completed analysis |
| Upload success rate | Share of eligible uploads processed successfully |
| Report adoption | Share of active users who create or use reports |
| Human-reviewed correctness | Correct verdicts among reviewed analyses, reported with review coverage |
| Golden-suite pass rate | Share of deterministic evaluation cases passing |
| Analysis latency | Time taken to complete an analysis |
| Provider failure rate | Frequency of AI provider failures |

Metrics require suitable instrumentation and a baseline before numeric targets are set.

## 11. Known limitations and risks

| Risk or limitation | Current response / next step |
|---|---|
| A safe query may still answer the wrong question | Show SQL and evidence; support clarification and human review |
| Some multi-part questions may not be fully answered | Improve plan-to-result coverage checks |
| AI summaries may contain unsupported interpretation | Strengthen evidence checks and review |
| Dashboard-builder workflows need further verification | Complete end-to-end QA |
| Langfuse configuration differs by environment | Verify tracing in each intended deployment topology |
| Real email delivery and public deployment are not established | Complete deployment and integration checks before launch |
| No production KPI baseline exists | Add instrumentation and measure actual usage |

## 12. Roadmap

The roadmap prioritizes trust and release readiness over adding more features.

| Horizon | Focus |
|---|---|
| **Now** | Complete report and dashboard verification; close known AI-quality gaps; confirm full test status; finish deployment, privacy, and operational checks |
| **Next** | Establish live-model evaluation benchmarks, human-review sampling, and product KPI instrumentation; improve user experience based on evidence |
| **Later** | Consider data connectors, multi-replica support, SSO/MFA, dashboard sharing, and accessibility improvements |

Items in this roadmap are priorities or future considerations, not claims of completed functionality.

## 13. Related documents

- [Product Overview](../PRODUCT.md)
- [Feature Implementation & Verification Register](../FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md)
- [Evaluation Framework](../../testing/EVALUATION.md)
- [AI Architecture](../../architecture/AI.md)
- [Security Documentation](../../security/SECURITY.md)
