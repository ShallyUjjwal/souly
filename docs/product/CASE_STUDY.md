# Souly AI - Case Study

## Problem

Business users have data but not always the SQL, statistical judgment or time
to turn it into a defensible answer. Chatbots lower the barrier but introduce a
new risk: confident numbers and causes that were never grounded in the data.
Souly's design question was: **how can an AI analyst be useful without asking
the user to trust the model?**

## Research assumptions

These are product assumptions, not validated customer research:

- Users value a visible SQL/evidence trail even when they do not write SQL.
- A fast first answer is useful only if it can be exported or shared.
- Teams need workspace separation before they will put real business data in a
  shared tool.
- A clear "unavailable" state is better than a fabricated answer when AI or
  identity infrastructure is missing.

## Product decision

The product is a verified analytics workspace, not a SQL chatbot. The core loop
is:

```text
Question -> plan -> proposed SQL -> independent validation -> read-only execute
-> result + chart + evidence -> persist -> dashboard/report/export
```

The AI is deliberately not the source of truth. It is a proposal layer.

## Design

- A calm, document-like workspace with a persistent navigation shell.
- A question box on datasets and the home dashboard.
- Analysis pages that lead with the answer and keep SQL/evidence available but
  secondary.
- Quality and anomaly features that explain their own limitations instead of
  presenting a single magical score.
- Responsive layouts: stacked cards at 390px, horizontally scrollable tab
  strips, and no page-level horizontal overflow.

## Architecture

FastAPI + PostgreSQL + SQLAlchemy/Alembic on the backend; Next.js/React on the
frontend; a same-origin proxy that keeps server credentials out of the browser;
a provider-agnostic AI layer; sqlglot AST validation; read-only execution with
timeouts and limits; deterministic result processing and evidence checks.

Detailed: [ARCHITECTURE.md](../architecture/ARCHITECTURE.md) and [SECURITY.md](../security/SECURITY.md).

## Implementation challenges

### 1. Making AI useful without trusting it
The planner and SQL generator can be wrong in ordinary ways. The solution was
to make validation independent of the prompt: table scope is server-resolved,
SQL is parsed, only read-only single statements pass, and execution re-validates.

### 2. Preserving exact numbers
AI narrative is not allowed to invent figures. Deterministic summaries and
insight verification compare claims against the executed result; unsupported
claims are dropped or labeled, not softened into fact.

### 3. Multi-table analysis
Optional data models introduce joins, cardinality and fanout risk. Only
accepted relationships route SQL; JOIN conditions and columns are checked; an
ambiguous path becomes a clarification rather than a silent guess.

### 4. Exporting without re-running analysis
CSV/XLSX export reads the persisted result. This preserves the exact verified
state and avoids a second execution path. Formula injection is neutralized.

### 5. Same-origin security behind a dev proxy
Browser QA found a real bug: Next.js canonicalized the internal URL host, so a
legitimate mutation from `127.0.0.1` was rejected as cross-origin. The fix
compares the browser origin with the forwarded Host header and is covered by a
regression test. This was a concrete example of why rendered QA matters.

### 6. Anomaly detection without AI
The anomaly feature is statistical and read-only: aggregate a metric by period,
use median/MAD or IQR, require enough history, and report baseline, magnitude,
period, explanation and limitations. It does not claim causation.

## Results

Verified in this repository:

- **694 backend tests passed, 12 skipped** (live-AI tests opt-in).
- **174 frontend tests passed**; TypeScript, ESLint, production build and
  production dependency audit pass.
- 50-case deterministic evaluation suite plus guard tests.
- A live Groq-backed analysis completed end to end and persisted.
- CSV/XLSX export and rename flows implemented and tested.
- Anomaly detection implemented and tested end to end.
- Responsive screenshots at 1440, 1280, 768 and 390 with no page-level
  horizontal overflow.
- One medium integration bug found and fixed during browser QA.

## Limitations

- Live Supabase authentication and two-account isolation are **not verified**
  because credentials are absent.
- Live Gemini is **not verified** because `GEMINI_API_KEY` is absent; the
  configured Groq provider was exercised.
- No production deployment or production PostgreSQL verification.
- Browser QA is substantial but not exhaustive across every detail route/state.
- Token streaming and controlled data repair are deliberately deferred to v1.1.
- The quality score is a documented heuristic; anomaly detection is statistical
  deviation, not a business diagnosis.
- No real customers, revenue, user counts, traffic or performance improvements
  are claimed.

## What this project demonstrates

- Designing a trust boundary around untrusted AI output.
- Building a realistic multi-tenant analytics product, not just a prompt demo.
- Testing SQL safety and workspace isolation at the service/API layers.
- Shipping a coherent UI across desktop, tablet and mobile.
- Distinguishing implemented, verified, blocked and deferred work honestly.

## Next steps

1. Configure Supabase and run the full live auth/role/two-account matrix.
2. Configure Gemini and run the opt-in live provider smoke suite.
3. Deploy to a real environment and repeat the journey/security checks there.
4. Add streaming and controlled repair only with explicit protocols, tests and
   auditability.
5. Expand browser E2E to authenticated detail routes and error/loading states.
