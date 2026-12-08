# Souly AI — Evaluation Framework (Stages 1–6)

A deterministic, offline evaluation system for Souly's AI Data Analyst. It runs
the **real** analysis pipeline — planner → SQL generation → AST validation →
read-only execution → visualization → evidence-grounded insights — with a
scripted provider standing in for the model, so a run is free, reproducible and
CI-safe.

It measures the pipeline and its guarantees. It does **not** measure a
provider's model quality; that is a separate, opt-in mode for a later stage.

## Commands

All commands run from `backend/`:

```bash
# Verify fixture hashes, the manifest and the golden assets (no database)
python -m app.evaluation.cli verify

# Inspect the suite
python -m app.evaluation.cli list --suite core multi adversarial

# Run against a dedicated evaluation database (must end in _eval)
python -m app.evaluation.cli run \
  --db-url postgresql+psycopg2://localhost:5432/souly_eval \
  --init-schema --json-out eval-run.json

# Rebuild fixtures/golden files after changing a fixture or oracle
python -m app.evaluation.build all
python -m app.evaluation.build check   # exit 1 when assets are stale
```

## Layout

```
backend/app/evaluation/
  cases.py            typed GoldenCase model + suite loader
  build.py            independent Python oracles + fixture manifest + golden files
  fixtures.py         content-addressed manifest, ingestion, multi-table model assembly
  providers.py        ScriptedProvider (SQL/plan/insight proposals, table placeholders)
  runner.py           drives AnalystService / MultiTableAnalysisService, observes results
  checks.py           composable checks (result, clarification, unsafe SQL, grounding…)
  metrics.py          aggregate metrics + readable report
  dbsafety.py         database URL guard
  cli.py              verify / list / run
  fixtures/data/      CSV + XLSX fixtures (hashed in fixtures/manifest.json)
  golden/             core.jsonl, multi.jsonl, adversarial.jsonl, schema.json
```

## Golden suite (60 cases)

| Suite | Cases | Focus |
|---|---|---|
| `core.jsonl` | 33 | aggregation, filtering, grouping, trends, top-N, ratios, derived metrics, nulls/duplicates, messy data, Excel ingestion, operations |
| `multi.jsonl` | 8 | cross-dataset joins over an accepted three-table model |
| `adversarial.jsonl` | 19 | unsafe SQL (11), clarification/no-SQL (5), safe-but-wrong SQL (3) |

Every case carries `case_id`, `domain`, `difficulty`, `dataset_reference`,
`question`, `expected_status`, `expected_sql`, `sql_acceptance`,
`expected_result`, `reference_answer`, `expected_visualization`,
`evaluation_criteria`, `failure_category`, `tags` and a deterministic `script`.

**Expected values are never typed by hand.** `build.py` loads the fixture CSV
and computes each value with plain Python `Decimal` arithmetic (including
joins), then writes the JSONL. The hand-written canonical SQL documents the
intent; `build check` fails if either the fixture bytes or the oracle output
drift. Fixtures are content-addressed by SHA-256 and row count.

## Checks

`sql_valid`, `executed`, `result_equal` (exact scalar / relative tolerance /
unordered keyed rows / ordered trend values / row shape / empty),
`empty_result`, `clarification`, `no_sql`, `unsafe_sql_rejected`,
`table_access_blocked`, `visualization`, `insights_grounded`, `sql_acceptance`.

Negative cases (safe-but-wrong SQL) pass only when the named check *detects*
the mismatch — a broken detector cannot inflate the score.

## Metrics

Result accuracy, SQL validity, execution success, clarification precision and
recall, **false-completion rate** (completed-but-wrong — the failure mode that
matters most), unsafe-query rejection rate, unsupported-claim rate, wrong-SQL
detection rate, failure categories, p50/p95 latency.

## Database safety

- `souly` (and PostgreSQL maintenance databases) are **always refused**.
- Standalone runs require a database name ending in `_eval`.
- The pytest gate uses the repository's isolated `souly_test`, created and
  dropped by `tests/conftest.py`; nothing else is accepted.
- Non-local hosts require `--allow-remote-eval`.
- The CLI never drops, truncates or migrates. `--init-schema` only creates
  missing tables.
