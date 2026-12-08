# Souly AI - Testing and Verification

## Strategy

Testing follows the trust boundaries:

- **Unit/service tests** for ingestion, profiling, planning, validation,
  execution, exports, quality scoring and anomaly math.
- **API/integration tests** against real PostgreSQL for endpoints, persistence,
  authorization and error contracts.
- **Frontend unit/component tests** for API contracts, error mapping, proxy
  behavior, state rendering and the anomaly panel.
- **Deterministic evaluation** for planner/execution/unsafe-SQL invariants.
- **Browser QA** for rendered layout and key interactions at four widths.
- **Build/dependency checks** for deployability and known vulnerabilities.

AI tests use scripted providers by default. The live-provider smoke suite is
opt-in and skipped in the hermetic run.

## Final automated results

| Check | Command | Result |
|---|---|---|
| Backend suite | `cd backend && .venv/Scripts/python.exe -m pytest -q` | **694 passed, 12 skipped** |
| Frontend suite | `cd frontend && npm test` | **176 passed** (20 files) |
| TypeScript | `npx tsc --noEmit` | pass |
| ESLint | `npm run lint` | pass |
| Production build | `npm run build` | pass |
| Python dependencies | `.venv/Scripts/python.exe -m pip check` | pass |
| Python audit | `pip-audit` | pass, no known vulnerabilities |
| npm production audit | `npm audit --omit=dev --audit-level=high` | 0 vulnerabilities |

The 12 backend skips are opt-in live-AI tests, not failures.

After upgrading `pillow` to 13.0.0 and `certifi` to 2026.10.23, the 35
export/report tests were rerun (35 passed) and then the full backend suite was
rerun. A fresh production-build smoke also returned 200 for health, DB health,
frontend, proxy datasets and same-origin anomaly detection, and 403 for a
cross-origin mutation.

## Coverage highlights

- Ingestion/profile/preview/deletion and workspace access.
- Dataset rename (display name only; physical table unchanged).
- SQL generation, AST validation, execution limits, unsafe statement rejection.
- Multi-table joins, accepted relationships, fanout behavior.
- Result processing, visualization, evidence-checked insights.
- Conversations, dashboards, reports, PDF/PPTX exports, sharing and schedules.
- Data-quality heuristic edge cases and labels.
- Persisted-result CSV/XLSX export: data, columns, formula injection, no SQL
  re-execution, authorization, completed-only requirement, XLSX readability.
- Standalone anomaly detection: robust z-score, IQR, invalid columns,
  insufficient history, missing dataset, source rows unchanged.
- 50-case deterministic evaluation suite plus guard tests.
- Proxy same-origin enforcement, credential stripping/injection, binary
  responses and size limits.

Release-prep checks recorded before this audit: production fail-closed
configuration and workspace/auth isolation (`25 passed`), frontend auth helpers
(`2 passed`), `docker compose config` validation, and an Alembic upgrade/check/
downgrade/upgrade round trip against a temporary database. The repeatable live
two-user script is `scripts/live_workspace_isolation.py`; it exits `2` with a
clear BLOCKED message until two real Souly access tokens are supplied.

**Current audit correction (2026-11-22):** Docker is available. This audit
validated `docker compose config` with dummy values and confirmed the existing
`souly-backend:latest` and `souly-frontend:latest` images, but did not rebuild
them. The earlier “Docker daemon unavailable” sentence applies only to the
2026-11-11 pass and is no longer a current environment limitation. Live
identity, deployment, SMTP and load testing remain unverified.

## Browser QA

Performed against the running Next.js app and FastAPI backend with a seeded
16-row dataset and a real Groq-backed persisted analysis. Screenshots are in
[`qa/`](qa/); the script is [`qa/run-qa.mjs`](qa/run-qa.mjs).

| View | Width x height | Result |
|---|---|---|
| Home (dark/light) | 1440 x 900 | Rendered; no page overflow |
| Dataset overview | 1440 x 900 | Rendered; quality card and metadata visible |
| Dataset quality | 1440 x 900 | Quality 100/100 and heuristic caveat visible |
| Dataset anomalies | 1440 x 900 | Real result: May 2024 spike, 586 vs 185 baseline |
| Rename modal | 1440 x 900 | Dialog opens, existing name populated, no clipping |
| Analysis result | 1280 x 800 | Chart, evidence, SQL/export controls rendered |
| Reports library | 1440 x 900 | Rendered; existing reports listed |
| Dashboards library | 1440 x 900 | Rendered; existing boards listed |
| Data models | 1440 x 900 | Rendered; existing models listed |
| Conversations | 1440 x 900 | Rendered; existing conversations listed |
| Not-found state | 1440 x 900 | Safe empty state (no stack trace) |
| Dataset overview | 768 x 1024 | Rendered; no page overflow |
| Home | 390 x 844 | Rendered; stacked cards, mobile header |
| Dataset overview | 390 x 844 | Rendered; controls stack, tabs scroll horizontally |
| Dataset anomalies | 390 x 844 | Rendered; form stacks; no page overflow |

Automated rendered checks found `scrollWidth == viewport width` for every
captured page. At 390px the dataset tab strip intentionally exceeds the content
width inside its own `overflow-x-auto` container; the page itself does not
overflow. The anomaly capture shows the top of the stacked form; the result is
below the fold by design and requires normal page scrolling.

This is meaningful visual/interaction QA, but it is **not exhaustive**: some
detail routes (analysis at 390, report/dashboard/model detail, settings, login,
register, shared report), every loading/error variant and full authenticated
role matrix were not visually exercised.

## Deterministic AI evaluation

`backend/tests/test_evaluation_suite.py` contains 50 cases plus guard tests:
planner, execution/oracle and unsafe-SQL rejection. It verifies pipeline
invariants, not live model quality. A live Groq integration call succeeded in
this session; live Gemini remains blocked by a missing key.

## Reproduce

```bash
# Backend (PostgreSQL required; test DB is created/reset by fixtures)
cd backend
.venv/Scripts/python.exe -m pytest -q

# Frontend
cd frontend
npm test
npx tsc --noEmit
npm run lint
npm run build
npm audit --omit=dev --audit-level=high

# Dependency checks
cd ../backend
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m pip_audit
```

## Limitations

- No live two-account auth test.
- No live Gemini call.
- No deployed-environment test.
- No exhaustive cross-browser or screen-reader audit.
- Browser screenshots use Chromium headless; Firefox/Safari were not tested.
