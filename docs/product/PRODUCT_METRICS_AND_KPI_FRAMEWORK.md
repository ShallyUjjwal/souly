# Souly — Product Metrics & KPI Framework

**Purpose:** Define how Souly could measure product value, user experience, AI answer quality, and operational reliability.  
**Audience:** Product, engineering, QA, and portfolio reviewers.

## 1. Measurement approach

Souly does not yet have verified production usage baselines or validated business outcomes in the available project audit. This framework therefore defines **proposed metrics**, not achieved results or committed targets.

Measurement should answer four questions:

1. Are users reaching meaningful analysis outcomes?
2. Are AI-generated answers accurate, safe, and understandable?
3. Can users complete important workflows without unnecessary friction?
4. Is the product reliable and responsive enough to trust?

## 2. North Star Metric

### Proposed North Star: Weekly Successful Analysis Users

**Definition:** Number of distinct users in a week who complete at least one successful analysis that returns a valid result and presents it to the user.

A successful analysis should:
- Be associated with an authenticated or explicitly supported guest user.
- Complete the validated, read-only query workflow.
- Return a result successfully.
- Be presented to the user without a system error.

**Why this metric:** Souly's central value is helping users turn business data into usable answers. Counting successful analysis users focuses on realised product value rather than uploads or AI requests alone.

**Important:** This is a proposed metric. Instrumentation, event definitions, and baseline collection must be verified before it can be reported.

## 3. Core product metrics

| Metric | Definition | What it helps answer |
|---|---|---|
| Weekly Successful Analysis Users | Distinct weekly users with at least one successful analysis. | Are users reaching the core product outcome? |
| Analysis Completion Rate | Successful analyses ÷ eligible analysis attempts. | How often does the core workflow complete? |
| Dataset-to-Analysis Conversion | Users who complete an analysis after uploading a dataset ÷ users who upload a dataset. | Do users move from onboarding to value? |
| Repeat Analysis Rate | Users who complete analyses on more than one distinct day in a defined period ÷ users who completed at least one analysis. | Do users return to use Souly? |
| Follow-up Analysis Rate | Conversations with at least one successful follow-up analysis ÷ conversations with an initial successful analysis. | Does the conversation experience support deeper exploration? |
| Report Creation Rate | Eligible users who create at least one report ÷ users who complete an analysis. | Are users turning analysis into a shareable output? |
| Dashboard Save Rate | Eligible users who save an analysis to a dashboard ÷ users who complete an analysis. | Are users finding ongoing value in dashboards? |

## 4. AI quality and trust metrics

| Metric | Definition | Measurement approach |
|---|---|---|
| Programmatic Evaluation Pass Rate | Passed evaluation cases ÷ executed eligible cases. | Existing deterministic evaluation suite; report case coverage and failures alongside the rate. |
| Human Review Correctness Rate | Human-reviewed analyses marked correct ÷ analyses with a final human verdict. | Existing human review workflow; report partially correct, incorrect, and cannot determine separately. |
| LLM Judge Score Distribution | Distribution of structured judge scores across evaluated responses. | Existing opt-in LLM-as-a-Judge workflow; show sample size and unscored cases. |
| SQL Validation Rejection Rate | Rejected generated queries ÷ generated queries submitted for validation. | Application events; interpret with rejection reasons, not as a standalone quality score. |
| Unsupported Claim Rate | Reviewed responses containing unsupported factual claims ÷ reviewed responses. | Human review rubric or a separately validated audit process. |
| Evidence Coverage | Analyses with the required supporting evidence ÷ eligible completed analyses. | Define evidence requirements by analysis type before measurement. |

**Interpretation notes**
- Programmatic evaluation measures defined test cases, not all real-world model behaviour.
- LLM-as-a-Judge is a complementary signal, not ground truth.
- Human review results depend on reviewer consistency and sample selection.
- Langfuse traces provide observability; trace volume or successful trace delivery is not itself an AI quality score.

## 5. Reliability and performance metrics

