# Souly AI Validation Architecture Audit

**Date:** 2026-11-22  
**Scope:** `backend/app/` SQL generation, planning, validation, execution, result processing, insights, evidence, authorization and relevant API schemas/routes.  
**Method:** Static code inspection only. No application code was changed, no tests were run, no packages were installed, no migrations or database changes were made, and no AI provider was called.  
**Evidence rule:** A capability is marked **Implemented** only where the current code enforces it. Comments, docstrings and product documentation are not treated as proof. Runtime-only behaviour is marked separately.

## 1. Executive summary

### The direct answer

**No. Souly does not currently validate whether the generated SQL actually answers the user's question.**

Souly does have a genuine and well-designed **SQL safety boundary**, plus a planning layer that checks whether the *plan* names real dataset columns. But once the AI returns SQL, the backend validates only that it is a single, read-only, correctly-scoped query. It does **not** independently compare the final SQL with the question or plan for:

- the requested metric or aggregation;
- the requested date range or filters;
- the requested grouping dimension;
- the requested sort direction or row limit;
- correct join semantics;
- duplicate handling or NULL handling;
- whether the returned result shape is sufficient to answer the question.

The plan is used as prompt guidance and stored in response metadata. It is not an enforceable contract after SQL generation.

### What is genuinely strong

- SQLGlot AST parsing, not regex matching.
- A read-only statement allow-list, rejection of mutating CTEs, `SELECT INTO`, row locks and multiple statements.
- Table scoping to the selected dataset, schema restrictions, and an accepted-relationship allow-list for multi-table queries.
- A second validation inside the executor, plus a PostgreSQL read-only transaction.
- A statement timeout, row cap and result-size handling.
- Workspace authorization on dataset reads and analysis reads.
- Deterministic result summaries and evidence checks for fabricated numbers and invented columns.
- Evidence checks that reject unsupported numbers in generated insights.

### What is missing

- No post-generation question-to-SQL or plan-to-SQL validator.
- No semantic metric, date, filter, grouping, ordering or aggregation check.
- No independent verification that query results are analytically correct.
- No semantic check that an insight's direction, entity, period or aggregation matches the result.
- No column-level authorization/least-privilege policy.
- No test that a wrong-but-safe SQL query is rejected.

### How to read the findings

- **Code-confirmed:** the branch or absence of a branch is visible in the listed function.
- **Runtime-dependent:** actual PostgreSQL parsing, provider output quality, timeout timing, or data-specific answers need a running database/provider to demonstrate.
- **Not tested in this audit:** the existing test suite was inspected, not executed.

## 2. Existing architecture and execution flow

The single-table analysis flow is orchestrated by `AnalystService.run_plan()` in `backend/app/ai/analyst.py`. Multi-table queries have a parallel orchestration path in `backend/app/data_models/multi_table.py`, but use the same safety validator and executor.

| Stage | File and function | Responsibility | Input → output | Validation? | Failure behaviour |
|---|---|---|---|---|---|
| HTTP entry | `backend/app/routers/analysis.py` → `create_analysis_query()` | Accept question and dataset id; authorize the dataset; invoke orchestration | `dataset_id`, `question` → `AnalysisResponse` | Authorization only (`assert_dataset_access(..., "editor")`) | 404/403 before any AI call |
| Dataset/profile load | `backend/app/ai/analyst.py` → `AnalystService.generate_analysis()` | Load the dataset and profiled schema; require a ready dataset and profile | `dataset_id` → `Dataset`, `DatasetProfileData` | Existence/readiness checks | 404/409, no AI call |
| Analysis planning | `backend/app/analysis/planner.py` → `AnalysisPlanner.plan()`, `plan_deterministic()`, `_reconcile_with_dataset()` | Decide analysis type and columns before SQL; reconcile plan columns against the real profile | question + profile → `AnalysisPlan` | **Yes, for plan columns** | `needs_clarification`, no SQL generated |
| SQL generation | `backend/app/ai/sql_generator.py` → `SQLGenerator.generate()`; `backend/app/ai/prompts.py` → `build_user_prompt()` | Ask the model to express the plan as PostgreSQL | question + context + plan → `SQLGenerationResult` | Prompt instructions only; no code enforcement | `generation_failed` or `needs_clarification` |
| SQL safety validation | `backend/app/services/sql_validation_service.py` → `SQLValidationService.validate()` | Parse and inspect the AST for read-only, table, function, limit and join safety | SQL + expected table(s) → `SQLValidationResult` | **Yes, for safety/scope** | `validation_failed`; nothing executes |
| Execution | `backend/app/services/sql_execution_service.py` → `SQLExecutionService.execute()` / `execute_multi_table()` | Re-validate independently, open a read-only transaction, set timeout/search path, fetch bounded rows | SQL → `AnalysisResult`, `ExecutionMetadata` | **Yes, re-validation** | `execution_failed` (`QUERY_TIMEOUT`, `QUERY_EXECUTION_FAILED`, or blocked) |
| Result processing | `backend/app/services/result_processing_service.py` → `ResultProcessingService.process()` | Convert values to JSON-safe types; infer column types; enforce row/byte bounds | raw columns/rows → `AnalysisResult` | Bounds and conversion only; no semantic validation | truncated/empty result returned normally |
| Response shaping | `backend/app/services/analysis_response_service.py` → `AnalysisResponseService.build()`, `generate_deterministic_summary()` | Build public response; produce a small deterministic summary | `Analysis` → `AnalysisResponse` | Shape-based summary only; no question/plan comparison | completed response, possibly no summary |
| Insight generation | `backend/app/insights/insight_service.py` → `InsightService.generate_insights()` | Ask for business insights; validate numbers/columns; fall back safely | result + context → `BusinessInsightResponse` | **Partial evidence validation** | insight generation can fail without failing the analysis |

### The critical missing link

`AnalystService.run_plan()` does this, in order:

