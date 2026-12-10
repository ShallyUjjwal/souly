# Souly — Product Overview

| | |
|---|---|
| **Document type** | Product Overview |
| **Product** | Souly — AI-assisted data analysis and business intelligence workspace |
| **Audience** | Product, engineering, design, QA, and portfolio reviewers |
| **Status** | Portfolio document; implementation and verification status must be read separately |
| **Last reviewed** | 2026-12-10 |
| **Related document** | [Master PRD](PRD/Souly_PRD.md) |

## 1. Product at a glance

Souly is an AI-assisted analytics workspace that helps people turn business data files into inspectable analysis, charts, dashboards, and reports. A user uploads structured data, asks a question in natural language, and receives an answer backed by a SQL query that the application validates and executes against PostgreSQL.

Souly is designed around a clear trust boundary:

**AI proposes. The backend validates and executes. The database supplies the numbers. The user reviews and decides.**

The model does not receive database credentials and does not execute SQL. Generated SQL is treated as untrusted input, independently checked by the backend, and executed through a read-only path with safety limits. Results, summaries, charts, and evidence are made available for review and reuse.

## 2. The problem

Business teams often have useful information in CSV and Excel exports but cannot quickly turn it into a reliable answer. They may need to wait for someone who knows SQL, move between tools to create charts and reports, or rely on a general-purpose chatbot that can produce plausible but unsupported numbers.

The underlying problem is not simply writing SQL. It is helping users obtain an answer that is:
- relevant to the business question;
- calculated from the uploaded data rather than invented by a model;
- inspectable through the query, results, and supporting evidence;
- reusable in dashboards and reports; and
- handled within clear data-access and execution boundaries.

## 3. Target users

The following audience positioning is a product hypothesis based on the workflows and capabilities implemented. It is not a claim that customer interviews or market validation have been completed.

### Primary audience — Business analysts

People who work with operational or business datasets, need to answer ad-hoc questions, and prepare findings for stakeholders. They benefit from natural-language analysis while retaining access to SQL, result rows, evidence, and exportable deliverables.

### Secondary audience — Founders and business operators

People in small teams who need to understand sales, operations, or other business data without writing SQL for every question. They need a quick first pass and a way to inspect the numbers before acting on them.

### Supporting users — Reviewers and workspace administrators

- **Analytical reviewers** inspect SQL, results, evidence, and answer quality; they can contribute human evaluation.
- **Workspace administrators** manage membership, roles, and access boundaries.

These personas and audience priorities remain hypotheses until validated through user research.

## 4. Product vision

Make a trustworthy AI analyst available wherever business data lives in structured files: ask a question, inspect the verified result and its evidence, and turn useful analysis into a dashboard or report without losing traceability.

## 5. Core user experience

The main product journey is:

1. **Upload** — Add a supported CSV, Excel, or JSON dataset.
2. **Understand the data** — Souly ingests the file, detects schema information, profiles columns, and makes the dataset available for analysis.
3. **Ask** — The user asks a business question in natural language.
4. **Plan and generate** — The AI-assisted pipeline creates an analysis plan and proposes SQL.
5. **Validate** — Backend validation checks the SQL against allowed query rules and the selected dataset or data model.
6. **Execute** — The backend runs the accepted query through a read-only execution path with configured limits.
7. **Review** — The user can inspect results, SQL, charts, summaries, insights, and evidence.
8. **Reuse** — Completed analyses can be used in conversations, dashboards, and reports, and exported where supported.

## 6. Main product capabilities

| Capability | Product value | Implementation / verification note |
|---|---|---|
| CSV, Excel, and JSON ingestion | Bring common structured business files into one workspace | Implemented; consult the feature register for verification detail |
| Data profiling and schema handling | Understand columns and data quality before analysis | Implemented |
| Natural-language analysis | Ask business questions without manually writing every query | Implemented; live-model behavior is not equivalent to a complete quality benchmark |
| SQL generation and validation | Convert a question into a constrained, inspectable query | Implemented; SQL safety is independently enforced by backend code |
| Read-only SQL execution | Calculate answers from database results while protecting source data | Implemented with execution safeguards |
| Evidence-backed insights | Review the data supporting generated findings | Implemented; quality still requires evaluation and human review |
| Charts and visual summaries | Understand results visually | Implemented |
| Conversations and follow-ups | Continue analysis with bounded conversational context | Implemented |
| Data models and multi-table analysis | Analyze related datasets through accepted relationships | Implemented; verify individual workflows against the feature register |
| Dashboards | Organize and revisit completed analyses | Implemented; some builder workflows require further verification |
| Reports and exports | Turn analyses into stakeholder-ready deliverables | Report builder and PDF/PPTX export paths are implemented; end-to-end status is tracked separately |
| Statistical anomaly detection | Identify unusual metric behavior over time | Implemented using statistical methods, not an LLM |
| Human review | Capture reviewer judgments on completed analyses | Implemented |
| AI observability | Inspect AI execution traces and operational behavior | Langfuse Cloud monitoring is working in the user's verified setup; availability depends on environment configuration |

## 7. AI quality, evaluation, and monitoring

Souly uses multiple complementary mechanisms. They answer different questions and should not be described as one interchangeable accuracy score.

### Programmatic evaluation

A deterministic evaluation suite contains **60 golden cases** across core analysis, multi-table analysis, and adversarial scenarios. It checks pipeline behavior such as SQL validity, execution, result matching, clarification behavior, unsafe-query rejection, and evidence grounding. The suite uses scripted providers for reproducibility; it tests pipeline guarantees and regressions, not live model quality by itself.

