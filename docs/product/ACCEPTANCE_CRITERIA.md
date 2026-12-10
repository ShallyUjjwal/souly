# Souly — Acceptance Criteria

**Purpose:** Define clear, testable conditions for the main Souly workflows.  
**Audience:** Product, design, engineering, and QA.  
**Source:** Current product scope, Master PRD, and User Stories.

These criteria describe intended product behaviour. They are not a claim that every scenario has passed end-to-end testing. Verification status is tracked separately in the [Feature Implementation & Verification Register](FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md).

## 1. Dataset onboarding

### AC-01 — Upload supported files
- Given a user is signed in and can access dataset upload,
- When they upload a supported CSV, Excel, or JSON file,
- Then Souly should accept the file and make the processed dataset available.
- And if the file is invalid or unsupported, Souly should show a clear error without presenting it as successfully imported.

### AC-02 — Process Excel workbooks
- Given a user uploads a valid Excel workbook,
- When the workbook contains one or more supported sheets,
- Then Souly should process the supported sheets and make the resulting data available for inspection.
- And processing errors should be communicated clearly.

### AC-03 — Preview and understand a dataset
- Given a dataset has been uploaded,
- When the user opens its preview,
- Then Souly should display available rows and relevant column or schema information.
- And the preview should not modify the source data.

## 2. Natural-language analysis

### AC-04 — Ask a question
- Given a user has access to a dataset,
- When they submit a question about that dataset,
- Then Souly should attempt to interpret the request and return an analysis response.
- And if the question cannot be answered from the available data, Souly should communicate the limitation rather than inventing a result.

### AC-05 — Generate and validate SQL
- Given Souly has interpreted a supported analysis request,
- When it generates SQL,
- Then the query must pass the server-side validation rules before execution.
- And queries that violate read-only, table-access, or other configured restrictions must be rejected.

### AC-06 — Execute analysis safely
- Given a query has passed validation,
- When Souly executes it,
- Then execution must use the configured read-only safeguards and result limits.
- And a failed or rejected query must not be presented as a successful analysis.

### AC-07 — Present results and evidence
- Given an analysis query completes successfully,
- When Souly presents the answer,
- Then the response should reflect the returned data and provide supporting evidence where available.
- And any chart shown should represent the underlying result accurately.
- And the system should not present unsupported values as facts.

### AC-08 — Continue an analysis conversation
- Given a user has an existing analysis conversation,
- When they ask a follow-up question,
- Then Souly should use the supported conversation context to interpret the follow-up.
- And it should make clear when required context or data is unavailable.

### AC-09 — Analyse related datasets
- Given a user has access to multiple related datasets,
- When they ask a question that requires more than one dataset,
- Then Souly should use only valid, supported relationships for the analysis.
- And it should not silently treat unrelated datasets as joined data.

## 3. Trust, evaluation, and monitoring

### AC-10 — Review analysis evidence
- Given an analysis has been completed,
- When a reviewer opens its details,
- Then the reviewer should be able to inspect the available result and supporting evidence.
- And the reviewer should be able to distinguish missing evidence from a verified result.

### AC-11 — Submit a human evaluation
- Given a reviewer has permission to evaluate an analysis,
- When they submit a verdict,
- Then Souly should record the selected verdict against the relevant analysis.
- And the review should be reflected in the appropriate review workflow.

### AC-12 — Run programmatic evaluations
- Given the evaluation suite and its test environment are configured,
- When the programmatic evaluation suite runs,
- Then it should report pass/fail outcomes for its defined cases.
- And the results should be reproducible for the same controlled inputs and configuration.

### AC-13 — Run LLM-as-a-Judge evaluation
- Given the judge evaluation is enabled and a supported provider is available,
- When an eligible analysis is evaluated,
- Then the judge should return a structured assessment using the configured rubric.
- And provider failures or invalid judge output should be treated as unscored, not as a successful evaluation.

### AC-14 — Monitor AI analysis with Langfuse
- Given Langfuse credentials and tracing configuration are available in the running environment,
- When an analysis workflow runs,
- Then the configured trace and observations should be sent to Langfuse.
- And sensitive values covered by the masking rules should not be exposed in captured trace content.
- And if tracing is unavailable, the core analysis workflow should follow the configured best-effort behaviour.

## 4. Dashboards, reports, and anomalies

### AC-15 — Save and revisit dashboard analyses
- Given a user has permission to use dashboards,
- When they save a supported analysis to a dashboard,
- Then the dashboard should display the saved item and its available result.
- And access should follow workspace permissions.

### AC-16 — Create a dashboard with assistance
- Given the dashboard assistance feature is enabled and the required data is available,
- When a user requests dashboard assistance,
- Then Souly should present a proposed dashboard or supported next step.
- And the user should be able to identify which parts require review or further configuration.

### AC-17 — Generate a report from saved analyses
- Given a user has eligible saved analysis records,
- When they generate a report,
- Then the report should use the available persisted analysis data.
- And it should not imply that the underlying analysis has been freshly re-run during report rendering.

### AC-18 — Export a report
- Given a report is available and the requested export format is supported,
- When the user selects PDF or PPTX export,
- Then Souly should generate a file in the selected format.
- And if export fails, the user should receive a clear failure state.

### AC-19 — Identify potential anomalies
- Given a dataset is eligible for anomaly analysis,
- When the user runs anomaly detection,
- Then Souly should return the anomalies identified by the configured statistical method.
- And the result should not be described as proof of a cause or business issue.

## 5. Workspace and access

### AC-20 — Authenticate and enforce access
- Given a user attempts to access a protected workspace resource,
- When the request is processed,
- Then Souly should validate the user's session and workspace permissions.
- And unauthorised requests must not reveal protected workspace data.

### AC-21 — Use guest access
- Given guest access is enabled and the user meets its configured conditions,
- When they enter the guest experience,
- Then Souly should allow only the features and resources permitted for guest access.
- And disabled or unauthorised guest access must be denied safely.

### AC-22 — Share supported links
- Given a user is allowed to create a supported share link,
- When they create and share it,
- Then access should follow the link's configured permissions and validity rules.
- And users without permission must not gain access to protected information.

### AC-23 — Schedule report delivery
- Given scheduled delivery is enabled and correctly configured,
- When a user creates a valid schedule,
- Then Souly should store the schedule and follow its configured delivery rules.
- And the workflow should report delivery failures rather than treating an attempted send as successful.

## 6. Release and verification guidance

Before a feature is marked fully verified, QA should:
1. Test the expected successful workflow.
2. Test invalid input, permission failures, and relevant boundary conditions.
3. Confirm that errors are clear and do not create misleading success states.
4. Check that data access and read-only safeguards remain enforced.
5. Record the test environment, result, and any known limitation in the verification register.

## Related documents

- [Master PRD](PRD/Souly_PRD.md)
- [Feature Implementation & Verification Register](FEATURE_IMPLEMENTATION_AND_VERIFICATION_REGISTER.md)
- [User Stories](USER_STORIES.md)
- [Product Roadmap](PRODUCT_ROADMAP.md) (to be added)