1. `AnalysisPlanner.plan()` returns `plan`.
2. `SQLGenerator.generate(..., plan=plan)` puts that plan into the prompt.
3. `SQLValidationService(dataset.table_name).validate(result.sql)` checks safety only.
4. The SQL executes.
5. `AnalysisResponseService.build()` produces the summary.
6. `InsightService.generate_insights(..., plan=plan)` receives the plan, but uses it for prompt context and follow-up suggestions, not for validating the answer.

There is no call that receives `(question, plan, generated_sql)` and verifies that the SQL implements the plan. The plan's `metric_columns`, `group_by_columns`, `time_column`, `filters`, `comparison_period`, `sort_direction` and `limit` are never compared with the final AST or result.

### Multi-table path

`MultiTableAnalysisService.analyze_model_question()` adds structural protections:

- deterministic scope selection over member tables;
- `JoinPathResolver.resolve()` over only accepted/manual relationships;
- exact accepted join-pair enforcement in `SQLValidationService._check_join_conditions()`;
- multi-table column-existence checking;
- `analyze_fanout()` warnings and possible pre-aggregation;
- re-validation in `SQLExecutionService.execute_multi_table()`.

This is strong **structural** safety. It still does not prove that the selected accepted relationship, join direction or table scope is the semantically correct one for the question. Scope detection defaults to the first member tables when no keyword matches, and `JoinPathResolver` resolves the shortest path; neither is a semantic answer check.

## 3. SQL safety validation inventory

The authoritative safety implementation is `SQLValidationService` in `backend/app/services/sql_validation_service.py`. It is called by `AnalystService.run_plan()` before execution and again by `SQLExecutionService`.

| Check | Implementation | Classification | Evidence / limitation |
|---|---|---|---|
| SQL syntax | `SQLValidationService.validate()` calls `sqlglot.parse(sql, read="postgres")` and maps `SqlglotError` to `PARSE_ERROR` | **Implemented, parse-level only** | SQLGlot parse success is not PostgreSQL execution validity. `SELECT 1/0` passes validation and fails in PostgreSQL (`test_database_error_returns_execution_failed`). A single-table unknown column also reaches execution. |
| Single statement | `validate()` rejects more than one parsed statement with `MULTIPLE_STATEMENTS` | **Implemented** | `SELECT ...; DROP ...` and two SELECTs are rejected. |
| Allowed statement types | `_READ_ONLY_STATEMENT_TYPES = (exp.Select, exp.Union)`; anything else is `NON_READ_ONLY` | **Implemented** | Allow-list, not a block-list. |
| DML/DDL rejection | Top-level type allow-list plus `_MUTATING_NODE_TYPES` walk | **Implemented** | INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT, COPY, CALL are rejected. |
| Data-modifying CTE | `_check_read_only_semantics()` walks for Insert/Update/Delete/Merge nodes | **Implemented** | Rejects `WITH deleted AS (DELETE ... RETURNING *) SELECT ...`. |
| `SELECT INTO` and row locks | `_check_read_only_semantics()` checks `into` and `locks` | **Implemented** | Rejects `SELECT ... INTO` and `FOR UPDATE`. |
| Multiple statements / statement smuggling | `validate()` parses all statements and checks length | **Implemented** | Tested with SELECT then DROP, SELECT then DELETE, and two SELECTs. |
| System schemas | `_SYSTEM_SCHEMAS` and `_check_tables()` | **Implemented** | Rejects `pg_catalog`, `information_schema`, `pg_toast`. |
| Non-public schemas | `_ALLOWED_SCHEMAS = {"public"}` and `_check_tables()` | **Implemented** | Rejects explicit `evil.table`; executor also pins `search_path` to `public`. |
| Table scope / dataset boundary | `_check_tables()` compares against `expected_table_name` or the multi-table `_by_ref` allow-list | **Implemented** | Single-table mode permits only the selected physical table; multi-table mode permits only model tables. |
| Column existence | `_check_columns()` only runs when `_multi_table` is true | **Partial / not implemented for single-table** | Single-table SQL is checked for table name only. A typo column is accepted by validation and fails later in PostgreSQL. Multi-table checks profiled columns, but unqualified names are accepted if they match any allowed table. |
| Column authorization / least privilege | No per-column allow-list or sensitivity policy; `SELECT *` is explicitly allowed | **Not implemented** | `test_select_star_allowed` confirms broad projection. Dataset access grants all columns of that dataset. |
| Dangerous functions | `_check_dangerous_functions()` block-list of filesystem, large-object, dblink, admin, sequence, sleep and advisory-lock functions | **Implemented, block-list not exhaustive** | PostgreSQL has no closed function list; read-only transaction is an additional defense. |
| Explicit oversized `LIMIT` | `_check_result_size()` rejects a literal top-level `Select` limit above `max_query_rows` | **Partial** | Only a top-level `Select` limit is inspected; `UNION` limits and nested limits are not. Executor still caps fetched rows. |
| Read-only execution | `SQLExecutionService._execute_validated()` executes `SET TRANSACTION READ ONLY` | **Implemented** | Independently tested by monkeypatching validation to allow a DELETE; PostgreSQL still blocks it. |
| Execution re-validation | `SQLExecutionService.execute()` and `execute_multi_table()` call `SQLValidationService` again | **Implemented** | No public executor path skips validation. |
| Query timeout | `SET LOCAL statement_timeout = <validated int>`; SQLSTATE `57014` maps to `QUERY_TIMEOUT` | **Implemented** | Config-derived integer, not request input. `test_query_timeout` exercises an expensive self cross-join. |
| Maximum returned rows | `fetchmany(max_query_rows + 1)`; `ResultProcessingService.process()` truncates to `max_rows` | **Implemented** | `truncated=True` is surfaced in metadata and response warnings. |
| Maximum response bytes | `ResultProcessingService.process()` stops adding rows when `max_bytes` would be exceeded | **Partial** | The first row is always retained, even if it alone exceeds `max_bytes`: the guard is `if converted_rows and (...)`. `test_byte_size_truncation` asserts at least one row is kept. |
| SQL injection into the database | AST allow-list and read-only transaction prevent write/other-table SQL; table names come from the database, not user input | **Partial** | The generated SQL is executed as text; literals are model-authored, not parameterized. Prompt-injection through dataset values can influence semantics, although it cannot bypass the write/table AST checks. |
| Self-joins / resource abuse | Single-table mode has no join-condition enforcement | **Not implemented / mitigated only** | `SELECT ... FROM table t0 CROSS JOIN table t1 ...` is valid in single-table mode and is used in the timeout test. The timeout and row cap limit damage, but there is no query-cost or self-join rejection. |

