# Souly AI — Phase 27 Release QA Checklist

> Historical Phase 27 record. Counts and statuses below were accurate at that
> time; current release evidence is in `docs/project-status/PROJECT_COMPLETION_STATUS.md` and the
> exact launch steps are in `docs/deployment/RELEASE_CHECKLIST.md`.

This checklist records the evaluation of the verified Souly codebase against the
Phase 27 goals (real-user testing, AI evaluation, release validation). It is a
record of *what was tested* and *what it showed*; it is not a product roadmap.

## How these were produced

- Backend: 519 pytest tests (real PostgreSQL; AI always scripted/fake).
- Frontend: 129 Vitest tests + lint + tsc + production build.
- Evaluation harness: `scripts/evaluation_test_harness.py`, `scripts/golden_question_values.py`,
  `scripts/security_isolation_tests.py` (the golden-question oracles and
  security/isolation/hallucination drivers above).
- Fresh-DB migration chain 0001→0015 clean; `alembic check` no drift.
- E2E: `scripts/e2e_phase25.py` passed (plan → approve → run → finding →
  follow-up reuse → report → dashboard).

## Release checklist

### Data

- [x] CSV ingest (10k+ row dataset, missing values, duplicate IDs) (golden Q1–Q8)
- [x] XLSX/XLS ingest — unchanged, verified by existing suite
- [x] Large file handling — preview/ingestion bounded (limit 1–100, row/byte caps)
- [x] Invalid file handling — extension + magic sniff + size + binary rejection

### Analysis

- [x] Single-table analysis — golden questions (total revenue, by region, top region, monthly trend, AOV, category top)
- [x] Multi-table analysis — dataset B golden questions (segment, category, region via accepted-relationship join)
- [x] Unsafe SQL blocked — DELETE/UPDATE/DROP/CREATE rejected by AST validator
- [x] Timeout — AI provider timeout returns `generation_failed` (no hang)
- [x] Verification — executed result is the ground truth; never the AI's numbers

### Modeling

- [x] Relationships — detection, manual, accept/reject/reapply
- [x] Star / Snowflake / Galaxy shapes — graph + join-path
- [x] AI suggestions — validated with backend validation_score; never auto-accepted
- [x] Manual editing — revalidated server-side

### Dashboard

- [x] Create / Edit / Resize / Reorder / Delete — bounded (24 items), persistence verified
- [x] Item references verified analyses only

### Reports

- [x] Create / Edit / AI edit / Refresh / Export / Share / Schedule
- [x] Blocks reference analyses; report survives deleted analysis (`Analysis unavailable`)
- [x] PDF/PPTX export renders verified state, no SQL leakage (sanitized)

### AI Analyst

- [x] Plan, approval, execution, adaptive steps, findings, report/dashboard creation
- [x] BUDGETS enforced: 12 steps, 5 adaptive, 2 parallel, 600s runtime
- [x] Pause/resume/cancel; completed findings retained; deterministic synthesis

### Security

- [x] Authorization — constant-time API-key auth on all business endpoints
- [x] SQL validation — read-only, single-statement, dataset-isolated
- [x] Prompt injection — treated as data, never instructions; no privileged action
- [x] Public share isolation — token-by-hash lookup, presentation-only payload
- [x] Secret handling — no secrets in repo; .env.example placeholders only

## Release gate results

- Backend tests: **519 passed**, 18 warnings
- Frontend tests: **129 passed**
- Lint/tsc/build: clean
- Fresh-DB migration: clean; dev DB upgraded to 0015; `alembic check` no drift
- Live E2E: passed (plan → approve → run → verified finding → follow-up reuse → report → dashboard)

## No critical security issue
No known data-isolation issue
No broken migration
No broken production build
No major frontend runtime errors
No unhandled privileged AI pathway
No secrets in repository

## Ready status

**READY FOR v1.0.0** — the product is feature-complete and verified; this phase
is a release freeze with documentation, not a feature phase.
