# Guest Access and Conversation History

**Status:** Approved product requirement — **not implemented**.
**Date:** 2026-11-24
**Owners:** Product (decisions), Engineering (feasibility), Security (review)
**Scope of this document:** requirement and acceptance criteria only. It does not
authorize or describe any code change. Where the requirement differs from the
current build, the discrepancy is documented in
[§12](#12-current-implementation-baseline-and-known-discrepancies) rather than
silently assumed.

Throughout, **[Existing]** means the behaviour is present in the repository today
(possibly not live-verified), **[New]** means this requirement introduces it, and
**[Change]** means existing behaviour must change to satisfy this requirement.

---

## 0. Terminology (reuses the project's existing vocabulary)

| Term | Meaning in this document |
|---|---|
| **Workspace** | The tenancy boundary used by the current product (`workspaces`, `workspace_members`, roles owner/admin/editor/viewer). Every dataset belongs to exactly one workspace. |
| **Dataset** | An uploaded CSV/XLSX materialized into a PostgreSQL table (`datasets`), owned by a workspace. |
| **Conversation** | A thread of follow-up questions scoped to one dataset (`conversations`, `conversation_messages`). |
| **Turn / message** | One `user`/`assistant`/`system` entry inside a conversation. |
| **Analysis** | One verified pipeline run (plan → SQL → validation → execution) that a turn may point at via `analysis_id`. |
| **Guest session** | **[New]** A server-issued, unguessable session identity that owns guest datasets and conversations and expires with the browser session. Not a user, not a workspace member. |
| **Guest principal** | **[New]** The authorization subject used for a guest request, derived only from the verified guest-session cookie. Never from a request body, header or client-supplied id. |
| **Transfer (claim)** | **[New]** The consented, idempotent move of guest-owned conversations and their datasets into the authenticated user's workspace. |

"Registered user", "signed-in user" and "authenticated user" are used
interchangeably, matching existing docs (`docs/security/SECURITY.md`,
`docs/product/PRD/Souly_PRD_v1_2026-11.md` F-11).

---

## 1. Objective

Let a first-time visitor get real analytical value from Souly **without creating
an account**, while making an account the thing that turns that work into
permanent, cross-session history.

Concretely:

1. Remove sign-in as a precondition for the core loop: upload a dataset → ask a
   question → read a verified answer.
2. Keep guest work coherent across refreshes and navigation **within one browser
   session**, without pretending it is permanent.
3. Make persistence, portability and multi-session history the clear, honest
   benefit of registering.
4. Never lose a guest's work at the moment they decide to sign up: offer a
   consented transfer of their guest conversations and datasets.
5. Preserve the existing security posture: guest data must be at least as
   isolated from other guests as authenticated data is from other workspaces.

Non-objective: guest mode is **not** an anonymous public data API, and it does
not weaken the production authentication guarantee for registered data.

---

## 2. Product behaviour

### 2.1 Guest journey (first visit, no account)

1. Visitor lands on `/` and sees the analyst workspace immediately — no redirect
   to `/login`.
2. They upload a CSV/XLSX through the existing **Upload dataset** flow. Ingestion,
   profiling and schema review behave exactly as they do for a signed-in user.
3. They ask a question and receive the normal verified response: plan, SQL,
   validation status, result, summary, evidence and insights.
4. They start a second and third conversation from the same or another dataset.
5. They refresh, navigate to `/datasets`, `/conversations`, `/analysis/{id}` and
   back — all guest work is still there.
6. A persistent but unobtrusive **“Sign in” / “Create account”** action is
   available at all times. It is never a blocking modal and never interrupts an
   analysis.
7. They close the browser session. Guest history is now **inaccessible**; the
   next visit starts with no conversations and no datasets.

### 2.2 Registered journey

1. A visitor registers or logs in from the optional action at any point.
2. If they had guest work, Souly offers (does not perform) a transfer — see §5.
3. From then on every conversation is saved to the account automatically, and is
   available from any device/session after login.
4. They can create, open, rename, delete and continue conversations, exactly as
   the current `/conversations` UI does for signed-in users.

### 2.3 What the user is told

Guest state must be stated in plain language, in the UI, at the point it matters:

- Near the account action: *“You're browsing as a guest. Your conversations are
  saved for this browser session only.”*
- On the transfer offer: what will move, what will not, and that it is optional.
- On session end: nothing to “dismiss”; the data is simply gone on return.

No copy may imply guest history is permanent, backed up, or shared across
devices.

---

## 3. Guest Mode requirements

**G-1 [New]** The application shell, dataset pages, conversation pages and
analysis pages are reachable without authentication.

**G-2 [New]** A guest can upload datasets (CSV/XLSX, existing validation and
limits unchanged) and run AI analysis, subject to the same verified pipeline and
the same per-request API key requirement between the Next.js proxy and FastAPI.

**G-3 [New]** A guest can create multiple conversations, each scoped to one
dataset, and continue each with follow-up turns.

**G-4 [New]** Guest conversation history and dataset access survive page
refresh, client-side navigation and same-tab history navigation for the life of
the browser session.

**G-5 [New]** Guest identity is established server-side on first use and carried
in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie. The cookie value is a
high-entropy opaque token; it contains no user id, email or dataset id. The
browser never sends a guest id in a body or query parameter that the server
trusts.

**G-6 [New]** Guest data is isolated by guest session: a request presenting
session A's cookie can never read, list, continue, export or delete session B's
datasets, conversations or analyses. Foreign ids return **404** (not 403), so
ids cannot be probed — the same rule already used for foreign workspace
resources.

**G-7 [New]** When the browser session ends, guest history becomes inaccessible:
revoking/losing the cookie must be sufficient to lose access, and no endpoint may
accept an expired or unknown guest session.

**G-8 [New]** Guests can delete their own guest conversations and datasets; the
existing delete semantics (dataset deletion cascades to its table, columns,
profile, analyses and conversations) apply unchanged.

**G-9 [New]** Guest screens show an optional, always-available sign-in/sign-up
action. Choosing it must not discard guest work before the transfer decision in
§5 is resolved.

**G-10 [New]** Registered-only surfaces must degrade honestly for guests rather
than fail with raw errors: workspace members/invitations, report distribution
(sharing, schedules, email delivery) and any account settings page.

**G-11 [New]** Guest traffic is rate-limited more conservatively than
authenticated traffic (anonymous upload and analysis attempts are the abuse
surface), using the existing in-process limiter configuration pattern.

**G-12 [Change]** Guest mode must **not** be implemented by setting
`AUTH_REQUIRED=false` in a deployed environment: that flag also disables
workspace authorization (`authorization.py::_workspace_matches` returns `True`
and `require_workspace_access` returns early), which would expose every
workspace's data. Guest access requires a distinct principal type, not a
disabled authorization layer.

---

## 4. Registered User requirements

**R-1 [Existing]** Users can register, log in, recover a password and complete the
Supabase callback flow (`/login`, `/register`, `/forgot-password`,
`/reset-password`, `/auth/callback`). *Live identity remains unverified in this
environment; see `docs/security/SECURITY.md`.*

**R-2 [Existing]** A signed-in user's conversations are persisted to PostgreSQL
and scoped to their workspace through the dataset they belong to.

**R-3 [Existing]** A signed-in user can create, list, open, rename, delete and
continue conversations (`POST/GET/PATCH/DELETE /conversations…`,
`POST /conversations/{id}/messages`).

**R-4 [New]** Every conversation created while authenticated is automatically
attached to the account — no “save” action, no per-conversation opt-in.

**R-5 [Existing]** History persists across browser restarts, logout and
subsequent login, because it lives in the database and is authorized by the
verified user + workspace.

**R-6 [Existing]** Datasets and conversations are associated with the
authenticated user's workspace (`datasets.workspace_id`,
`datasets.created_by_user_id`), and the user identity is resolved from the
verified token subject, never from client input.

