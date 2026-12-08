# Stage 7 — Final Browser End-to-End Verification Report

Date: 2026-12-08 · Scope: verification and bug fixing only (no features, no redesign) · Nothing committed, pushed or deployed.

## 1. Overall verdict: **PARTIAL**

Every core journey was exercised through the real browser UI and works: authentication, workspace isolation, CSV/Excel/JSON ingestion, the AI analysis pipeline (SQL, results, charts, insights, clarification, read-only enforcement), Report Builder editing and autosave, AI summary gating, PDF and PPTX export, dashboards and failure handling. One Medium defect was found and fixed. The full backend and frontend regression is green.

It is **not a PASS** because these required items were **not verified** (see section 12): real-AI behaviour through the browser (Groq was rate-limited, so AI results here are **scripted**), the multi-table journey, the email-based password-reset and verification flows, the upload-concurrency limit, a visual render of the PPTX, and natural access-token expiry timing.

## 2. Environment and browser

| Item | Value |
|---|---|
| Browser | Claude desktop app built-in browser pane (Chromium); desktop 1024x768 and 1440x900, mobile 375x812 |
| Frontend | Production Next.js build (`next start`, port 3000) built from the working tree, rebuilt after the fix |
| Backend | FastAPI/uvicorn on 127.0.0.1:8002, `ENVIRONMENT=development`, auth required, email verification off, guest access off |
| Database | **`souly_test` only** (recreated empty and migrated to `0025_email_verification` with Alembic before the run) |
| AI | **Scripted local provider** injected by an out-of-repo launcher (see section 5). Live Groq was tried once and returned `AI_RATE_LIMITED`; it was not retried. Langfuse disabled for the run. |
| Test data | Synthetic only (`sales_e2e.csv` 120 rows, `big_orders_e2e.csv` 12,000 rows, `customers_e2e.xlsx`, `support_tickets.json`). Two synthetic accounts (`user.a@example.com`, `user.b@example.com`); credentials are not recorded here. |

Environment checks: frontend serves `/login` 200; backend `/health` ok; the frontend's same-origin proxy reaches the backend; the backend was confirmed to be on `souly_test`; required settings were present (no secrets printed). Harness-only note: `next start` warns that the project uses `output: "standalone"`; the Docker image runs `node server.js`, so this affects only this harness.

## 3. Journeys tested

Legend: PASS = executed and observed; PASS (scripted) = executed with the scripted AI; NOT VERIFIED = not executed.

### A. Authentication
| Scenario | Result |
|---|---|
| Protected page while logged out | PASS: `/dashboard` and a report URL redirect to `/login?next=…` |
| Registration | PASS: creates the account and a personal workspace |
| Registration with a reserved-TLD email | PASS (validation works); message is generic, see O6 |
| Login with valid credentials | PASS (user A, twice) |
| Login with invalid credentials | PASS: wrong password and unknown email show the identical message, so no account enumeration |
| Session persistence after refresh / full page load | PASS; access/refresh tokens are not readable by script (HttpOnly cookies; only CSRF and theme cookies are visible) |
| Logout | PASS: lands on `/login`; protected URLs redirect again |
| Token refresh | PASS: after the backend was restarted with a different JWT secret, the next page load got 401s, then `POST /auth/refresh` 200, and continued without a login prompt |
| Login rate limiting | PASS: 11th wrong attempt returns 429 `AUTH_RATE_LIMITED` (no `Retry-After` header, see O8) |
| Forgot password | PASS (API): identical 202 for known and unknown email |
| Password-reset and verification email flows | **NOT VERIFIED**: no email provider is configured in the test environment and verification was disabled |
| Natural access-token expiry during a workflow | **NOT VERIFIED** (the secret rotation above exercises the same refresh path; timing expiry was not waited out) |

