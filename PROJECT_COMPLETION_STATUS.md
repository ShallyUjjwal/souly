# Souly AI — Project Completion Status

Living progress record. Resume from here after an interrupted session.
Statuses: COMPLETE (implemented + verified) · PARTIAL · BLOCKED · NOT STARTED · FAILED.
"Live" = real external service called. "Mocked" = scripted provider / in-memory transport.

_Last updated: 2026-11-10_

## Decisions

- **AI provider for v1: Groq** (OpenAI-compatible, `openai/gpt-oss-120b`). The user
  has no Google AI Studio key; Gemini stays implemented but **not live-verified**.
- Repository is now a single git monorepo (`main`). The frontend's former
  standalone `.git` (one create-next-app commit) is preserved at
  `../souly-git-backups/frontend-dot-git`.

## Phase status

| Phase | Status | Evidence / notes |
|---|---|---|
| 7A Gemini provider | PARTIAL | 21 mocked tests pass. **BLOCKED — NOT LIVE VERIFIED** (no Gemini key). |
| 7A.1 Live provider verification (Groq) | COMPLETE | `tests/test_live_ai_smoke.py` 8/8 live: KPI 750, region 250/320/180, monthly 300/330/120 all match Postgres; injection blocked; bad key/model sanitized. |
| 7A.2 OpenAI-compatible hardening | COMPLETE | `AI_MAX_RETRIES` honoured, persistent 429 → `AI_RATE_LIMITED` (429), client closed per call. 17 mocked tests + live re-run 8/8 (429s recovered by retries, no event-loop errors). |
| 0 Repository recovery | PARTIAL | Git baseline, secret scan clean, Starlette/FastAPI upgrade (pip-audit clean), migration round trip verified, CI workflow written. CI **not run on GitHub** (no remote). |
| 7B AI Analyst gaps | NOT STARTED | Follow-up suggestions missing; ranking question kept 0 insights live. |
| 7C Conversations | NOT STARTED | Audit pending. |
| 7D Streaming | NOT STARTED | No streaming in codebase; evaluate fit. |
| 7E Evaluation suite (50+ Q) | NOT STARTED | Reuse `scripts/evaluation_test_harness.py`, `golden_question_values.py`. |
| 8 Core product verification | NOT STARTED | |
| 9 Data quality / intelligence | NOT STARTED | |
| 10 Security audit | NOT STARTED | Supabase auth **BLOCKED — NOT LIVE VERIFIED** (no project credentials). |
| 11 QA / browser E2E | NOT STARTED | |
| 12 Deployment readiness | NOT STARTED | Docker 28 available locally. |
| 13 Launch readiness | NOT STARTED | |
| 14 Docs / portfolio | NOT STARTED | |

## Latest test results (actually run)

| Suite | Command | Result |
|---|---|---|
| Backend offline | `cd backend && .venv/Scripts/python.exe -m pytest -q` | 595 passed, 8 skipped (skips = live AI tests) |
| Backend live AI (Groq) | `SOULY_LIVE_AI=1 ... pytest tests/test_live_ai_smoke.py -s` | 8 passed |
| Migrations | upgrade head → check → downgrade base → upgrade head (scratch DB) | OK, no drift |
| Backend deps | `pip-audit -r requirements.txt` | No known vulnerabilities |
| Frontend unit | `npm test` | 164 passed (18 files) |
| Frontend types / lint / build | `npx tsc --noEmit`, `npm run lint`, `npm run build` | all exit 0 |
| Frontend deps | `npm audit --omit=dev` | 0 vulnerabilities |

## Changed files (since baseline audit)

- `backend/app/ai/provider.py` — 7A.2 hardening.
- `backend/tests/test_openai_compatible_provider.py` — new (mocked).
- `backend/tests/test_live_ai_smoke.py` — new (live, opt-in).
- `backend/tests/conftest.py` — offline suite blanks AI credentials (hermetic).
- `backend/requirements.txt` — fastapi 0.162.3, starlette 1.10.0, pytest 9.2.0, pytest-asyncio 1.4.1.post1.
- `backend/.env.example` — removed stray `[TEMPLATE]` lines; Groq example.
- `docker-compose.yml` — persistent `exports` volume.
- `.gitignore`, `frontend/.gitignore`, `.gitattributes`, `.github/workflows/ci.yml` — new/updated.

## Blockers (external)

1. Supabase project (URL, anon key) — needed for real sign-in and two-account isolation tests.
2. Gemini API key — only if Gemini is to be verified.
3. GitHub remote — to run CI.
4. Hosting / domain accounts — Phase 12.

## Known issues / risks

- Groq free tier rate-limits heavily (429s during every live run; retries recover).
- `frontend/.env.local` defines `NEXT_PUBLIC_API_URL`, which the code does not use (proxy reads `SOULY_BACKEND_URL`).
- `scripts/phase27_release_qa_checklist.md` claims "READY FOR v1.0.0"; it predates Phase 4 and used scripted AI only. Treat as historical.
- Groq API key was pasted into chat on 2026-11-10 — user should rotate it.

## Next steps

1. Commit Phase 0.
2. Phase 7B: audit analyst pipeline; add evidence-backed follow-up suggestions; investigate 0-insight ranking result.