**R-7 [New]** The account view must make history ownership explicit: a header or
empty-state line confirming *“Conversations are saved to your account.”*

**R-8 [New]** On logout, no guest session is silently created and no previous
guest cookie is resurrected; the signed-out state is either the optional-login
guest state (§3) or a signed-out landing state, and returning to guest mode
starts a **fresh** guest session.

---

## 5. Guest-to-Account migration

**M-1 [New]** When a guest successfully signs up or logs in while holding guest
data, Souly presents a single optional offer: transfer guest conversations and
their associated datasets to the account.

**M-2 [New]** Nothing is transferred without explicit consent. Declining (or
dismissing) leaves the account untouched and the guest session intact until it
expires. No silent background transfer, no “already moved it for you” copy.

**M-3 [New]** The offer enumerates what will move: N conversations, M datasets,
and any analyses referenced by transferred messages.

**M-4 [New]** Transfer is authorized only after verifying **guest-session
ownership**: the request must present the same valid guest-session cookie that
created the data, and the destination must be the just-authenticated user's
workspace. A guest id supplied in a body must never be trusted.

**M-5 [New]** Transfer preserves semantics:
- conversation titles, message order, roles, content and timestamps;
- each message's `analysis_id` pointer where the analysis exists;
- each conversation's dataset association (conversation → dataset stays the same
  dataset row, now owned by the destination workspace);
