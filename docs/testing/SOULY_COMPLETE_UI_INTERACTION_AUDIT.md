# Souly — Complete UI, Interaction and Workflow Audit

**Audit date:** 2026-11-22  
**Scope:** every rendered route and every JSX interactive control in the current working tree  
**Mode:** read-only. No application code, database schema, migration, fixture or data was changed. This document and `docs/project-status/SOULY_COMPLETE_PROJECT_HISTORY.md` are the only created files.

> **What “verified” means here:** the control’s destination/API was exercised on 2026-11-22, or the control was part of a focused test run. “Implemented – Unverified” means a real handler exists and is wired, but its runtime outcome was not exercised in this audit. A present handler is never reported as proof that the feature works.

---

## 1. Executive summary

Souly exposes **24 route surfaces**: 21 rendered pages, the Supabase callback, the server-side API proxy and the not-found boundary. Across those surfaces this audit indexed **383 interactive control instances**:

| Control family | Count |
|---|---:|
| Buttons (including explicit icon buttons) | 214 |
| Links | 66 |
| Menu/dropdown actions | 15 |
| Tabs | 7 |
| Inputs, selects, textareas and checkboxes | 77 |
| Toggles | 2 |
| Disclosures | 2 |
| **Total** | **383** |

The interaction layer is broad and mostly wired. The overwhelming majority of buttons have real handlers, call real APIs or perform a real client transition. There are **no confirmed dead buttons** in the static inventory. The problems are concentrated in completion feedback, destructive-action safety and workflow gaps:

- **Report creation is partially working.** The backend creates and persists the report; the modal can remain open and disabled on a cold route compile because success does not clear the creation state.
- **Report deletion is immediate.** Unlike datasets, dashboards, models and conversations, the reports list does not ask for confirmation.
- **Several backend capabilities have no UI.** Workspace invitations, report duplication and dashboard-to-report creation exist as APIs but are not exposed.
- **Several requested outputs are absent.** Reports have PDF/PPTX but no Excel export; dashboards have no share contract.
- **Auth, live AI, sharing and schedules are not runtime-verified.** The local stack currently runs with `AUTH_REQUIRED=false`, so route checks prove rendering, not signed-in permissions.

### Status totals

| Status | Count |
|---|---:|
| Working – Verified | 77 |
| Implemented – Unverified | 304 |
| Partially Working | 1 |
| Broken | 0 |
| Placeholder | 0 |
| Disabled | 1 |
| Missing (control-level) | 0 |
| **Total** | **383** |

The 77 verified entries are 66 links whose destinations loaded, 9 quick-find menu actions whose destinations loaded and 2 report export actions that completed. “Missing” is zero at the control-instance level because every indexed element exists; **12 missing interactions/workflows are listed separately in §11** and are not silently added to the 383.

### Release implication

The UI is demonstrable but **not release-ready**. The blocker is not a lack of screens; it is the absence of a verified signed-in, multi-tenant, deployed path and a small number of concrete completion/safety defects.

---

## 2. Complete route and page inventory

| # | Route | Type | Purpose | Auth expectation | Current evidence | Status |
|---:|---|---|---|---|---|---|
| 1 | `/` | Page | Home: metrics, activity, recent datasets/analyses/reports, Ask Souly | Signed-in workspace | HTTP 200; source read | Working – Verified (route) |
| 2 | `/analysis/[id]` | Dynamic page | Verified analysis detail: result, SQL, chart, evidence, follow-ups, add to board/report, export | Signed-in; analysis workspace | Real ID HTTP 200; source read | Implemented – Unverified (interactions) |
| 3 | `/analyst` | Page | AI Analyst investigation list and creation | Signed-in | HTTP 200 | Working – Verified (route) |
| 4 | `/analyst/[investigationId]` | Dynamic page | Investigation plan, steps, findings, pause/resume/cancel, outputs | Signed-in; workspace | Real ID HTTP 200 | Implemented – Unverified |
| 5 | `/auth/callback` | Route handler | Exchange Supabase auth code, establish session, redirect | Public callback with code | Source read; live Supabase blocked | Implemented – Unverified |
| 6 | `/conversations` | Page | Conversation list, search, create, delete | Signed-in | HTTP 200 | Working – Verified (route) |
| 7 | `/conversations/[id]` | Dynamic page | Thread, follow-ups, evidence links, deep investigation, rename | Signed-in; workspace | Real ID HTTP 200 | Implemented – Unverified |
| 8 | `/dashboard` | Page | Dashboard list, search, sort, create, delete | Signed-in | HTTP 200 | Working – Verified (route) |
| 9 | `/dashboard/[id]` | Dynamic page | Dashboard studio: widgets, filters, templates, AI, export, layout | Signed-in; editor for mutations | Real board HTTP 200 | Implemented – Unverified |
| 10 | `/datasets` | Page | Dataset list, search, status filter, sort, upload, open | Signed-in | HTTP 200 | Working – Verified (route) |
| 11 | `/datasets/[id]` | Dynamic page | Overview, preview, columns, quality, anomalies, profiling, history; rename/delete/ask/upload | Signed-in; workspace | Real ID HTTP 200 | Implemented – Unverified |
| 12 | `/forgot-password` | Page | Request Supabase recovery email | Public | HTTP 200 | Implemented – Unverified |
| 13 | `/help` | Page | Product help and guided links | Public/signed-in | HTTP 200 | Working – Verified (route) |
| 14 | `/login` | Page | Email/password sign-in | Public | HTTP 200; live auth blocked | Implemented – Unverified |
| 15 | `/models` | Page | Data-model list, create, delete | Signed-in | HTTP 200 | Working – Verified (route) |
| 16 | `/models/[modelId]` | Dynamic page | Model tables, graph, relationships, derived dataset, AI suggestions, ask | Signed-in; editor for mutations | Real ID HTTP 200 | Implemented – Unverified |
| 17 | `/register` | Page | Supabase registration and email confirmation | Public | HTTP 200; live auth blocked | Implemented – Unverified |
| 18 | `/reports` | Page | Report list, search/filter/sort, create, delete | Signed-in | HTTP 200; POST tested | **Partially Working** |
| 19 | `/reports/[reportId]` | Dynamic page | Report builder: sections/blocks, autosave, AI, export, share, schedule | Signed-in; viewer/edit roles | Real ID HTTP 200 | Implemented – Unverified |
| 20 | `/reset-password` | Page | Set a new password from a recovery session | Public/recovery session | HTTP 200 | Implemented – Unverified |
| 21 | `/settings` | Page | Profile, theme, workspace switch, member roles, security links | Signed-in | HTTP 200 | Implemented – Unverified |
| 22 | `/share/report/[token]` | Public page | Read-only shared report presentation | Capability token | Source read; live token not created | Implemented – Unverified |
| 23 | `/api/backend/[...path]` | BFF route | Same-origin proxy to FastAPI; session/workspace injection, same-origin mutation check | Session where required | Unit/proxy tests | Implemented – Unverified (live auth) |
| 24 | `not-found` | Boundary | Branded 404 with return link | Public | HTTP 404 confirmed for missing route | Working – Verified |

**Route count rationale:** Next.js reports 21 `page.tsx` files. `/auth/callback/route.ts` and `/api/backend/[...path]/route.ts` are route handlers, and `not-found.tsx` is a boundary; all are included as user/HTTP surfaces. API documentation endpoints (`/docs`, `/openapi.json`) are backend surfaces, not Souly UI pages, and are excluded from the 24.

### 2.1 Conditional and role-gated surfaces

- Signed-out users are redirected by middleware from application pages to `/login`; the local audit stack bypasses this with `AUTH_REQUIRED=false`.
- Owner/admin roles can manage members and delete workspace-level resources; editors can create/update content; viewers are read-only. The exact live matrix is unverified (§9).
- Report edit mode exposes destructive/section controls; non-edit mode hides them.
- Dashboard edit mode exposes move/resize/remove controls; non-edit mode hides them.
- AI panels appear only when opened; their buttons are conditional.
- Empty states replace lists with create/upload CTAs.
- The mobile sidebar is an overlay with a close control; the desktop sidebar collapse control is separate.

---

## 3. Every button and its purpose

This section gives the actual outcome for each button family and names the handler/API. **Appendix A is the authoritative individual ledger for all 214 button instances**, including each source location and runtime status. The appendix is not a summary: each row is one control instance. Dynamic list templates are counted once (for example, “Delete report” is one control template even when rendered for N reports).

### 3.1 Global shell and navigation

| Button label / accessible name | Where | Purpose and actual outcome | Handler / API | Status |
|---|---|---|---|---|
| Quick find ⌘K | Top bar | Opens command palette; no API | `setOpen(true)` | Implemented – Unverified |
| Open quick find | Mobile/top bar icon | Opens the same palette | `setOpen(true)` | Implemented – Unverified |
| Collapse sidebar / Expand sidebar | Sidebar footer | Toggles desktop rail width; persists only for the session/client | `onToggle` | Implemented – Unverified |
| Close navigation | Mobile sidebar | Closes the overlay drawer | `onClose` | Implemented – Unverified |
| Open navigation | Top bar (mobile) | Opens the drawer | `onMenuClick` | Implemented – Unverified |
| Account menu trigger | Top bar | Opens profile/workspace menu; no navigation | `setOpen(!open)` | Implemented – Unverified |
| Account settings | Account menu | Navigates to `/settings` and closes menu | Next link | Working – Verified (destination) |
| Sign out | Account menu | Calls Supabase sign-out, clears session, redirects to `/login` | `handleLogout` | Implemented – Unverified |
| System / Light / Dark | Theme control | Sets theme preference; writes local storage/class; no API | `setPreference` | Implemented – Unverified |

The “Quick find” palette itself contains nine actions: Home, AI Analyst, Datasets, Reports, Dashboards, Data models, Conversations, Settings, Help. Each calls `router.push()` and closes the palette. All nine destinations returned 200.

### 3.2 Home

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| Ask Souly | Smooth-scrolls to the `#ask-souly` composer; does not submit | DOM scroll | Implemented – Unverified |
| Ask / submit question | Submits the selected dataset and question; navigates to the created analysis; validates non-empty and dataset selection | `POST /analysis/query` | Implemented – Unverified |
| Suggested question chip | Fills/submits the suggested question | same analysis API | Implemented – Unverified |
| Upload dataset / choose file | Opens file picker, validates supported type, uploads, then routes to the dataset | `POST /datasets/upload` | Implemented – Unverified |
| Open AI Analyst | Link to `/analyst` | navigation | Working – Verified (destination) |
| Go to datasets | Link to `/datasets` in empty state | navigation | Working – Verified (destination) |

### 3.3 Authentication

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| Sign in | Validates email/password, calls Supabase password grant, routes to `/` or safe next path; shows inline error on failure | Supabase auth | Implemented – Unverified |
| Create account | Validates email/password/confirmation, calls Supabase sign-up, shows confirmation guidance | Supabase auth | Implemented – Unverified |
| Send recovery link | Calls Supabase reset-password-for-email; always presents a neutral result | Supabase auth | Implemented – Unverified |
| Update password | Requires recovery session, validates match/length, updates password | Supabase auth | Implemented – Unverified |

Live provider behavior, email delivery, callback exchange and session refresh were **not verified**; no credentials were used.

### 3.4 Datasets

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| Upload dataset file | Hidden file input; selecting a file starts upload; resets input to allow re-selection | `POST /datasets/upload` multipart | Implemented – Unverified |
| Choose file / upload trigger | Clicks the hidden input | DOM | Implemented – Unverified |
| Rename | Opens inline/modal rename; saves trimmed non-empty name | `PATCH /datasets/{id}` | Implemented – Unverified |
| Save name | Submits rename form | same | Implemented – Unverified |
| Delete dataset | `window.confirm` warns that the physical data table will be removed; then deletes and routes to list | `DELETE /datasets/{id}` | Implemented – Unverified |
| Back to datasets | Routes to `/datasets` | navigation | Implemented – Unverified |
| Previous / Next | Paginates the 25-row preview; disabled at bounds/loading | `GET /datasets/{id}/preview?offset=&limit=` | Implemented – Unverified |

Dataset tabs (Overview, Data preview, Columns, Data quality, Anomalies, Profiling, Analysis history) are client-side state switches; they do not fetch on every tab change because data is loaded by the detail page. Seven tabs are counted in “other controls.”

### 3.5 Analysis detail

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| New analysis | Routes home to ask a new question | navigation | Implemented – Unverified |
| Retry (generation/execution error) | Increments reload token; re-fetches analysis | `GET /analysis/{id}` | Implemented – Unverified |
| Submit clarification | Sends the clarified question and re-runs the analysis | `POST /analysis/{id}/clarify` | Implemented – Unverified |
| Cancel clarification | Routes home | navigation | Implemented – Unverified |
| Ask a different question | Routes home | navigation | Implemented – Unverified |
| Add to Board | Opens `AddToDashboardDialog`; creates a dashboard or adds the analysis | `POST /dashboards`, `POST /dashboards/{id}/items` | Implemented – Unverified |
| Add to Report | Opens `AddToReportDialog`; creates a report and/or adds the analysis | `POST /reports`, `POST /reports/{id}/analyses` | Implemented – Unverified |
| CSV | Downloads persisted result rows as CSV | `GET /analysis/{id}/export?format=csv` | Implemented – Unverified |
| Excel | Downloads persisted result rows as XLSX | same, `format=xlsx` | Implemented – Unverified |
| Suggested follow-up | Submits a follow-up question in the conversation/analysis context | analysis/follow-up API | Implemented – Unverified |
| View SQL | Opens SQL viewer with executed SQL and validation/evidence context | client state | Implemented – Unverified |
| Close SQL viewer | Closes the overlay | client state | Implemented – Unverified |

### 3.6 AI Analyst

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| New investigation / Start an investigation | Opens create modal; loads datasets/models | `GET` lists | Implemented – Unverified |
| Create investigation | Creates a draft investigation from title, goal and one source | `POST /investigations` | Implemented – Unverified |
| Dataset / Data model | Switches source type and resets source selection | client state | Implemented – Unverified |
| Cancel (row/modal) | Cancels modal or cancels an investigation | `POST /investigations/{id}/cancel` for row | Implemented – Unverified |
| Create plan / Re-plan | Requests a bounded plan from the AI | `POST /investigations/{id}/plan` | Implemented – Unverified |
| Run investigation | Executes approved steps within the budget | `POST /investigations/{id}/run` | Implemented – Unverified |
| Pause / Resume | Pauses or resumes a running investigation | `POST .../pause`, `.../resume` | Implemented – Unverified |
| Ask follow-up | Adds a follow-up and runs it | `POST .../follow-up` | Implemented – Unverified |
| Create report | Creates a report from investigation findings and navigates to it | `POST /investigations/{id}/create-report` | Implemented – Unverified |
| Create dashboard | Creates a board from findings and navigates to it | `POST /investigations/{id}/create-dashboard` | Implemented – Unverified |
| Clear filters | Resets search/status filters | client state | Implemented – Unverified |

### 3.7 Conversations

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| New conversation / Start a conversation | Opens dataset picker and creates a thread | `POST /conversations` | Implemented – Unverified |
| Start conversation | Validates dataset, creates thread, routes to it | same | Implemented – Unverified |
| Clear search | Clears local query | client state | Implemented – Unverified |
| Delete conversation | Confirms, deletes, removes row | `DELETE /conversations/{id}` | Implemented – Unverified |
| Rename conversation | Opens inline title edit | client state | Implemented – Unverified |
| Save / Cancel rename | Persists title or discards edit | `PATCH /conversations/{id}` | Implemented – Unverified |
| Ask / send | Sends message, gets verified analysis, appends reply | `POST /conversations/{id}/messages` | Implemented – Unverified |
| Deep investigation | Creates an investigation from the current question context | `POST /investigations` | Implemented – Unverified |
| Suggested question | Sends a pre-written follow-up | message API | Implemented – Unverified |
| Back to conversations | Routes to list | navigation | Implemented – Unverified |

### 3.8 Reports — list and create (critical path)

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| New report | Opens “New report” modal; loads ready datasets/models | list APIs | Implemented – Unverified |
| Create report | Creates a draft report and navigates to its builder | `POST /reports` | **Partially Working** |
| Cancel | Closes modal without creating | client state | Implemented – Unverified |
| Dataset / Data model | Toggle source kind; resets selected source | client state | Implemented – Unverified |
| Delete report (trash icon) | Deletes immediately, then removes the row | `DELETE /reports/{id}` | Implemented – Unverified (no confirmation) |
| Clear filters | Resets search/status | client state | Implemented – Unverified |

