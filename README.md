# Souly AI

Upload a CSV or Excel file, ask a question in plain English, and get an answer backed by your data.

Souly is an AI-powered business analytics platform that transforms raw data into actionable insights.

The AI proposes a SQL query. The backend validates it (read-only and restricted to the permitted dataset), executes it against PostgreSQL, and presents the results with supporting evidence. Every reported number is backed by an executed query.

## What it does

- **Datasets:** Upload CSV, Excel (including multiple sheets), and JSON files. Souly profiles the data, detects column types and data-quality issues, and lets you review and correct the schema.
- **Ask Souly:** Ask business questions in plain English and receive charts, tables, executed SQL, and plain-language insights. Follow-up questions retain context.
- **AI Analyst:** Provide a broad business goal and Souly proposes a step-by-step investigation plan for your approval before execution.
- **Insights:** Discover trends, comparisons, anomalies, and key drivers, with each insight linked to the query that produced it.
- **Explore:** Build charts by selecting fields, aggregations, filters, and sorting without writing SQL.
- **Dashboards:** Arrange verified charts and KPIs into saved dashboards.
- **Data models:** Connect multiple tables through defined relationships so questions can span datasets.
- **Reports:** Turn analyses into structured reports with AI-assisted summaries. Export to PDF or PowerPoint, share reports by link, or schedule delivery.
- **Workspaces:** Sign in with your own account. Each workspace's data is private and isolated.

## AI evaluation and reliability

Souly uses an evaluation process to assess the quality and reliability of its AI-generated outputs.

- **Programmatic evaluations:** Automated checks assess SQL validity, query execution, evidence verification, and expected output behaviour.
- **Human evaluations:** Manual review helps assess AI-generated answers, insights, and reports for correctness, relevance, and usefulness.
- **Evidence-based verification:** Results are checked against executed queries so generated insights are grounded in actual database results.
- **Regression testing:** Automated tests help identify issues when changes are made to the application or AI workflows.

The goal is to make AI-generated business analysis more reliable, traceable, and verifiable.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | Next.js, React, TypeScript |
| Backend | Python, FastAPI, SQLAlchemy |
| Database | PostgreSQL |
| Database migrations | Alembic |
| AI provider | Groq (OpenAI-compatible API) |
| Observability | Langfuse Cloud (optional) |
| Evaluation | Programmatic evaluations and human review |
| Deployment | Docker, Render |

## Local development

For local development, you need:

- Node.js 22
- Python 3.12+
- PostgreSQL

See the [Local Development Guide](https://github.com/ShallyUjjwal/souly/blob/main/docs/deployment/LOCAL_DEVELOPMENT.md) for setup instructions and environment configuration.

## Docker

Souly includes Docker configuration for running the application locally. See the repository's Docker Compose configuration and deployment documentation for setup details.

## Testing and evaluation

Souly includes backend and frontend automated test suites. Its evaluation approach also includes programmatic checks and human review to assess AI output quality and reliability.

See the [Testing Documentation](https://github.com/ShallyUjjwal/souly/blob/main/docs/testing/TESTING.md) for details.

## Deployment

### Render

Souly supports deployment using Docker and Render. The deployment architecture uses separate services for:

- **Frontend:** Next.js
- **Backend:** FastAPI
- **Database:** PostgreSQL

Deployment resources:

- [Render deployment guide](https://github.com/ShallyUjjwal/souly/blob/main/docs/RENDER_DEPLOYMENT.md)
- [Render Blueprint configuration](https://github.com/ShallyUjjwal/souly/blob/main/render.yaml)

### Self-hosted production deployment

For deployment on your own infrastructure, see the [Production Deployment Guide](https://github.com/ShallyUjjwal/souly/blob/main/docs/deployment/PRODUCTION_DEPLOYMENT_GUIDE.md).

## Documentation

Detailed project documentation is available in the [`docs/`](https://github.com/ShallyUjjwal/souly/blob/main/docs/README.md) directory.

- **Product:** [Product Requirements Document](https://github.com/ShallyUjjwal/souly/blob/main/docs/product/PRD/Souly_PRD.md), [Project Presentation](https://github.com/ShallyUjjwal/souly/blob/main/docs/product/presentations/Souly_Presentation.pptx)
- **Architecture:** [Architecture Documentation](https://github.com/ShallyUjjwal/souly/blob/main/docs/architecture/ARCHITECTURE.md)
- **Security:** [Security Documentation](https://github.com/ShallyUjjwal/souly/blob/main/docs/security/SECURITY.md)
- **Testing:** [Testing Documentation](https://github.com/ShallyUjjwal/souly/blob/main/docs/testing/TESTING.md)
- **Local Development:** [Local Development Guide](https://github.com/ShallyUjjwal/souly/blob/main/docs/deployment/LOCAL_DEVELOPMENT.md)

## Security

- Never commit `.env` files, API keys, passwords, or other secrets.
- Production startup requires authentication, strong secrets, and explicitly configured CORS settings.
- SQL execution is restricted through backend validation and read-only query controls.
- Workspace data is isolated to protect user information.

---

**Souly AI — From raw data to evidence-backed business insights.**