- dataset name, original filename, schema snapshots, columns, profile, row count
  and physical table.

**M-6 [New]** Transfer must be atomic per requested batch: either the batch is
committed (datasets re-owned, conversations re-owned, visible in the account) or
nothing changes.

**M-7 [New]** Transfer must be idempotent. Retrying the same request (network
retry, double-click, refresh during the operation) must not create duplicate
datasets, conversations or messages. Duplicate prevention is keyed on
`(guest_session, destination_workspace)` plus an idempotency token, not on
dataset names.

**M-8 [New]** Name collisions with existing account datasets are resolved without
data loss or overwrite: the transferred dataset keeps its own table and receives
a disambiguated display name (e.g. `Orders (guest)`), or the user is asked which
to keep. Never merge two datasets' rows implicitly.

**M-9 [New]** After a successful transfer the guest session's copy of the moved
items is no longer readable from the guest session (no shadow duplicate), and
the guest cookie may be cleared.

**M-10 [New]** If the destination account already contains a conversation that
is an exact copy of a guest conversation (same transfer previously completed),
the offer must show it as already transferred and offer nothing duplicate.

**M-11 [New]** Guests who never sign in retain nothing after session end; there
is no email-based recovery of guest work and no support path that can reconstruct
it.

---

## 6. Data ownership and security

**S-1 [New]** A guest principal is a first-class, session-scoped owner. Guest
datasets and conversations carry an explicit owner reference (guest session) —
they must not be stored with a null owner that other code paths treat as
“belongs to everyone”.

**S-2 [Change]** Resource authorization must extend the existing deny-by-default
model (`authorization.py`) with a guest branch: verify cookie → resolve guest
principal → authorize the concrete resource → return 404 for anything not owned
by that principal. No endpoint may authorize a guest by id alone.

**S-3 [New]** The SQL execution boundary is unchanged for guests: dataset table
names still resolve server-side from a verified dataset row; the AST validator,
read-only transaction, statement timeout and row/byte caps apply identically.

**S-4 [New]** Guest sessions must not be able to reach registered-user data:
presenting a guest cookie and a registered dataset id returns 404; presenting a
registered token and a guest dataset id returns 404.

**S-5 [New]** Session lifetime is enforced server-side (expiry), not only by
cookie deletion. An expired guest session can neither read nor write; the
response is a controlled error envelope (`GUEST_SESSION_EXPIRED`), not a 500.

**S-6 [New]** Guest data is purged after expiry (datasets, physical tables,
columns, profiles, analyses, conversations, messages), on a bounded schedule.
Purge failures are logged and retried; a failed purge must not silently orphan
physical `souly_dataset_*` tables.

**S-7 [New]** The guest cookie is `HttpOnly`; it is never read by client
JavaScript, never placed in URLs, logs, analytics or error payloads. Server logs
record a hashed/truncated session reference only.

**S-8 [Existing]** Secrets remain server-side: the browser never receives the
backend API key, database credentials or the Supabase service key; the Next.js
proxy continues to inject the API key and a session-derived token.