### B. Workspace and authorization
| Scenario | Result |
|---|---|
| Personal workspace created and navigable | PASS |
| User B cannot read/modify user A's report, dataset, analysis, export list, or delete A's dataset | PASS: all 404 (existence not leaked), via the browser session |
| User B forcing A's workspace id | PASS: 403 `WORKSPACE_ACCESS_DENIED` |
| User B downloading A's PDF/PPTX export | PASS: 404; with A's workspace header 403; no token 401; bad token 401 |
| B opens A's report URL in the UI | PASS: clean "Report not found" page |
| B's report/dataset lists | PASS: empty |
| Guest restrictions | PASS: guest endpoint returns 403 `GUEST_ACCESS_DISABLED` |

### C. Dataset ingestion
| Scenario | Result |
|---|---|
| CSV upload, preview, schema review and save (v2) | PASS: 120 rows, 6 columns, types integer/date/string, quality 100/100 |
| Excel upload (`customers_e2e.xlsx`) | PASS: 4 columns detected, review page shown |
| JSON upload (`support_tickets.json`) | PASS: 4 columns detected |
| Unsupported file (`.txt`) | PASS: rejected client-side with a clear message (see O5) |
| Empty file | PASS: "That file is empty." |
| Malformed JSON | PASS: "Nothing was saved … check that it contains a header row…"; leaves a `failed` dataset record and a header alert "1 dataset failed ingestion" (see O9) |
| Recovery after failure | PASS: valid uploads succeed immediately afterwards |
| Upload concurrency limit | **NOT VERIFIED** in the browser (covered by backend tests) |

### D. AI-powered analysis (all PASS (scripted); not real AI)
| Question | Observed |
|---|---|
| Aggregation: "total revenue" / filter "revenue for the North region" | KPI 15,020, matches independently computed value |
| Grouping: "total revenue by region" | 4 rows: North 15,020, West 14,710, East 14,400, South 14,090; exactly the sums computed from the generated data |
| Two-dimension grouping: "revenue by product and region" | 12 rows; table shown with the stated reason (no clean single chart) |
| Time grouping: "revenue by month" | 12 rows, bar chart |
| Empty result: "revenue for the Mars region" | 0 rows; "No matching records were found." |
| Ambiguous: "How are we doing?" | One clarification card; answering it ("revenue by region") completes the analysis |
| Destructive: scripted model returns `DELETE FROM …` | Blocked: `SQL_VALIDATION_FAILED`, reason `NON_READ_ONLY`, `executed_query` null; the table afterwards still has 120 rows and revenue sum 58,220 |
| Generated SQL view, evidence panel, insight area | Inspected (SQL shown, "validated and executed", "Numbers come from the executed query, never from a language model") |
| Real Groq | **Failed call observed, not retried:** UI shows "Souly is rate-limited on the AI provider right now. Please wait a moment and try again." This verifies the failed-AI UX only. |
| Multi-table question | **NOT VERIFIED** in the browser (the Excel customers sheet has no join key to the sales data; covered by backend tests and live Stage 3) |
| LLM-written insights | **NOT VERIFIED** (the scripted provider returns none) |

### E. Charts and exploration
| Scenario | Result |
|---|---|
| Chart renders; labels and values match results | PASS: bar heights are proportional to 15,020/14,710/14,400/14,090; PDF data labels 15.0K/14.7K/14.4K/14.1K match |
| Empty results | PASS |
| Large result (12,000-row dataset, "List all orders") | PASS: capped at 10,000 rows, "Showing the first 10,000 of a larger result"; page responsive (scroll 81 ms, ~50 MB heap) |
| Loading / error states | PASS (failed AI; backend down) |
| Refresh | PASS |
| Multiple series | **NOT VERIFIED**: the chart selector shows a table for two categorical dimensions; no multi-series chart was exercised |

### F. Report Builder (AI parts PASS (scripted))
| Scenario | Result |
|---|---|
| Create report from an analysis | PASS |
| Add title, text, KPI, chart, table blocks | PASS |
| Edit heading and narrative text; autosave | PASS: stored within 4 s; persisted after reload |
| Reorder blocks | PASS |
| Delete section with confirmation | PASS: dialog; Cancel keeps it; confirm removes it |
| Delete block | Works but has no confirmation or undo (O1) |
| Suggest structure, then apply | PASS: "Revenue results" section created |
| Executive summary: acceptable AI draft | PASS: accepted and stored |
| Executive summary: unsupported AI draft ("grew 45% in 2024… market demand") | PASS: rejected; none of that text reaches the page, PDF or PPTX; deterministic fallback used (see O2) |
| Save/reload/metadata persistence | PASS |
| Add to Board / dashboard | PASS |
| Section-delete then summary | **DEFECT D1, fixed and re-verified** |

