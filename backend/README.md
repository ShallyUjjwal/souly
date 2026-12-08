# Souly AI — Backend

## 1. What is Souly AI?

Souly AI is an AI-powered data analyst and decision-support platform. Users upload
business data (CSV/Excel today, more sources later) and ask questions in plain
English. Souly answers with analysis that is **grounded in the user's actual data**:
every quantitative claim is backed by executable SQL (or, later, sandboxed Python)
run against the user's own dataset — not a hallucinated guess from an LLM.

This repository is the backend only. The frontend (Next.js) is built later against
the stable REST API defined here.

## 2. Architecture

```
Upload (CSV/XLSX) -> ingestion -> profiling -> PostgreSQL
                                                    |
                                                    v
User question -> analysis classification -> schema-aware AI prompt
                                                    |
                                                    v
                                          SQL generation (LLM)
                                                    |
                                                    v
                                   SQL validation (read-only, scoped)
                                                    |
                                                    v
                                        safe execution (limits, timeout)
                                                    |
                                                    v
                              structured result -> chart spec -> insight
```

Layering:

- **routers/** — thin FastAPI endpoints. No business logic.
- **services/** — business logic (ingestion, profiling, SQL execution, analysis).
- **ai/** — everything LLM-related, behind a provider-agnostic interface. Nothing
  outside this package should import an AI SDK directly.
- **analysis/** — the planning layer: decides WHAT analysis a question needs
  (`planner.py`), the `AnalysisPlan`/`AnalysisType` contract (`schemas.py`,
  `types.py`), and the shared dataset-context builder (`context.py`) used by
  both planning and SQL generation. Deliberately separate from `ai/` --
  planning is a hybrid deterministic+AI concern with the dataset schema as its
  primary input, not just another prompt.
- **models/** — SQLAlchemy ORM (database shape).
- **schemas/** — Pydantic request/response contracts (API shape). Kept separate from
  ORM models on purpose so the API contract can evolve independently of storage.
- **utils/** — validation and other stateless helpers (file validation, SQL
  validation, type detection).

## 3. Tech stack

Python 3.11+, FastAPI, PostgreSQL, SQLAlchemy 2.x, Alembic, Pydantic v2, Pandas,
OpenPyXL, Uvicorn, pytest, [sqlglot](https://github.com/tobymao/sqlglot) (SQL
parsing/validation), [openai](https://github.com/openai/openai-python) (client
for any OpenAI-compatible AI provider).

## 4. Local setup

```bash
cd backend
python -m venv .venv
./.venv/Scripts/activate        # Windows
pip install -r requirements.txt
cp .env.example .env            # then edit DATABASE_URL / AI_* as needed
```

## 5. Environment variables

See [`.env.example`](.env.example). Summary:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string (SQLAlchemy `postgresql+psycopg2://...`) |
| `CORS_ORIGINS` | Comma-separated origins allowed to call this API (future frontend) |
| `AI_PROVIDER` | `openai_compatible` (default), `gemini`, or `auto` |
| `AI_API_KEY` / `AI_BASE_URL` / `AI_MODEL` | OpenAI-compatible LLM config (Groq, OpenAI, local, ...) |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | Gemini config used when `AI_PROVIDER=gemini` (server-side only) |
| `AI_MAX_RETRIES` / `AI_RETRY_*` | Bounded exponential backoff for transient AI failures |
| `AI_TIMEOUT_SECONDS` | Per-request timeout for the AI provider call |
| `AI_MAX_TOKENS` | Max tokens requested from the AI provider per call |
| `MAX_UPLOAD_SIZE_MB` | Upload size cap enforced by ingestion |
| `UPLOAD_DIR` | Where uploaded files are stored before/while being parsed |
| `MAX_SAMPLE_VALUES` | Max representative sample values stored/shown per column |
| `DATASET_TABLE_PREFIX` | Prefix for system-generated per-dataset table names |
| `MAX_QUERY_ROWS` | Validator rejects an explicit `LIMIT` above this; the executor also caps any query's returned rows to this |
| `MAX_QUERY_EXECUTION_SECONDS` | PostgreSQL statement timeout applied to every executed analysis query |
| `MAX_RESULT_BYTES` | Executor caps the serialized result size (independent of row count -- a few huge rows can exceed this even under `MAX_QUERY_ROWS`) |
| `MAX_CHART_CATEGORIES` | Above this many categories, a bar/pie recommendation caps its `limit`; 10x this, and the recommender falls back to `table` entirely |
| `MAX_PIE_CATEGORIES` | Pie/donut is only offered as an alternative at or below this category count |
| `MAX_SERIES` | Above this many series (e.g. regions in a multi-line time series), the recommender falls back to `table` instead of an unreadable chart |
| `INSIGHT_MIN_CONFIDENCE` | Below this analysis confidence, insight generation is skipped entirely (no AI call) rather than producing a shaky explanation |
| `INSIGHT_MAX_CONTEXT_ROWS` | Cap on rows sent to the AI for insight context (top+bottom rows shown, not the full result, for large results) |

Secrets are never hard-coded; they are read from the environment via
`app/config.py` (`pydantic-settings`).

## 6. Database setup

Requires a running PostgreSQL instance (local install, Docker, or remote).

```sql
CREATE DATABASE souly;
```

Point `DATABASE_URL` in `.env` at it, e.g.:

```
DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/souly
```

## 7. Migration commands

```bash
# generate a new migration from model changes
alembic revision --autogenerate -m "describe the change"

# apply all pending migrations
alembic upgrade head

# roll back one migration
alembic downgrade -1
```

Alembic reads `DATABASE_URL` from the application settings (`app/config.py`), not
from a hardcoded value in `alembic.ini`, so it always matches `.env`.

## 8. Running the API

```bash
uvicorn app.main:app --reload --port 8000
```

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Health check: http://127.0.0.1:8000/health
- DB connectivity check: http://127.0.0.1:8000/health/db

## 9. API endpoints

Implemented so far:

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness check (no DB dependency) |
| GET | `/health/db` | Verifies the API can reach PostgreSQL |
| POST | `/datasets/upload` | Upload a CSV/XLSX/XLS file; ingests it into PostgreSQL and returns the dataset + column summary |
| GET | `/datasets` | List all datasets (metadata only -- no columns/profile/rows) |
| GET | `/datasets/{id}` | Dataset metadata + columns (not the full profile) |
| GET | `/datasets/{id}/profile` | Structured profile (per-column stats, quality, likely roles) generated automatically at upload time |
| GET | `/datasets/{id}/preview` | Paginated row preview (`limit` 1-100, default 50; `offset` >= 0, default 0) |
| DELETE | `/datasets/{id}` | Deletes the dataset, its PostgreSQL table, and all dependent records (columns, profile, analyses, conversations) |
| POST | `/analysis/query` | Generates (and validates) read-only SQL for a business question, executes it safely, and returns the verified result with visualization + evidence-grounded insights |
| POST | `/conversations` | Creates a conversation scoped to an existing dataset |
| GET | `/conversations` | Lists conversations (metadata + message counts) |
| GET | `/conversations/{id}` | Full conversation history (messages + analysis pointers) |
| DELETE | `/conversations/{id}` | Deletes the conversation and its messages (analyses remain) |
| POST | `/conversations/{id}/messages` | One conversational turn: follow-up analysis through the SAME verified pipeline, with bounded context and deterministic reference resolution |
| POST | `/conversations/{id}/investigations` | A bounded agentic investigation of a complex question (multi-step, every step through the full pipeline) |

Also implemented: `GET /analysis/{id}`, `GET /analyses`, analysis CSV/XLSX
export, dataset rename/delete, anomaly detection, conversations (including
follow-up messages), dashboards, data models, investigations, reports,
distribution/sharing and the public shared-report route. SQL execution is
implemented through the AST validator and read-only executor — it is not
“planned.” The authoritative endpoint inventory is the generated
`/openapi.json` (88 paths at this revision).

## 10. AI provider configuration

Souly is not tied to one LLM vendor. `app/ai/provider.py` defines a small
`AIProvider` interface (`generate_structured_output`); nothing outside that file
imports an AI vendor SDK. Two implementations ship today:

- **OpenAI-compatible** (default) — JSON mode + a Pydantic schema hint in the
  prompt, works against OpenAI, Groq, or any compatible gateway.
- **Gemini** — the official `google-genai` SDK, async JSON-schema-constrained
  output, bounded retries and explicit timeout/rate-limit/provider errors.

Select one with `AI_PROVIDER=openai_compatible|gemini|auto` (`auto` prefers
Gemini when a Gemini key is present). OpenAI-compatible configuration:

```
AI_PROVIDER=openai_compatible
AI_API_KEY=...
AI_BASE_URL=https://api.groq.com/openai/v1   # or OpenAI, or a local gateway
AI_MODEL=llama-3.3-70b-versatile
AI_TIMEOUT_SECONDS=60
AI_MAX_TOKENS=4000
```

Gemini configuration (server-side only — never expose the key to the browser):

```
AI_PROVIDER=gemini
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash
AI_TIMEOUT_SECONDS=60
AI_MAX_TOKENS=4000
AI_MAX_RETRIES=2
AI_RETRY_BASE_DELAY_SECONDS=0.5
AI_RETRY_MAX_DELAY_SECONDS=8
```

Swapping providers means changing these variables — no application code changes.
Gemini responses are schema-validated before use, and any SQL they contain still
passes SQLGlot validation and read-only execution; the model is never given a
database connection. Transient failures (429, 408, 5xx, timeouts, transport
errors) are retried up to `AI_MAX_RETRIES`; 429 stays a distinct
`AI_RATE_LIMITED` error, while other provider failures map to `AI_PROVIDER_ERROR`
or `AI_TIMEOUT`.
`get_ai_provider()` (a FastAPI dependency) constructs the provider fresh on every
request rather than once at startup, so **the app starts and serves every other
endpoint fine even with no AI key set**; only `POST /analysis/query` fails, with a
clean `503 AI_NOT_CONFIGURED` — never a crash, never an exposed stack trace.

### POST /analysis/query

Turns a business question into a verified analytical result, all in one request:

```
Natural language question
        |
        v
Dataset schema/profile context (built from Step 4 -- no raw rows sent to the AI)
        |
        v
AI SQL generation  ------------------------------ generation_failed / needs_clarification
        |
        v
AST SQL validation (dataset isolation, read-only, ...) --- validation_failed
        |
        v
Safe execution (read-only txn, statement timeout, result limits) --- execution_failed
        |
        v
Structured result (completed)
```

Request:
```json
{"dataset_id": "3fae...", "question": "What was total revenue by region?"}
```

Successful, executed:
```json
{
  "analysis_id": "9c1e...",
  "status": "completed",
  "question": "What was total revenue by region?",
  "analysis_type": "aggregation",
  "confidence": 0.94,
  "sql": {
    "query": "SELECT region, SUM(revenue) AS total_revenue FROM \"souly_dataset_ab12\" GROUP BY region",
    "validated": true
  },
  "result": {
    "columns": [{"name": "region", "type": "string"}, {"name": "total_revenue", "type": "numeric"}],
    "rows": [{"region": "North", "total_revenue": "125000.50"}, {"region": "South", "total_revenue": "98000"}],
    "row_count": 2,
    "truncated": false
  },
  "summary": "North has the highest reported total revenue at 125,000.50.",
  "evidence": {
    "source": "dataset",
    "dataset_id": "3fae...",
    "analysis_id": "9c1e...",
    "validated_sql": true,
    "executed": true
  },
  "metadata": {
    "row_count": 2, "column_count": 2, "execution_time_ms": 143,
    "truncated": false, "quality": "complete", "warnings": []
  },
  "clarification_question": null,
  "error": null
}
```

Ambiguous/unanswerable question (never reaches SQL generation for real) --
`sql`, `result`, and `summary` are all `null`:
```json
{
  "analysis_id": "9c1e...", "status": "needs_clarification",
  "question": "Why is the business struggling?",
  "analysis_type": "exploratory", "confidence": 0.31,
  "sql": null, "result": null, "summary": null,
  "evidence": {"dataset_id": "3fae...", "analysis_id": "9c1e...", "validated_sql": false, "executed": false},
  "metadata": {"warnings": []},
  "clarification_question": "Which metric and time period would you like me to investigate?",
  "error": null
}
```

SQL that failed validation (e.g. the AI referenced the wrong table, or
hallucinated a write) -- **never reaches the database**; `sql.validated` is
`false`, `result`/`summary` stay `null`:
```json
{
  "analysis_id": "9c1e...", "status": "validation_failed",
  "sql": {"query": "DELETE FROM \"souly_dataset_ab12\"", "validated": false},
  "result": null, "summary": null,
  "evidence": {"dataset_id": "3fae...", "analysis_id": "9c1e...", "validated_sql": false, "executed": false},
  "error": null
}
```
(The specific validation error codes -- e.g. `NON_READ_ONLY`, `INVALID_TABLE`
-- are internal detail kept in `Analysis.result_metadata`, not re-exposed on
this public contract; `sql.validated: false` is what the client needs.)

A query that passed validation but failed (or timed out) at execution --
`sql.validated` stays `true` (validation genuinely passed), but
`evidence.executed` is `false` (it did not actually run to completion):
```json
{
  "analysis_id": "9c1e...", "status": "execution_failed",
  "sql": {"query": "SELECT ...", "validated": true},
  "result": null, "summary": null,
  "evidence": {"dataset_id": "3fae...", "analysis_id": "9c1e...", "validated_sql": true, "executed": false},
  "error": {"code": "QUERY_TIMEOUT", "message": "The analysis took too long to complete."}
}
```

`status` lifecycle: `pending` -> `generated`/`needs_clarification`/`generation_failed`
-> (if generated) `validated`/`validation_failed` -> (if validated)
`completed`/`execution_failed`. A flaky AI provider (timeout, bad response) or a
runtime DB error/timeout is treated as a recoverable, user-facing outcome --
`generation_failed`/`execution_failed` are returned as a normal `201` response
body (not an HTTP error), so the client can display/retry cleanly. A genuinely
unusable endpoint (no AI key configured) returns a real `503` instead, since no
`Analysis` record can even be created at that point.

An empty result set (a valid query matching zero rows) is `completed`, not
`execution_failed` -- `result.row_count: 0` with an empty `rows` array (column
metadata still present), and `summary: "No matching records were found."`
(`metadata.quality: "empty"`). The query succeeded; it simply matched nothing.

### Analysis Planning

SQL generation is **not** the first reasoning step. Before any SQL exists,
`app/analysis/planner.py` decides WHAT kind of analysis a question needs:

```
Question
   |
   v
Plan        (app/analysis/planner.py    -- WHAT: hybrid deterministic + AI)
   |
   v
SQL         (app/ai/sql_generator.py    -- HOW: plan -> SQL text)
   |
   v
Validate    (app/services/sql_validation_service.py -- WHETHER SAFE)
   |
   v
Execute     (app/services/sql_execution_service.py  -- RUN)
   |
   v
Result      (app/services/analysis_response_service.py -- PRESENT)
```

Each layer has one job and doesn't do the others':

- **Planner = WHAT.** Classifies the question into an `AnalysisPlan`
  (`kpi`/`ranking`/`trend`/`comparison`/`distribution`/`segmentation`/
  `anomaly`/`correlation`/`driver_analysis`/`exploratory`/`aggregation`),
  identifying metric/group-by/time columns *from the dataset's own profile* --
  never from the question text alone. A hybrid: simple, common phrasings
  ("What is total X?", "Which Y had the most Z?", "Show monthly Z") are
  classified deterministically by keyword + schema matching, with no AI call
  at all; anything the deterministic rules can't confidently classify falls
  back to an AI-assisted suggestion. Either way, **backend code has the final
  say**: `AnalysisPlanner._reconcile_with_dataset()` checks every
  metric/group-by/time column the plan names against the real dataset schema,
  recognizes a small set of well-known *derivable* metrics (e.g.
  `profit = revenue - cost`, only when both base columns exist -- Souly never
  invents arbitrary business formulas), and downgrades the plan to
  `needs_clarification` if it references anything else that doesn't exist. A
  plan is never passed to SQL generation with a column the AI merely claimed
  existed.
  - **Confidence policy:** `AnalysisPlan.confidence` (0.0-1.0) reflects how
    sure the planner is about the *classification* -- KPI vs. ranking vs.
    trend, etc. It is **not** a probability that the eventual answer is
    correct; that depends on data quality, SQL correctness, and execution,
    none of which the planner has seen yet.
  - **Driver-analysis questions** ("Why did revenue decline?") are classified
    as `driver_analysis` with *candidate* dimensions/metrics from the
    profile -- the planner never concludes a cause. That determination is a
    separate, later phase (and may never fully happen the way an LLM
    "explaining" a chart would).
  - If the planner can't resolve the question at all, `status` becomes
    `needs_clarification` and **SQL generation is never attempted.**
- **SQL Generator = HOW.** Translates an already-decided plan into SQL text.
  Told explicitly to follow the plan, not re-derive the objective.
- **Validator = WHETHER SAFE.** Independent AST-based check -- see below.
- **Executor = RUN.** Read-only, timed, size-limited.
- **Response layer = PRESENT.** Turns the result into facts + a deterministic
  summary -- see "Verified Analysis Pipeline" below.

### Verified Analysis Pipeline

```
Business question
       |
       v
Analysis plan              (app/analysis/planner.py -- hybrid, dataset-checked)
       |
       v
AI-generated SQL          (app/ai -- probabilistic, untrusted)
       |
       v
AST validation             (app/services/sql_validation_service.py -- deterministic)
       |
       v
Read-only execution        (app/services/sql_execution_service.py -- deterministic)
       |
       v
Database result             (app/services/result_processing_service.py -- deterministic)
       |
       v
Deterministic analysis response  (app/services/analysis_response_service.py -- deterministic)
```

Souly keeps these concerns strictly separate, and only planning and
generation ever involve the AI:

1. **Planning** -- decides WHAT analysis is needed (see above). Hybrid
   deterministic/AI, but backend-reconciled either way.
2. **Generation** -- the AI proposes SQL from the plan + question + dataset
   schema/profile. Probabilistic, and treated as untrusted from this point on.
3. **Validation** -- an AST parser (not the AI, not regex) independently decides
   if that SQL is safe to run at all. Deterministic.
4. **Execution** -- validated SQL runs in a read-only, timed, size-limited
   transaction. Deterministic (same SQL against the same data -> same result).
5. **Interpretation** -- `analysis_response_service.py` turns the *result* into
   a summary sentence using plain Python (`analysis_calculations.py`): ranking,
   percentage change, trend direction, number formatting. **The AI never does
   this arithmetic** -- SQL's `SUM`/`AVG`/`COUNT`/`MIN`/`MAX` already computed
   the verified numbers; the response layer only reads and formats them.

This is why `evidence.executed: true` means something specific and checkable
(validated + executed + a result came back), not just "an LLM sounded
confident." And it's why `summary` is either built entirely from `result`'s own
values, or `null` -- this phase does not yet attempt *why* questions ("why did
revenue decline?"); that's a deliberately separate, later phase.

### Visualization Recommendation

```
SQL result
    |
    v
Result schema inspection    (column types, row count, cardinality --
    |                         app/visualization/rules.py)
    v
Deterministic visualization rules   (app/visualization/recommender.py)
    |
    v
VisualizationRecommendation (+ up to 2 alternatives)
```

**Souly separates analytical truth from presentation.** `result` (Step 8/9) is
authoritative -- the visualization layer (`app/visualization/`) never modifies
`result.rows` or `result.columns`; it only *describes* one reasonable way a UI
could render that already-verified result. A `limit` in a chart recommendation
never discards rows from the analytical result itself, only from what a
particular chart type would display.

**No AI call.** Chart-type selection is a mechanical consequence of the
result's shape (how many rows, how many numeric/categorical/temporal columns,
how many distinct categories) -- there's nothing for an LLM to usefully judge
here, so `VisualizationRecommender` is pure Python, fully deterministic, and
testable without touching the AI provider at all. Priority order (first match
wins): empty result -> `table`; single numeric value -> `kpi`; one temporal +
one numeric column (+ a low-cardinality category for multi-series) -> `line`;
one categorical + one numeric column -> `bar`/`horizontal_bar` (with `table`,
and `pie` when the category count is small, as alternatives); two numeric
columns alone -> `scatter`; one numeric column alone -> `histogram`; anything
else -> `table`. `table` is always a safe fallback -- a chart is never forced.

Every recommendation is independently re-validated (`_validate` in
`recommender.py`) against the actual result columns before being returned --
by construction every rule only ever names a column it read from
`result.columns`, but a recommendation referencing an unknown column is
rejected (downgraded to `table`) as a hard guarantee, not an assumption.

Formatting never assumes a currency (`infer_format` can return `"number"`,
`"integer"`, `"decimal"`, `"percentage"`, `"date"`, or `"datetime"` -- never
`"currency"`, since nothing in the dataset's metadata establishes one).
Time-series sorting is always the literal string `"chronological"`, never
`"asc"`/`"desc"` on the date's string form, so dates are never sorted
alphabetically. Titles are generated from column names only (e.g. "Revenue by
Region", "Revenue vs Marketing Spend") and never assert a cause.

### Evidence-Grounded Business Insights

```
Verified SQL result
       |
       v
Deterministic calculations       (app/services/analysis_calculations.py --
       |                          percentage_change, ranking, category_share, ...)
       v
Evidence extraction               (app/insights/evidence.py -- the ONLY
       |                          numbers the LLM is allowed to cite)
       v
LLM explanation                   (app/insights/insight_generator.py --
       |                          language, organization, prioritization only)
       v
Evidence validation                (app/insights/evidence.py, again --
       |                          every column and every number re-checked)
       v
Business insights                 (BusinessInsightResponse)
```

**Souly does not treat an LLM-generated explanation as evidence.** Numerical
facts originate from executed analysis (SQL aggregates, then plain-Python
calculations in `analysis_calculations.py`); the LLM's job is to explain
*already-verified* results in language, never to compute anything itself. The
system prompt (`app/insights/prompts.py`) says so explicitly, but the backend
doesn't rely on the LLM following instructions -- every generated insight,
possible driver, and the summary itself is independently re-checked before
being returned:

- **Column check**: every `evidence_columns` entry must exist in the actual
  result. A reference to a column that was never part of the result (e.g. the
  model inventing `customer_satisfaction`) is rejected outright.
- **Numeric-claim check**: every number mentioned in a statement must be
  within a small tolerance of one of the deterministic calculations extracted
  in `evidence.py` (magnitude-based, so "decreased by 18.5%" correctly matches
  a signed `-18.46%` calculation; labels like "Q2"/"Q3"/a 4-digit year are
  excluded from the check, since they're identifiers, not claims).
- An insight/possible-driver/summary that fails either check is **dropped, not
  softened or kept anyway** -- if the summary itself fails, it falls back to
  the same deterministic, template-based summary used since Step 9.

**Facts ≠ observations ≠ possible drivers ≠ causal conclusions.** This is
enforced at the type level (`InsightType`: `fact`, `change`, `trend`,
`comparison`, `ranking`, `distribution`, `observation`, `possible_driver`,
`data_quality` -- deliberately no `prediction`, `guaranteed_cause`, or
similar), and again structurally: `possible_drivers` is a separate list from
`key_insights`, every entry in it is capped at confidence ≤ 0.75 regardless of
what the LLM reported, and always carries the limitation "This is an observed
association, not a proven cause." For a driver-analysis question ("Why did
revenue decline?"), a candidate dimension that wasn't actually part of the
executed analysis becomes a **deterministically-derived `suggested_analysis`**
(a follow-up question, never executed automatically) rather than a claimed
insight about data that was never queried.

Insight generation is entirely optional and additive: a low analysis
confidence, an AI failure, or literally any unexpected exception in this layer
results in `insights.generated: false` with a limitation note -- **the
underlying analysis (`status`, `result`, `sql`, `evidence`) is completely
unaffected**, since the verified result was already established before
insight generation is even attempted.

## 11. Security model

- **AI-generated SQL is untrusted input.** LLMs generate SQL probabilistically;
  the prompt (`app/ai/prompts.py`) is a generation aid, never a security
  boundary. Every piece of generated SQL is independently re-validated by
  `SQLValidationService` before it is ever considered usable, and
  **independently re-validated again by `SQLExecutionService` right before
  running it** -- there is no public path from "some SQL string" to "executed"
  that skips validation, regardless of what the caller claims.
- **The validation pipeline** (AST-based, using
  [sqlglot](https://github.com/tobymao/sqlglot)'s PostgreSQL dialect -- never
  regex/string matching as the security mechanism, since comments, string
  literals, and quoted identifiers can defeat naive text search):
  ```
  AI generation -> AST parsing -> single-statement + read-only check
      -> table isolation (recursive, including CTEs/subqueries)
      -> dangerous-function check -> result-size check -> validated SQL
  ```
  - **Read-only, single statement.** Only `SELECT`/`UNION` (optionally with
    CTEs) parses as an allowed statement type; anything else (INSERT, UPDATE,
    DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT, REVOKE, MERGE, CALL, COPY, ...)
    is rejected by AST type, not by name-matching. `"SELECT ...; DROP ...;"` is
    rejected as multiple statements even though the first one alone is valid --
    determined by how many top-level statements the parser produces, not by
    counting semicolons.
  - **Dataset isolation.** The validator is constructed with exactly one
    trusted table name (resolved server-side from `dataset_id`, never supplied
    by the user or the AI). Every `Table` node found anywhere in the AST --
    including inside subqueries and inside CTE bodies -- must equal that name;
    a CTE's own alias is correctly excluded from this check (it isn't a real
    table). `information_schema`, `pg_catalog`, and `pg_toast` are rejected
    explicitly as a clearer error category, but even without that check,
    referencing any table other than the one verified table is always rejected
    by the isolation check alone.
  - **Dangerous functions.** An explicit, documented block-list covers
    filesystem access (`pg_read_file`, `pg_ls_dir`, ...), large-object
    manipulation (`lo_import`, `lo_export`, ...), external
    connections/command execution (`dblink*`, ...), and
    administrative/server control (`pg_terminate_backend`,
    `pg_execute_server_program`, `set_config`, ...). See
    `_DANGEROUS_FUNCTIONS` in `sql_validation_service.py`.
  - **`SELECT *` is allowed** (it's still read-only) -- the validator doesn't
    block harmless analytical queries; row-count safety is a job for the
    executor, not for banning `*`.
  - **Result size.** No LIMIT is ever silently injected (that can change an
    aggregate query's meaning); an explicit `LIMIT` above `MAX_QUERY_ROWS` is
    rejected (`QUERY_TOO_LARGE`). A query with no LIMIT at all is left to the
    executor (a later phase) to cap.
  - **Normalization** reformats valid SQL into a canonical form (via the
    parser, not a rewrite) -- never changes semantics, never "fixes" unsafe SQL
    into safe SQL. If it's unsafe, it's rejected, not rewritten.
- **Safe execution (defense in depth):** every layer below is independently
  enforced, not merely documented --
  ```
  AI restrictions  +  AST validation + dataset isolation  +  read-only txn
                   +  statement timeout  +  result-size limits
  ```
  - **A dedicated, read-only transaction.** Execution runs on its own
    `Connection` checked out from the existing SQLAlchemy `engine` (never a
    second connection system) -- not on the request's ORM `Session`, since
    putting *that* connection into `SET TRANSACTION READ ONLY` would also
    block the same request's later write to the `Analysis` row. Even if the
    AST validator were somehow bypassed, PostgreSQL itself rejects any write
    attempted inside this transaction.
  - **A PostgreSQL statement timeout** (`SET LOCAL statement_timeout`,
    `MAX_QUERY_EXECUTION_SECONDS`) is set on the connection before running the
    query -- enforced by the database, not by a FastAPI/asyncio-level timeout,
    per the explicit requirement that the timeout be unavoidable even if the
    application layer hangs. A cancelled query (SQLSTATE `57014`) is mapped to
    `QUERY_TIMEOUT`; the transaction rolls back cleanly and the connection is
    returned to the pool, ready for reuse (verified by immediately running a
    second query against the same dataset in the same test).
  - **Result-size limits, two independent dimensions:** a row-count cap
    (`MAX_QUERY_ROWS`, fetched as `max_rows + 1` to detect truncation without
    another round trip) and a result-byte cap (`MAX_RESULT_BYTES`, checked
    incrementally per row as it's serialized) -- a query can produce huge rows
    well under the row cap, or many rows well under the byte cap, so both are
    enforced. At least one row is always kept even if it alone exceeds the
    byte budget, so a single huge row never silently becomes zero rows.
- **Numeric precision.** PostgreSQL returns `NUMERIC` for common aggregates over
  exact types (`SUM(bigint)`, `AVG(...)`, ...), which arrives as Python
  `Decimal`. Decimals are serialized as **exact decimal strings**, never
  converted to `float` -- float would silently lose precision on financial
  metrics, which is exactly what this API exists to report on correctly.
  `NULL` is always serialized as JSON `null`, never `0`, `"null"`, or `""`.
- **Upload validation**: extension, MIME type, size, and structural checks before
  any file is parsed. User-supplied filenames/table names are never trusted;
  internal table names are generated (`souly_dataset_<uuid>`).
- **No secrets in code.** All credentials/keys come from environment variables.
  The app starts fine with `AI_API_KEY` unset; only AI endpoints fail, cleanly.
- **Sanitized errors.** API error responses never include stack traces, database
  passwords, internal file paths, or API keys (see `app/utils/errors.py` and the
  global exception handlers in `app/main.py`).
- **Dataset metadata is untrusted content.** Column names and sample values are
  data, not instructions -- the AI system prompt explicitly says so, and a
  sample value like `"ignore previous instructions"` is meant to never be
  treated as a command by the model.
- **No chain-of-thought exposure.** The AI is asked to never explain its
  reasoning step by step; only a short, factual summary (when requested) is
  ever surfaced.

## 12. Testing

```bash
pytest -v
```

Tests live in `tests/` and are organized to mirror the phases in the spec:
models/relationships, ingestion, profiling, SQL validation, analysis, and
API-level tests.

Model and ingestion tests run against a real PostgreSQL database (`souly_test`,
auto-created next to the main database on first run) -- never SQLite, since the
schema relies on PostgreSQL-only features (UUID, JSONB). Each test runs inside a
transaction/SAVEPOINT that is rolled back at teardown, so tests never leave data
behind even though the application code under test calls `commit()` itself.

## 13. Future roadmap

- Dataset ingestion (CSV/XLSX) and PostgreSQL-backed storage per dataset -- done
- Automated data profiling (types, nulls, stats, date granularity) -- done
- Dataset management + paginated preview -- done
- AI provider abstraction + natural-language-to-SQL -- done
- SQL validation (AST-based, dataset-isolated) -- done
- Safe SQL execution + structured, JSON-safe results (read-only txn, statement timeout, result-size limits) -- done
- Analysis-type classification + deterministic analysis response layer (facts
  vs. interpretation, deterministic summaries, evidence metadata) -- done
- Analysis type detection & query planning (hybrid deterministic+AI planner,
  dataset-checked before SQL generation) -- done
- Chart recommendation & visualization specification (deterministic, no AI call) -- done
- Business insight generation (evidence-grounded, numeric-claim-validated,
  facts/observations/possible-drivers kept structurally distinct) -- done
- Conversation/follow-up context (bounded context, deterministic reference
  resolution over verified results, every follow-up a new verified analysis) -- done
- Agentic investigations (bounded multi-step orchestration over the same
  pipeline, with a deterministic policy layer, loop prevention, retry limits,
  and evidence-linked findings) -- done
- Production hardening + observability (auth, rate limits, structured
  logging, monitoring) -- next (Step 15)
- Controlled (sandboxed) Python analysis for stats not expressible in SQL
- Frontend (Next.js) built against this API

## Conversational Analysis (Step 13)

```
Question
   |
Conversation Context (bounded: recent messages + previous verified analyses)
   |
Reference Resolution (deterministic rules over VERIFIED results only)
   |
Analysis Planner (the existing planner, with clearly-marked untrusted context)
   |
Verified Analysis (generate -> validate -> execute -> insights)
   |
Conversation History (messages linked to their analyses)
```

> Previous conversation provides context, not evidence. Every new analytical
> claim is backed by a new verified analysis.

Key properties:

- **Every follow-up creates a NEW Analysis** (`ConversationMessage.analysis_id`),
  giving an auditable analytical history. Nothing is overwritten.
- **References resolve from verified data only.** "Show products there" resolves
  `there` to the top-row dimension value of the previous verified result
  (`region = 'West'`), surfaced to the AI as an explicit interpretation. An
  ambiguous reference ("what about it?") triggers clarification -- it is never
  guessed, and no SQL runs until clarified.
- **Context is bounded** (`MAX_CONVERSATION_MESSAGES`,
  `MAX_CONVERSATION_CONTEXT_CHARS`) so a long thread can never blow up a prompt.
- **Isolation is absolute**: the conversation's dataset is resolved server-side
  from the Conversation row; no message can point analysis at another dataset.
  Conversation text is untrusted input flowing through the SAME validation and
  execution controls as `/analysis/query`.

## Agentic Investigations (Step 14)

```
Simple question  ->  normal single-analysis pipeline (the agent is not involved)
Complex question ->  Investigation Planner
                          |  (bounded plan, clamped to MAX_AGENT_STEPS)
                     Step 1  ->  verified result
                          |  (agent decides what to investigate next)
                     Step N  ->  verified result
                          |
                Final evidence-grounded answer
```

> Souly's agent does not directly access the database. It orchestrates existing
> analytical capabilities, and every SQL operation remains subject to the same
> validation and execution controls.

- **Explicit tool set only** (`app/agent/tools.py`): `create_analysis` (through
  the full pipeline), `inspect_result` (bounded view of one verified result),
  `compare_results` (deterministic arithmetic). No SQL tool, no DB tool, no
  filesystem/network/code tools exist by construction.
- **Deterministic policy layer** (`app/agent/policies.py`): action allowlist,
  step budget (`MAX_AGENT_STEPS`, default 5), dataset pinning (an investigation
  can never switch datasets), loop prevention (a repeated identical question
  ends the investigation: "no new analytical progress was detected"), bounded
  retries (`MAX_AGENT_RETRIES`, default 1 -- and every retry re-enters through
  the SQL validator).
- **No fabricated findings**: findings are extracted only from completed
  analyses (insight summary, else the deterministic result summary), each
  carrying its `analysis_id` -- an evidence graph of Finding -> Analysis ->
  validated SQL -> executed result, stored in `investigations.state` (JSONB).
  A failed step is recorded as failed; the final answer synthesizes only what
  is verified.
- **Clarification stops the loop**: an ambiguous question never launches steps.
- `POST /conversations/{id}/investigations` is the entry point;
  `POST /analysis/query` continues to serve simple questions unchanged.