**Create-report actual behavior:** `handleCreate()` sets `creating=true`, awaits `api.createReport({name, dataset_id, data_model_id})`, then calls `router.push('/reports/{id}')`. On success it never calls `setCreating(false)` or `setCreateOpen(false)`. If the dynamic route is cold (measured 5.6s compile), the modal stays open with a spinner and disabled button while the report already exists. On the warmed route, navigation is fast enough that the stale state is not visible. The catch path does reset `creating` and shows an error. This is a success-path cleanup defect, not a failed POST.

### 3.9 Reports — builder, AI and distribution

| Button/menu action | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| AI Assist | Opens report AI panel | client state | Implemented – Unverified |
| Share | Opens share-link dialog | `GET/POST/DELETE /reports/{id}/share` | Implemented – Unverified |
| Export (menu) | Opens PDF/PPTX choices | client state | Implemented – Unverified |
| Export PDF | Starts async PDF export and polls/completes | `POST /reports/{id}/exports`, poll | Working – Verified (export run) |
| Export PowerPoint | Starts async PPTX export | same, format=pptx | Working – Verified (export run) |
| Refresh data | Re-runs report analyses through verified pipeline | `POST /reports/{id}/refresh` | Implemented – Unverified |
| Schedule delivery | Opens schedule manager | schedule APIs | Implemented – Unverified |
| Copy share link | Copies an existing share URL or opens share dialog | client state | Implemented – Unverified |
| Executive summary | Requests an AI summary proposal | `POST /reports/{id}/ai/executive-summary` | Implemented – Unverified |
| Suggest structure | Requests an AI structure proposal | `POST /reports/{id}/propose-structure` | Implemented – Unverified |
| Mark final / Reopen as draft | Toggles `report.status` between draft and final | `PATCH /reports/{id}` | Implemented – Unverified |
| Edit report / Done | Toggles edit mode | client state | Implemented – Unverified |
| Apply structure / Discard | Applies or dismisses proposal; apply mutates sections/blocks | structure endpoints | Implemented – Unverified |
| Report start / section nav | Selects active section for the block palette | client state | Implemented – Unverified |
| Rename section | `window.prompt`; renames on non-empty value | `PATCH .../sections/{id}` | Implemented – Unverified |
| Move section up/down | Reorders sections and persists | `POST .../sections/reorder` | Implemented – Unverified |
| Delete section | Deletes section and its blocks immediately | `DELETE .../sections/{id}` | Implemented – Unverified (no confirmation) |
| Move block up/down | Reorders blocks | `POST .../blocks/reorder` | Implemented – Unverified |
| Shrink / Widen block | Toggles 1/2-column width | `PATCH .../blocks/{id}` | Implemented – Unverified |
| Add section | Adds section from inline title | `POST .../sections` | Implemented – Unverified |
| Add block | Adds title/text/divider or selected analysis block | `POST .../blocks` | Implemented – Unverified |
| Remove block (trash) | Deletes block immediately | `DELETE .../blocks/{id}` | Implemented – Unverified (no confirmation) |
| AI assistant action buttons | Run summary/structure/rewrite/check proposals | report AI endpoints | Implemented – Unverified |
| Apply / Dismiss AI proposal | Applies or dismisses a proposed action | `/ai/actions/{id}/apply|dismiss` | Implemented – Unverified |
| Copy Link / Create Link / Disable Link | Manages capability share link | share APIs | Implemented – Unverified |
| Refresh (distribution) | Re-runs analyses and reports changed counts | refresh API | Implemented – Unverified |
| Toggle schedule | Enables/disables a schedule | `PATCH` schedule | Implemented – Unverified |
| Delete schedule | Deletes schedule immediately | `DELETE` schedule | Implemented – Unverified |
| Save Schedule | Creates a schedule from frequency/day/time/email/PDF choice | `POST` schedules | Implemented – Unverified |

**Report Excel export does not exist.** The report export menu offers PDF and PowerPoint only. CSV/XLSX exist for persisted analysis results and dashboard widgets, not for the report document.

### 3.10 Dashboard list and studio

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| New dashboard | Opens create modal; loads datasets | lists | Implemented – Unverified |
| Create dashboard | Creates a board for the selected dataset and routes to studio | `POST /dashboards` | Implemented – Unverified |
| Delete dashboard (list) | Confirms, deletes, removes row | `DELETE /dashboards/{id}` | Implemented – Unverified |
| Clear search | Clears query | client state | Implemented – Unverified |
| Refresh | Refreshes all board items | `POST /dashboards/{id}/refresh` | Implemented – Unverified |
| Export | Toggles CSV/XLSX menu | client state | Implemented – Unverified |
| Download CSV / Excel | Exports widget data | `GET /dashboards/{id}/export?format=` | Implemented – Unverified |
| Settings | Opens metadata/filters/delete panel | client state | Implemented – Unverified |
| Templates | Opens adaptive template gallery | client state | Implemented – Unverified |
| Add widget | Opens manual widget editor | client state | Implemented – Unverified |
| Edit layout / Done | Toggles move/resize controls | client state | Implemented – Unverified |
| AI assistant toggle | Opens/closes the dashboard AI panel | client state | Implemented – Unverified |
| Generate with AI | Generates widgets for an empty board | `POST /dashboards/{id}/ai/generate` | Implemented – Unverified |
| Use a template / Use template | Applies a template's widget set | widget/template APIs | Implemented – Unverified |
| Move item left/right/up/down | Changes grid position and persists | `PATCH /dashboards/{id}/items/{itemId}` | Implemented – Unverified |
| Shrink/Grow item | Changes width/height | same | Implemented – Unverified |
| Edit widget | Opens editor prefilled with the item's spec | client state | Implemented – Unverified |
| Remove from board | Removes item immediately | `DELETE .../items/{itemId}` | Implemented – Unverified (no confirm) |
| Add filter | Opens filter dialog | client state | Implemented – Unverified |
| Remove filter / Clear all | Mutates board filters and saves | `PATCH /dashboards/{id}` | Implemented – Unverified |
| Save changes (settings) | Saves name/description | `PATCH` | Implemented – Unverified |
| Delete dashboard (settings) | Requires a second confirm click | `DELETE` | Implemented – Unverified |
| Apply changes / Discard (AI proposal) | Applies or discards AI-proposed edits | `POST .../ai/apply`, client discard | Implemented – Unverified |
| Send dashboard prompt | Sends conversational edit request | `POST .../ai/chat` | Implemented – Unverified |
| Apply filter / Cancel | Saves filter or closes dialog | `PATCH` | Implemented – Unverified |
| Apply widget / Cancel | Creates/updates widget spec | item create/update | Implemented – Unverified |
| Back to dashboards / Dashboards | Routes to list | navigation | Working – Verified (destination) |

**Dashboard sharing is absent.** There is no share button, public dashboard route or reciprocal UI. The builder documentation explicitly excludes it. **Create report from dashboard is also absent**, even though `POST /reports/from-dashboard` exists and the API client exposes it.

### 3.11 Data models

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| New model / Create model | Creates model from selected datasets | `POST /data-models` | Implemented – Unverified |
| Delete model | Confirms then deletes | `DELETE /data-models/{id}` | Implemented – Unverified |
| Detect relationships | Runs deterministic relationship detection | `POST .../detect-relationships` | Implemented – Unverified |
| Suggest model with AI | Requests join suggestions | `POST .../suggest` | Implemented – Unverified |
| Add relationship | Opens manual relationship builder | client state | Implemented – Unverified |
| Create relationship | Validates columns and persists relationship | `POST .../relationships` | Implemented – Unverified |
| Remove relationship | Deletes relationship immediately | `DELETE .../relationships/{id}` | Implemented – Unverified |
| Create derived dataset | Opens derived builder | client state | Implemented – Unverified |
| Preview | Runs a bounded preview query | `POST .../derived/preview` | Implemented – Unverified |
| Save as dataset | Creates derived dataset + lineage | `POST .../derived` | Implemented – Unverified |
| Ask | Runs a model-scoped question | `POST /analysis/query` with model | Implemented – Unverified |
| Accept / Reject / Edit / Apply model | Suggestion lifecycle; apply requires confirmation | suggestion endpoints | Implemented – Unverified |
| Zoom − / + / Fit | Client-side graph controls | client state | Implemented – Unverified |

### 3.12 Settings and shared overlays

| Button | Purpose and outcome | API/effect | Status |
|---|---|---|---|
| Save profile | Updates display name | `PATCH /auth/me` | Implemented – Unverified |
| Switch workspace | Sets workspace, reloads page | workspace selection | Implemented – Unverified |
| Member role select | Changes a member's role (admin/owner only) | `PATCH .../members/{userId}` | Implemented – Unverified |
| Close dialog | Shared modal X | `onClose` | Implemented – Unverified |
| Close panel | Shared side-panel X | `onClose` | Implemented – Unverified |

The settings email field is **Disabled** (provider-managed). It is the only intentionally disabled control in the inventory.

---

## 4. Every link and its destination

All 66 links were destination-checked. Every internal destination returned 200; none returned a 404 or blank page. The exhaustive per-instance list is Appendix A. This table gives each label/destination relationship; repeated links are individual instances in the appendix.

| Source | Link label | Destination | Purpose / result | Status |
|---|---|---|---|---|
| Global | Souly logo / S | `/` | Home | Working – Verified |
| Sidebar | New analysis | `/` | Ask composer | Working – Verified |
| Sidebar | AI Analyst | `/analyst` | Investigation workspace | Working – Verified |
| Sidebar | Datasets | `/datasets` | Dataset list | Working – Verified |
| Sidebar | Reports | `/reports` | Report list | Working – Verified |
| Sidebar | Dashboards | `/dashboard` | Board list | Working – Verified |
| Sidebar | Data models | `/models` | Model list | Working – Verified |
| Sidebar | Conversations | `/conversations` | Thread list | Working – Verified |
| Sidebar | Settings | `/settings` | Settings | Working – Verified |
| Sidebar | Help | `/help` | Help | Working – Verified |
| Top bar/account | Souly / Sign in | `/`, `/login` | Home or auth | Working – Verified |
| Account menu | Account settings | `/settings` | Settings | Working – Verified |
| Home | View all datasets | `/datasets` | List | Working – Verified |
| Home | How it works | `/help` | Help | Working – Verified |
| Home | View all reports / Go to reports | `/reports` | List | Working – Verified |
| Home | Report card / analyses | `/reports/{id}` | Report | Working – Verified |
| Home | Dataset card | `/datasets/{id}` | Dataset | Working – Verified |
| Home | Analysis card | `/analysis/{id}` | Analysis | Working – Verified |
| Home | Activity item | event href | Relevant resource | Working – Verified |
| Ask Souly | Go to datasets | `/datasets` | Empty state | Working – Verified |
| Ask Souly | Open AI Analyst | `/analyst` | Analyst | Working – Verified |
| Datasets | Dataset row/open/metrics | `/datasets/{id}` | Detail | Working – Verified |
| Dataset detail | Analysis history row | `/analysis/{id}` | Analysis | Working – Verified |
| Dataset cards | Dataset | `/datasets/{id}` | Detail | Working – Verified |
| Reports | Report row | `/reports/{id}` | Builder | Working – Verified |
| Reports | Source picker empty link | `/datasets` or `/models` | Add source | Working – Verified |
| Report builder | Back to reports / Reports | `/reports` | List | Working – Verified |
| Report builder | Open analysis | `/analysis/{id}` | Verified analysis | Working – Verified |
| Reports/AI | Open dataset to run analysis | `/datasets/{id}` | Dataset | Working – Verified |
| Reports/Add | Report sections/blocks | `/reports/{id}` | Report | Working – Verified |
| Dashboard | Board row/open/updated | `/dashboard/{id}` | Studio | Working – Verified |
| Studio | Back to dashboards / Dashboards | `/dashboard` | List | Working – Verified |
| Studio cards | Open analysis | `/analysis/{id}` | Analysis | Working – Verified |
| Studio empty | Explore Analyses | `/` | Home/composer | Working – Verified |
| Models | Model row/open | `/models/{id}` | Model | Working – Verified |
| Analyst | Investigation row/open | `/analyst/{id}` | Investigation | Working – Verified |
| Analyst detail | Open full analysis / View analysis | `/analysis/{id}` | Analysis | Working – Verified |
| Conversations | Thread row | `/conversations/{id}` | Thread | Working – Verified |
| Conversation | Back/list/evidence | `/conversations`, `/analysis/{id}` | Navigation | Working – Verified |
| Auth shell | Souly | `/` | Home | Working – Verified |
| Login/Register | Create an account / Sign in | `/register`, `/login` | Auth switch | Working – Verified |
| Login | Forgot password? | `/forgot-password` | Recovery | Working – Verified |
| Recovery/reset | Back to sign in / Request another | `/login`, `/forgot-password` | Auth | Working – Verified |
| Settings | Go to sign in | `/login` | Auth | Working – Verified |
| Settings | Reset password | `/forgot-password` | Recovery | Working – Verified |
| Settings | Help & support | `/help` | Help | Working – Verified |
| 404 | Back to workspace | `/` | Home | Working – Verified |

**External links:** none found in the rendered application UI. Documentation links inside docs are not application controls. Therefore there is no external-link target/rel audit surface in the app.

**Workspace context:** internal links are relative paths; the BFF derives the active workspace from the session/selection, not from a URL query. A link does not carry an arbitrary workspace ID, which is good for isolation but means a shared URL is interpreted in the recipient’s active workspace. Report share links are the deliberate exception: they are capability-token URLs and do not require workspace membership.

---

## 5. Every icon button

The taxonomy records **2 explicit icon-button controls** (shared modal/panel close). Many other buttons render only an icon and are counted once in the 214 buttons, named by their accessible label; they are not added again as a second category. The complete instance list, including unnamed icon-only buttons, is Appendix A. This table covers the icon-only families that need individual explanation:

| Icon / accessible name | Surface | Meaning and click outcome | Tooltip / accessible name | Status |
|---|---|---|---|---|
| X / Close dialog | Shared modal | Closes overlay without saving | `aria-label="Close dialog"` | Implemented – Unverified |
| X / Close panel | Shared side panel | Closes panel | `aria-label="Close panel"` | Implemented – Unverified |
| Pencil / Rename conversation | Conversation header | Opens inline rename | `aria-label="Rename conversation"` | Implemented – Unverified |
| Trash / Delete conversation | Conversation row | Confirms and deletes | `aria-label="Delete {title}"` | Implemented – Unverified |
| Trash / Delete report | Report row | Deletes immediately; no confirm | `aria-label="Delete report {name}"` | Implemented – Unverified |
| Trash / Delete schedule | Schedule row | Deletes immediately | textual/accessible context | Implemented – Unverified |
| Trash / Remove relationship | Model relationship card | Deletes relationship | `aria-label`/text context | Implemented – Unverified |
| Chevron / Expand step | Investigation step | Expands step details | accessible summary | Implemented – Unverified |
| Left/right/up/down arrows | Dashboard card | Moves widget in grid and persists | `aria-label="Move item …"` | Implemented – Unverified |
| Shrink/Grow arrows | Dashboard card | Resizes widget columns | `aria-label="Shrink/Grow item"` | Implemented – Unverified |
| Pencil / Edit widget | Dashboard card | Opens widget editor | `aria-label="Edit widget"` | Implemented – Unverified |
| X / Remove from board | Dashboard card | Removes item; no confirm | `aria-label="Remove from board"` | Implemented – Unverified |
| X / Remove filter | Dashboard filter chip | Removes filter and saves | `aria-label="Remove filter …"` | Implemented – Unverified |
| Arrows / Move section | Report section header | Reorders section; persists | `aria-label="Move section …"` | Implemented – Unverified |
| Arrows / Move block | Report block toolbar | Reorders block; persists | `aria-label="Move block …"` | Implemented – Unverified |
| Arrows / Widen or Shrink block | Report block toolbar | Toggles width; persists | `aria-label` | Implemented – Unverified |
| Trash / Remove block | Report block | Deletes immediately; no confirm | `aria-label="Remove …"` | Implemented – Unverified |
| Trash / Delete section | Report section | Deletes immediately; no confirm | `aria-label="Delete section …"` | Implemented – Unverified |
| Magnifier / Quick find | Top bar | Opens palette | `aria-label="Open quick find"` | Implemented – Unverified |
| Panel icon / Collapse sidebar | Sidebar footer | Toggles rail | `aria-label="Collapse/Expand sidebar"` | Implemented – Unverified |
| X / Close navigation | Mobile drawer | Closes drawer | `aria-label="Close navigation"` | Implemented – Unverified |
| Menu / Open navigation | Mobile top bar | Opens drawer | `aria-label="Open navigation"` | Implemented – Unverified |
| Sparkles / AI assistant | Report/dashboard header | Toggles AI panel | `aria-label="Open/Close AI assistant"` | Implemented – Unverified |
| Arrow / Send prompt | AI composer | Sends prompt; disabled when empty/busy | `aria-label="Send request"` | Implemented – Unverified |
| X / Close SQL viewer | SQL overlay | Closes SQL overlay | `aria-label="Close SQL viewer"` | Implemented – Unverified |
| − / + / Fit | Model graph | Zooms/fits the graph | visible symbols/text | Implemented – Unverified |