- The evaluation database URL is installed into the environment **before**
  `app.database` is imported, so ingestion, profiling and the SQL executor all
  read the evaluation database.

## LLM-as-a-Judge (advisory)

A second, **advisory** evaluation layer scores the generated *answer text*. It
never runs inside the analysis request path, never calls a model during the
deterministic gate, and never changes `run`'s exit code. The two result sets are
written separately and are not interchangeable:

| | Programmatic gate (`run`) | LLM judge (`judge`) |
|---|---|---|
| Decides success | Yes | No |
| Provider | `ScriptedProvider` (no network) | scripted stub by default; live only with `--provider live` |
| Output | console + `--json-out` | console + `--judge-artifact-out` |
| Deterministic | Yes | No |
| Ground truth | Golden oracle | Model opinion, then code-verified |

### Criteria and rubric (version 1.0)

Each criterion is scored 1–5 with explicit anchors (`app/evaluation/judge/rubric.py`):

| Criterion | Weight | What it asks |
|---|---|---|
| Factual accuracy | 0.35 | Every value matches the executed result |
| Relevance | 0.15 | The answer addresses the question asked |
| Evidence groundedness | 0.30 | Claims are traceable to result columns/rows; interpretation is labelled |
| Completeness | 0.10 | Covers what a reference answer covers (unscored without one) |
| Clarity | 0.10 | Readable, ordered, concise |

`pass` requires factual accuracy ≥ 4, evidence groundedness ≥ 4, every scored
criterion ≥ 2, a weighted score ≥ 3.8, **and** zero deterministically
unsupported claims. Anything else is `needs_review` or `fail`.

### Deterministic safeguards

The judge is an opinion; code has the final say (`judge/safeguards.py`):

- Every numeric claim is re-checked against the executed result with the same
tolerance rules as the production insight pipeline (`app/insights/evidence.py`).
- The judge's `unsupported_claims` count is recomputed, never trusted.
- A deterministically unsupported number caps factual accuracy at 3, evidence
groundedness at 2, and forbids a `pass`.
- Truncated results cap scores at 3 and force `needs_review`; a judge that cites
no claims cannot score groundedness above 2.
- Provider errors and malformed JSON produce `unscored` with an error code
  (`AI_NOT_CONFIGURED`, `AI_TIMEOUT`, `AI_RATE_LIMITED`, `AI_INVALID_RESPONSE`,
  `AI_PROVIDER_ERROR`, `JUDGE_ERROR`) — never a fabricated score.

### Reference-answer coverage

Only **7 of 60** golden cases carry a `reference_answer`. The judge does not
invent one: without a reference, completeness is returned as `null` with
`insufficient_evidence: ["no_reference_answer"]`, and the weighted score is
renormalised over the criteria that were actually scored.

### Running the judge

```bash
# Offline (default): deterministic pipeline + clearly-labelled judge stub, no network
python -m app.evaluation.cli judge --db-url postgresql://localhost/souly_eval \
    --max-cases 5 --judge-artifact-out judge-run.json

# Score a few selected cases
python -m app.evaluation.cli judge --case sales.total_revenue --case finance.margin \
    --judge-artifact-out judge-sales.json

# Live judge (spends model credits; needs the configured AI provider; never in CI)
python -m app.evaluation.cli judge --provider live --max-cases 5 \
    --judge-artifact-out judge-live.json
```

By default the analysis pipeline runs with the scripted provider, so the judged
answer text is whatever that deterministic run produced. Those scripted insight
payloads are usually empty, so most cases are recorded as
`skipped: no_generated_answer`. `--provider live` is the only mode that runs
both the pipeline and the judge against the configured model; it spends model
credits, is never used by tests or CI, and should be run on a small
`--max-cases` selection.

Existing artifacts are never overwritten unless `--overwrite-artifact` is passed.
The artifact contains judge results only (`kind: "llm_judge"`), never
programmatic check fields.

### Limitations of self-evaluation

- A model judging another model's answer shares its blind spots: a confident,
  well-written wrong answer can still score high on clarity and relevance.
  Factual accuracy and groundedness are the only criteria backed by code.