### LLM-as-a-Judge

An advisory LLM evaluation layer scores generated answer text against a defined rubric, including factual accuracy, relevance, evidence groundedness, completeness where a reference answer exists, and clarity. Deterministic safeguards independently re-check numeric claims and unsupported claims. Judge output is advisory and is not treated as ground truth or as a standalone product accuracy metric.

### Human evaluation

Reviewers can assess completed analyses using the verdicts **correct**, **partially correct**, **incorrect**, or **cannot determine**, with a quality rating and optional feedback. Human review is an independent quality signal, not an automatic rewrite of the analysis.

### Langfuse monitoring and observability

Langfuse Cloud is integrated and working in the user's verified environment for AI monitoring and trace inspection. The instrumentation is designed to make analysis execution and AI-related steps observable. Langfuse configuration is environment-dependent; an environment without the required configuration may run without tracing. Monitoring does not itself certify that an answer is correct.

**Together:** programmatic evaluation checks deterministic behavior, LLM-as-a-Judge provides an additional rubric-based assessment, human evaluation captures reviewer judgment, and Langfuse supports operational observability.

## 8. Product principles

1. **AI proposes; application code enforces.** Model output is untrusted until it passes backend validation.
2. **Numbers come from execution.** Reported numeric results must be grounded in executed query results, not model memory.
3. **Evidence remains inspectable.** Users should be able to review the SQL, result, and supporting evidence.
4. **Read-only by default.** AI analysis does not silently modify uploaded source data.
5. **Access is enforced server-side.** Workspace isolation must not depend on frontend visibility.
6. **Uncertainty is explicit.** Statistical anomalies and possible explanations are not proof of causation.
7. **Evaluation signals stay distinct.** Programmatic checks, judge scores, human reviews, and monitoring traces serve different purposes.
8. **Degrade honestly.** Missing provider or observability configuration should produce a clear unavailable or untraced state, not fabricated success.

## 9. Scope boundaries

### In the current product scope

- Structured-file ingestion and dataset profiling.
- Natural-language analysis through a validated, read-only SQL pipeline.
- Result review, charts, insights, and evidence.
- Conversations and follow-up analysis.
- Data models and multi-table analysis.
- Dashboards, reports, and supported exports.
- Statistical anomaly detection.
- Programmatic evaluation, LLM-as-a-Judge, human evaluation, and Langfuse monitoring.

### Not part of the current architecture

- **RAG or a vector database:** the current analytics workflow operates on structured data stored in PostgreSQL; it is not a RAG-first product.
- **LangChain or LangGraph orchestration:** these are not required by the current implementation and are not part of the chosen architecture.
- **Autonomous source-data modification:** AI-generated changes to original datasets are not part of the current product behavior.
- **A claim of public production availability:** the repository audit identified the product as pre-launch; a public production deployment must not be implied.

Features such as reliable token streaming and a controlled data-repair workflow have been treated as future work in the existing PRD.

## 10. Success measures

The following are proposed product measures, not measured production outcomes. No customer adoption, revenue, production baseline, or achieved improvement is claimed here.

| Measure | Definition / purpose |
|---|---|
| Weekly Successfully Completed Analyses | Candidate North Star: count of analyses successfully completed during a week |
| Analysis completion rate | Completed analysis requests divided by eligible analysis requests |
| Time to first verified answer | Time from a user's first eligible question to a completed verified analysis |
| Upload success rate | Successful dataset ingestions divided by upload attempts |
| Analysis reuse rate | Share of completed analyses later reopened, exported, or added to a dashboard/report |
| Evidence review rate | Share of completed analyses where users inspect SQL or evidence |
| Human review coverage | Share of eligible completed analyses receiving a human evaluation |
| Unsafe-query rejection rate | Share of identified unsafe SQL proposals rejected by validation |
| Evaluation-suite pass rate | Pass rate for the deterministic golden evaluation suite, tracked by version |
| Provider and pipeline reliability | AI provider errors, analysis failures, and latency, monitored over time |

The candidate North Star and supporting measures require event definitions, instrumentation, baselines, and validation before targets are set.

## 11. Key risks and mitigations

| Risk | Product / technical mitigation |
|---|---|
| AI proposes unsafe SQL | Parse and validate SQL independently; enforce read-only execution and resource limits |
| Answer is safe but answers the wrong question | Clarification behavior, visible SQL/results, programmatic evaluation, and human review |
| Narrative contains unsupported claims | Evidence checks and deterministic safeguards; keep reviewer judgment available |
| Users mistake anomaly detection for causation | Explain the statistical method, baseline, and limitations |
| Workspace data is exposed across users | Server-side authorization and workspace-scoped resource access |
| Monitoring is mistaken for quality assurance | Explain that Langfuse traces execution; evaluation and review assess answer quality |
| Evaluation scores are overinterpreted | Keep programmatic, LLM-judge, and human results separate; do not present judge scores as accuracy |
| Pre-launch readiness is overstated | Track production deployment, live integrations, and end-to-end verification separately |

## 12. Open product questions

1. Validate the primary audience and highest-value workflows through user interviews.
2. Establish production event instrumentation and baseline metrics before setting KPI targets.
3. Complete end-to-end verification of dashboard-builder and report workflows.
4. Confirm deployment configuration for Langfuse in each target environment.
5. Define the release criteria for any future streaming or controlled data-repair work.

## 13. Related documentation

- [Master PRD](PRD/Souly_PRD.md)
- [Evaluation Framework](../testing/EVALUATION.md)
- [AI Architecture](../architecture/AI.md)
- [Feature Implementation & Verification Register](FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md)
