# Souly AI

Upload a CSV or Excel file, ask a question in plain English, and get an answer backed by your data.

The AI proposes a SQL query. The backend validates it (read-only, limited to your dataset), runs it on PostgreSQL, and shows the result with the evidence. Every number comes from an executed query.

## What it does

- Upload CSV, Excel and JSON datasets and review the detected schema
- Ask questions and get charts, tables and insights
- Build dashboards and reports, and export them as PDF or PowerPoint
- Sign in with your own account; each workspace's data is private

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