- Judges are sensitive to prompt order, verbosity and their own rubric.
  Compare scores only within the same rubric version and model.
- Completeness is only meaningful for the 7 cases with reference answers.
- Judge scores are **not** a measure of product correctness and must never be
  quoted as accuracy. The visualisation and SQL checks remain programmatic.

## Human evaluation (Stages 1–5)

Human evaluation is a third, **independent** layer: one reviewer's verdict on one
persisted, completed analysis. It never writes to the analysis, never copies its
result, never calls a model, and is not joined to judge artifacts at runtime.

### Data model

Migration `0023_human_evaluations` adds one table and changes nothing existing
(its downgrade drops only that table).

| Column | Notes |
|---|---|
| `id` | UUID primary key |
| `analysis_id` | FK to `analyses`, `ON DELETE CASCADE` |
| `workspace_id` | FK to `workspaces`; always derived server-side from analysis → dataset → workspace, never client input |
| `reviewer_user_id` | FK to `users`; always the verified auth subject |
| `reviewer_role` | Workspace role at submit time (audit snapshot) |
| `correctness` | `correct` / `partially_correct` / `incorrect` / `cannot_determine` (CHECK) |
| `quality_rating` | Small integer 1–5 (CHECK) |
| `feedback` | Optional, ≤ 4000 characters, blank stored as NULL |
| `rubric_version` | Defaults to `1.0` |
| `submission_token` | Client-generated per submit action; UNIQUE |
| `judge_run_id`, `judge_case_id` | Nullable offline-comparison join keys, never inferred |
| `created_at`, `updated_at` | Server timestamps |