| Metric | Definition | Why it matters |
|---|---|---|
| Analysis API Success Rate | Successful analysis requests ÷ eligible analysis requests. | Indicates workflow availability. |
| Analysis Latency (p50 / p95) | Median and 95th-percentile elapsed time from accepted request to completed response. | Captures typical and slower user experiences. |
| SQL Execution Failure Rate | Failed SQL executions ÷ SQL execution attempts. | Highlights query and data-related failures. |
| Report Generation Success Rate | Successfully generated reports ÷ report generation attempts. | Measures reporting reliability. |
| Export Success Rate | Successful PDF/PPTX exports ÷ export attempts. | Measures the reliability of report delivery formats. |
| Background Delivery Success Rate | Successfully delivered scheduled reports ÷ delivery attempts. | Relevant only after scheduled delivery is fully configured and verified. |
| Observability Coverage | Eligible analysis workflows with the expected trace data ÷ eligible workflows. | Shows whether operators can investigate system behaviour. |

Latency should be segmented by workflow type and, where useful, provider/model. Avoid reporting a single average that hides slow requests.

## 6. Onboarding and usability metrics

Potential measures for validating the onboarding journey:

- Upload success rate by file format.
- Time from successful upload to first successful analysis.
- Dataset preview usage and failure rate.
- Percentage of users who abandon the journey after upload.
- User-reported ease of asking a question and understanding the result.

Combine quantitative events with interviews and usability testing. Event counts alone do not explain why users struggle.

## 7. Guardrail metrics

Growth or usage should not come at the expense of safety and trust.

| Guardrail | What to monitor |
|---|---|
| Unauthorised access incidents | Confirmed access-control failures and security reports. |
| Unsafe query execution | Any query execution that violates the intended read-only restrictions. |
| Data exposure | Confirmed leakage of protected data or sensitive values in logs/traces. |
| Misleading answer reports | User or reviewer reports of incorrect or unsupported answers. |
| Evaluation regressions | Material drops in programmatic or human-reviewed quality. |
| Operational failures | Repeated API, database, report, or export failures. |

Security incidents and unsafe query execution should be investigated individually; a low aggregate rate must not be used to dismiss a confirmed incident.

## 8. Instrumentation requirements

Before publishing dashboards or KPI reports, define and validate events such as:

- dataset_upload_started
- dataset_upload_succeeded
- dataset_upload_failed
- analysis_requested
- analysis_succeeded
- analysis_failed
- sql_validation_rejected
- analysis_followup_succeeded
- human_review_submitted
- report_created
- report_export_succeeded
- report_export_failed
- dashboard_analysis_saved

For each event, document:
- Trigger and success/failure definition.
- Timestamp and correlation identifier.
- User/workspace identifiers in privacy-safe form.
- Relevant workflow type and outcome.
- Data retention and access rules.

Do not put raw dataset contents, credentials, or unnecessary personal information into analytics events or traces. Reconcile product analytics events with backend records so that success metrics cannot be inflated by duplicate or incomplete client events.

## 9. Baseline and target-setting plan

1. Confirm event definitions and ensure the application emits the required events.
2. Validate event accuracy against backend records and manual test scenarios.
3. Collect an initial baseline over a representative usage period after deployment.
4. Segment results by workflow, file type, and user type where sample sizes permit.
5. Set targets only after the baseline and user needs are understood.
6. Review quality and safety guardrails alongside adoption and engagement metrics.

No numeric targets are assigned in this document because verified usage baselines and validated business objectives are not yet available.

## 10. Review cadence

A proposed operating rhythm, once sufficient usage data exists:

- **Weekly:** core workflow completion, failures, latency, and operational incidents.
- **Monthly:** repeat usage, onboarding conversion, reporting adoption, and evaluation trends.
- **Before each release:** regression evaluation, security checks, and relevant workflow acceptance tests.

## Related documents

- [Product Overview](PRODUCT.md)
- [Master PRD](PRD/Souly_PRD.md)
- [Feature Implementation & Verification Register](FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md)
- [Product Roadmap](PRODUCT_ROADMAP.md)
- [Acceptance Criteria](ACCEPTANCE_CRITERIA.md)