### Important distinction: parseable versus database-valid

`SQLValidationService` proves the SQL is parseable by SQLGlot and safe in the modelled sense. It does not prove PostgreSQL will accept it. In single-table mode it does not pre-check columns, and it does not pre-check expression validity such as `1/0`. Those failures occur at execution and are classified as `execution_failed`, not `validation_failed`.

That is not a security hole (the transaction is read-only), but it is a validation gap: a query can pass the “validated” flag and still be impossible to execute.

## 4. Analytical correctness validation inventory

The requested checks are mapped below to the actual code. “Not implemented” means no backend code compares the final SQL or result with the question/plan; it does not mean every query will be wrong.

| Requested check | Current behaviour | Classification | Code evidence |
|---|---|---|---|
| 1. Requested metric vs selected aggregation | Planner records `metric_columns`, but the final SQL's aggregate/function is never inspected | **Not implemented** | `AnalysisPlanner._reconcile_with_dataset()` only checks column existence. `SQLValidationService` has no metric/aggregate logic. `AnalystService.run_plan()` does not compare `plan.metric_columns` to the AST. |
| 2. Correct column selection | Plan columns are reconciled against the profile; final SQL columns are not compared to them | **Partial for planning, not implemented for final SQL** | `_reconcile_with_dataset()` validates plan names; `_check_columns()` is multi-table-only; single-table SQL may use any column of the table. |
| 3. Date range interpretation | No date-range parser or AST filter check for arbitrary dates | **Not implemented** | `_build_comparison_plan()` only extracts two 4-digit years into a string filter. “February 2024” becomes a KPI plan and the SQL generator may or may not add the date filter. No validator verifies it. |
| 4. Filters and conditions | Plan `filters` are prompt text; final `WHERE`/`HAVING` is not compared | **Not implemented** | `AnalysisPlan.filters` is passed to `_describe_plan()` for prompting. `SQLValidationService` does not accept or inspect a plan. |
| 5. `GROUP BY` dimensions | Plan `group_by_columns` is prompt text; final grouping is not compared | **Not implemented** | Same path: `SQLGenerator.generate(plan=...)` → prompt; no post-generation comparison. |
| 6. JOIN correctness and relationships | Accepted-table and exact accepted-pair enforcement; ambiguity detection; fanout analysis | **Partial — structural safety only** | `JoinPathResolver.resolve()` and `SQLValidationService._check_join_conditions()`. It cannot verify that the accepted relationship is the correct business relationship, that the chosen shortest path is semantically preferable, or that table scope matches the question. |
| 7. NULL handling | Prompt says to handle NULLs; result preserves NULLs; no aggregate/NULL semantic check | **Partial — representation only** | `prompts.py` instructs the model; `ResultProcessingService.to_json_safe()` preserves `None`. No check that `COUNT(*)` vs `COUNT(col)` or SUM/AVG NULL behaviour matches the question. |
| 8. Duplicate counting | No check of row identity or `COUNT` vs `COUNT(DISTINCT ...)` | **Not implemented** | The validator sees columns/functions but has no semantic count policy. `COUNT(*)` and `COUNT(DISTINCT customer_id)` both pass. |
| 9. Currency and unit interpretation | No unit/currency metadata on measures; the visualizer merely avoids inventing a currency symbol | **Not implemented** | `AnalysisResult`/`AnalysisPlan` carry no unit. `VisualizationRecommender` may avoid a currency assumption, but nothing prevents summing mixed units or labelling a value incorrectly. |
| 10. Comparison periods | Comparison plan may contain `comparison_period` and a year filter, but SQL is not checked | **Not implemented** | `_build_comparison_plan()` creates `filters=["year IN (...)"]`; no validator enforces it. A generated query can omit one or both years. |
| 11. Ambiguous business terminology | Deterministic keyword planner and some clarification paths; only `profit` and `margin` are recognized as derivable | **Partial** | `plan_deterministic()` and `_DERIVABLE_METRICS`; no business glossary, metric definitions or semantic layer. Unknown terms generally go to AI planning or clarification. |
| 12. Result sufficient to answer | Empty/truncated are surfaced, but no check of expected shape, date coverage, row count or required dimensions | **Not implemented** | `AnalysisResponseService.build()` marks `empty`/`truncated`/`complete`; `InsightService` skips AI on empty. Neither asks whether the result can answer the question. |

### Concrete SQL that passes every current safety check but can answer the wrong question

These examples assume the same sales table used throughout the repository tests: `order_date`, `region`, `product`, `revenue`, `cost`.

| # | User question | SQL that passes validation | Incorrect answer the user can receive | Why the safety checks miss it |
|---|---|---|---|---|
| 1 | “What is total revenue?” | `SELECT SUM(cost) AS total_revenue FROM "souly_dataset_x"` | Validator accepts it; result is cost, but the alias and deterministic summary call it revenue. | The validator checks the table and read-only shape, not the requested metric. `plan.metric_columns` is not compared to the AST. |
| 2 | “What was revenue in February 2024?” | `SELECT SUM(revenue) AS total FROM "souly_dataset_x"` | All-time revenue, not February revenue. | No date-range parser or `WHERE`-filter enforcement. The planner may produce a KPI plan with only `metric_columns=["revenue"]`; the SQL generator is trusted to add the date predicate. |
| 3 | “Which region has the lowest revenue?” | `SELECT region, SUM(revenue) AS revenue FROM "souly_dataset_x" GROUP BY region` | Correct values for all regions, but no ordering/limit; the deterministic summary says “North has the highest reported revenue…” even though the question asked for the lowest. | No comparison of plan `sort_direction="asc", limit=1` to SQL. `generate_deterministic_summary()` always ranks descending and is not passed the plan. |