**Accessibility caveat:** unnamed icon-only controls are the main risk. Some buttons expose no visible text; their accessible name comes from an `aria-label`, a title, or enclosing context, and a few rely only on an icon. These need an accessibility pass; a `lucide` icon alone is not an accessible name. No formal screen-reader test was run.

---

## 6. Every menu and dropdown

### 6.1 Report overflow menu

Trigger: ellipsis in report builder header. Items:

1. **Refresh data** — re-runs the report’s analyses; shows progress/errors. API `POST /reports/{id}/refresh`.
2. **Schedule delivery** — opens schedule manager. Schedule APIs.
3. **Copy share link** — copies an existing link or opens share dialog. Share API.

Menu closes on selection; permissions are the page’s report-edit permissions. All three handlers exist; none was live-exercised.

### 6.2 Report export menu

Trigger: Export button in distribution bar.

1. **Export PDF** — creates an async PDF, polls status, downloads on completion. Verified completion.
2. **Export PowerPoint** — same for PPTX. Verified completion.

No Excel item exists. Menu closes after selection; error state is surfaced.

### 6.3 Quick find command palette

Trigger: Quick find button or ⌘/Ctrl+K. Search input filters actions; arrow/Enter keyboard behavior is implemented by the palette. Items:

1. Home → `/`
2. AI Analyst → `/analyst`
3. Datasets → `/datasets`
4. Reports → `/reports`
5. Dashboards → `/dashboard`
6. Data models → `/models`
7. Conversations → `/conversations`
8. Settings → `/settings`
9. Help → `/help`

All nine destinations loaded. The palette closes on navigation.

### 6.4 Account menu

Trigger: avatar/name in top bar.

1. **Workspace select** — switches active workspace; reloads/refreshes. Not a menu item in the count? It is an input/select.
2. **Account settings** — `/settings`.
3. **Sign out** — Supabase sign-out and redirect.

Permissions: available to any signed-in user; workspace options are memberships. The sign-out path is unverified live.

### 6.5 Dashboard export menu

Trigger: Export in studio. Items **Download CSV** and **Download Excel** are rendered as buttons in a disclosure, not native menu roles. Both call the dashboard export endpoint.

### 6.6 Theme control

Three explicit choices (System, Light, Dark), not a dropdown; each is a button. Preference is applied client-side.

---

## 7. All other interactive controls

### 7.1 Inputs, selects and textareas (77)

| Module | Controls and purpose |
|---|---|
| Auth | Email, password, confirm password, recovery email, new password, confirm new password. Native validation plus client checks; Supabase calls. |
| Datasets | Search, status filter, sort; rename name; preview pagination via buttons; upload file input. |
| Home/Ask | Dataset select, question input, suggestion chips. |
| Analysis | Clarification text input; follow-up question; SQL viewer is read-only. |
| Analyst | Search, status filter, investigation title, goal textarea, source type, source select, follow-up input. |
| Conversations | Search, dataset select, message composer, rename title. |
| Reports | Search, status filter, sort; report name/description; source kind; source select; section title; block title/text; AI audience/request. |
| Report distribution | Schedule frequency, day, time, email, attach-PDF checkbox. |
| Dashboard | Search, sort; board name/description; dataset; widget type/title/metric/aggregation/dimension/time column/granularity/limit/sort; filter column/operator/value. |
| Models | Model name/description, dataset checkboxes, relationship source/target dataset/column, derived dataset name, question, suggestion edit. |
| Settings | Display name; email (disabled); role selects. |
| Anomalies | Metric, time column, granularity, method. |
| Global | Quick-find search. |

All are controlled inputs with real state handlers except the disabled settings email. Validation is inline for most forms; API errors are mapped to user-facing messages.

### 7.2 Tabs (7)

Dataset detail: Overview, Data preview, Columns, Data quality, Anomalies, Profiling, Analysis history. These are client-side tabs; selecting one changes panel content and does not change the URL. The active tab is reflected with `aria-selected`/button state. No deep-linkable tab state exists, so a shared URL cannot open a specific tab.

### 7.3 Toggles (2)

Report source kind: **Dataset** / **Data model**. These are segmented buttons, not checkbox switches; selecting one resets the source to the first available option and validates on create.

### 7.4 Disclosures (2)

- “Why it was blocked” in analysis: expands validation rejection reasons.
- “Continue exploring” / suggested follow-up disclosure: expands follow-up suggestions.

Both are native button/disclosure patterns; both are client-side and accessible via keyboard. No tooltip-specific components were found; most icon controls rely on `aria-label`/`title`.

### 7.5 Checkboxes and radio buttons

- Schedule “Attach PDF” checkbox (native input).
- Dataset inclusion checkboxes in model creation.
- No radio groups found; segmented toggles serve that role.

### 7.6 Keyboard-triggered and responsive controls

- Quick find supports ⌘/Ctrl+K.
- Modals/panels close on Escape (shared overlay).
- Mobile navigation opens from the top bar and closes via the drawer X.
- Form submission supports Enter in native forms.
- No global keyboard shortcuts beyond quick find were found.
- Drag-and-drop on dashboard widgets is pointer-based; arrow buttons provide an alternative. No keyboard drag-and-drop.

---

## 8. API and database actions

| User action | Frontend call | Backend operation | Database effect | Idempotency / feedback |
|---|---|---|---|---|
| Upload dataset | `POST /datasets/upload` | Validate, parse, create physical table, profile | `datasets`, `data_columns`, `dataset_profiles`, physical table | Upload progress; duplicate submissions guarded by busy state |
| Ask question | `POST /analysis/query` | Plan, AI SQL, validate, execute, persist | `analyses`; conversation messages if threaded | Busy state; errors normalized |
| Add to board | `POST /dashboards/{id}/items` | Validate item/analysis membership, append layout | `dashboard_items` | Dialog closes on success; list refresh |
| Add to report | `POST /reports/{id}/analyses` | Create/reuse section and block referencing analysis | `report_sections`, `report_blocks` | Dialog result; report refresh |
| Create report | `POST /reports` | Validate exactly one source; insert draft | `reports` | **Success cleanup defect**; 201 observed |
| Delete report | `DELETE /reports/{id}` | Cascade sections/blocks; shares/exports per schema | Report rows removed; analyses retained | Optimistic row removal; no confirm |
| Add section | `POST /reports/{id}/sections` | Insert ordered section | `report_sections` | Autosave/refresh |
| Delete section | `DELETE /reports/{id}/sections/{id}` | Delete section and blocks | Rows removed | No confirm/undo |
| Add block | `POST /reports/{id}/blocks` | Validate type/analysis source; insert | `report_blocks` | Inline error on empty title/text |
| Delete block | `DELETE /reports/{id}/blocks/{id}` | Delete block | Row removed | No confirm/undo |
| Move/reorder | reorder endpoints | Rewrite positions in transaction | Section/block order | Error surfaced |
| Mark final / Reopen as draft | `PATCH /reports/{id}` | Update status | `reports.status` | Toast/state |
| Share | share APIs | Create/hash token; return raw token once | `report_shares` | Copy success/error |
| Export | export create + poll | Render snapshot to file | `report_exports`, file volume | Progress then download; PDF/PPTX completed |
| Schedule | schedule APIs | Insert/update schedule; compute next run | `report_schedules`, deliveries | Saved immediately; SMTP unverified |
| Dashboard refresh | `POST /dashboards/{id}/refresh` | Re-run item analyses | `analyses`, item refs | Per-item errors |
| Dashboard widget | item create/update/delete | Validate spec, compile, execute, persist analysis | `dashboard_items`, `analyses` | Editor errors; busy state |
| Model relationship | relationship APIs | Validate columns/types; persist | `data_relationships` | Duplicate/endpoint errors |
| Derived dataset | derived APIs | Build join SQL, preview, materialize | `derived_dataset_lineage`, new dataset | Preview before save |
| Role change | member PATCH | Owner/admin only; last-owner guard | `workspace_members` | Inline error; optimistic select |
| Sign out | Supabase | Clear session cookies | no app DB write | Redirect |

**Error handling:** the API client maps `{error:{code,message}}` to a friendly message and preserves request IDs in logs. Most mutations show inline callouts/toasts; destructive deletes generally surface an error but have no undo. Loading states use spinners and disabled buttons; list skeletons and empty states exist.

---

## 9. Authentication and permissions

### 9.1 Intended model

- Supabase issues the session; Next.js middleware refreshes/validates it for application routes.
- The BFF strips browser `Authorization`/API-key headers, derives the user/workspace from the server session, injects the server API key and enforces same-origin on mutations.
- FastAPI verifies the Supabase JWT (issuer/audience/expiry/signature) when auth is required, maps to the local user, resolves workspace membership and enforces roles at router level.
- Roles: owner, admin, editor, viewer. Reads require viewer; content mutations require editor; membership/workspace administration requires admin/owner. Foreign resource IDs return 404.
- Public report share is capability-token access, not workspace membership; it exposes presentation data only.

### 9.2 What was verified

- Auth helper and proxy behavior have unit tests.
- Middleware/route gating exists; unauthenticated pages redirect when auth is enabled.
- Role constants/checks and cross-workspace 404 tests exist in backend suites.
- Public share payload construction intentionally excludes SQL/internals (code/test evidence).
- The local dev backend currently runs `AUTH_REQUIRED=false`, so this audit’s route checks do **not** prove signed-in behavior.

### 9.3 What is unverified or blocked

- Live Supabase project configuration, redirect allow-list and callback exchange.
- Registration email confirmation, login, refresh, logout, recovery and password update.
- Two-account/two-workspace isolation in a running environment.
- Role matrix in the browser (viewer cannot mutate; editor cannot administer; last owner protected).
- Share-token revocation/expiry behavior in a live browser.
- RLS policies, if the deployment relies on Supabase RLS in addition to the API.

**Do not claim multi-tenant security from this audit.** The code controls are substantive, but live identity is the largest release blocker.

---

## 10. Broken and non-functional interactions

### 10.1 Confirmed partial failure

**Create report (reports list modal).** Confirmed:
- POST returned `201` in ~1.0s.
- Report persisted and was retrievable by `GET` once navigated.
- Modal remained open/disabled during a 5.6s dynamic-route compile.
- No success cleanup in `handleCreate()`.

This is the only control marked **Partially Working**. It is not a broken backend, and it is not a broken link.

### 10.2 No confirmed dead controls

No indexed button was found with an empty handler and no enclosing form action. A blank inline handler on a form-submit button usually means submission is handled by the enclosing `<form onSubmit>`; an icon-only button can still have a real handler. None of these cases is evidence that the interaction is dead.

### 10.3 Safety defects rather than broken functions

- **Delete report** works but has no confirmation.
- **Delete section/block** works but has no confirmation/undo.
- **Remove dashboard item/filter** works without confirmation (lower impact; reversible by re-adding).
- **Delete schedule** works without confirmation.
- These are not “broken”; they are destructive-action UX defects.

### 10.4 Feedback defects

- Slow-route report creation leaves stale modal state (above).
- Some icon-only controls lack a discoverable tooltip; accessible name depends on `aria-label`/context.
- Dashboard background refresh errors are per-item; a board-level summary is limited.
- List deletes remove rows optimistically; a failed request restores/keeps data only via error state, not an undo.
- Session-only dataset analysis history can look like data loss after refresh/browser change.

### 10.5 Navigation dead ends

None found in destination checks: every internal link resolved. The report creation modal is a perceived dead end because the user remains on `/reports` despite a successful create.

---

## 11. Missing interactions and workflows

These are **not** counted as 383 controls; they are absent capabilities or UI entrances. They are listed separately to avoid inflating the control total.

| # | Missing interaction | User need | Evidence | Severity |
|---:|---|---|---|---|
| 1 | Confirm before deleting a report | Prevent accidental irreversible loss | `reports/page.tsx::handleDelete` calls delete immediately | High |
| 2 | Confirm/undo section and block deletion | Recover from a misclick in the builder | `deleteSection`, `removeBlock` direct calls | Medium |
| 3 | Report Excel/XLSX export | Finance/ops users need workbook output | Export menu only PDF/PPTX | Medium |
| 4 | Workspace creation UI | Start a new tenant without API calls | Settings says invitations unavailable; no create workspace control | Medium |
| 5 | Member invitation UI | Onboard teammates | No invite button/form; backend/member APIs only | Medium |
| 6 | Dashboard sharing | Share a live board with a stakeholder | No share control/route; PRD excludes it | Medium |
| 7 | Create report from dashboard | Turn a board into a document | `POST /reports/from-dashboard` exists; no studio button | Medium |
| 8 | Duplicate report from UI | Reuse a report structure | `duplicateReport` API exists; no button | Low |
| 9 | Edit existing title/text report blocks | Fix copy without delete/re-add | Block view exposes remove only | Medium |
| 10 | Re-point an existing analysis block | Replace an outdated analysis | Blocks can move/remove, not swap analysis | Low |
| 11 | Dataset-scoped analysis history from backend | See history across browsers/sessions | Session cache only | Medium |
| 12 | In-app notification center / delivery status | Know a schedule/export finished or failed | Toasts/status text only | Low |

Additional non-control gaps: no dashboard sharing contract, no multi-series/dual-axis charts, no cross-source report, no automated data pipelines, no mobile-specific table redesign beyond responsive layout.

---

## 12. Report creation deep audit

### 12.1 Flow as implemented

```mermaid
sequenceDiagram
  participant U as User
  participant L as /reports list
  participant M as New report modal
  participant B as Next BFF
  participant A as FastAPI reports
  participant D as PostgreSQL
  participant R as /reports/[id]
  U->>L: Click New report
  L->>L: openCreate(); load ready datasets/models
  U->>M: Enter name, choose Dataset/Data model, choose source
  U->>M: Click Create report
  M->>M: creating=true; button disabled; spinner
  M->>B: POST /api/backend/reports {name, dataset_id|data_model_id}
  B->>A: POST /reports
  A->>A: validate exactly one source and source exists
  A->>D: INSERT reports(status=draft)
  D-->>A: report row
  A-->>B: 201 ReportDetail
  B-->>M: 201
  M->>R: router.push(/reports/{id})
  Note over M,R: On a cold route, compile can take seconds.<br/>creating stays true and modal stays open.
  R->>B: GET /reports/{id} (after navigation commits)
  B-->>R: 200 ReportDetail
```

### 12.2 Step-by-step findings

| Step | Control/endpoint | Evidence | Result |
|---:|---|---|---|
| 1 | `/reports` page | HTTP 200 | Loads |
| 2 | New report | `openCreate()` | Opens modal; loads sources |
| 3 | Report name | Controlled input | Defaults to “Untitled report” if blank |
| 4 | Dataset/Data model toggle | `switchSourceKind` | Resets selected source |
| 5 | Source select | Filtered ready datasets / models | Required; Create disabled without it |
| 6 | Create report | `handleCreate()` | POST begins; spinner |
| 7 | `POST /reports` | `{name, dataset_id, data_model_id}` | **201**, report inserted as draft |
| 8 | Response | `ReportDetail` with id | Received |
| 9 | Navigation | `router.push('/reports/{id}')` | Called; cold compile 5.6s |
| 10 | Modal state | `creating` remains true | **Stuck disabled modal** |
| 11 | Listing | Report appears after refresh/list fetch | Persisted |
| 12 | Viewing | `GET /reports/{id}` after manual nav | 200 |
| 13 | Editing | Name/description autosave; sections/blocks | Implemented |
| 14 | AI generation | Report assistant/summary/structure | Implemented; live AI unverified |
| 15 | PDF | Export menu → async job | Completed |
| 16 | Excel | — | **Missing** |
| 17 | Error handling | Catch sets error and resets creating | Implemented for failure |
| 18 | Duplicate prevention | `creating` guard while request in flight | Prevents double-click before success |
| 19 | Success toast/link | None | **Missing** |

