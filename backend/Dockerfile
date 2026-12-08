# Production image for the Souly AI backend.
# Build:  docker build -t souly-backend ./backend
# Run:    see docker-compose.yml at the repository root.

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv/app

# System deps: libpq for psycopg2, curl for the container health check.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

# Non-root runtime user; storage/ holds temporary upload artifacts.
RUN useradd --system --create-home souly \
    && mkdir -p /srv/app/storage \
    && chown -R souly:souly /srv/app
USER souly

EXPOSE 8000

# Entrypoint applies pending migrations, then starts the ASGI server on $PORT
# (Render injects it; defaults to 8000 for Docker Compose).
# All configuration comes from the environment (DATABASE_URL, SOULY_API_KEY,
# AI_*, CORS_ORIGINS); nothing is baked in at build time.
#
# Uvicorn's raw access log is disabled because capability tokens appear in
# share URLs. The application middleware emits an equivalent access log with
# those paths redacted.
#
# Migrations run through app.migrate, which takes a PostgreSQL advisory lock so
# two containers can never apply DDL concurrently (docs/deployment/DEPLOYMENT.md). The
# plain `alembic upgrade head` path still works for a manual release job.
#
# One worker on purpose: rate limits, the report scheduler, guest purge and
# BFF refresh coordination are in-process (docs/deployment/DEPLOYMENT.md). A bounded
# graceful shutdown keeps container restarts from waiting on hung requests.
ENTRYPOINT ["/bin/sh", "-c", "python -m app.migrate && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-graceful-shutdown 30 --no-access-log"]