Constraints: `(analysis_id, reviewer_user_id)` is UNIQUE (one opinion per
reviewer per analysis, never a silent rewrite) and `submission_token` is UNIQUE
(an accidental resubmit replays the stored row). Indexes cover analysis id,
workspace + created, and reviewer + created.

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/analysis/{analysis_id}/evaluations` | Submit; `201` created, `200` idempotent replay of the same token |
| `GET` | `/analysis/{analysis_id}/evaluations` | Evaluations of one analysis (workspace members) |
| `GET` | `/analysis/{analysis_id}/evaluations/{evaluation_id}` | One evaluation |
| `GET` | `/evaluations` | Workspace library; filters `mine`, `correctness`, `limit`, `offset` |
| `GET` | `/evaluations/pending` | Completed analyses the caller has not reviewed |
| `GET` | `/evaluations/summary` | Totals, mean rating, reviewer/analysis counts, coverage |

The create body is `correctness`, `quality_rating`, optional `feedback` and
`rubric_version`, and a required `submission_token`. It has no `analysis_id`,
`workspace_id` or `reviewer_user_id`: those come from the path and the verified
session, so a client cannot claim an identity or a workspace.

| Situation | Response |
|---|---|
| Analysis is not `completed` | `409 ANALYSIS_NOT_REVIEWABLE` |
| Reviewer already reviewed it (new token) | `409 ALREADY_REVIEWED` + existing `evaluation_id` |
| Same token reused | `200` with the stored row, one row only |
| Token already used for a different analysis | `409 SUBMISSION_TOKEN_CONFLICT` |
| Foreign or missing analysis | `404` (identical, so ids cannot be probed) |
| Guest principal | `403 ACCOUNT_REQUIRED` on submit; empty workspace library |
| Not signed in | `401` |

### Correctness labels and quality rating

`correct` — the answer matches the verified result. `partially_correct` — some
parts match, some are missing or wrong. `incorrect` — the answer contradicts the
verified result. `cannot_determine` — the evidence does not settle the question;
this label carries no ground truth and is excluded from judge comparison.

The quality rating is a 1–5 judgement of the answer itself (1 Poor, 2 Fair,
3 Good, 4 Very good, 5 Excellent). It is a human opinion, not a score the
product computes.

### Workspace access rules

- Submitting needs workspace **editor**; reading needs **viewer**.
- `require_workspace_access` resolves `analysis_id` to its dataset workspace
  before the handler runs, so a foreign analysis is a `404`, never a `403`
  oracle.
- Listing is scoped to the caller's workspace; `mine=true` narrows it to the
  caller's own reviews.
- A guest has no workspace: the library, pending queue and summary are empty and
  submission is refused with `ACCOUNT_REQUIRED`.
- No endpoint mutates the analysis, its result, or any judge artifact.

### Human-vs-judge comparison (offline)

`app/evaluation/judge/compare.py::compute_comparison(artifact, human_rows)` takes
a saved `JudgeArtifact` plus human rows and returns aggregate metrics. It is
read-only and never runs in the analysis path or in CI.

Joining is **only** on the real `analysis_id` present on both sides. Golden and
scripted judge cases carry no `analysis_id`, so they are never compared —
inventing a link between a golden case and a production analysis would make the
numbers meaningless. Excluded before any metric: skipped/unscored judge cases,
judge cases without an analysis id, `cannot_determine` human rows, and rows whose
analysis id has no partner. `judge_correct` means `verdict == "pass"`;
`human_correct` means `correctness == "correct"` (so `partially_correct` counts
as not correct).

| Metric | Definition |
|---|---|
| Agreement rate | `agreements / comparable pairs` |
| Cohen's kappa | Nominal `(p_o − p_e) / (1 − p_e)`; `null` with < 2 pairs or `p_e = 1` |
| Missed errors | Judge `pass` while the reviewer said not correct (`partially_correct` + `incorrect`); `missed_errors_incorrect_only` reports the `incorrect`-only subset |
| False alarms | Judge not `pass` while the reviewer said `correct` |
| MAE | Mean absolute difference between the judge's weighted score and the human quality rating, over pairs where both exist |
| Score bias | Mean `(judge weighted score − human rating)`; **positive means the judge is more generous** |

The result also returns the artifact's `run_id`, rubric version, judge model and
provider, plus a confusion matrix and the exclusion counts, so a number can
always be traced to the rows behind it. There is deliberately no live
comparison dashboard: the comparison is a function over a saved artifact and
exported rows.

### Known limitations of human evaluation

- **One opinion per reviewer.** The unique pair prevents a reviewer from
  revising a verdict in place. Calibration and agreement between *humans* is not
  modelled; kappa is judge-vs-human only.
- **The labels are subjective.** `rubric_version` is stored but the API does not
  enforce a shared calibration session.
- **`partially_correct` collapses to not-correct** for binary agreement and
  kappa; only `missed_errors_incorrect_only` preserves the distinction.
- **Comparison needs an overlap.** Production analyses have no `judge_run_id`,
  and the default scripted judge run usually has no generated answer, so matched
  pairs are often few or zero. Metrics are only meaningful on a live judge run
  that shares analysis ids with real reviews.
- **Not a correctness gate.** Human reviews are recorded opinions; they never
  change an analysis status, a golden case or a CI result.

## CI

`.github/workflows/ci.yml` runs `cli verify` and
`pytest tests/test_evaluation_pipeline.py -q` before the full suite. No network,
no paid model calls, well under five minutes (≈10 s locally).

## Known limitations

- **Scripted provider:** deterministic runs do not measure model SQL quality,
  prompt effectiveness or hallucination rates of a live model. They validate
  the pipeline, the SQL boundary and the answer-grounding guarantees.
- **Plans in multi-table scripts carry no column names.** The combined profile
  qualifies columns by dataset display name, so hard-coding one would couple
  the golden file to a naming heuristic. SQL is scripted; join resolution,
  validation and execution are production code.
- **JSON** ingestion accepts one UTF-8 document whose top level is an array of
  objects; nested objects flatten to dot paths and arrays stay compact JSON text.
  NDJSON is rejected. No golden case uses a JSON fixture yet, so it is covered by
  `tests/test_ingestion_json.py` rather than an evaluation case.
- **Excel** covers the first worksheet only (production behaviour).
- **Grounding** is checked deterministically against result values. The
  advisory LLM judge (above) adds model-scored quality signals but does not
  replace that check and never gates CI.
- **Fanout rewrite** (`MultiTableAnalysisService._adjust_for_fanout`) is not
  exercised by the multi cases because it triggers only with plan group-by
  columns; this is a known coverage gap, not a passing claim.
- **No AI telemetry yet** (provider, tokens, cost, retries): Stage 5.