Additional realistic variants:

- “How many customers?” → `COUNT(*)` instead of `COUNT(DISTINCT customer_id)`.
- “Compare 2023 and 2024 revenue.” → SQL includes only 2024, or omits the year filter entirely.
- “Show monthly revenue by product.” → SQL groups only by month.
- “What is average order value?” → SQL sums revenue instead of averaging per order.
- “Which product has the highest margin?” → SQL sums revenue and calls it margin; only `profit`/`margin` derivations are recognized for plan columns, not for final SQL semantics.

### The plan is not an executable contract

`AnalysisPlan` in `backend/app/analysis/schemas.py` already models `metric_columns`, `group_by_columns`, `time_column`, `time_granularity`, `filters`, `comparison_period`, `sort_direction` and `limit`. That is a good foundation. The gap is enforcement, not missing concepts.

`AnalysisResponseService.build()` receives `full_plan`, but only `VisualizationRecommender.recommend(..., plan=full_plan)` uses it. `generate_deterministic_summary(result)` receives only the result. This is a code-confirmed reason the summary can contradict the question.

## 5. Result validation inventory

The result layer validates **bounds and serialization**, not analytical correctness.

| Area | Current behaviour | Classification | Evidence |
|---|---|---|---|
| Empty results | `row_count == 0` is a completed analysis; quality is `empty`; summary is “No matching records were found.”; insights are skipped | **Handled, not validated against expectation** | `AnalysisResponseService.build()`, `InsightService.generate_insights()`; API test `test_empty_result_is_completed_with_no_matching_records_summary` |
| Unexpected result types | Column type is inferred from the first non-null value; all-null becomes `unknown`; no expected type is supplied | **Partial** | `ResultProcessingService._infer_column_type()`; `test_all_null_column_type_is_unknown` |
| Invalid or missing values | NULL is preserved; Decimal/date/UUID are serialized; bytes become `None`; invalid numeric strings are left as strings and `to_number()` returns `None` | **Partial — representation only** | `to_json_safe()`, `to_number()`; no schema/expected-value rejection |
| Numerical consistency | No independent recomputation, no sum-of-parts check, no consistency check across columns | **Not implemented** | `extract_verified_facts()` computes facts from the same result it later validates; it is not an independent source |
| Aggregation correctness | SQL result is trusted; no check of aggregate function, grain, distinctness or filter | **Not implemented** | No validator receives both `plan` and result AST/values |
| Evidence references | Insight evidence must name existing result columns; final `InsightEvidence` stores only column names, not values/rows/calculations | **Partial** | `evidence_columns_exist()`; `InsightService` constructs `InsightEvidence(columns=...)` only |
| Explanations match results | Only numeric claims are checked, against a set of verified numbers with tolerance | **Partial** | `statement_numbers_are_supported()`; qualitative claims can pass untouched |
| Invented trends/comparisons | Direction is not checked; absolute values are compared | **Not implemented** | `_within_tolerance()` compares `abs(claimed)` to `abs(verified)` |
| Appropriate qualification | Empty results skip AI; low confidence skips AI; truncated results add a limitation; possible drivers are capped at 0.75 and labelled associations | **Partial — good safeguards, not semantic proof** | `InsightService.generate_insights()` |
| Result completeness | `truncated` is surfaced as a warning; the answer is still treated as complete | **Partial** | `AnalysisResponseService.build()`; `ResultProcessingService.process()` sets `truncated` |
| Expected result shape | No expected row/column shape is defined or checked (KPI should be one numeric value, ranking should have dimension + measure, trend should have time + measure) | **Not implemented** | No shape contract in `AnalysisPlan` or `AnalysisResult` |
| Maximum response bytes | First row is always kept, even if over the byte cap | **Partial** | `ResultProcessingService.process()` guard; `test_byte_size_truncation` |

### Deterministic summaries are not validation

`generate_deterministic_summary()` recognizes only three shapes:

- one row, one numeric column → “Total revenue is …”;
- one category + one numeric column → “X has the highest …”;
- one date + one numeric column → first row vs last row trend.

It never receives the question or plan. Consequences:

- A “lowest” question gets a “highest” summary.
- A “by product” question whose SQL grouped by month still gets a shape-appropriate summary of the wrong dimension.
- A trend summary assumes the SQL returned rows in chronological order; it does not validate the date ordering or time bucket.
- A one-row, two-column ranking result gets no deterministic summary at all; the UI may still display the row, and insights may describe it without a direction check.

This is not a cosmetic issue: the summary is one of the most visible “answers” in the response.

## 6. Insight and evidence validation inventory

`InsightService.generate_insights()` and `backend/app/insights/evidence.py` implement a useful but narrow evidence gate.

| Claim property | Checked? | Details |
|---|---|---|
| Referenced columns exist in the result | **Yes** | `evidence_columns_exist()` checks names against `AnalysisResult.columns`; empty list passes because `all([])` is true. |
| Claimed numbers are near a verified number | **Yes, partial** | `statement_numbers_are_supported()` requires each extracted number to be within 3% or 0.5 of *some* verified value. |
| Sign / direction | **No** | `_within_tolerance()` compares absolute values. “Increased by 18.5%” can match a verified `-18.46%`. |
| Entity / category | **No** | A claim about “West” is not bound to a West row; only column names and numbers are checked. |
| Time period / date | **No** | “This quarter” is not resolved to the result's date range; year-like tokens are explicitly ignored. |
| Aggregation type | **No** | “Average revenue” is not checked against a SUM result or vice versa. |
| Qualitative claim with no numbers | **No — trivially accepted** | `test_statement_with_no_numbers_trivially_supported` confirms “Revenue declined this quarter.” passes with `[100.0]`, even if the real direction is increasing. |
| Row-level / cell-level citation | **No** | `InsightEvidence` supports `values` and `calculation`, but `InsightService` only stores `columns`. |
| Summary is grounded | **Partial** | Only the summary's numbers are checked; it is not required to cite evidence columns, and no-number qualitative summaries pass. |
| Possible drivers are causal proof | **Correctly no** | Drivers are capped at 0.75 and always carry “observed association, not a proven cause”; this is a strength. |
| Unsupported claims are rejected | **Partial** | Fabricated numbers and invented columns are rejected; unsupported qualitative claims are not. |
| Qualification when evidence is insufficient | **Partial** | Empty result, low confidence, truncation and possible-driver limitations are handled; there is no general “the result does not answer the question” detector. |

