# Souly AI — Frontend

Next.js 15 (App Router) + React 19 + TypeScript + Tailwind v4 + Recharts 3.
The browser talks **only** to the same-origin Next.js proxy at `/api/backend/*`
via [`src/lib/api.ts`](src/lib/api.ts); the proxy adds the server-only backend
API key. Response shapes in [`src/lib/types.ts`](src/lib/types.ts) mirror the
backend's Pydantic contracts 1:1 (snake_case). There is no mock data path — the
app runs entirely on the real API.

## Setup

```bash
npm install
cp .env.example .env.local   # SOULY_BACKEND_URL (+ SOULY_API_KEY if the API is locked)
npm run dev -- --port 3000
```

`SOULY_API_KEY` and `SOULY_BACKEND_URL` are **server-only** and read by
`src/app/api/backend/[...path]/route.ts`. Never expose the key with a
`NEXT_PUBLIC_*` name; those values are compiled into the browser bundle.

## Routes

| Route | What it shows |
|---|---|
| `/` | Analyst workspace: ask box, suggested questions, dataset strip |
| `/datasets` | Dataset library, upload, empty/error states |
| `/datasets/[id]` | Profile health, columns, paginated preview, ask, delete |
| `/analysis/[id]` | Result: chart/table, insights, possible drivers, evidence, SQL viewer, clarification & failure states |
| `/conversations` | Conversation list, create (dataset picker), delete |
| `/conversations/[id]` | Turns with inline analysis blocks, follow-ups, deep investigation |

Analyses are durable: `/analysis/[id]` loads from `GET /analysis/{id}`. The
session cache is only an instant-paint/offline fallback; a failed refresh keeps
the last saved copy visible with an error and a Retry action.

## Scripts

```bash
npm run dev     # dev server (Turbopack)
npm run build   # production build
npm run lint    # eslint
npm test        # vitest (component + API client tests)
npm start       # serve the production build
```

## Tests

Vitest + Testing Library tests (`npm test`), no live backend or AI needed:

- `src/lib/backend-proxy.test.ts` — same-origin proxy: key injection, path
  traversal, cross-origin mutations, body limits and fail-closed config.
- `src/lib/api.test.ts` — API client: same-origin proxy usage, backend error
  envelope → friendly `ApiError` (raw messages never blindly surfaced),
  `NETWORK_ERROR`, 204 handling, the sessionStorage analysis cache (remember,
  hit/miss, 25-entry eviction, quota fallback), and exact request shapes.
- `src/components/datasets/dataset-states.test.tsx` — status badges, profile-
  driven health card (percentages + factual flags), column list with fallback.
- `src/components/insights/insight-states.test.tsx` — epistemic ordering
  (facts → observations → possible drivers), driver limitations always shown,
  confidence never rendered as a percentage.
- `src/components/charts/chart-rendering.test.tsx` — renderer mapping + table
  fallback, KPI view preserving exact decimals, DataTable truncation/empty/null
  rendering, shape-based viz fallback mirroring the backend priority.
- `src/components/analyst/analysis-states.test.tsx` — status labels, progress
  stepper, plain-language validation-failure explanation.
- `src/app/pages.test.tsx` — clarification UI (question, re-ask box, disabled
  submit, cancel) and conversation page (history render, optimistic follow-up
  via the API client).

## Deployment

The Dockerfile builds a standalone Next.js server. Configure it at **runtime**:

```bash
docker build -t souly-frontend .
docker run -p 3000:3000 \
  -e SOULY_BACKEND_URL=http://backend:8000 \
  -e SOULY_API_KEY="$SOULY_API_KEY" \
  souly-frontend
```

Vercel works too — set `SOULY_BACKEND_URL` and `SOULY_API_KEY` as server-side
Project Environment Variables (not `NEXT_PUBLIC_*`).
