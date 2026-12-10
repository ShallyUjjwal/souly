# Souly — User Stories

**Purpose:** Describe the main user needs Souly is intended to support.  
**Source:** Current product scope and the simplified Master PRD.  
**Note:** These stories are product-planning artifacts, not evidence of validated customer demand. Persona assumptions remain hypotheses.

## Priority guide

- **Must:** Core workflow needed to deliver the product's primary value.
- **Should:** Important supporting capability that improves usefulness or trust.
- **Could:** Additional capability or future enhancement; not required for the core workflow.

## Epic 1 — Dataset onboarding

| ID | User story | Priority | Product status |
|---|---|---|---|
| US-01 | As a business analyst, I want to upload a CSV, Excel, or JSON file so that I can analyse my business data in Souly. | Must | Implemented; recorded verification |
| US-02 | As a business analyst, I want Souly to process multiple sheets in an Excel workbook so that related data is available for analysis. | Should | Implemented; recorded verification |
| US-03 | As a business analyst, I want to preview uploaded data and understand its columns and structure so that I can check it before asking questions. | Must | Implemented; recorded verification |
| US-04 | As a business analyst, I want Souly to identify data types and useful dataset relationships so that I can work with data without manually defining every detail. | Should | Implemented; partially verified |

## Epic 2 — Ask questions and analyse data

| ID | User story | Priority | Product status |
|---|---|---|---|
| US-05 | As a business analyst, I want to ask questions in natural language so that I can explore data without writing SQL myself. | Must | Implemented; partially verified |
| US-06 | As a business analyst, I want Souly to generate a query plan and SQL for my question so that the requested analysis can be performed. | Must | Implemented; partially verified |
| US-07 | As a workspace user, I want generated SQL to be validated and executed with read-only safeguards so that analysis does not modify my data. | Must | Implemented; security tests recorded |
| US-08 | As a business analyst, I want results to include supporting evidence and suitable charts so that I can understand the answer and inspect the underlying numbers. | Must | Implemented; partially verified |
| US-09 | As a business analyst, I want to ask follow-up questions in the same conversation so that I can investigate a topic without restarting each time. | Should | Implemented; partially verified |
| US-10 | As a business analyst, I want to analyse related datasets together so that I can answer questions that involve more than one table. | Should | Implemented; partially verified |

## Epic 3 — Trust, quality, and review

| ID | User story | Priority | Product status |
|---|---|---|---|
| US-11 | As a reviewer, I want to inspect the analysis result and its supporting evidence so that I can judge whether the answer is reliable. | Must | Implemented; partially verified |
| US-12 | As a reviewer, I want to submit a human evaluation verdict so that incorrect or incomplete AI answers can be identified. | Should | Implemented; owner-confirmed workflow |
| US-13 | As a product or engineering owner, I want repeatable programmatic evaluation cases so that changes to the analysis pipeline can be checked for regressions. | Should | Implemented; 60-case suite documented |
| US-14 | As a product or engineering owner, I want an LLM-as-a-Judge evaluation option so that responses can receive structured quality assessments in addition to deterministic checks. | Should | Implemented; provider-backed evaluation is opt-in |
| US-15 | As an operator, I want analysis traces and provider-call observations in Langfuse so that I can monitor the AI workflow and investigate failures or latency. | Should | Working in the owner's verified environment; deployment configuration-dependent |

## Epic 4 — Dashboards and reports

| ID | User story | Priority | Product status |
|---|---|---|---|
| US-16 | As a business analyst, I want to save useful analyses to a dashboard so that I can revisit important results together. | Should | Implemented; partially verified |
| US-17 | As a business analyst, I want assistance creating a dashboard from my data and analysis needs so that I can organise insights more quickly. | Could | Partially implemented; not fully verified |
| US-18 | As a business analyst, I want to create a report from saved analysis results so that I can communicate findings in a structured format. | Should | Implemented; partially verified |
| US-19 | As a business analyst, I want to export a report to PDF or PPTX so that I can share findings outside Souly. | Should | Implemented; recorded export verification |
| US-20 | As a business analyst, I want to identify unusual patterns in my data so that I can investigate potential anomalies. | Could | Implemented; partially verified |

## Epic 5 — Workspace and access

| ID | User story | Priority | Product status |
|---|---|---|---|
| US-21 | As a workspace user, I want secure sign-in and workspace-level access controls so that my data and analyses are available only to authorised users. | Must | Implemented; recorded verification |
| US-22 | As a guest user, I want to access the supported guest experience so that I can try or use permitted features without a standard workspace account. | Could | Implemented behind a feature flag; recorded verification |
| US-23 | As a workspace user, I want to share supported analysis or report links so that others can review the information. | Could | Implemented; partially verified |
| US-24 | As a workspace owner, I want scheduled report delivery so that recurring updates can reach their intended audience without manual effort. | Could | Partially implemented; end-to-end delivery not verified |

## Product implications

1. **Protect the core loop:** onboarding data, asking a question, validating and executing analysis, and presenting evidence are the central user journey.
2. **Make trust visible:** users and reviewers need access to supporting evidence, safe query handling, and clear evaluation workflows.
3. **Treat advanced workflows carefully:** dashboard assistance, anomaly investigations, guest access, sharing, and scheduled delivery should not be presented as equally mature as the core analysis workflow.
4. **Validate the hypotheses:** interview business analysts and business operators to confirm which jobs, pain points, and priorities matter most.

## Related documents

- [Product Overview](PRODUCT.md)
- [Master PRD](PRD/Souly_PRD.md)
- [Feature Implementation & Verification Register](FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md)
- [User Personas](USER_PERSONAS.md)
- [Customer Journey Maps](CUSTOMER_JOURNEY_MAPS.md)