Concrete accepted-but-wrong insight examples:

1. Result: revenue increased from 100 to 120. Insight: “Revenue declined this quarter.” No numbers → `statement_numbers_are_supported()` returns `True`; columns may exist → accepted.
2. Result: percentage change `-18.46%`. Insight: “Revenue increased by 18.5%.” Absolute tolerance matches; direction is ignored → accepted.
3. Result: two regions, North and South. Insight: “West drove the decline.” With evidence columns `["region", "revenue"]` and no numbers, column existence passes and number checking is vacuous → accepted, even though West is not in the result.
4. Result: a SUM total. Insight: “Average order value fell.” No number and valid columns → accepted; aggregation semantics are not checked.

The evidence layer is therefore **anti-fabrication for numbers and column names**, not **truth validation for statements**.

## 7. Existing test coverage

These tests were inspected, not run in this audit.

| Area | Representative tests | What they prove | What they do not prove |
|---|---|---|---|
| SQL parsing | `test_sql_validation.py::test_valid_simple_select`, `test_invalid_sql_is_parse_error`, `test_structurally_broken_sql_is_parse_error`, `test_normalized_sql_preserves_semantics` | SQLGlot parses/normalizes expected SQL; malformed SQL is rejected | PostgreSQL execution validity; unknown single-table columns; expression errors such as `1/0` |
| AST validation | `test_valid_cte`, `test_valid_subquery_same_dataset`, `test_data_modifying_cte_rejected`, `test_select_into_rejected`, `test_row_locking_select_rejected` | Read-only AST rules and CTE handling | Correct metric, date, grouping or join semantics |
| Dangerous SQL rejection | `test_insert_rejected`, `test_update_rejected`, `test_delete_rejected`, `test_drop_rejected`, `test_alter_rejected`, `test_truncate_rejected`, `test_create_rejected`, `test_grant_rejected`, `test_copy_rejected`, `test_call_rejected`, `test_multiple_statements_*`, `test_side_effect_functions_rejected`, `test_dangerous_functions_rejected`, `test_pg_catalog_rejected` | The safety boundary rejects writes and known dangerous functions | Exhaustive PostgreSQL function coverage; semantic correctness of allowed reads |
| Read-only execution | `test_sql_execution.py::test_read_only_transaction_rejects_write_even_if_somehow_validated`, `test_validation_bypass_impossible`, `test_wrong_dataset_table_rejected`; `test_analysis.py::test_hallucinated_write_query_never_executes` | Even a bypass of AST validation is blocked by the read-only transaction; wrong table is rejected; data is untouched | That a safe read is the right read |
| Workspace isolation | `test_auth_workspaces.py::test_unauthenticated_request_is_rejected`, `test_cross_user_dataset_and_children_are_invisible`, `test_cross_workspace_data_models_and_investigations_are_invisible`, `test_viewer_can_read_but_cannot_mutate`; `test_analysis.py::test_dataset_isolation_uses_correct_table_in_context`; `test_sql_validation.py::test_dataset_isolation_a_cannot_reference_b` | Workspace and dataset boundaries, role checks, prompt context isolation | Column-level authorization; behaviour when `auth_required` is disabled |
| Query limits | `test_sql_validation.py::test_limit_exceeding_max_rows_rejected`, `test_count_query_without_limit_not_penalized`; `test_result_processing.py::test_row_count_truncation`, `test_byte_size_truncation`; `test_sql_execution.py::test_query_timeout` | Row cap, explicit limit rejection, timeout, byte truncation | That the first oversized row is capped; query cost governance; nested/UNION limits |
| Correct analytical answers | `test_evaluation_suite.py::test_execution_against_oracle` (24 scripted cases), `test_planner_classification` (16 cases), `test_unsafe_sql_is_rejected` (10 cases); `test_analysis.py::test_supported_question_returns_completed_result`; live `test_live_ai_smoke.py` cases | Known SQL returns known fixture values; planner classifies known questions; basic pipeline behaviour | That AI-generated SQL is correct. `test_evaluation_suite.py` explicitly says its SQL is a scripted oracle and “a passing run says nothing about a provider's SQL quality.” The live smoke test is skipped unless `SOULY_LIVE_AI=1`. |
| Incorrect metric selection | No test found that asserts a wrong metric is rejected | Nothing | That `SUM(cost)` for “revenue” is caught |
| Date-filter errors | No test found that asserts a missing/wrong date predicate is rejected; `E10`, `E23`, `E24` test correct scripted SQL | Correct date SQL returns correct values | That the system detects an omitted date filter |
| Join errors | `test_data_models.py::test_multi_table_sql_accepted_join_passes`, `test_multi_table_sql_unaccepted_join_fails`, `test_multi_table_sql_bogus_on_condition_fails`, `test_multi_table_sql_unknown_table_and_write_fail`, `test_multi_table_sql_unknown_column_fails`; `test_join_path_ambiguity_detected`, `test_join_path_ambiguous_two_routes`, `test_join_path_happy_path` | Unaccepted joins and bogus ON conditions are rejected; ambiguity is surfaced | Semantic correctness of an accepted relationship; cardinality/business meaning; wrong shortest path |
| Insight grounding | `test_insights_evidence.py::test_extract_facts_*`, `test_statement_with_no_numbers_trivially_supported`, `test_statement_matching_verified_percentage_supported`, `test_large_result_cells_are_not_blanket_verified`, `test_validate_insight_claim_*`; `test_insights_service.py::test_invented_number_is_rejected_not_returned`, `test_invented_column_is_rejected_not_returned`; `test_analysis.py::test_fabricated_insight_number_is_rejected_at_api_level` | Invented columns/numbers are rejected; small-result cell values are verified; no-number claims are accepted by design | Direction, entity, period, aggregation, qualitative claims, row-level evidence |
| Unsupported claims | `test_insights_service.py::test_unsupported_causal_claim_kept_as_possible_driver_with_limitation`, `test_low_confidence_skips_llm_call_entirely`, `test_empty_result_skips_llm_call_and_never_invents_insights` | Causal language is downgraded to possible driver; low-confidence/empty result avoids invented claims | A qualitative but non-causal false claim with valid columns |