### 12.3 Exact failure point

The failure is in `frontend/src/app/reports/page.tsx`, `handleCreate()`:

```ts
const created = await api.createReport({...});
router.push(`/reports/${created.id}`);
```

There is no success cleanup after `router.push`. In the App Router, `router.push` initiates a transition; it does not synchronously unmount the list/modal. A cold dynamic route compiles for ~5.6s, during which:

- `creating === true`
- the Create button is disabled
- the modal remains open
- the URL still reads `/reports`

The backend has already committed. The user reasonably concludes creation failed.

### 12.4 Root cause classification

- **Not** an API failure: 201 observed.
- **Not** a persistence failure: report retrievable.
- **Not** a missing route: `/reports/[reportId]` exists and returns 200.
- **Not** a validation failure: source and payload valid.
- **Yes** a frontend success-state/navigation feedback defect, exposed by slow client-side route compilation.
- The absence of a fallback (“Open report” link / toast) turns a slow transition into a perceived failure.

### 12.5 Recommended minimal fix (not applied)

```ts
const created = await api.createReport({...});
setCreating(false);
setCreateOpen(false);
router.push(`/reports/${created.id}`);
```

For resilience:

1. Clear the busy state and close the modal immediately on 201.
2. Show a success state with an explicit “Open report” link before/while navigation commits.
3. Optionally `router.prefetch('/reports/[reportId]')` is not useful for an unknown ID; instead keep a short-lived “Creating…” route-level indicator or navigate with a transition that does not disable the only escape.
4. Add a regression test that mocks a delayed `router.push` and asserts the modal closes and the button is no longer disabled on success.
5. Add an idempotency/double-submit test: the `creating` guard must not permit a second POST after the first 201.

### 12.6 Report source variants

All were verified at the API level in this audit:

| Source | Endpoint | Result | Notes |
|---|---|---|---|
| Dataset | `POST /reports` with `dataset_id` | 201 | Draft report |
| Data model | `POST /reports` with `data_model_id` | 201 | Draft report |
| Existing analysis | `POST /reports/{id}/analyses` | 201 | Adds/reuses section + block |
| Dashboard | `POST /reports/from-dashboard` | 201 | API exists; no UI |
| Investigation | `POST /investigations/{id}/create-report` | 201 | UI button exists |
| Duplicate | `POST /reports/{id}/duplicate` | API exists | No UI |

### 12.7 Report persistence and export

- `reports` row: name, description, exactly one source, status (`draft` initially), timestamps.
- Sections/blocks: ordered; analysis blocks reference `analyses`, not copied numbers.
- Delete semantics: deleting a referenced analysis sets the block reference null; the builder shows unavailable rather than silently re-running.
- PDF: async export record + generated file; verified completed.
- PPTX: async export record + generated file; verified completed.
- Excel: **not implemented for report documents**.
- Share: hashed capability token; public presentation route.
- Schedules: persisted; SMTP delivery unverified.

---

## 13. User journey diagrams

### 13.1 Registration → login → workspace → home

```mermaid
flowchart TD
  A[Visit /register] --> B[Enter email + password]
  B --> C[Supabase sign-up]
  C --> D{Email confirmation required?}
  D -->|Yes| E[Confirmation email]
  E --> F[ /auth/callback exchanges code]
  D -->|No| F
  F --> G[Session cookie established]
  G --> H[Workspace membership resolved]
  H --> I[Home /]
  I --> J[Ask Souly or upload]
  C -.->|live Supabase not verified| X[UNVERIFIED]
  F -.->|callback not exercised| X
```

**Verified:** pages render, links resolve. **Unverified:** the entire Supabase leg, confirmation email, callback exchange, session refresh and workspace bootstrap.

### 13.2 Upload → profile → ask → results

```mermaid
flowchart LR
  A[Choose CSV/XLSX] --> B[Validate type/size/content]
  B --> C[Parse + create physical table]
  C --> D[Profile columns/quality]
  D --> E[Open dataset]
  E --> F[Ask a question]
  F --> G[Verified analysis]
  G --> H[Result + chart + evidence]
  H --> I[Export CSV/XLSX]
  H --> J[Add to dashboard]
  H --> K[Add to report]
  B -.->|invalid file| E1[Inline upload error]
  G -.->|blocked SQL| E2[Rejection reasons]
```

**Verified in this audit:** route/detail pages, report/dashboard handoffs at API level. **Recorded only:** live upload/analysis execution. **Unverified now:** XLSX/XLS parsing at runtime.

### 13.3 Question → SQL → validate → execute → visualise

```mermaid
flowchart TD
  Q[Business question] --> P[Planner: type, metrics, dimensions, limits]
  P --> L[AI provider proposes SQL]
  L --> V1[SQLGlot parse]
  V1 --> V2{Single read-only statement?}
  V2 -->|No| R[Reject: reasons, no execution]
  V2 -->|Yes| V3{Allowed table/columns/joins/functions?}
  V3 -->|No| R
  V3 -->|Yes| X[Read-only execution: timeout, row/byte caps]
  X --> D[Result rows/columns]
  D --> S[Deterministic summary + chart recommendation]
  S --> I[Evidence-grounded insights]
  I --> U[Analysis UI: SQL, result, chart, evidence]
  R --> U2[Blocked state + ask different]
```

**Critical distinction:** a green path proves SQL safety and execution, not business-semantic correctness. Analytical correctness remains unverified (§8.4 of the history document).

### 13.4 Create dashboard → add widgets → save → reopen

```mermaid
flowchart TD
  A[/dashboard] --> B[New dashboard]
  B --> C[Name + dataset]
  C --> D[POST /dashboards]
  D --> E[Studio]
  E --> F{Add content}
  F -->|Manual| G[Widget editor: type/metric/agg/dim/time/limit]
  F -->|Template| H[Apply adaptive template]
  F -->|AI| I[Generate widgets proposal]
  G --> J[Compile spec -> validate -> execute -> persist analysis]
  H --> J
  I --> K[Explicit apply]
  K --> J
  J --> L[Board layout + filters]
  L --> M[Save/reorder/resize]
  M --> N[Reopen /dashboard/id]
  N --> O[View widgets]
  O --> P[Export CSV/XLSX]
  O -.->|no share UI| Q[MISSING: dashboard sharing]
```

**Verified:** 33 dashboard tests, real board retrieval, export code paths. **Unverified:** live AI generation and exhaustive manual UI interactions.

### 13.5 Create report → generate → save → view → export

```mermaid
flowchart TD
  A[/reports] --> B[New report]
  B --> C{Source}
  C -->|Dataset| D[POST /reports dataset_id]
  C -->|Data model| E[POST /reports data_model_id]
  D --> F[201 draft]
  E --> F
  F --> G[router.push /reports/id]
  G --> H{Cold route compile?}
  H -->|Yes| S[Modal stays disabled: PARTIAL]
  H -->|No| I[Report builder]
  S --> I
  I --> J[Add sections/blocks/analyses]
  J --> K[Autosave / refresh data]
  K --> L[Optional AI summary/structure]
  L --> M[Mark final]
  M --> N[View report]
  N --> O[Export PDF/PPTX]
  N --> P[Create share link]
  N --> Q[Schedule delivery]
  O -.->|no Excel| R[MISSING: report XLSX]
  Q -.->|SMTP unverified| T[UNVERIFIED delivery]
```

### 13.6 Share and schedule

```mermaid
flowchart LR
  A[Report builder] --> B[Share]
  B --> C{Existing link?}
  C -->|No| D[Create Link]
  C -->|Yes| E[Copy Link / Disable Link]
  D --> F[POST share -> raw token returned once]
  F --> G[/share/report/token]
  G --> H[Presentation-only payload]
  A --> I[Schedule delivery]
  I --> J[Frequency/day/time/email/PDF]
  J --> K[POST schedule]
  K --> L[Scheduler tick]
  L --> M[Render report]
  M --> N[SMTP send + delivery record]
  L -.->|in-process scheduler| O[Single-worker assumption]
  N -.->|SMTP unverified| P[UNVERIFIED]
```

---

## 14. Testing and verification evidence

### 14.1 Executed in this audit

| Check | Result | What it covers |
|---|---|---|
| Route crawl, static pages | 14 × 200, 1 × 404 (intentional missing route) | Page rendering under auth-disabled dev |
| Detail route checks | Dataset, analysis, report, dashboard, model, conversation, investigation all 200 | Dynamic routes resolve with real IDs |
| Report creation API | `POST /reports` 201 in ~1.0s | Backend create/persist |
| Report detail | `GET /reports/{id}` 200 after manual nav | Retrieval |
| Report from model | 201 | Source variant |
| Report from analysis | 201 | Add-to-report |
| Report from dashboard | 201 | API path |
| Report from investigation | 201 | API path |
| PDF export | completed | Document output |
| PPTX export | completed | Document output |
| Report backend tests | 29 passed | CRUD, source validation, blocks, exports, sharing/schedules |
| Dashboard tests | 33 passed | Builder query generation, widget validation, API regressions |
| Frontend suite | 176 passed / 20 files / 32.64s | Components, API client, report/dashboard UI logic |
| Report frontend suite | 24 passed | Report builder/list behavior |
| Backend collection | 717 tests | Suite size only; not a pass result |
| Migration state | `0017_dashboard_builder`; `alembic check` no drift | Schema reproducibility |

### 14.2 Not executed

- Full backend suite on the current tree (717 collected; only focused suites re-run).
- Live Supabase auth/registration/login/logout/refresh/recovery.
- Two-account workspace isolation.
- Live AI (Groq/Gemini) analysis, report AI, dashboard AI, investigations.
- SMTP/scheduled delivery.
- Share link in a separate browser.
- Role matrix in a browser.
- Screen reader, keyboard-only drag-and-drop, cross-browser and exhaustive responsive checks.
- Performance/load/soak tests.
- External penetration test.

### 14.3 Historical evidence used only as context

Recorded earlier: 694 backend passed / 12 skipped, 174 frontend passed, 15 screenshots at four widths, production build/TypeScript/ESLint passing, 101 targeted security regressions. These are **not** presented as current-run results. The current frontend suite is 176 passing; the delta is consistent with tests added for newer work.

### 14.4 What the evidence supports

Supported:

- The application renders broadly.
- Report creation/persistence/export works at the API layer.
- Dashboard widget compilation and 33 focused tests pass.
- Links are not broken.
- The control inventory is complete at the source level.

Not supported:

- Production readiness.
- Signed-in multi-tenant isolation.
- Live AI quality.
- End-to-end report creation on a cold browser route.
- Email/share/schedule delivery.
- “Every button works.”

---

## 15. Prioritised fixes

### 15.1 Top 10 most serious issues

1. **Live authentication and workspace isolation are unverified.** Release-blocking; no real customer data should be used.
2. **No public deployment/TLS/managed database.** Release-blocking; production behavior unknown.
3. **Report creation modal sticks on cold navigation.** Confirmed partial failure; creates duplicate risk.
4. **Report deletion has no confirmation.** Confirmed data-loss risk.
5. **AI analytical correctness is not established.** Safe SQL can answer the wrong question.
6. **Release provenance is unresolved.** Most feature work is uncommitted/untracked.
7. **Workspace invitation/creation UI is absent.** Team onboarding is API-only.
8. **Report Excel export is absent.** A concrete output gap.
9. **Dashboard sharing and dashboard-to-report UI are absent.** Backend capability is stranded.
10. **Report section/block deletion has no confirmation/undo.** Builder data-loss risk.

### 15.2 Top 10 recommended fixes

1. **Fix `handleCreate()` success cleanup.** Clear `creating`, close modal, then navigate; add success link/fallback and a delayed-navigation regression test. Small, high-impact.
2. **Add report delete confirmation.** Reuse the existing `window.confirm` pattern used by datasets/dashboards/models/conversations; ideally add undo.
3. **Configure and verify Supabase end-to-end.** Registration, confirmation, callback, login, refresh, logout, recovery; record a two-account isolation matrix.
4. **Stand up a controlled staging deployment.** TLS, headers, CORS, managed PostgreSQL, backups, health checks, logs; then repeat auth/data tests.
5. **Commit and tag the release candidate.** Separate intended changes from local artifacts; record the exact migration head and test run.
6. **Run the full backend suite and record pass/skip/duration.** Do not rely on 717 collected as a pass.
7. **Add confirmation/undo for section and block deletion.** Align with report-level safety.
8. **Decide report XLSX export.** Implement it or explicitly document it as a non-goal; do not leave “Excel export, if implemented” ambiguous.
9. **Expose or remove stranded backend capabilities.** Add “Create report” in dashboard studio and report duplicate; add workspace invite/create UI or mark API-only.
10. **Add live AI quality/rate-limit tests and a domain-labeled evaluation set.** Separate SQL safety from business correctness in the release claim.

### 15.3 Fix ordering by dependency

```text
Report modal cleanup ──┐
Report delete confirm ─┼─> safe demo
Section/block confirm ─┘

Supabase config ─> live auth ─> two-account isolation ─> staging ─> release candidate
                                      │
Full backend suite ───────────────────┘
Commit/tag ───────────────────────────┘

Live AI key ─> quality/rate tests ─> AI claims
SMTP config ─> delivery test ─> schedule claims
```

### 15.4 Verification after fixes

- Rerun the affected frontend report test file and add a delayed-navigation test.
- Rerun `tests/test_reports.py` after any report server change.
- Rerun the full backend suite once before release.
- Repeat route/API checks on a signed-in staging origin, not the auth-disabled dev server.
- Do not mark auth/share/schedule/AI verified until the actual provider path is exercised.

### 15.5 Overall release readiness

| Target | Verdict | Reason |
|---|---|---|
| Local demo (no real customer data) | **Ready with caveats** | Broad UI, API report creation/export and dashboard tests work; report modal and destructive-action issues are known. |
| Controlled pilot / staging | **Needs verification** | Requires live Supabase, two-account isolation, deployment/TLS, full backend suite and live AI/email checks. |
| Public production | **Blocked** | Auth verification, deployment/operations, release provenance and external security/monitoring evidence are missing. |

**Overall:** **NOT READY FOR PUBLIC PRODUCTION.** The UI is substantial and demonstrable; release readiness is gated by identity, deployment and verification, not by missing screens.

---

## Appendix A — Exhaustive individual interaction ledger (383 entries)

**Reading the ledger:** each row is one JSX control instance. `Control` is the visible text or the accessible name; braces such as `{report.name}` identify a runtime value. `Handler / effect` is the actual inline behavior from source, not a promise. Dynamic list templates appear once. Status meanings are defined at the top of this document.