**S-9 [New]** Anonymous access raises the value of abuse controls: per-session
upload/analysis quotas in addition to per-IP limits, and the existing size caps
(`MAX_UPLOAD_SIZE_MB`, `MAX_REQUEST_BYTES`) are never relaxed for guests.

**S-10 [New]** A guest cannot enumerate other sessions' resources through list
endpoints: `GET /datasets` and `GET /conversations` return only rows owned by the
presented guest session.

**S-11 [Existing]** Foreign resource ids return 404 rather than confirming
existence; error envelopes stay sanitized (`{error: {code, message}}`).

---

## 7. Conversation History UI

### 7.1 Surfaces

| Surface | Guest | Registered |
|---|---|---|
| `/conversations` list | Lists this session's conversations; banner: “Saved for this browser session only.” | Lists account conversations; banner: “Saved to your account.” |
| Conversation detail | Full history, follow-up box, rename, delete, “new conversation”. | Same, plus cross-session availability. |
| Home / analyst workspace | Ask box available immediately; optional `Sign in` / `Create account`. | Account menu with workspace switcher and sign out. |
| `/datasets` | Upload available; guest-owned datasets listed; same isolation copy. | Workspace datasets. |
| Header | Compact guest badge + single optional CTA. | Avatar/account menu. |

### 7.2 Behaviour

**U-1 [New]** History is visible after refresh and after navigating away and
back, with no “restore” step.

**U-2 [New]** The guest banner is persistent (not a one-time toast) and is the
only place the word “session” needs to appear.

**U-3 [New]** Empty states differ: guest → “Start a conversation — it lasts for
this browser session.”; registered → “Your conversations are saved to your
account.”

**U-4 [New]** The sign-in CTA is reachable from every guest surface without
losing the current view (return to the same path after authentication, using the
existing `?next=` mechanism in `frontend/src/middleware.ts`).

**U-5 [New]** The transfer offer appears **after** authentication completes, as a
single dialog listing counts; actions are `Transfer to my account` and
`Not now`. `Not now` is a first-class action, not a close-only affordance.

**U-6 [Change]** While a guest session is active, destructive actions keep the
existing confirmations; “delete conversation” and “delete dataset” remain
available.

**U-7 [New]** When a session has expired, the UI explains it once
(“This session ended. Your guest conversations are no longer available.”) and
then behaves like a fresh guest — no repeated error toasts, no infinite retry.

**U-8 [New]** No UI may show a guest conversation as “shared”, “synced” or
“backed up”.

---

## 8. Acceptance criteria

All criteria are externally observable (HTTP response, cookie behaviour, DOM
text, database row counts). “Session end” is simulated by clearing the guest
cookie **and** letting the server-side session expire.

### Guest access

- **AC-01** Given no auth cookies, when I `GET /` then `GET /datasets` then
  `GET /conversations`, then each returns **200** and no response is a redirect
  to `/login`. *(Today: `GET /` is 307 → `/login`.)*
- **AC-02** Given a fresh guest session, when I upload a valid 120-row CSV, then
  the upload returns **201**, the dataset reaches `ready`, and the physical table
  exists.
- **AC-03** Given a ready guest dataset, when I ask a supported question, then the
  response is **201** with `status: "completed"`, non-null `sql`, `result` and
  `evidence.executed: true`.
- **AC-04** Given a guest session, when I create 3 conversations and continue one
  with a follow-up, then all 3 are listed and the follow-up produces a new
  analysis without altering the earlier one.
- **AC-05** Given a guest conversation, when I refresh the page and navigate to
  `/datasets` and back, then the full message history is still rendered and no
  data is refetched from another session.
- **AC-06** Given a guest session cookie, when I inspect it in the browser, then
  `HttpOnly` is true, `Secure` is true in HTTPS deployments, `SameSite` is `Lax`,
  and the value is ≥128 bits of entropy with no readable identity fields.

### Guest isolation

- **AC-07** Given guest sessions A and B, when B requests A's conversation,
  dataset, analysis or export by id, then the response is **404** in all four
  cases and no data is returned.
- **AC-08** Given guest sessions A and B, when B calls `GET /conversations` and
  `GET /datasets`, then only B's rows are returned (counts match B's own
  creations).