### The coverage conclusion

The suite is strong on **safety, isolation, deterministic calculations and known-SQL execution**. It is not an evaluation of generated-SQL correctness. The 50-case suite is explicitly a deterministic oracle; the live provider test is opt-in and only checks selected questions. No test asserts that a syntactically valid but semantically wrong query is rejected.

## 8. Missing capabilities

1. **Post-generation answer contract validation.** No code compares final SQL AST/result shape with `AnalysisPlan` or the question.
2. **Metric/aggregation semantics.** No check that the requested metric is aggregated with the expected function, grain and distinctness.
3. **Date and filter enforcement.** No general date-range parser; comparison-year filters and arbitrary `WHERE` predicates are not verified.
4. **Dimension/grouping enforcement.** No check that the final `GROUP BY` matches the requested dimension or time bucket.
5. **Ordering/limit enforcement.** No check that a ranking question's sort direction and top-N limit are implemented.
6. **Semantic join validation.** Structural accepted relationships are enforced, but the business correctness of the relationship and path is not.
7. **Result sufficiency.** No expected shape, row count, date coverage or metric presence check; empty/truncated results are surfaced but not judged against the question.
8. **Independent numerical verification.** The evidence layer computes facts from the same result it validates; it does not recompute from source data or a second query.
9. **Semantic insight validation.** No entity, direction, period, aggregation or qualitative claim verification; no row-level citation.
10. **Column-level least privilege.** `SELECT *` is allowed, and there is no per-column authorization or sensitivity policy at the SQL layer.
11. **Query-cost governance.** Self cross-joins and expensive read-only queries are limited only by timeout/row caps; there is no cost estimate or join restriction in single-table mode.
12. **Wrong-SQL regression/evaluation coverage.** No tests for wrong metric, missing date filter, wrong group, reversed ranking, or `COUNT` vs `COUNT(DISTINCT)`.
13. **Observability for semantic failures.** There is no metric/event for “safe SQL that failed answer-contract validation”, so silent wrong answers are invisible.

## 9. Security and reliability risks

| Risk | Severity | Why it matters | Evidence / classification |
|---|---|---|---|
| Confidently wrong business answers | **Critical** | The product returns a completed analysis with no semantic warning; users may make decisions on the wrong metric, date, group or direction. | Code-confirmed absence of plan/question comparison; examples in §4. Actual occurrence is runtime/data-dependent. |
| Misleading “validated” indicator | **High** | `sql.validated=True` and `evidence.validated_sql=True` mean “safe to execute”, not “answers the question”. A consumer may read it as correctness. | `AnalysisResponseService.build()` sets these from safety validation only. |
| Column exposure / no least privilege | **High** | `SELECT *` is allowed and all columns of an authorized dataset are queryable; prompt redaction does not prevent SQL from selecting sensitive columns. | `test_select_star_allowed`; `SQLValidationService._check_columns()` is multi-table-only; no column ACL. |
| Resource-heavy read-only queries | **Medium–High** | Single-table self cross-joins are allowed; a query can consume database resources until timeout. Row caps do not reduce database work. | `test_query_timeout` intentionally uses 15 cross joins; no self-join/cost check in `_check_tables()` / `_check_join_conditions()` for single-table mode. |
| Prompt injection through dataset values | **Medium** | Values are inert to the parser, but can influence the model's SQL semantics; AST safety prevents writes but not a wrong read. | Prompt labels untrusted data; `SQLValidationService` enforces table/write safety only. Runtime-dependent. |
| Result truncation used as a complete answer | **Medium** | A summary/insight may be computed from a truncated result; the response warns, but the analysis remains `completed`. | `ResultProcessingService` sets `truncated`; `AnalysisResponseService` adds a warning; no answer-level block. |
| Oversized single row bypasses byte cap | **Medium** | A very large text/JSON value can exceed the configured response budget because the first row is always kept. | `ResultProcessingService.process()` guard; `test_byte_size_truncation`. |
| Wrong accepted relationship / shortest-path choice | **Medium** | Multi-table safety permits only accepted joins, but an accepted relationship can still be semantically wrong; shortest path may not be the intended path. | `JoinPathResolver.resolve()`; `_check_join_conditions()`. |
| Workspace isolation depends on configuration | **Medium** | With `auth_required=false`, `_workspace_matches()` returns true and dataset access is intentionally open for local development. Production must keep auth required. | `authorization.py::_workspace_matches`, `require_workspace_access`. Config-dependent, not a runtime-unknown. |
| Non-exhaustive dangerous-function block-list | **Low–Medium** | New or unusual PostgreSQL functions could have side effects; the read-only transaction is the backstop. | `_DANGEROUS_FUNCTIONS`; block-list comment acknowledges non-exhaustiveness. |
| Execution failure instead of validation failure | **Low** | A single-table typo column or `1/0` passes validation and fails later, producing a less precise error and wasting a DB round trip. | `SQLValidationService` single-table path; `test_database_error_returns_execution_failed`. |

## 10. Recommended improvements, prioritized by severity

These are recommendations only; none were implemented.

