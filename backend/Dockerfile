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

# Entrypoint applies pending migrations, then starts the ASGI server.
# All configuration comes from the environment (DATABASE_URL, SOULY_API_KEY,
# AI_*, CORS_ORIGINS); nothing is baked in at build time.
ENTRYPOINT ["/bin/sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