- **AC-09** Given a guest session cookie, when the cookie is cleared and the
  server-side session is expired, then every guest endpoint returns a controlled
  `GUEST_SESSION_EXPIRED` error and the UI shows the single expiry notice.
- **AC-10** Given an expired guest session, when I retry a write (upload, message)
  repeatedly, then no new dataset, conversation or message rows are created.

### Registered user history

- **AC-11** Given a signed-in user, when they create conversations and then log
  out and log in again in a new browser session, then all conversations,
  messages and analysis links are present and openable.
- **AC-12** Given a signed-in user, when they rename and then delete a
  conversation, then the new title is returned by `GET /conversations/{id}` and
  the deleted conversation returns 404 afterwards.
- **AC-13** Given a signed-in user, when they create a conversation, then its
  dataset and conversations are associated with that user's workspace
  (`workspace_id` set; `created_by_user_id` set).
- **AC-14** Given two registered accounts, when account B requests account A's
  conversation id, then the response is **404**.

### Guest-to-account transfer

- **AC-15** Given a guest with 2 datasets and 3 conversations, when they log in
  and choose `Transfer to my account`, then the account lists exactly those 3
  conversations and 2 datasets, with message counts, titles and timestamps
  unchanged.
- **AC-16** Given the same scenario, when they choose `Not now`, then the account
  lists 0 transferred conversations, the guest session still owns them, and no
  rows changed owner in the database.
- **AC-17** Given a completed transfer, when the same transfer request is sent
  three times (including one concurrent duplicate), then the account still has
  exactly 3 conversations / 2 datasets and the message count is unchanged.
- **AC-18** Given a completed transfer, when the guest cookie is used to list
  conversations, then the moved conversations are **not** returned (no shadow
  copy remains readable).
- **AC-19** Given a guest session that has never authenticated, when a transfer
  request is made with a body-supplied guest id but no matching guest cookie,
  then the request is rejected (403/404) and nothing moves.
- **AC-20** Given an account that already has a dataset named `Orders` and a guest
  dataset named `Orders`, when the transfer runs, then both datasets exist with
  distinct tables and distinct display names, and no guest rows were merged into
  the existing dataset.
- **AC-21** Given a message that referenced an analysis, when it is transferred,
  then the transferred message's `analysis_id` still resolves and the analysis is
  owned by the destination workspace.
- **AC-22** Given a transfer that fails partway (simulated error), when it is
  retried, then the outcome is all-or-nothing: the account contains either the
  complete batch or none of it, never a partial conversation.

### Product copy

- **AC-23** Given a guest surface, then a sign-in/sign-up action is visible on
  `/`, `/datasets`, `/conversations` and conversation detail, and it never opens
  automatically.
- **AC-24** Given a guest conversation list, then the rendered text includes an
  explicit statement that history lasts only for the browser session, and no
  text claims it is saved, synced or backed up.
- **AC-25** Given a registered user's conversation list, then the rendered text
  states that conversations are saved to the account.

### Regression and safety

- **AC-26** Given the existing backend suite, when guest-session support is added,
  then all previously passing tests still pass and no test relies on
  `AUTH_REQUIRED=false` to simulate a guest.
- **AC-27** Given a production configuration, when the app starts with
  `ENVIRONMENT=production` and guest access enabled, then it must **not** start
  with `AUTH_REQUIRED=false`; the startup guard that rejects anonymous access
  must be replaced by an explicit, reviewed guest-principal configuration — never
  bypassed.
- **AC-28** Given a guest upload of an oversized or binary-renamed file, then the
  existing `FILE_TOO_LARGE` / `INVALID_DATASET` envelopes are returned unchanged.
- **AC-29** Given guest traffic over the configured guest quota, then further
  uploads/analyses return a controlled rate-limit error and no partial rows.

---

## 9. Out-of-scope functionality

1. **Cross-device guest sync.** Guest history is per browser session; there is no
   account-less sync, magic link or recovery code.
2. **Guest data retention beyond session end.** No “recently deleted” window for
   guests, no support-led restoration.
3. **Merging guest work into an existing conversation.** Transfers append whole
   conversations; they never splice messages into an account conversation.
