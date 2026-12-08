# Souly AI

Upload a CSV or Excel file, ask a question in plain English, and get an answer backed by your data.

The AI proposes a SQL query. The backend validates it (read-only, limited to your dataset), runs it on PostgreSQL, and shows the result with the evidence. Every number comes from an executed query.

## What it does

- **Datasets:** upload CSV, Excel (multi-sheet) and JSON files; Souly profiles them, detects column types and data quality issues, and lets you review and fix the schema
- **Ask Souly:** ask a business question in plain English and get a chart, a table, the SQL that was run, and a plain-language insight, with follow-up questions that keep context
- **AI Analyst:** give a broad goal and it proposes a step-by-step investigation plan, which you approve before it runs
- **Insights:** trends, comparisons, anomalies and key drivers, each tied to the query that produced it
- **Explore:** build your own charts by picking fields, aggregations, filters and sorting, with no SQL needed
- **Dashboards:** arrange verified charts and KPIs into saved boards
- **Data models:** link several tables with relationships so questions can span them
- **Reports:** turn analyses into structured reports with AI-assisted summaries, then export to PDF or PowerPoint, share by link, or schedule delivery
- **Workspaces:** sign in with your own account; each workspace's data is private and isolated

## Tech

- **Frontend:** Next.js, React, TypeScript (`frontend/`)
- **Backend:** FastAPI, SQLAlchemy, Alembic (`backend/`)
- **Database:** PostgreSQL
- **AI:** Groq (OpenAI-compatible), optional Langfuse tracing

## Run locally

You need Node 22, Python 3.12+ and PostgreSQL.

**Backend**
```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then fill in your values
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

**Frontend**
```bash
cd frontend
npm install
cp .env.example .env.local       # then fill in your values
npm run dev
```

Open http://localhost:3000.

## Run with Docker

```bash
cp .env.example .env             # fill in every value
docker compose up --build
```

## Tests

```bash
cd backend && python -m pytest -q
cd frontend && npm test
```

## Deploy

- Render (free staging): [docs/RENDER_DEPLOYMENT.md](docs/RENDER_DEPLOYMENT.md), using [render.yaml](render.yaml)
- Production on your own server: [docs/deployment/PRODUCTION_DEPLOYMENT_GUIDE.md](docs/deployment/PRODUCTION_DEPLOYMENT_GUIDE.md)

## Documentation

Everything else is in [docs/](docs/README.md):

- Product: [PRD](docs/product/PRD/Souly_PRD.md), [presentation](docs/product/presentations/Souly_Presentation.pptx)
- [Architecture](docs/architecture/ARCHITECTURE.md)
- [Security](docs/security/SECURITY.md)
- [Testing](docs/testing/TESTING.md)
- [Local development details](docs/deployment/LOCAL_DEVELOPMENT.md)

## Security

Never commit `.env` files or API keys. The backend refuses to start in production without auth, strong secrets and explicit CORS settings.
