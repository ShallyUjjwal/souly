# Souly — Customer Journey Maps

| | |
|---|---|
| **Document type** | Customer Journey Maps |
| **Product** | Souly — AI-assisted data analysis workspace |
| **Audience** | Product, design, engineering, and portfolio reviewers |
| **Status** | Working journey maps based on intended product workflows |
| **Last reviewed** | 2026-12-10 |
| **Related documents** | [Product Overview](PRODUCT.md) · [User Personas](USER_PERSONAS.md) |

## 1. Purpose

These journey maps describe how key users may move from a business question to an analysis they can inspect and reuse. They help identify user needs, friction, and opportunities across the experience.

**Research note:** These are hypothesis-based journeys derived from Souly's product workflow and working personas. They are not validated through customer interviews or observed usability sessions.

## 2. Primary journey — Maya, Business Analyst

**Scenario:** Maya receives a business question and needs to analyze a dataset and share a reliable finding with stakeholders.

| Stage | User actions | User questions / needs | Potential friction | Product opportunity |
|---|---|---|---|---|
| 1. Start | Opens Souly and selects or uploads a dataset | “Can I use the data I already have?” | Unsupported or poorly structured files; uncertainty about upload requirements | Explain supported formats and upload requirements clearly |
| 2. Understand | Reviews dataset profile, schema, and preview | “Does this dataset contain the fields I need?” | Unclear column names, missing values, or unfamiliar data | Make profiling and previews easy to understand |
| 3. Ask | Enters a business question | “Can I ask this in ordinary language?” | Ambiguous questions or missing context | Offer clarification and examples without forcing users to learn SQL |
| 4. Analyze | Waits while Souly plans, generates, validates, and executes the query | “Is the result based on my data?” | Model latency, provider errors, or a rejected query | Show clear progress and understandable error or clarification states |
| 5. Review | Inspects answer, SQL, result, chart, and evidence | “Can I trust these numbers?” | Unsupported narrative or incomplete answers | Keep evidence accessible and make limitations visible |
| 6. Continue | Asks a follow-up or explores another dimension | “Can I investigate this further?” | Context loss or a multi-part question not fully answered | Preserve useful context and make missing dimensions clear |
| 7. Share / reuse | Adds analysis to a dashboard or report and exports it where supported | “Can I present this to my stakeholders?” | Report layout or dashboard workflow may require extra effort | Make reuse and export straightforward and reliable |

**Desired outcome:** Maya reaches an answer grounded in executed data, can inspect its supporting evidence, and can reuse the analysis in a stakeholder deliverable.

## 3. Secondary journey — Arjun, Founder / Business Operator

**Scenario:** Arjun wants to understand a change in business performance but does not have time to prepare a manual spreadsheet analysis.

| Stage | User actions | User questions / needs | Potential friction | Product opportunity |
|---|---|---|---|---|
| 1. Identify a question | Notices a change or has a business concern | “What changed in my business?” | Does not know which metric or dataset to start with | Provide a clear starting point and example questions |
| 2. Bring data | Uploads an available CSV, Excel, or JSON file | “Can I use this export?” | File format or data structure issues | Explain upload outcomes and dataset readiness |
| 3. Ask simply | Writes the question in everyday language | “Can Souly understand what I mean?” | Business terms may be ambiguous or absent from column names | Ask for clarification when needed |
| 4. Understand results | Reviews the answer and chart | “What does this mean?” | Technical language or too much detail | Lead with a concise answer and explain the supporting figures |
| 5. Check confidence | Opens supporting results or evidence | “Where did this number come from?” | User may not understand SQL or query output | Present evidence in accessible language while keeping SQL available |
| 6. Take the next step | Saves, revisits, or shares useful analysis | “How can I use this with my team?” | Reuse and sharing may take additional steps | Improve report and dashboard workflows |

**Desired outcome:** Arjun can explore business data independently and understand the basis and limitations of the answer before acting on it.

## 4. Supporting journey — Priya, Analytical Reviewer

**Scenario:** Priya reviews an AI-assisted analysis before a colleague relies on or shares its findings.

| Stage | User actions | User questions / needs | Potential friction | Product opportunity |
|---|---|---|---|---|
| 1. Open analysis | Opens a completed analysis | “What question was asked?” | Missing context about the original request | Keep the question and analysis context visible |
| 2. Inspect calculation | Reviews SQL and executed results | “Does the query match the question?” | Complex SQL or unfamiliar result structure | Make query and result inspection clear |
| 3. Check evidence | Compares narrative claims with supporting data | “Are the conclusions supported?” | Unsupported explanations or incomplete evidence | Distinguish calculated facts from interpretation |
| 4. Record review | Selects a review verdict and adds feedback | “How do I record my assessment?” | Inconsistent criteria or insufficient review context | Use consistent verdicts and capture useful feedback |
| 5. Support improvement | Review data informs quality assessment | “Are recurring issues visible?” | Small or biased review samples | Track review coverage and recurring issue categories |

**Desired outcome:** Priya can assess an answer using its evidence and record a consistent human-review decision.

## 5. Cross-journey themes

| Theme | User need | Product response |
|---|---|---|
| Easy start | Use existing structured business files | CSV, Excel, and JSON ingestion |
| Clear understanding | Know whether data is ready for analysis | Dataset profiling, schema, and preview |
| Natural interaction | Ask business questions without writing SQL manually | Natural-language analysis |
| Trust | Know where figures come from | Backend SQL validation, read-only execution, visible results and evidence |
| Recovery | Understand when a question cannot be answered | Clarification and clear error states |
| Reuse | Carry findings into ongoing work | Conversations, dashboards, reports, and exports |
| Quality | Identify incomplete or incorrect answers | Programmatic evaluation, LLM-as-a-Judge, and human review |
| Operational visibility | Understand AI execution behavior | Langfuse monitoring when configured |

## 6. Key friction points to prioritize

1. **Ambiguous questions:** Help users clarify intent before an incorrect analysis is produced.
2. **Complex questions:** Check that all requested dimensions are addressed, rather than silently omitting part of a request.
3. **Trust and interpretation:** Keep evidence visible and prevent unsupported claims in AI-generated summaries.
4. **Long-running analysis:** Provide clear progress and failure feedback when provider calls take time or fail.
5. **Report reliability:** Verify the complete report-generation and editing journey before treating it as a dependable workflow.
6. **First-time experience:** Make file requirements, dataset readiness, and example questions easy to understand.

## 7. Opportunities for future research

Validate these journeys by observing representative users completing realistic tasks. Useful research activities include:

- Ask a business analyst to upload a real, non-sensitive dataset and answer a stakeholder question.
- Ask a business operator to investigate a simple business metric without help from an analyst.
- Ask a reviewer to assess an answer using SQL, results, and evidence.
- Observe where users hesitate, ask for help, abandon a task, or misunderstand a result.
- Measure task completion, time to first useful answer, clarification frequency, and confidence in the result.

Do not treat the journey stages or friction points as measured user behavior until research has been conducted.

## 8. Related documents

- [Product Overview](PRODUCT.md)
- [Master PRD](PRD/Souly_PRD.md)
- [User Personas](USER_PERSONAS.md)
- [User Stories](USER_STORIES.md)
- [Feature Implementation & Verification Register](FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md)