4. **Automatic or background transfer.** Consent is mandatory.
5. **Changing AI behaviour.** No prompt, model, provider or token-budget change is
   part of this requirement; the guest path uses the same verified pipeline.
6. **Sharing guest datasets or conversations with other sessions** (including the
   existing public report share links, which stay a registered-user feature).
7. **Billing, trials, plan limits, or paid guest quotas.**
8. **SSO/SCIM, enterprise identity, compliance certification.**
9. **RLS policy authoring in Supabase.** Backend authorization is in scope;
   database-level RLS remains an external configuration concern
   (`docs/testing/TDD.md` §27.5).
10. **Multi-worker session store.** A shared session store is an implementation
    detail to be chosen when the feature is built; it is not specified here.
11. **Changes to report distribution, dashboards, investigations or data models**
    beyond making them degrade honestly for guests (G-10).

---

## 10. Implementation constraints

**C-1** This document is the only deliverable of this phase. No application,
schema, migration, endpoint, environment or dependency change is authorized by
it.

**C-2** Guest access must be built as a **new principal type**, integrated with
`authorization.py` and the existing router-level dependency pattern. It must not
be implemented by disabling `AUTH_REQUIRED` in any deployed environment
(see G-12, AC-27).

**C-3** Production startup validation (`backend/app/config.py::model_post_init`)
must remain fail-closed. A future change must be an explicit, reviewed
configuration switch that admits guest principals **while keeping workspace
authorization active**, and must be documented in `docs/security/SECURITY.md` and
`docs/testing/TDD.md`.

**C-4** Ownership must be explicit in storage. Guest rows need a real owner
reference (guest session) rather than nullable `workspace_id` reuse. Nullable
ownership remains a legacy/test accommodation, not a guest design.

**C-5** Reuse existing contracts and terminology: `{error: {code, message}}`
envelopes, 404-for-foreign-ids, `Dataset`/`Conversation`/`Analysis` naming,
role names, and the `/api/backend/*` proxy boundary. No new public error shape.

**C-6** The 120-row Phase 1B dataset (`qa/phase1b/sales_orders_phase1b.csv`) and
its expected answers are the reference acceptance data; guest acceptance runs use
the same file so results stay comparable.

**C-7** Transfer must be implemented as one transaction with an idempotency key
and must not re-run analyses, re-create physical tables, or re-run SQL.

**C-8** Session expiry and purge must be bounded and observable: a scheduled
purge with logged failures, and metrics for active guest sessions, expired
sessions purged, and transfer success/duplicate rates.

**C-9** No secret, cookie value or guest token may appear in logs, error
payloads, URLs, analytics or client bundles.

**C-10** Guest mode must not change the AI call path, provider configuration or
`AI_MAX_TOKENS`, and must not introduce live provider calls into tests.

---

## 11. Success criteria

| # | Criterion | Measure | Target |
|---|---|---|---|
| SC-1 | Guests reach first value | Upload→answered analysis completed without any auth redirect | ≥ 90 % of new visitors who upload |
| SC-2 | Guest continuity | Sessions where history is intact after a refresh mid-conversation | 100 % (no reported losses) |
| SC-3 | Honest expectations | Users who believe guest history is permanent (survey/support) | < 2 % |
| SC-4 | Isolation | Confirmed cross-session access incidents | **0** |
| SC-5 | Transfer acceptance | Guests with data who accept the transfer offer | ≥ 50 % (tracked, not forced) |
| SC-6 | Transfer integrity | Transfers completing with no duplicate or lost conversation/message | 100 % |
| SC-7 | Registration lift | Visitor→account conversion vs. the pre-guest baseline | Increase, measured, no forced gate |
| SC-8 | Registered retention | Users returning to a prior conversation across sessions | Measured baseline; no regression |
| SC-9 | Abuse control | Guest requests rejected by quota without affecting registered users | Quotas enforced; 0 registered-user impact |
| SC-10 | Operability | Expired guest sessions purged within the configured window | 100 % of sessions, failures alerted |

---

## 12. Current implementation baseline and known discrepancies