| Priority | Improvement | What it would enforce | Primary files/functions |
|---|---|---|---|
| **P0** | **Add an answer-contract validator** between SQL generation and execution | A structured comparison of `AnalysisPlan`/question with the generated AST: metric/aggregate, selected columns, date predicates, filters, group-by, sort direction, limit, expected result shape. Reject, clarify, or explicitly mark “unverified” before execution. | New `backend/app/services/answer_validation_service.py`; call from `backend/app/ai/analyst.py::AnalystService.run_plan()` after `SQLGenerator.generate()` and before `SQLExecutionService.execute()` |
| **P0** | **Make the plan a semantic contract** | Add expected aggregation, concrete date range/filter representation, units, comparison period and expected result shape to the plan, then populate them in the deterministic and AI-assisted planner paths. | `backend/app/analysis/schemas.py::AnalysisPlan`; `backend/app/analysis/planner.py::plan`, `_build_*`, `_reconcile_with_dataset` |
| **P0** | **Make evidence validation semantic** | Check direction, entity/category, time period, aggregation type and qualitative claims; require row/cell citations or reject unsupported claims; make numeric tolerance direction-aware. | `backend/app/insights/evidence.py::_within_tolerance`, `statement_numbers_are_supported`, `validate_insight_claim`, `extract_verified_facts`; `backend/app/insights/insight_service.py::generate_insights` |
| **P1** | **Validate result shape and sufficiency** | Define expected shapes per analysis type; check required dimension/measure/time columns, row count, date coverage and completeness; make summaries plan-aware and direction-aware. | `backend/app/services/analysis_response_service.py::generate_deterministic_summary`, `build`; `backend/app/services/result_processing_service.py::process`; `backend/app/schemas/analysis_result.py` |
| **P1** | **Add wrong-SQL regression and mutation tests** | Tests that safe-but-wrong SQL is rejected or flagged: wrong metric, missing date filter, wrong group, reversed ranking, `COUNT(*)` vs `COUNT(DISTINCT)`, wrong join, wrong comparison period. Add a live-model evaluation gate separate from the scripted oracle. | `backend/tests/test_answer_validation.py` (new); `test_evaluation_suite.py`; `test_analysis.py`; `test_sql_validation.py`; `test_insights_evidence.py` |
| **P1** | **Add column least privilege and query-cost controls** | Per-column allow-lists/deny-lists for generated SQL; reject `SELECT *` where not needed; reject self cross-joins or estimate cost; enforce byte cap including the first row. | `backend/app/services/sql_validation_service.py::_check_columns`, `_check_tables`, `_check_result_size`; `backend/app/services/result_processing_service.py::process` |
| **P2** | **Add semantic multi-table join validation** | Validate relationship meaning, join direction, expected cardinality and scope against the question; do not rely only on shortest accepted path. | `backend/app/data_models/join_path.py::JoinPathResolver.resolve`; `backend/app/data_models/multi_table.py::MultiTableAnalysisService.analyze_model_question`, `_select_relevant_tables`; `backend/app/data_models/fanout.py::analyze_fanout`; `backend/app/data_models/measure_validation.py::validate_measure_expression` |
| **P2** | **Expose semantic validation separately from safety validation** | Add an `answer_validated`/`answer_validation` status so clients do not confuse “safe SQL” with “correct answer”; emit metrics for rejected answer contracts. | `backend/app/services/analysis_response_service.py::build`; `backend/app/schemas/analysis_response.py` (`SQLEvidence`, `AnalysisEvidence`) |

### The five most important improvements

1. **Answer-contract validator after SQL generation** — the single highest-value change.
2. **Semantic plan enrichment** — aggregation, date range, filters, units and expected shape must be explicit enough to validate.
3. **Semantic evidence validation** — direction, entity, period, aggregation and qualitative claims, not just numbers.
4. **Result-shape and sufficiency validation with a plan-aware summary** — stop summarizing the wrong shape or the wrong direction.
5. **Wrong-SQL tests and a real live-model evaluation** — prove the validator catches mistakes rather than only proving safe SQL executes.

## 11. Exact files and functions for a future implementation

| File | Function / symbol | Needed change |
|---|---|---|
| `backend/app/ai/analyst.py` | `AnalystService.run_plan()` | Insert answer-contract validation after `SQLGenerator.generate()` and before `SQLValidationService`/execution; store the semantic result separately from safety; map failures to a clear status. |
| `backend/app/services/answer_validation_service.py` | New service (e.g. `AnswerValidationService.validate`) | Parse final SQL with SQLGlot; compare aggregate/columns/filters/grouping/order/limit/date predicates against `AnalysisPlan`; return structured errors. This must not replace `SQLValidationService`; safety and correctness are separate gates. |
| `backend/app/analysis/schemas.py` | `AnalysisPlan` | Add explicit expected aggregation, date range/filter representation, unit/currency, comparison period and expected result shape. |
| `backend/app/analysis/planner.py` | `AnalysisPlanner.plan`, `plan_deterministic`, `_build_kpi_plan`, `_build_ranking_plan`, `_build_trend_plan`, `_build_comparison_plan`, `_build_distribution_plan`, `_reconcile_with_dataset` | Populate the stronger contract, including concrete date filters and expected shapes; keep the existing column-existence reconciliation. |
| `backend/app/services/sql_validation_service.py` | `validate`, `_check_columns`, `_check_tables`, `_check_join_conditions`, `_check_result_size` | Add single-table column existence/allow-list checks; reject or bound self cross-joins; inspect `UNION`/nested limits; keep table and read-only enforcement unchanged. |
| `backend/app/services/sql_execution_service.py` | `execute`, `execute_multi_table`, `_execute_validated` | Keep the independent re-validation; ensure the answer-contract result is available to the executor so a semantic failure cannot fall through to execution. |
| `backend/app/services/result_processing_service.py` | `process`, `_infer_column_type` | Enforce the byte cap for the first row (or explicitly mark oversize); validate expected column types/shape when provided. |
| `backend/app/services/analysis_response_service.py` | `generate_deterministic_summary`, `AnalysisResponseService.build` | Pass the question/plan into summary generation; make ranking direction-aware; verify trend ordering/time grain; stop emitting “highest” for a “lowest” question; expose semantic validation status. |
| `backend/app/insights/evidence.py` | `_within_tolerance`, `statement_numbers_are_supported`, `validate_insight_claim`, `extract_verified_facts` | Check signs/direction, entity/category, time period, aggregation type and evidence citations; make no-number claims require a supported qualitative evidence binding. |
| `backend/app/insights/insight_service.py` | `generate_insights` | Validate summary and each insight against the question/plan/result; require evidence columns/values for claims; keep the existing possible-driver cap and fallback behaviour. |
| `backend/app/data_models/join_path.py` | `JoinPathResolver.resolve`, `_minimal_paths` | Add semantic/expected-relationship checks and report ambiguous non-shortest alternatives, not just multiple minimal paths. |
| `backend/app/data_models/multi_table.py` | `MultiTableAnalysisService.analyze_model_question`, `_select_relevant_tables` | Make scope selection explainable and validate it against the question; do not silently default to the first member tables without a warning. |
| `backend/app/data_models/fanout.py` | `analyze_fanout` | Keep the warning/pre-aggregation policy; add a check that the chosen aggregation grain matches the expected metric grain. |
| `backend/app/data_models/measure_validation.py` | `validate_measure_expression` | Reuse the restricted measure grammar for semantic metric checks where applicable; it is currently a UI/data-model boundary, not a final-SQL answer validator. |
| `backend/app/schemas/analysis_response.py` | `SQLEvidence`, `AnalysisEvidence` | Add a distinct `answer_validated`/`answer_validation` field so clients cannot confuse safety with correctness. |
| `backend/tests/test_answer_validation.py` | New tests | Safe-but-wrong metric, date, group, ranking, comparison, count and join queries must be rejected or flagged. |
| `backend/tests/test_evaluation_suite.py` | `ExecutionCase`, `test_execution_against_oracle` | Add negative cases, not only correct scripted SQL; keep the existing honesty note that the suite is not a model benchmark. |
| `backend/tests/test_analysis.py` | Pipeline tests | Add a test where the fake provider returns semantically wrong SQL and assert the analysis does not claim completion. |
| `backend/tests/test_insights_evidence.py` | Evidence tests | Add no-number false claims, direction mismatch, wrong entity and wrong period; assert rejection. |