| # | Surface | Control | Type | Handler / effect | Source | Status |
|---:|---|---|---|---|---|---|
| 1 | /analysis/[id] | New analysis | Button | () => router.push("/") | app/analysis/[id]/page.tsx:155 | Implemented – Unverified |
| 2 | /analysis/[id] | Retry | Button | () => setReloadToken((token) => token + 1) | app/analysis/[id]/page.tsx:176 | Implemented – Unverified |
| 3 | /analysis/[id] | Your clarified question | Input/select | (e) => setClarifyDraft(e.target.value) | app/analysis/[id]/page.tsx:229 | Implemented – Unverified |
| 4 | /analysis/[id] | Run analysis | Button | () => void handleClarifySubmit() | app/analysis/[id]/page.tsx:239 | Implemented – Unverified |
| 5 | /analysis/[id] | Cancel | Button | () => router.push("/") | app/analysis/[id]/page.tsx:246 | Implemented – Unverified |
| 6 | /analysis/[id] | Why it was blocked | Disclosure |  | app/analysis/[id]/page.tsx:274 | Implemented – Unverified |
| 7 | /analysis/[id] | Ask a different question | Button | () => router.push("/") | app/analysis/[id]/page.tsx:302 | Implemented – Unverified |
| 8 | /analysis/[id] | Retry | Button | () => setReloadToken((token) => token + 1) | app/analysis/[id]/page.tsx:356 | Implemented – Unverified |
| 9 | /analysis/[id] | Dataset | Link | `/datasets/$analysis.dataset_id` | app/analysis/[id]/page.tsx:374 | Working – Verified (destination loaded) |
| 10 | /analysis/[id] | Add to Board | Button | () => setBoardDialogOpen(true) | app/analysis/[id]/page.tsx:391 | Implemented – Unverified |
| 11 | /analysis/[id] | Add to Report | Button | () => setReportDialogOpen(true) | app/analysis/[id]/page.tsx:395 | Implemented – Unverified |
| 12 | /analysis/[id] | CSV | Button | () => void handleExport("csv") | app/analysis/[id]/page.tsx:399 | Implemented – Unverified |
| 13 | /analysis/[id] | Excel | Button | () => void handleExport("xlsx") | app/analysis/[id]/page.tsx:409 | Implemented – Unverified |
| 14 | /analysis/[id] | Query | Disclosure |  | app/analysis/[id]/page.tsx:542 | Implemented – Unverified |
| 15 | /analysis/[id] | Suggested follow-up: {question} | Button | () =>  setSubmittedFollowUp(s.question); void handleFollowUp(s.question); | app/analysis/[id]/page.tsx:606 | Implemented – Unverified |
| 16 | /analyst/[investigationId] | View analysis / Details | Button | () => setOpen((v) => !v) | app/analyst/[investigationId]/page.tsx:108 | Implemented – Unverified |
| 17 | /analyst/[investigationId] | Open full analysis | Link | `/analysis/$step.analysis_id` | app/analyst/[investigationId]/page.tsx:122 | Working – Verified (destination loaded) |
| 18 | /analyst/[investigationId] | View analysis | Link | `/analysis/$finding.source_analysis_ids[0]` | app/analyst/[investigationId]/page.tsx:159 | Working – Verified (destination loaded) |
| 19 | /analyst/[investigationId] | Back to AI Analyst | Button | () => router.push("/analyst") | app/analyst/[investigationId]/page.tsx:246 | Implemented – Unverified |
| 20 | /analyst/[investigationId] | Pause | Button | () => runAction("pause", () => api.pauseInvestigation(investigationId)) | app/analyst/[investigationId]/page.tsx:298 | Implemented – Unverified |
| 21 | /analyst/[investigationId] | Resume | Button | () => runAction("resume", () => api.resumeInvestigation(investigationId)) | app/analyst/[investigationId]/page.tsx:308 | Implemented – Unverified |
| 22 | /analyst/[investigationId] | Cancel | Button | () => runAction("cancel", () => api.cancelInvestigation(investigationId)) | app/analyst/[investigationId]/page.tsx:317 | Implemented – Unverified |
| 23 | /analyst/[investigationId] | Create plan | Button | plan | app/analyst/[investigationId]/page.tsx:358 | Implemented – Unverified |
| 24 | /analyst/[investigationId] | Re-plan | Button | plan | app/analyst/[investigationId]/page.tsx:385 | Implemented – Unverified |
| 25 | /analyst/[investigationId] | Cancel | Button | () => runAction("cancel", () => api.cancelInvestigation(investigationId)) | app/analyst/[investigationId]/page.tsx:388 | Implemented – Unverified |
| 26 | /analyst/[investigationId] | Run investigation | Button | run | app/analyst/[investigationId]/page.tsx:391 | Implemented – Unverified |
| 27 | /analyst/[investigationId] | Follow-up question | Input/select | (e) => setFollowUp(e.target.value) | app/analyst/[investigationId]/page.tsx:456 | Implemented – Unverified |
| 28 | /analyst/[investigationId] | Ask | Button | () => runAction("follow-up", async () =>  await api.followUpInvestigation(investigationId, | app/analyst/[investigationId]/page.tsx:462 | Implemented – Unverified |
| 29 | /analyst/[investigationId] | Create report | Button | () => runAction("report", async () =>  const r = await api.createReportFromInvestigation(i | app/analyst/[investigationId]/page.tsx:486 | Implemented – Unverified |
| 30 | /analyst/[investigationId] | Create dashboard | Button | () => runAction("dashboard", async () =>  const d = await api.createDashboardFromInvestiga | app/analyst/[investigationId]/page.tsx:499 | Implemented – Unverified |
| 31 | /analyst | New investigation | Button | () => void openCreate() | app/analyst/page.tsx:159 | Implemented – Unverified |
| 32 | /analyst | Start an investigation | Button | () => void openCreate() | app/analyst/page.tsx:182 | Implemented – Unverified |
| 33 | /analyst | All statuses | Input/select | (event) => setStatusFilter(event.target.value) | app/analyst/page.tsx:198 | Implemented – Unverified |
| 34 | /analyst | Clear filters | Button | () =>  setQuery(""); setStatusFilter("all");  | app/analyst/page.tsx:233 | Implemented – Unverified |
| 35 | /analyst | Investigation title | Link | `/analyst/$inv.id` | app/analyst/page.tsx:254 | Working – Verified (destination loaded) |
| 36 | /analyst | `Open $inv.title ¦¦ "investigation"` | Link | `/analyst/$inv.id` | app/analyst/page.tsx:268 | Working – Verified (destination loaded) |
| 37 | /analyst | `Cancel $inv.title ¦¦ "investigation"` | Button | () => void cancel(inv) | app/analyst/page.tsx:276 | Implemented – Unverified |
| 38 | /analyst | Cancel | Button | () => setCreateOpen(false) | app/analyst/page.tsx:324 | Implemented – Unverified |
| 39 | /analyst | Create investigation | Button | () => void create() | app/analyst/page.tsx:327 | Implemented – Unverified |
| 40 | /analyst | e.g. Analyze why September revenue declined and where the biggest gaps are. | Input/select | (event) => setGoal(event.target.value) | app/analyst/page.tsx:343 | Implemented – Unverified |
| 41 | /analyst | Q3 revenue investigation | Input/select | (event) => setTitle(event.target.value) | app/analyst/page.tsx:356 | Implemented – Unverified |
| 42 | /analyst | Dataset | Button | () => switchSourceKind("dataset") | app/analyst/page.tsx:366 | Implemented – Unverified |
| 43 | /analyst | Data model | Button | () => switchSourceKind("data_model") | app/analyst/page.tsx:373 | Implemented – Unverified |
| 44 | /analyst | Data source | Input/select | (event) => setSelectedSource(event.target.value) | app/analyst/page.tsx:381 | Implemented – Unverified |
| 45 | /conversations/[id] | View verified analysis | Link | `/analysis/$message.analysis_id` | app/conversations/[id]/page.tsx:107 | Working – Verified (destination loaded) |
| 46 | /conversations/[id] | Rename conversation | Button | start | app/conversations/[id]/page.tsx:168 | Implemented – Unverified |
| 47 | /conversations/[id] | conversation-title | Input/select | (e) => setDraft(e.target.value) | app/conversations/[id]/page.tsx:180 | Implemented – Unverified |
| 48 | /conversations/[id] | Save | Button |  | app/conversations/[id]/page.tsx:193 | Implemented – Unverified |
| 49 | /conversations/[id] | Cancel | Button | () => setEditing(false) | app/conversations/[id]/page.tsx:196 | Implemented – Unverified |
| 50 | /conversations/[id] | Back to conversations | Button | () => router.push("/conversations") | app/conversations/[id]/page.tsx:315 | Implemented – Unverified |
| 51 | /conversations/[id] | Conversations | Link | /conversations | app/conversations/[id]/page.tsx:336 | Working – Verified (destination loaded) |
| 52 | /conversations/[id] | (evidence) | Link | `/analysis/$f.analysis_id` | app/conversations/[id]/page.tsx:387 | Working – Verified (destination loaded) |
| 53 | /conversations/[id] | Suggested follow-up: {question} | Button | () => void handleSend(q) | app/conversations/[id]/page.tsx:410 | Implemented – Unverified |
| 54 | /conversations/[id] | Deep investigation | Button | () =>  const q = draft.trim(); setDraft(""); void handleInvestigate(q);  | app/conversations/[id]/page.tsx:447 | Implemented – Unverified |
| 55 | /conversations | New conversation | Button | () => void openCreate() | app/conversations/page.tsx:108 | Implemented – Unverified |
| 56 | /conversations | Start a conversation | Button | () => void openCreate() | app/conversations/page.tsx:131 | Implemented – Unverified |
| 57 | /conversations | Clear search | Button | () => setQuery("") | app/conversations/page.tsx:159 | Implemented – Unverified |
| 58 | /conversations | message · | Link | `/conversations/$conversation.id` | app/conversations/page.tsx:171 | Working – Verified (destination loaded) |
| 59 | /conversations | `Delete $conversation.title ?? "conversation"` | Button | () => void handleDelete(conversation) | app/conversations/page.tsx:189 | Implemented – Unverified |
| 60 | /conversations | Cancel | Button | () => setCreateOpen(false) | app/conversations/page.tsx:216 | Implemented – Unverified |
| 61 | /conversations | Start conversation | Button | () => void handleCreate() | app/conversations/page.tsx:219 | Implemented – Unverified |
| 62 | /conversations | datasets page | Link | /datasets | app/conversations/page.tsx:242 | Working – Verified (destination loaded) |
| 63 | /conversations | conversation-dataset | Input/select | (event) => setSelectedDataset(event.target.value) | app/conversations/page.tsx:248 | Implemented – Unverified |
| 64 | /dashboard | New dashboard | Button | () => void openCreate() | app/dashboard/page.tsx:125 | Implemented – Unverified |
| 65 | /dashboard | New dashboard | Button | () => void openCreate() | app/dashboard/page.tsx:148 | Implemented – Unverified |
| 66 | /dashboard | Sort dashboards | Input/select | (event) => setSort(event.target.value as SortKey) | app/dashboard/page.tsx:164 | Implemented – Unverified |
| 67 | /dashboard | Clear search | Button | () => setQuery("") | app/dashboard/page.tsx:188 | Implemented – Unverified |
| 68 | /dashboard | block Updated | Link | `/dashboard/$board.id` | app/dashboard/page.tsx:198 | Working – Verified (destination loaded) |
| 69 | /dashboard | `Open $board.name` | Link | `/dashboard/$board.id` | app/dashboard/page.tsx:216 | Working – Verified (destination loaded) |
| 70 | /dashboard | `Delete $board.name` | Button | () => void handleDelete(board) | app/dashboard/page.tsx:223 | Implemented – Unverified |
| 71 | /dashboard | Cancel | Button | () => setCreateOpen(false) | app/dashboard/page.tsx:251 | Implemented – Unverified |
| 72 | /dashboard | Create dashboard | Button | () => void handleCreate() | app/dashboard/page.tsx:254 | Implemented – Unverified |
| 73 | /dashboard | e.g. Revenue Overview | Input/select | (event) => setName(event.target.value) | app/dashboard/page.tsx:270 | Implemented – Unverified |
| 74 | /dashboard | datasets page | Link | /datasets | app/dashboard/page.tsx:286 | Working – Verified (destination loaded) |
| 75 | /dashboard | board-dataset | Input/select | (event) => setSelectedDataset(event.target.value) | app/dashboard/page.tsx:292 | Implemented – Unverified |
| 76 | /datasets/[id] | Back to datasets | Button | () => router.push("/datasets") | app/datasets/[id]/page.tsx:224 | Implemented – Unverified |
| 77 | /datasets/[id] | Back to datasets | Button | () => router.push("/datasets") | app/datasets/[id]/page.tsx:238 | Implemented – Unverified |
| 78 | /datasets/[id] | Rename | Button | openRename | app/datasets/[id]/page.tsx:289 | Implemented – Unverified |
| 79 | /datasets/[id] | Delete dataset | Button | () =>  if (window.confirm(`Delete “$dataset.name”? Its data table will be removed.`))  voi | app/datasets/[id]/page.tsx:293 | Implemented – Unverified |
| 80 | /datasets/[id] | Cancel | Button | () => setRenameOpen(false) | app/datasets/[id]/page.tsx:325 | Implemented – Unverified |
| 81 | /datasets/[id] | Save name | Button | rename-dataset-form | app/datasets/[id]/page.tsx:333 | Implemented – Unverified |
| 82 | /datasets/[id] | dataset-name | Input/select | (event) => setRenameValue(event.target.value) | app/datasets/[id]/page.tsx:349 | Implemented – Unverified |
| 83 | Dataset detail | Overview | Tab | setTab | app/datasets/[id]/page.tsx:399 | Implemented – Unverified |
| 84 | Dataset detail | Data preview | Tab | setTab | app/datasets/[id]/page.tsx:399 | Implemented – Unverified |
| 85 | Dataset detail | Columns | Tab | setTab | app/datasets/[id]/page.tsx:399 | Implemented – Unverified |
| 86 | Dataset detail | Data quality | Tab | setTab | app/datasets/[id]/page.tsx:399 | Implemented – Unverified |
| 87 | Dataset detail | Anomalies | Tab | setTab | app/datasets/[id]/page.tsx:399 | Implemented – Unverified |
| 88 | Dataset detail | Profiling | Tab | setTab | app/datasets/[id]/page.tsx:399 | Implemented – Unverified |
| 89 | Dataset detail | Analysis history | Tab | setTab | app/datasets/[id]/page.tsx:399 | Implemented – Unverified |
| 90 | /datasets/[id] | Previous | Button | () => void loadPreviewPage(Math.max(0, offset - PREVIEW_PAGE_SIZE))  | app/datasets/[id]/page.tsx:479 | Implemented – Unverified |
| 91 | /datasets/[id] | Next | Button | () => void loadPreviewPage(offset + PREVIEW_PAGE_SIZE) | app/datasets/[id]/page.tsx:490 | Implemented – Unverified |
| 92 | /datasets/[id] | Analysis history entry | Link | `/analysis/$entry.analysis_id` | app/datasets/[id]/page.tsx:846 | Working – Verified (destination loaded) |
| 93 | /datasets | Filter by profiling status | Input/select | (event) => setStatus(event.target.value as "all" ¦ DatasetStatus)  | app/datasets/page.tsx:129 | Implemented – Unverified |
| 94 | /datasets | Sort datasets | Input/select | (event) => setSort(event.target.value as SortKey) | app/datasets/page.tsx:143 | Implemented – Unverified |
| 95 | /datasets | Clear filters | Button | () =>  setQuery(""); setStatus("all");  | app/datasets/page.tsx:168 | Implemented – Unverified |
| 96 | /datasets | {dataset.name} | Link | `/datasets/$dataset.id` | app/datasets/page.tsx:215 | Working – Verified (destination loaded) |
| 97 | /datasets | Open | Link | `/datasets/$dataset.id` | app/datasets/page.tsx:240 | Working – Verified (destination loaded) |
| 98 | /datasets | Rows rows Columns cols Uploaded | Link | `/datasets/$dataset.id` | app/datasets/page.tsx:260 | Working – Verified (destination loaded) |
| 99 | /help | Conversations | Link | /conversations | app/help/page.tsx:106 | Working – Verified (destination loaded) |
| 100 | /help | Datasets | Link | /datasets | app/help/page.tsx:110 | Working – Verified (destination loaded) |
| 101 | /models/[modelId] | Detect relationships | Button | handleDetect | app/models/[modelId]/page.tsx:371 | Implemented – Unverified |
| 102 | /models/[modelId] | Suggest model with AI | Button | handleAiSuggest | app/models/[modelId]/page.tsx:375 | Implemented – Unverified |
| 103 | /models/[modelId] | Add relationship | Button | () => setBuilderOpen((v) => !v) | app/models/[modelId]/page.tsx:379 | Implemented – Unverified |
| 104 | /models/[modelId] | Create derived dataset | Button | () => setDerivedOpen((v) => !v) | app/models/[modelId]/page.tsx:383 | Implemented – Unverified |
| 105 | /models/[modelId] | Select… | Input/select | (e) =>  setSrcDs(e.target.value); setSrcCol("");  | app/models/[modelId]/page.tsx:401 | Implemented – Unverified |
| 106 | /models/[modelId] | Select… | Input/select | (e) => setSrcCol(e.target.value) | app/models/[modelId]/page.tsx:420 | Implemented – Unverified |
| 107 | /models/[modelId] | Select… | Input/select | (e) =>  setTgtDs(e.target.value); setTgtCol("");  | app/models/[modelId]/page.tsx:439 | Implemented – Unverified |
| 108 | /models/[modelId] | Select… | Input/select | (e) => setTgtCol(e.target.value) | app/models/[modelId]/page.tsx:458 | Implemented – Unverified |
| 109 | /models/[modelId] | Create relationship | Button | handleBuildRelationship | app/models/[modelId]/page.tsx:475 | Implemented – Unverified |
| 110 | /models/[modelId] | Cancel | Button | () => setBuilderOpen(false) | app/models/[modelId]/page.tsx:479 | Implemented – Unverified |
| 111 | /models/[modelId] | Derived dataset name | Input/select | (e) => setDerivedName(e.target.value) | app/models/[modelId]/page.tsx:494 | Implemented – Unverified |
| 112 | /models/[modelId] | Preview | Button | handlePreview | app/models/[modelId]/page.tsx:500 | Implemented – Unverified |
| 113 | /models/[modelId] | Save as dataset | Button | handleCreateDerived | app/models/[modelId]/page.tsx:546 | Implemented – Unverified |
| 114 | /models/[modelId] | Cancel | Button | () => setDerivedOpen(false) | app/models/[modelId]/page.tsx:550 | Implemented – Unverified |
| 115 | /models/[modelId] | Remove relationship | Button | () => removeRelationship(rel) | app/models/[modelId]/page.tsx:635 | Implemented – Unverified |
| 116 | /models/[modelId] | e.g. "What was revenue by customer region?" | Input/select | (e) => setQuestion(e.target.value) | app/models/[modelId]/page.tsx:666 | Implemented – Unverified |
| 117 | /models/[modelId] | Ask | Button |  | app/models/[modelId]/page.tsx:671 | Implemented – Unverified |
| 118 | /models/[modelId] | Accept | Button | onAccept | app/models/[modelId]/page.tsx:743 | Implemented – Unverified |
| 119 | /models/[modelId] | Reject | Button | onReject | app/models/[modelId]/page.tsx:746 | Implemented – Unverified |
| 120 | /models | New model | Button | () => void openCreate() | app/models/page.tsx:126 | Implemented – Unverified |
| 121 | /models | New model | Button | () => void openCreate() | app/models/page.tsx:149 | Implemented – Unverified |
| 122 | /models | Clear search | Button | () => setQuery("") | app/models/page.tsx:177 | Implemented – Unverified |
| 123 | /models | · · updated | Link | `/models/$model.id` | app/models/page.tsx:192 | Working – Verified (destination loaded) |
| 124 | /models | `Open $model.name` | Link | `/models/$model.id` | app/models/page.tsx:206 | Working – Verified (destination loaded) |
| 125 | /models | `Delete $model.name` | Button | () => void handleDelete(model) | app/models/page.tsx:213 | Implemented – Unverified |
| 126 | /models | Cancel | Button | () => setCreateOpen(false) | app/models/page.tsx:240 | Implemented – Unverified |
| 127 | /models | Create model | Button | () => void handleCreate() | app/models/page.tsx:243 | Implemented – Unverified |
| 128 | /models | Sales Analysis Model | Input/select | (event) => setName(event.target.value) | app/models/page.tsx:259 | Implemented – Unverified |
| 129 | /models | What these tables describe together | Input/select | (event) => setDescription(event.target.value) | app/models/page.tsx:270 | Implemented – Unverified |
| 130 | /models | `Include $dataset.name` | Input/select | () => toggle(dataset.id) | app/models/page.tsx:290 | Implemented – Unverified |
| 131 | /not-found.tsx | Back to workspace | Link | / | app/not-found.tsx:12 | Working – Verified (destination loaded) |
| 132 | / | Ask Souly | Button | () => document.getElementById("ask-souly")?.scrollIntoView( behavior: "smooth", block: "ce | app/page.tsx:281 | Implemented – Unverified |
| 133 | / | View all | Link | /datasets | app/page.tsx:366 | Working – Verified (destination loaded) |
| 134 | / | How it works | Link | /help | app/page.tsx:384 | Working – Verified (destination loaded) |
| 135 | / | View all | Link | /reports | app/page.tsx:408 | Working – Verified (destination loaded) |
| 136 | / | Go to reports | Link | /reports | app/page.tsx:422 | Working – Verified (destination loaded) |
| 137 | / | · analyses | Link | `/reports/$report.id` | app/page.tsx:435 | Working – Verified (destination loaded) |
| 138 | /reports/[reportId] | Back to reports | Link | /reports | app/reports/[reportId]/page.tsx:318 | Working – Verified (destination loaded) |
| 139 | /reports/[reportId] | Back to reports | Link | /reports | app/reports/[reportId]/page.tsx:330 | Working – Verified (destination loaded) |
| 140 | /reports/[reportId] | Reports | Link | /reports | app/reports/[reportId]/page.tsx:362 | Working – Verified (destination loaded) |
| 141 | /reports/[reportId] | Report name | Input/select | (e) =>  metaDirty.current = true; setNameValue(e.target.value);  | app/reports/[reportId]/page.tsx:373 | Implemented – Unverified |
| 142 | /reports/[reportId] | Report description | Input/select | (e) =>  metaDirty.current = true; setDescriptionValue(e.target.value);  | app/reports/[reportId]/page.tsx:382 | Implemented – Unverified |
| 143 | /reports/[reportId] | AI Assist | Button | () => setAiOpen((v) => !v) | app/reports/[reportId]/page.tsx:406 | Implemented – Unverified |
| 144 | /reports/[reportId] | Share | Button | () => setShareOpen(true) | app/reports/[reportId]/page.tsx:410 | Implemented – Unverified |
| 145 | Report builder | Refresh data | Menu action | onSelect | app/reports/[reportId]/page.tsx:419 | Implemented – Unverified |
| 146 | Report builder | Schedule delivery | Menu action | onSelect | app/reports/[reportId]/page.tsx:423 | Implemented – Unverified |
| 147 | Report builder | Copy share link | Menu action | onSelect | app/reports/[reportId]/page.tsx:428 | Implemented – Unverified |
| 148 | /reports/[reportId] | Executive summary | Button | () => void generateSummary() | app/reports/[reportId]/page.tsx:434 | Implemented – Unverified |
| 149 | /reports/[reportId] | Suggest structure | Button | () => void suggestStructure() | app/reports/[reportId]/page.tsx:438 | Implemented – Unverified |
| 150 | /reports/[reportId] | Mark final / Reopen as draft | Button | () => void toggleStatus() | app/reports/[reportId]/page.tsx:441 | Implemented – Unverified |
| 151 | /reports/[reportId] | Done | Button | () => setEditMode(false) | app/reports/[reportId]/page.tsx:446 | Implemented – Unverified |
| 152 | /reports/[reportId] | Edit report | Button | () => setEditMode(true) | app/reports/[reportId]/page.tsx:451 | Implemented – Unverified |
| 153 | /reports/[reportId] | Apply structure | Button | () => void applyProposal() | app/reports/[reportId]/page.tsx:483 | Implemented – Unverified |
| 154 | /reports/[reportId] | Discard | Button | () => setProposal(null) | app/reports/[reportId]/page.tsx:489 | Implemented – Unverified |
| 155 | /reports/[reportId] | Report start | Button | () => setActiveSectionId(null) | app/reports/[reportId]/page.tsx:505 | Implemented – Unverified |
| 156 | /reports/[reportId] | {section title} | Button | () => setActiveSectionId(s.id) | app/reports/[reportId]/page.tsx:518 | Implemented – Unverified |
| 157 | /reports/[reportId] | `Rename section $s.title` | Button | () =>  const title = window.prompt("Section title", s.title); if (title && title.trim()) v | app/reports/[reportId]/page.tsx:530 | Implemented – Unverified |
| 158 | /reports/[reportId] | `Move section $s.title up` | Button | () => void moveSection(s, -1) | app/reports/[reportId]/page.tsx:541 | Implemented – Unverified |
| 159 | /reports/[reportId] | `Move section $s.title down` | Button | () => void moveSection(s, 1) | app/reports/[reportId]/page.tsx:550 | Implemented – Unverified |
| 160 | /reports/[reportId] | `Delete section $s.title` | Button | () => void deleteSection(s.id) | app/reports/[reportId]/page.tsx:559 | Implemented – Unverified |
| 161 | /reports/[reportId] | Move block up | Button | () => void moveBlock(b, -1) | app/reports/[reportId]/page.tsx:611 | Implemented – Unverified |
| 162 | /reports/[reportId] | Move block down | Button | () => void moveBlock(b, 1) | app/reports/[reportId]/page.tsx:619 | Implemented – Unverified |
| 163 | /reports/[reportId] | b.width === 2 ? "Shrink block" : "Widen block" | Button | () => void toggleWidth(b) | app/reports/[reportId]/page.tsx:628 | Implemented – Unverified |
| 164 | /reports/[reportId] | Open analysis | Link | `/analysis/$b.analysis_id` | app/reports/[reportId]/page.tsx:645 | Working – Verified (destination loaded) |
| 165 | /reports/[reportId] | New section title | Input/select | (e) => setTitle(e.target.value) | app/reports/[reportId]/page.tsx:729 | Implemented – Unverified |
| 166 | /reports/[reportId] | Add | Button | () =>  if (title.trim())  onCreate(title.trim()); setTitle("");   | app/reports/[reportId]/page.tsx:742 | Implemented – Unverified |
| 167 | /reports/[reportId] | e.g. Revenue Performance | Input/select | (e) => setValue(e.target.value) | app/reports/[reportId]/page.tsx:781 | Implemented – Unverified |
| 168 | /reports/[reportId] | Write narrative text for the report… | Input/select | (e) => setValue(e.target.value) | app/reports/[reportId]/page.tsx:790 | Implemented – Unverified |
| 169 | /reports/[reportId] | Cancel | Button | onClose | app/reports/[reportId]/page.tsx:806 | Implemented – Unverified |
| 170 | /reports/[reportId] | Add block | Button | () =>  if (!value.trim())  setError(blockType === "title" ? "A title is required." : "The  | app/reports/[reportId]/page.tsx:809 | Implemented – Unverified |
| 171 | /reports | New report | Button | () => void openCreate() | app/reports/page.tsx:155 | Implemented – Unverified |
| 172 | /reports | New report | Button | () => void openCreate() | app/reports/page.tsx:178 | Implemented – Unverified |
| 173 | /reports | All statuses | Input/select | (event) => setStatusFilter(event.target.value) | app/reports/page.tsx:195 | Implemented – Unverified |
| 174 | /reports | Sort reports | Input/select | (event) => setSort(event.target.value as SortKey) | app/reports/page.tsx:208 | Implemented – Unverified |
| 175 | /reports | Clear filters | Button | () =>  setQuery(""); setStatusFilter("all");  | app/reports/page.tsx:233 | Implemented – Unverified |
| 176 | /reports | {report.name} | Link | `/reports/$report.id` | app/reports/page.tsx:255 | Working – Verified (destination loaded) |
| 177 | /reports | `Delete report $report.name` | Button | () => void handleDelete(report) | app/reports/page.tsx:286 | Implemented – Unverified |
| 178 | /reports | Cancel | Button | () => setCreateOpen(false) | app/reports/page.tsx:313 | Implemented – Unverified |
| 179 | /reports | Create report | Button | () => void handleCreate() | app/reports/page.tsx:316 | Partially Working |
| 180 | /reports | e.g. Quarterly Business Review | Input/select | (event) => setName(event.target.value) | app/reports/page.tsx:332 | Implemented – Unverified |
| 181 | /reports | Dataset | Toggle | () => switchSourceKind("dataset") | app/reports/page.tsx:346 | Implemented – Unverified |
| 182 | /reports | Data model | Toggle | () => switchSourceKind("data_model") | app/reports/page.tsx:355 | Implemented – Unverified |
| 183 | /reports | datasets page / data models page | Link | sourceKind === "dataset" ? "/datasets" : "/models" | app/reports/page.tsx:375 | Working – Verified (destination loaded) |
| 184 | /reports | report-source | Input/select | (event) => setSelectedSource(event.target.value) | app/reports/page.tsx:384 | Implemented – Unverified |
| 185 | /settings | Go to sign in | Link | /login | app/settings/page.tsx:155 | Working – Verified (destination loaded) |
| 186 | /settings | How should we address you? | Input/select | (event) => setName(event.target.value) | app/settings/page.tsx:204 | Implemented – Unverified |
| 187 | /settings | settings-email | Input/select |  | app/settings/page.tsx:216 | Disabled (provider-managed) |
| 188 | /settings | Save profile | Button |  | app/settings/page.tsx:221 | Implemented – Unverified |
| 189 | /settings | Switch | Button | () =>  setWorkspaceId(workspace.id); window.location.reload();  | app/settings/page.tsx:266 | Implemented – Unverified |
| 190 | /settings | `member-role-$member.user_id` | Input/select | (event) => void changeRole( member, event.target.value as WorkspaceRole, )  | app/settings/page.tsx:345 | Implemented – Unverified |
| 191 | /settings | Reset password | Link | /forgot-password | app/settings/page.tsx:410 | Working – Verified (destination loaded) |
| 192 | /settings | Help &amp; support | Link | /help | app/settings/page.tsx:415 | Working – Verified (destination loaded) |
| 193 | Analysis / Analyst shared | Submit question | Button |  | components/analyst/question-input.tsx:100 | Implemented – Unverified |
| 194 | Analysis / Analyst shared | Ask a business question | Input/select | (e) => setText(e.target.value) | components/analyst/question-input.tsx:87 | Implemented – Unverified |
| 195 | Analysis / Analyst shared | {suggested question} | Button | () => onSelect?.(q) | components/analyst/suggested-questions.tsx:22 | Implemented – Unverified |
| 196 | Auth pages | S Souly | Link | / | components/auth/auth-shell.tsx:25 | Working – Verified (destination loaded) |
| 197 | Auth pages | Back to sign in | Link | /login | components/auth/forgot-password-form.tsx:47 | Working – Verified (destination loaded) |
| 198 | Auth pages | you@company.com | Input/select | (event) => setEmail(event.target.value) | components/auth/forgot-password-form.tsx:59 | Implemented – Unverified |
| 199 | Auth pages | Send recovery link | Button |  | components/auth/forgot-password-form.tsx:74 | Implemented – Unverified |
| 200 | Auth pages | Sign in | Link | /login | components/auth/forgot-password-form.tsx:81 | Working – Verified (destination loaded) |
| 201 | Auth pages | Create an account | Link | /register | components/auth/login-form.tsx:103 | Working – Verified (destination loaded) |
| 202 | Auth pages | you@company.com | Input/select | (event) => setEmail(event.target.value) | components/auth/login-form.tsx:64 | Implemented – Unverified |
| 203 | Auth pages | Forgot password? | Link | /forgot-password | components/auth/login-form.tsx:77 | Working – Verified (destination loaded) |
| 204 | Auth pages | Your password | Input/select | (event) => setPassword(event.target.value) | components/auth/login-form.tsx:81 | Implemented – Unverified |
| 205 | Auth pages | Sign in | Button |  | components/auth/login-form.tsx:96 | Implemented – Unverified |
| 206 | Auth pages | Repeat your password | Input/select | (event) => setConfirm(event.target.value) | components/auth/register-form.tsx:107 | Implemented – Unverified |
| 207 | Auth pages | Create account | Button |  | components/auth/register-form.tsx:123 | Implemented – Unverified |
| 208 | Auth pages | Sign in | Link | /login | components/auth/register-form.tsx:130 | Working – Verified (destination loaded) |
| 209 | Auth pages | Back to sign in | Link | /login | components/auth/register-form.tsx:70 | Working – Verified (destination loaded) |
| 210 | Auth pages | you@company.com | Input/select | (event) => setEmail(event.target.value) | components/auth/register-form.tsx:82 | Implemented – Unverified |
| 211 | Auth pages | At least 8 characters | Input/select | (event) => setPassword(event.target.value) | components/auth/register-form.tsx:94 | Implemented – Unverified |
| 212 | Auth pages | At least 8 characters | Input/select | (event) => setPassword(event.target.value) | components/auth/reset-password-form.tsx:50 | Implemented – Unverified |
| 213 | Auth pages | Repeat your password | Input/select | (event) => setConfirm(event.target.value) | components/auth/reset-password-form.tsx:63 | Implemented – Unverified |
| 214 | Auth pages | Update password | Button |  | components/auth/reset-password-form.tsx:79 | Implemented – Unverified |
| 215 | Auth pages | Request another | Link | /forgot-password | components/auth/reset-password-form.tsx:86 | Working – Verified (destination loaded) |
| 216 | Home / activity | {event.title} | Link | event.href | components/dashboard/activity-feed.tsx:40 | Working – Verified (destination loaded) |
| 217 | Home / Ask Souly | Choose a dataset | Input/select | (event) => setDatasetId(event.target.value) | components/dashboard/ask-souly.tsx:101 | Implemented – Unverified |
| 218 | Home / Ask Souly | Go to datasets | Link | /datasets | components/dashboard/ask-souly.tsx:149 | Working – Verified (destination loaded) |
| 219 | Home / Ask Souly | Open AI Analyst | Link | /analyst | components/dashboard/ask-souly.tsx:84 | Working – Verified (destination loaded) |
| 220 | Home / recent | {entry.question} | Link | `/analysis/$entry.analysis_id` | components/dashboard/recent-analyses.tsx:57 | Working – Verified (destination loaded) |
| 221 | Home / recent | Go to datasets | Link | /datasets | components/dashboard/recent-datasets.tsx:24 | Working – Verified (destination loaded) |
| 222 | Home / recent | rows · cols · rows · | Link | `/datasets/$dataset.id` | components/dashboard/recent-datasets.tsx:40 | Working – Verified (destination loaded) |
| 223 | Dashboard studio / cards | Move item left | Button | () => onMove?.(item, -1, 0) | components/dashboards/dashboard-components.tsx:247 | Implemented – Unverified |
| 224 | Dashboard studio / cards | Move item right | Button | () => onMove?.(item, 1, 0) | components/dashboards/dashboard-components.tsx:256 | Implemented – Unverified |
| 225 | Dashboard studio / cards | Move item up | Button | () => onMove?.(item, 0, -1) | components/dashboards/dashboard-components.tsx:265 | Implemented – Unverified |
| 226 | Dashboard studio / cards | Move item down | Button | () => onMove?.(item, 0, 1) | components/dashboards/dashboard-components.tsx:274 | Implemented – Unverified |
| 227 | Dashboard studio / cards | Shrink item | Button | () => onResize?.(item, -1, 0) | components/dashboards/dashboard-components.tsx:282 | Implemented – Unverified |
| 228 | Dashboard studio / cards | Grow item | Button | () => onResize?.(item, 1, 0) | components/dashboards/dashboard-components.tsx:290 | Implemented – Unverified |
| 229 | Dashboard studio / cards | Edit widget | Button | () => onEdit?.(item) | components/dashboards/dashboard-components.tsx:298 | Implemented – Unverified |
| 230 | Dashboard studio / cards | Remove from board | Button | () => onRemove?.(item) | components/dashboards/dashboard-components.tsx:306 | Implemented – Unverified |
| 231 | Dashboard studio / cards | Open analysis | Link | `/analysis/$item.analysis_id` | components/dashboards/dashboard-components.tsx:316 | Working – Verified (destination loaded) |
| 232 | Dashboard studio / cards | Generate with AI | Button | onGenerate | components/dashboards/dashboard-components.tsx:414 | Implemented – Unverified |
| 233 | Dashboard studio / cards | Add widget | Button | onAddWidget | components/dashboards/dashboard-components.tsx:419 | Implemented – Unverified |
| 234 | Dashboard studio / cards | Use a template | Button | onTemplate | components/dashboards/dashboard-components.tsx:424 | Implemented – Unverified |
| 235 | Dashboard studio / cards | Explore Analyses | Link | / | components/dashboards/dashboard-components.tsx:430 | Working – Verified (destination loaded) |
| 236 | Dashboard studio / cards | Updated just now | Link | `/dashboard/$dashboard.id` | components/dashboards/dashboard-components.tsx:44 | Working – Verified (destination loaded) |
| 237 | Dashboard studio / cards | e.g. Revenue Overview | Input/select | (e) => setNewName(e.target.value) | components/dashboards/dashboard-components.tsx:515 | Implemented – Unverified |
| 238 | Dashboard studio / cards | items | Button | () => setSelected(b.id) | components/dashboards/dashboard-components.tsx:531 | Implemented – Unverified |
| 239 | Dashboard studio / cards | Create New Board | Button | () => setCreating(true) | components/dashboards/dashboard-components.tsx:549 | Implemented – Unverified |
| 240 | Dashboard studio / cards | Use an existing board | Button | () => setCreating(false) | components/dashboards/dashboard-components.tsx:557 | Implemented – Unverified |
| 241 | Dashboard studio / cards | Cancel | Button | onClose | components/dashboards/dashboard-components.tsx:571 | Implemented – Unverified |
| 242 | Dashboard studio / cards | Add | Button | () => void handleAdd() | components/dashboards/dashboard-components.tsx:574 | Implemented – Unverified |
| 243 | Dashboard studio | Apply changes | Button | onApply | components/dashboards/dashboard-studio.tsx:1018 | Implemented – Unverified |
| 244 | Dashboard studio | Discard | Button | onDiscard | components/dashboards/dashboard-studio.tsx:1021 | Implemented – Unverified |
| 245 | Dashboard studio | {quick prompt} | Button | () => onInput(prompt) | components/dashboards/dashboard-studio.tsx:1031 | Implemented – Unverified |
| 246 | Dashboard studio | Dashboard assistant prompt | Input/select | (event) => onInput(event.target.value) | components/dashboards/dashboard-studio.tsx:1042 | Implemented – Unverified |
| 247 | Dashboard studio | Send dashboard prompt | Button | onSend | components/dashboards/dashboard-studio.tsx:1056 | Implemented – Unverified |
| 248 | Dashboard studio | Cancel | Button | onClose | components/dashboards/dashboard-studio.tsx:1194 | Implemented – Unverified |
| 249 | Dashboard studio | Add to dashboard / Save widget | Button | submit | components/dashboards/dashboard-studio.tsx:1197 | Implemented – Unverified |
| 250 | Dashboard studio | widget-type | Input/select | (e) => setType(e.target.value as DashboardWidgetSpec["widget_type"]) | components/dashboards/dashboard-studio.tsx:1209 | Implemented – Unverified |
| 251 | Dashboard studio | e.g. Monthly revenue | Input/select | (e) => setTitle(e.target.value) | components/dashboards/dashboard-studio.tsx:1221 | Implemented – Unverified |
| 252 | Dashboard studio | Row count | Input/select | (e) =>  setMetric(e.target.value); if (e.target.value === "*") setAggregation("count");  | components/dashboards/dashboard-studio.tsx:1227 | Implemented – Unverified |
| 253 | Dashboard studio | widget-aggregation | Input/select | (e) => setAggregation(e.target.value as DashboardWidgetSpec["aggregation"]) | components/dashboards/dashboard-studio.tsx:1248 | Implemented – Unverified |
| 254 | Dashboard studio | widget-dimension | Input/select | (e) => setDimension(e.target.value) | components/dashboards/dashboard-studio.tsx:1266 | Implemented – Unverified |
| 255 | Dashboard studio | widget-time | Input/select | (e) => setTimeColumn(e.target.value) | components/dashboards/dashboard-studio.tsx:1282 | Implemented – Unverified |
| 256 | Dashboard studio | widget-granularity | Input/select | (e) => setGranularity(e.target.value as DashboardWidgetSpec["time_granularity"]) | components/dashboards/dashboard-studio.tsx:1294 | Implemented – Unverified |
| 257 | Dashboard studio | widget-limit | Input/select | (e) => setLimit(Number(e.target.value) ¦¦ 20) | components/dashboards/dashboard-studio.tsx:1312 | Implemented – Unverified |
| 258 | Dashboard studio | Highest first Lowest first | Input/select | (e) => setSort(e.target.value as "asc" ¦ "desc") | components/dashboards/dashboard-studio.tsx:1325 | Implemented – Unverified |
| 259 | Dashboard studio | Cancel | Button | onClose | components/dashboards/dashboard-studio.tsx:1421 | Implemented – Unverified |
| 260 | Dashboard studio | Apply filter | Button | save | components/dashboards/dashboard-studio.tsx:1424 | Implemented – Unverified |
| 261 | Dashboard studio | filter-column | Input/select | (e) => setColumn(e.target.value) | components/dashboards/dashboard-studio.tsx:1435 | Implemented – Unverified |
| 262 | Dashboard studio | equals does not equal greater than greater than or equal less than less than or equal is o | Input/select | (e) => setOperator(e.target.value as DashboardFilterOperator) | components/dashboards/dashboard-studio.tsx:1447 | Implemented – Unverified |
| 263 | Dashboard studio | operator === "between" ¦¦ operator === "in" ? "Comma-separated values" : "Value" | Input/select | (e) => setValue(e.target.value) | components/dashboards/dashboard-studio.tsx:1469 | Implemented – Unverified |
| 264 | Dashboard studio | Back to dashboards | Link | /dashboard | components/dashboards/dashboard-studio.tsx:537 | Working – Verified (destination loaded) |
| 265 | Dashboard studio | Back to dashboards | Link | /dashboard | components/dashboards/dashboard-studio.tsx:551 | Working – Verified (destination loaded) |
| 266 | Dashboard studio | Dashboards | Link | /dashboard | components/dashboards/dashboard-studio.tsx:562 | Working – Verified (destination loaded) |
| 267 | Dashboard studio | Dataset | Input/select | (event) => void switchDataset(event.target.value) | components/dashboards/dashboard-studio.tsx:580 | Implemented – Unverified |
| 268 | Dashboard studio | Refresh | Button | () => void refresh() | components/dashboards/dashboard-studio.tsx:597 | Implemented – Unverified |
| 269 | Dashboard studio | Export | Button | () => setExportOpen((v) => !v) | components/dashboards/dashboard-studio.tsx:602 | Implemented – Unverified |
| 270 | Dashboard studio | Download CSV | Button | () => void exportFile("csv") | components/dashboards/dashboard-studio.tsx:607 | Implemented – Unverified |
| 271 | Dashboard studio | Download Excel | Button | () => void exportFile("xlsx") | components/dashboards/dashboard-studio.tsx:614 | Implemented – Unverified |
| 272 | Dashboard studio | Settings | Button | () =>  setDeleteConfirm(false); setSettingsOpen(true);  | components/dashboards/dashboard-studio.tsx:624 | Implemented – Unverified |
| 273 | Dashboard studio | Templates | Button | () => void openTemplates() | components/dashboards/dashboard-studio.tsx:634 | Implemented – Unverified |
| 274 | Dashboard studio | Add widget | Button | () =>  setEditingItem(null); setWidgetEditorOpen(true);  | components/dashboards/dashboard-studio.tsx:637 | Implemented – Unverified |
| 275 | Dashboard studio | Edit / Done | Button | () => setEditMode((v) => !v) | components/dashboards/dashboard-studio.tsx:646 | Implemented – Unverified |
| 276 | Dashboard studio | aiOpen ? "Close AI assistant" : "Open AI assistant" | Button | () => setAiOpen((v) => !v) | components/dashboards/dashboard-studio.tsx:654 | Implemented – Unverified |
| 277 | Dashboard studio | Dismiss error | Button | () => setError(null) | components/dashboards/dashboard-studio.tsx:669 | Implemented – Unverified |
| 278 | Dashboard studio | `Remove filter $filterLabel(filter)` | Button | () =>  const next = (board.filters ?? []).filter((_, i) => i !== index); void setFilters(n | components/dashboards/dashboard-studio.tsx:695 | Implemented – Unverified |
| 279 | Dashboard studio | Add filter | Button | () => setFilterOpen(true) | components/dashboards/dashboard-studio.tsx:708 | Implemented – Unverified |
| 280 | Dashboard studio | Clear all | Button | () => void setFilters([]) | components/dashboards/dashboard-studio.tsx:712 | Implemented – Unverified |
| 281 | Dashboard studio | Cancel | Button | () => setSettingsOpen(false) | components/dashboards/dashboard-studio.tsx:793 | Implemented – Unverified |
| 282 | Dashboard studio | Save changes | Button | () => void saveSettings() | components/dashboards/dashboard-studio.tsx:796 | Implemented – Unverified |
| 283 | Dashboard studio | dashboard-name | Input/select | (e) => setMetaName(e.target.value) | components/dashboards/dashboard-studio.tsx:807 | Implemented – Unverified |
| 284 | Dashboard studio | dashboard-description | Input/select | (e) => setMetaDescription(e.target.value) | components/dashboards/dashboard-studio.tsx:813 | Implemented – Unverified |
| 285 | Dashboard studio | Delete dashboard | Button | () => void removeBoard() | components/dashboards/dashboard-studio.tsx:829 | Implemented – Unverified |
| 286 | Dashboard studio | Cancel | Button | () => setDeleteConfirm(false) | components/dashboards/dashboard-studio.tsx:832 | Implemented – Unverified |
| 287 | Dashboard studio | Delete dashboard | Button | () => setDeleteConfirm(true) | components/dashboards/dashboard-studio.tsx:837 | Implemented – Unverified |
| 288 | Dashboard studio | Use template | Button | () => void applyTemplate(template) | components/dashboards/dashboard-studio.tsx:899 | Implemented – Unverified |
| 289 | Dashboard studio | Close AI assistant | Button | onClose | components/dashboards/dashboard-studio.tsx:965 | Implemented – Unverified |
| 290 | Dataset detail | Select | Input/select | (event) => setMetric(event.target.value) | components/datasets/anomaly-panel.tsx:115 | Implemented – Unverified |
| 291 | Dataset detail | Select | Input/select | (event) => setTimeColumn(event.target.value) | components/datasets/anomaly-panel.tsx:129 | Implemented – Unverified |
| 292 | Dataset detail | Day Week Month | Input/select | (event) => setGranularity(event.target.value as AnomalyGranularity)  | components/datasets/anomaly-panel.tsx:143 | Implemented – Unverified |
| 293 | Dataset detail | Robust z-score IQR bounds | Input/select | (event) => setMethod(event.target.value as AnomalyMethod) | components/datasets/anomaly-panel.tsx:157 | Implemented – Unverified |
| 294 | Dataset detail | Detect anomalies | Button |  | components/datasets/anomaly-panel.tsx:167 | Implemented – Unverified |
| 295 | Dataset detail | Upload dataset file | Input/select | (e) =>  const file = e.target.files?.[0]; e.target.value = ""; // allow re-selecting the s | components/datasets/dataset-components.tsx:326 | Implemented – Unverified |
| 296 | Dataset detail | Upload dataset | Button | () => inputRef.current?.click() | components/datasets/dataset-components.tsx:338 | Implemented – Unverified |
| 297 | Dataset detail | Rows rows Columns columns Uploaded | Link | `/datasets/$dataset.id` | components/datasets/dataset-components.tsx:78 | Working – Verified (destination loaded) |
| 298 | Analysis detail | View SQL | Button | () => setSqlOpen(true) | components/evidence/evidence-panel.tsx:107 | Implemented – Unverified |
| 299 | Analysis detail | Close SQL viewer | Button | onClose | components/evidence/evidence-panel.tsx:67 | Implemented – Unverified |
| 300 | Global quick find | Quick find ⌘K | Button | () => setOpen(true) | components/layout/command-menu.tsx:120 | Implemented – Unverified |
| 301 | Global quick find | Open quick find | Button | () => setOpen(true) | components/layout/command-menu.tsx:132 | Implemented – Unverified |
| 302 | Global quick find | Home | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 303 | Global quick find | AI Analyst | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 304 | Global quick find | Datasets | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 305 | Global quick find | Reports | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 306 | Global quick find | Dashboards | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 307 | Global quick find | Data models | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 308 | Global quick find | Conversations | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 309 | Global quick find | Settings | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 310 | Global quick find | Help | Menu action | navigate | components/layout/command-menu.tsx:20 | Working – Verified (destination loaded) |
| 311 | Global sidebar | S | Link | onNavigate | components/layout/sidebar.tsx:110 | Working – Verified (destination loaded) |
| 312 | Global sidebar | New analysis | Link | onNavigate | components/layout/sidebar.tsx:133 | Working – Verified (destination loaded) |
| 313 | Global sidebar | {item.label} | Link | onNavigate | components/layout/sidebar.tsx:161 | Working – Verified (destination loaded) |
| 314 | Global sidebar | {analysis.question} | Link | onNavigate | components/layout/sidebar.tsx:189 | Working – Verified (destination loaded) |
| 315 | Global sidebar | collapsed ? "Expand sidebar" : "Collapse sidebar" | Button | onToggle | components/layout/sidebar.tsx:209 | Implemented – Unverified |
| 316 | Global sidebar | Close navigation | Button | onClose | components/layout/sidebar.tsx:303 | Implemented – Unverified |
| 317 | Global top bar | Open navigation | Button | onMenuClick | components/layout/top-bar.tsx:14 | Implemented – Unverified |
| 318 | Global top bar | S Souly | Link | / | components/layout/top-bar.tsx:24 | Working – Verified (destination loaded) |
| 319 | Global account menu | Switch workspace | Input/select | (event) =>  setWorkspaceId(event.target.value); setOpen(false); router.refresh(); window.l | components/layout/user-menu.tsx:128 | Implemented – Unverified |
| 320 | Global account menu | Account settings | Link | () => setOpen(false) | components/layout/user-menu.tsx:149 | Working – Verified (destination loaded) |
| 321 | Global account menu | Menu action at source line | Menu action | handleLogout | components/layout/user-menu.tsx:158 | Implemented – Unverified |
| 322 | Global account menu | Sign in | Link | /login | components/layout/user-menu.tsx:82 | Working – Verified (destination loaded) |
| 323 | Global account menu | {workspace name or initials} | Button | () => setOpen((value) => !value) | components/layout/user-menu.tsx:97 | Implemented – Unverified |
| 324 | Data model detail | − | Button | () => setZoom((z) => Math.max(0.4, z - 0.15)) | components/models/model-graph.tsx:113 | Implemented – Unverified |
| 325 | Data model detail | + | Button | () => setZoom((z) => Math.min(2, z + 0.15)) | components/models/model-graph.tsx:121 | Implemented – Unverified |
| 326 | Data model detail | Fit | Button | fit | components/models/model-graph.tsx:129 | Implemented – Unverified |
| 327 | Data model detail | Why? / Hide details | Button | () => setWhyOpen((v) => !v) | components/models/model-suggestions.tsx:115 | Implemented – Unverified |
| 328 | Data model detail | Edit | Button | () =>  setDraft(editValue ?? ""); setEditing((v) => !v);  | components/models/model-suggestions.tsx:128 | Implemented – Unverified |
| 329 | Data model detail | Accept | Button | onAccept | components/models/model-suggestions.tsx:141 | Implemented – Unverified |
| 330 | Data model detail | Reject | Button | onReject | components/models/model-suggestions.tsx:145 | Implemented – Unverified |
| 331 | Data model detail | Edited definition | Input/select | (e) => setDraft(e.target.value) | components/models/model-suggestions.tsx:152 | Implemented – Unverified |
| 332 | Data model detail | Save | Button | () =>  onEdit(draft); setEditing(false);  | components/models/model-suggestions.tsx:158 | Implemented – Unverified |
| 333 | Data model detail | Apply model | Button | () =>  setConfirmOpen(false); onApply();  | components/models/model-suggestions.tsx:461 | Implemented – Unverified |
| 334 | Data model detail | Cancel | Button | () => setConfirmOpen(false) | components/models/model-suggestions.tsx:472 | Implemented – Unverified |
| 335 | Data model detail | Apply model | Button | () => setConfirmOpen(true) | components/models/model-suggestions.tsx:478 | Implemented – Unverified |
| 336 | Report builder / AI assistant | Close assistant | Button | onClose | components/reports/ai-assistant.tsx:144 | Implemented – Unverified |
| 337 | Report builder / AI assistant | {a.label} | Button | () =>  if (a.key === "executive-summary") void run(a.key, () => api.aiExecutiveSummary(rep | components/reports/ai-assistant.tsx:167 | Implemented – Unverified |
| 338 | Report builder / AI assistant | {audience} | Button | () => setAudience(aud) | components/reports/ai-assistant.tsx:198 | Implemented – Unverified |
| 339 | Report builder / AI assistant | Rewrite report text ( ) | Button | () => void run("rewrite", () => api.aiRewriteReport(report.id, audience)) | components/reports/ai-assistant.tsx:211 | Implemented – Unverified |
| 340 | Report builder / AI assistant | e.g. "Make this report suitable for a management meeting" | Input/select | (e) => setRequest(e.target.value) | components/reports/ai-assistant.tsx:237 | Implemented – Unverified |
| 341 | Report builder / AI assistant | Send request | Button |  | components/reports/ai-assistant.tsx:244 | Implemented – Unverified |
| 342 | Report builder / AI assistant | Based on verified | Button | () => setSourcesOpen((v) => !v) | components/reports/ai-assistant.tsx:279 | Implemented – Unverified |
| 343 | Report builder / AI assistant | Apply | Button | () => onApply(entry) | components/reports/ai-assistant.tsx:352 | Implemented – Unverified |
| 344 | Report builder / AI assistant | Dismiss | Button | () => onDismiss(entry) | components/reports/ai-assistant.tsx:356 | Implemented – Unverified |
| 345 | Report builder / AI assistant | Refresh Report | Button | onOpenRefresh | components/reports/ai-assistant.tsx:393 | Implemented – Unverified |
| 346 | Report builder / AI assistant | Open the dataset to run this analysis | Link | `/datasets/$report.dataset_id` | components/reports/ai-assistant.tsx:475 | Working – Verified (destination loaded) |
| 347 | Report builder / AddToReport | Remove executive summary | Button | () => onRemove?.(block) | components/reports/report-components.tsx:104 | Implemented – Unverified |
| 348 | Report builder / AddToReport | Remove conclusion | Button | () => onRemove?.(block) | components/reports/report-components.tsx:144 | Implemented – Unverified |
| 349 | Report builder / AddToReport | e.g. Quarterly Business Review | Input/select | (e) => setNewName(e.target.value) | components/reports/report-components.tsx:358 | Implemented – Unverified |
| 350 | Report builder / AddToReport | blocks | Button | () => setSelected(r.id) | components/reports/report-components.tsx:374 | Implemented – Unverified |
| 351 | Report builder / AddToReport | Create New Report | Button | () => setCreating(true) | components/reports/report-components.tsx:392 | Implemented – Unverified |
| 352 | Report builder / AddToReport | Use an existing report | Button | () => setCreating(false) | components/reports/report-components.tsx:404 | Implemented – Unverified |
| 353 | Report builder / AddToReport | Cancel | Button | onClose | components/reports/report-components.tsx:419 | Implemented – Unverified |
| 354 | Report builder / AddToReport | Add | Button | () => void handleAdd() | components/reports/report-components.tsx:422 | Implemented – Unverified |
| 355 | Report builder / AddToReport | Add | Button | () => void handleAdd(a) | components/reports/report-components.tsx:499 | Implemented – Unverified |
| 356 | Report builder / AddToReport | Done | Button | onClose | components/reports/report-components.tsx:523 | Implemented – Unverified |
| 357 | Report builder / AddToReport | {item.label} | Button | () => onPick(item.type) | components/reports/report-components.tsx:558 | Implemented – Unverified |
| 358 | Report builder / AddToReport | sections · blocks | Link | `/reports/$report.id` | components/reports/report-components.tsx:593 | Working – Verified (destination loaded) |
| 359 | Report builder / AddToReport | Remove divider | Button | () => onRemove?.(block) | components/reports/report-components.tsx:650 | Implemented – Unverified |
| 360 | Report builder / AddToReport | Remove title block | Button | () => onRemove?.(block) | components/reports/report-components.tsx:680 | Implemented – Unverified |
| 361 | Report builder / AddToReport | Remove text block | Button | () => onRemove?.(block) | components/reports/report-components.tsx:708 | Implemented – Unverified |
| 362 | Report builder / distribution | Export PDF | Menu action | runExport | components/reports/report-distribution.tsx:145 | Working – Verified (export run) |
| 363 | Report builder / distribution | Export PowerPoint | Menu action | runExport | components/reports/report-distribution.tsx:152 | Working – Verified (export run) |
| 364 | Report builder / distribution | Copy Link / Copied | Button | () => void copyLink() | components/reports/report-distribution.tsx:238 | Implemented – Unverified |
| 365 | Report builder / distribution | Disable Link | Button | () => void disableLink() | components/reports/report-distribution.tsx:242 | Implemented – Unverified |
| 366 | Report builder / distribution | Create Link | Button | () => void createLink() | components/reports/report-distribution.tsx:252 | Implemented – Unverified |
| 367 | Report builder / distribution | Done | Button | onClose | components/reports/report-distribution.tsx:264 | Implemented – Unverified |
| 368 | Report builder / distribution | Close / Cancel | Button | onClose | components/reports/report-distribution.tsx:347 | Implemented – Unverified |
| 369 | Report builder / distribution | Refresh | Button | () => void runRefresh() | components/reports/report-distribution.tsx:351 | Implemented – Unverified |
| 370 | Report builder / distribution | Disable / Enable | Button | () => void toggleSchedule(s) | components/reports/report-distribution.tsx:457 | Implemented – Unverified |
| 371 | Report builder / distribution | Delete schedule | Button | () => void removeSchedule(s) | components/reports/report-distribution.tsx:460 | Implemented – Unverified |
| 372 | Report builder / distribution | Daily Weekly Monthly (1st–28th) | Input/select | (e) => setFrequency(e.target.value as ReportScheduleInput["frequency"]) | components/reports/report-distribution.tsx:478 | Implemented – Unverified |
| 373 | Report builder / distribution | select | Input/select | (e) => setDayOfWeek(Number(e.target.value)) | components/reports/report-distribution.tsx:491 | Implemented – Unverified |
| 374 | Report builder / distribution | time | Input/select | (e) => setTimeOfDay(e.target.value) | components/reports/report-distribution.tsx:506 | Implemented – Unverified |
| 375 | Report builder / distribution | you@company.com | Input/select | (e) => setEmail(e.target.value) | components/reports/report-distribution.tsx:516 | Implemented – Unverified |
| 376 | Report builder / distribution | checkbox | Input/select | (e) => setAttachPdf(e.target.checked) | components/reports/report-distribution.tsx:525 | Implemented – Unverified |
| 377 | Report builder / distribution | Done | Button | onClose | components/reports/report-distribution.tsx:535 | Implemented – Unverified |
| 378 | Report builder / distribution | Save Schedule | Button | () => void saveSchedule() | components/reports/report-distribution.tsx:538 | Implemented – Unverified |
| 379 | Report builder / distribution | {label} | Button | () => setOpen((v) => !v) | components/reports/report-distribution.tsx:60 | Implemented – Unverified |
| 380 | Global theme | label | Button | () => setPreference(value) | components/theme/theme-toggle.tsx:35 | Implemented – Unverified |
| 381 | Global quick find | Search commands | Input/select | setQuery | components/ui/command-bar.tsx:72 | Implemented – Unverified |
| 382 | Shared dialogs | Close dialog | Icon button | onClose | components/ui/overlays.tsx:115 | Implemented – Unverified |
| 383 | Shared panels | Close panel | Icon button | onClose | components/ui/overlays.tsx:174 | Implemented – Unverified |

---

## Appendix B — Counting methodology and limitations

### B.1 Method

1. Enumerated all `page.tsx` files under `frontend/src/app`, plus route handlers and the not-found boundary.
2. Parsed non-test TSX under `frontend/src/app` and `frontend/src/components` for `button`, `Button`, `a`, `Link`, `input`, `select`, `textarea`, `summary`, menu items and tab controls.
3. Recorded the surface, control label/accessible name, element type, inline handler/effect, source path and line.
4. Counted each JSX control instance once. A link nested inside a clickable card or a button nested inside a link is counted once, at the outermost interactive element, to avoid double-counting the same click.
5. Counted dynamic list templates once (for example, one “Delete report” template even when N rows render).
6. Counted menu items separately from their trigger, because they are separate clickable actions.
7. Counted icon buttons as buttons; the two explicit overlay close controls are reported as an icon-button subtype but **not added again** to the 383.
8. Counted tabs at their runtime instances: 7 dataset-detail tabs. Tab-like segmented controls are counted as toggles, not tabs.
9. Added the command-palette search input and the two shared overlay close icon buttons after the AST pass so they were not omitted.
10. Status assignment: a link was “Working – Verified” only when its destination loaded; a menu action was verified only when its destination loaded; exports were verified only when the job completed; all other wired controls were “Implemented – Unverified” unless exercised.

### B.2 Required final statistics

| Statistic | Count |
|---|---:|
| Pages/routes inspected | 24 |
| Total interactive elements discovered | 383 |
| Total buttons | 214 |
| Total links | 66 |
| Total icon buttons | 2 explicit (subset of the 214; other icon-only buttons are counted once as buttons and are not added again) |
| Total dropdown/menu actions | 15 |
| Total tabs | 7 |
| Total other controls | 81 (77 inputs/selects/textareas/checkboxes + 2 toggles + 2 disclosures) |
| Working – Verified | 77 |
| Implemented – Unverified | 304 |
| Partially Working | 1 |
| Broken | 0 |
| Placeholder | 0 |
| Disabled | 1 |
| Missing (control-level) | 0 |

`214 + 66 + 15 + 7 + 81 = 383`. The 2 explicit icon buttons are already inside the 214; `81` other controls plus `7` tabs are reported separately. Icon buttons are therefore **not** double-counted.

Status reconciliation:

| Status | Count | Composition |
|---|---:|---|
| Working – Verified | 77 | 66 links + 9 quick-find actions + 2 report exports |
| Implemented – Unverified | 304 | All other wired controls |
| Partially Working | 1 | Create report |
| Disabled | 1 | Settings email |
| Broken | 0 | — |
| Placeholder | 0 | — |
| Missing | 0 | — |
| **Total** | **383** | |

`77 + 304 + 1 + 1 = 383`.

### B.3 What the count does not include

- Runtime rows rendered by data (each report row, dataset row, analysis row, etc.). The row action templates are counted once.
- Backend OpenAPI operations (128) or API endpoints; these are not UI controls.
- Documentation links, README badges or test-runner controls.
- Native browser controls (file-picker chrome, scrollbars).
- The 12 missing workflows in §11; they are absent, not indexed controls.
- Purely decorative icons with no click handler.

### B.4 Limitations

- This is a **static source inventory**, not a runtime DOM count. Conditional controls are counted even when not currently rendered (for example, empty-state vs list-state CTAs).
- Component instances reused across pages are counted per rendered surface where they produce a distinct control (for example, shared dialog buttons in different modules), but a component’s internal button is counted once per source instance unless the same component is rendered with different actions and labelled separately.
- Some icon-only controls rely on an `aria-label`, title or parent label for their accessible name; a few may have no programmatic name. A screen-reader audit is still required.
- The 77 verified entries are destination/export checks, not full behavioral verification. A link loading does not prove the destination’s data or permissions.
- No live auth, AI, SMTP, share or deployment path was exercised. Those interactions are unverified regardless of handler quality.
- The existing historical QA screenshots/run script were not re-run as a portable suite.

---

## Appendix C — What Souly has achieved and what remains

### Achieved

- A coherent, broad analytics product rather than a prototype: ingestion, verified analysis, conversations, dashboards, models, investigations, reports, exports, sharing and schedules.
- A defensible AI trust boundary with AST SQL validation, read-only execution and evidence-grounded insights.
- A 26-table schema with 17 migrations and no local drift.
- 717 collected backend tests, 176 passing frontend tests, and focused report/dashboard suites passing.
- A dashboard builder with typed widget specs, deterministic SQL compilation, filters, templates, exports and suggestion-first AI.
- A complete interaction surface with no confirmed dead links and only one partially working control.

### Remains before launch

1. Live Supabase auth and two-account isolation.
2. A controlled public/staging deployment with TLS, managed DB, backups and monitoring.
3. The report-creation success-state fix and confirmation for report deletion.
4. Full backend suite and a committed/tagged release candidate.
5. Live AI quality/rate-limit verification and honest correctness claims.
6. Email/share/schedule verification or explicit feature gating.
7. Decisions on report Excel, workspace invitations and dashboard sharing.
8. An accessibility pass for icon-only controls and keyboard workflows.

**Bottom line:** Souly is a substantial, demonstrable product with a real verification architecture. It is not yet a production service. The shortest path to a credible launch demo is the report-modal fix plus a signed-in staging deployment; the shortest path to production is closing the auth/isolation, provenance and operational gaps.