Inspected: `docs/product/PRD/Souly_PRD_v1_2026-11.md` (F-11), `docs/security/SECURITY.md`, `docs/architecture/ARCHITECTURE.md`
(§Authentication), `docs/testing/TDD.md` §27, `docs/project-status/PROJECT_DISCOVERY.md`
(§Authentication behaviour), `frontend/src/middleware.ts`,
`backend/app/config.py`, `backend/app/auth.py`, `backend/app/authorization.py`,
`backend/app/models/dataset.py`, `backend/app/models/conversation.py`,
`backend/app/routers/datasets.py`, `backend/app/routers/analysis.py`,
`frontend/src/app/datasets/page.tsx`,
`frontend/src/components/datasets/dataset-components.tsx`.

| # | Requirement | Current implementation | Discrepancy / decision needed |
|---|---|---|---|
| D-1 | Guests reach app pages (G-1) | `frontend/src/middleware.ts` redirects every non-public path to `/login` when Supabase is configured; verified live: `GET /` → **307** → `/login` | **Direct conflict.** Guest mode requires an allow-list/bypass for app routes plus an inline optional CTA. This is a product decision about the middleware, not a config tweak. |
| D-2 | Guests may use the API (G-2) | Business routes require the proxy API key and, when `AUTH_REQUIRED=true`, a verified Supabase token + workspace (`authorization.py`) | **Direct conflict.** No guest principal exists. `AuthContext.anonymous()` is a placeholder for `AUTH_REQUIRED=false` test mode, not a session identity. |
| D-3 | Production forbids anonymous access (G-12/AC-27) | `config.py` refuses to start in production unless `AUTH_REQUIRED=true` ("anonymous access is not allowed"), and docs (`SECURITY.md`, `TDD.md` §27.2) treat `AUTH_REQUIRED=false` as local/test only | **Policy conflict requiring an explicit security decision.** Flipping the flag would also disable workspace matching and expose all workspaces — must not be the mechanism. |
| D-4 | Guest history dies with the session (G-5/G-7) | `conversations` / `conversation_messages` are ordinary database rows; there is no session id, no TTL and no anonymous owner | **Missing capability.** Requires a guest-session owner + expiry + purge; DB persistence alone contradicts "inaccessible after session end" unless access is gated by a live session. |
| D-5 | Guest datasets are session-owned (S-1) | `datasets.workspace_id` and `created_by_user_id` are nullable only for legacy/test fixtures; with auth on, unowned rows are refused by authorization | **Missing capability.** Guest uploads currently cannot exist without a workspace, so an explicit guest owner is required (C-4). |
| D-6 | Guest may create multiple conversations (G-3) | Conversation creation requires `assert_dataset_access(..., "editor")` on the dataset | Works once guest datasets exist with a guest owner; no design change to conversations themselves. |
| D-7 | Registered history persists (R-2…R-6) | Persisted in PostgreSQL, workspace-scoped, create/list/get/rename/delete/continue all implemented; UI at `/conversations` | **Implemented, live Supabase sign-in unverified** per `SECURITY.md` and `TDD.md` §27.4. Do not claim live verification. |
| D-8 | Transfer of guest work (M-1…M-11) | No endpoint, service, idempotency mechanism, consent UI or guest identity to transfer from | **Entirely new capability.** Nothing to reuse beyond the dataset/conversation ownership model. |
| D-9 | Guest UI affordances (U-1…U-8) | No guest banner, no guest empty state, no transfer dialog; signed-out users never reach these screens | **Missing.** Also no copy anywhere states session-scoped persistence (because it does not exist). |
| D-10 | Documentation consistency | `docs/product/PRD/Souly_PRD_v1_2026-11.md` F-11 / `docs/security/SECURITY.md` / `docs/architecture/ARCHITECTURE.md` state authentication is required for business routes; `README.md` says the same for production | **Intentional conflict with this new requirement.** Those documents are correct for the shipped build; this requirement supersedes them only if implemented and must then update them (not done here, to avoid rewriting unrelated docs). |

**Not invented:** no guest-session table, endpoint, cookie, UI state or transfer
flow is claimed to exist. Every "[Existing]" marker above corresponds to code or
documentation in the repository; every "[New]" / "[Change]" marker is a requirement
only.