## Capability matrix

| Capability | Existing implementation | Evidence | Status | Risk |
|---|---|---|---|---|
| SQL syntax validation | `SQLValidationService.validate()` parses with SQLGlot in the `postgres` dialect and rejects `SqlglotError` | `sql_validation_service.py`; `test_invalid_sql_is_parse_error`; `test_structurally_broken_sql_is_parse_error` | **Implemented (parse-level)** | Medium — not a guarantee of PostgreSQL execution validity; single-table column/expression errors reach execution |
| AST validation | Read-only statement allow-list; mutating-node walk; `SELECT INTO`/lock checks; table/schema checks; dangerous-function block-list; multi-table join/column checks | `sql_validation_service.py::_check_read_only_semantics`, `_check_tables`, `_check_dangerous_functions`, `_check_join_conditions`, `_check_columns` | **Implemented for security/scope** | Medium — no analytical AST semantics |
| Read-only execution | AST allow-list, mutating CTE rejection, `SET TRANSACTION READ ONLY`, independent executor re-validation | `SQLValidationService`; `SQLExecutionService._execute_validated`; `test_read_only_transaction_rejects_write_even_if_somehow_validated` | **Implemented** | Low |
| Dataset authorization | Workspace-scoped `assert_dataset_access(..., "editor")` on query; table-name allow-list in validator; workspace filters on reads | `routers/analysis.py::create_analysis_query`; `authorization.py::assert_dataset_access`; `sql_validation_service.py::_check_tables` | **Implemented (when `auth_required` is true)** | Low–Medium — dev mode intentionally bypasses workspace matching |
| Column authorization | Multi-table column existence only; single-table has no column check; `SELECT *` allowed; no per-column ACL | `sql_validation_service.py::_check_columns`; `test_select_star_allowed` | **Not implemented as authorization; partial existence check** | High — broad projection of sensitive dataset columns |
| Query limits | Statement timeout; row cap; explicit top-level LIMIT rejection; byte cap with first-row exception | `sql_execution_service.py`; `sql_validation_service.py::_check_result_size`; `result_processing_service.py::process` | **Partial** | Medium — nested/UNION limits, self cross-joins, and oversized first row |
| Question-to-SQL correctness | No post-generation comparison of question/plan to SQL; prompt guidance only | `analyst.py::run_plan`; `sql_generator.py::generate`; `prompts.py`; absence of plan argument in `SQLValidationService` | **Not implemented** | **Critical** — silent wrong answers are possible |
| Metric correctness | No check of requested metric vs aggregate/function; plan metric only reconciled on the plan side | `planner.py::_reconcile_with_dataset`; `sql_validation_service.py` (no metric logic) | **Not implemented** | **Critical** |
| Date-filter correctness | No general date parser; comparison-year filter is prompt text; no AST date-predicate check | `planner.py::_build_comparison_plan`; `prompts.py::_describe_plan` | **Not implemented** | High — all-time or wrong-period answers |
| Join correctness | Accepted-table and exact accepted-join-pair enforcement; ambiguity detection; fanout warnings | `join_path.py::JoinPathResolver.resolve`; `sql_validation_service.py::_check_join_conditions`; `fanout.py::analyze_fanout` | **Partial — structural only** | High — accepted but semantically wrong relationship/path |
| Result validation | Empty/truncated quality, type inference, JSON-safe conversion, row/byte bounds | `result_processing_service.py`; `analysis_response_service.py::build`; `test_result_processing.py` | **Partial** | High — no expected shape, numerical consistency or sufficiency check |
| Insight grounding | Evidence column existence; numeric tolerance (3%/0.5); fabricated-number/column rejection; possible-driver cap/limitation | `evidence.py`; `insight_service.py`; `test_insights_evidence.py`; `test_insights_service.py` | **Partial** | High — no direction, entity, period, aggregation or qualitative-claim validation |

## Bottom line

Souly’s current validation is best described as **“safe SQL against the right dataset” plus “plan columns exist”** — not **“SQL that answers the question”**.

The safety architecture is solid and the existing plan object is a good foundation. The missing piece is an explicit, code-enforced **answer contract** between the plan, the generated SQL and the result. That can be added incrementally at the existing orchestration point (`AnalystService.run_plan`) without redesigning the provider, executor or UI.

No recommendations in this report were implemented.