### G. PDF and PPTX exports (files downloaded and opened)
| Check | Result |
|---|---|
| Download from the UI | PASS: PDF 171,945 bytes `application/pdf`; PPTX 102,866 bytes; filenames `E2E-Sales-Report-2026-12-08.pdf/.pptx` (safe) |
| PDF content (PyMuPDF) | 4 pages; title "E2E Sales Report"; KPI 15,020; charts rendered as images; all 12 table rows; "no result rows" note for the empty analysis; "Verified analysis" labels |
| PPTX content (python-pptx) | 13 slides; same content; table 13x3 (header + 12); 0 shapes outside the slide; core title property empty (O7) |
| Truncation disclosure | PASS: "Chart shows the first 500 of 10,000 rows; the complete result is available in Souly." in both formats |
| Long text (6,942 characters including a 400-character unbroken string) | PASS: PDF wraps inside the margins over pages; PPTX splits across slides, no shape outside the slide |
| Multiple KPI blocks | **PARTIAL**: one KPI block rendered; several-KPI layout not separately tested |
| Visual fit of PPTX text boxes | **NOT VERIFIED**: no PowerPoint/LibreOffice renderer available |
| Another user's exports | PASS (section B) |

### H. Reliability and errors
| Scenario | Result |
|---|---|
| Backend unreachable | PASS: BFF returns 502 `BACKEND_UNREACHABLE`; UI shows "Datasets couldn't be loaded — The Souly backend is unreachable" with Try again (header shows "Sign in", see O4) |
| Backend restored | PASS: recovered without a login prompt |
| 401 / 403 / 404 / 429 / 502 | Observed and handled; 500/504 were not produced (backend logs contain no 500/504 and no tracebacks) |
| Navigation, refresh | PASS |
| Failed upload recovery | PASS |
| Mobile 375x812 (analysis, report) | PASS: no horizontal overflow; header overlap, see O3 |
| Console errors | Only HTTP status errors from deliberately induced cases (422, 401, 403, 404, 502) and a blocked iframe (X-Frame-Options DENY working as intended); **no JavaScript exceptions or React errors** |

## 4. Console, network and backend errors
- Console: see above; all attributable to induced cases.
- Backend: no tracebacks, no 500/504 in either backend log. Expected warnings only (e.g. `SQL validation failed … NON_READ_ONLY`, the D1 404, login 401s/429).

## 5. How the AI was driven (so results are not over-read)
The pipeline (planner, SQL validation, conformance, read-only execution, deterministic summary, chart, evidence gate) was real. Only the model's words were scripted by a launcher kept outside the repository (scratchpad), which returns fixed SQL per question, including a deliberately destructive statement to test the real validator, and fixed report text, including a deliberately unsupported summary to test the real claim gate. **No claim in this report depends on real model quality.**

## 6. Defects found and fixed
| ID | Severity | Journey | Steps | Expected | Actual | Root cause | Fix |
|---|---|---|---|---|---|---|---|
| D1 | **Medium** | Report Builder, `/reports/{id}` | Edit report, add a section (it becomes active), delete it, click "Executive summary" (or add a block) | Summary generated | Request sent the deleted section id; backend 404 `REPORT_SECTION_NOT_FOUND`; UI toast "That section doesn't exist anymore. Reload…"; reload recovers | `deleteSection` never cleared `activeSectionId` when the deleted section was active | [page.tsx](../../frontend/src/app/reports/[reportId]/page.tsx): clear the active section after a successful delete |

Re-verified in the browser after rebuilding the frontend: create section, delete, then summary returns 200 with no error. No Critical or High defects were found.

## 7. Regression tests added
- [report-builder-hardening.test.tsx](../../frontend/src/app/reports/report-builder-hardening.test.tsx): "does not keep targeting a deleted active section". Confirmed to fail without the fix and pass with it.

## 8. Observations not fixed (Low; no MVP blocker)
| ID | Observation |
|---|---|
| O1 | Block removal has no confirmation or undo; removing a hand-written text block loses the text (analysis-backed blocks are harmless) |
| O2 | When an AI summary is rejected, the fallback is a raw `key = value (description)` list and the UI does not say an AI draft was replaced |
| O3 | Mobile header: the workspace name is overlapped by the search and bell icons |
| O4 | With the backend down the header shows "Sign in" although the session is valid |
| O5 | Unsupported-file message says "CSV or Excel" although JSON is accepted |
| O6 | Registration with a reserved TLD (`.test`) shows the generic "Check the email address, and use a password with at least 12 characters" |
| O7 | PPTX core "title" property is empty (the PDF title is set) |
| O8 | 429 responses have no `Retry-After` header |
| O9 | A failed upload leaves a `failed` dataset record and a header alert; deletion of that record was not exercised |
| O10 | The analysis page renders the 10,000-row result twice (two tables in the DOM) |

## 9. Exact automated results
| Suite | Result |
|---|---|
| Backend `pytest -q` (full) | **1463 passed, 26 skipped, 0 failed, 0 errors** (1489 collected), 44 warnings, 900.9 s |
| Frontend `vitest run` | **366 passed / 40 files, 0 failed** |
| Frontend `tsc --noEmit` | exit 0 |
| Frontend `eslint` | exit 0: 0 errors, 1 warning (existing unused import in `evaluation-form.tsx`) |
| Frontend `next build` (production) | exit 0, run twice (before and after the fix) |
| Relevant security/report/export tests | included in the full backend run |

Skips (26) are all live-provider tests gated on `SOULY_LIVE_AI=1`: 12 `test_live_ai_smoke`, 6 `test_live_groq_structured_output`, 4 `test_live_ai_reliability_smoke`, 2 `test_live_langfuse_cloud`, 2 `test_live_langfuse_summaries`. They were verified live in Stages 3 and 4, and were not re-run here because the provider was rate-limited. Backend warnings are unchanged: mostly Starlette/FastAPI deprecations (including `on_event` in `app/main.py`).

## 10. Database safety
- Only `souly_test` was used by the application and tests. A throwaway database `souly_e2e_stage6` was created earlier in the stage, then dropped before any browser testing, because the stage rules name `souly_test` only.
- Main `souly` database: revision `0024_custom_auth`, 42 tables, 2,068 rows; per-table counts **identical** before and after (read-only fingerprint). No migration was run against it.
- `souly_test` was recreated and migrated to head for the E2E run, then reset to empty before the regression suite; it ends empty.
- No connection strings or credentials were printed; `.env` was not modified (timestamp unchanged).
- Git: working-tree status unchanged in count and content hash (300 entries); only two files were edited (the report page and its test), both already modified/untracked. Nothing committed, pushed or deployed.

## 11. Evidence
Screenshots and downloaded PDF/PPTX files were taken during the session in a scratchpad folder outside the repository (page renders of the PDFs were reviewed). They are not stored in the repository.

## 12. Remaining blockers and risks
Not verified in this stage: (1) real-AI answers through the browser, because Groq was rate-limited, so real model behaviour in the report and analysis UI is unconfirmed here (verified live in Stage 3); (2) multi-table question in the browser; (3) email-based password reset and email verification flows; (4) upload-concurrency limit in the browser; (5) PPTX visual rendering; (6) several-KPI export layout; (7) natural access-token expiry. Residual risk: the claim gate is keyword-based (Stage 2 finding) and the scripted AI cannot reveal real phrasing it would miss.

## 13. Ready for Stage 8 (deployment preparation)?
**Conditionally yes for deployment preparation, not for deployment.** No Critical or High defects remain and regression is green, so drafting the deployment checklist can begin. Before any real deployment, (a) re-run the real-AI summary and analysis checks once Groq capacity is available, (b) run the Docker/Caddy/backup items that could not run on this machine, and (c) confirm the email provider and reset/verification flows on the target environment. Stopping here for your review; nothing in Stage 8 has been started.
