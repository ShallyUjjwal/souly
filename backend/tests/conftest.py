import os

# The legacy regression suite exercises business logic, not identity. New
# Phase 4 tests override the auth context explicitly. Production rejects this
# setting at startup, so it can never disable auth in a real deployment.
os.environ["AUTH_REQUIRED"] = "false"

# The offline suite must be hermetic: it must never reach a real AI provider
# just because a developer configured one in backend/.env (that would spend
# quota, make results non-deterministic, and break the AI_NOT_CONFIGURED
# tests). Env vars beat .env in pydantic-settings, so blanking them here wins.
# Only the opt-in live smoke test (SOULY_LIVE_AI=1) uses the real credentials.
if os.environ.get("SOULY_LIVE_AI") != "1":
    os.environ["AI_PROVIDER"] = "openai_compatible"
    for _ai_var in ("AI_API_KEY", "AI_BASE_URL", "AI_MODEL", "GEMINI_API_KEY"):
        os.environ[_ai_var] = ""
    # Same hermeticity for tracing: otherwise mock-provider tests would send
    # synthetic observations into the real Langfuse project configured in .env.
    for _langfuse_var in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        os.environ[_langfuse_var] = ""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

# Point the WHOLE application (including the app-level engine in
# app/database.py used by SQLExecutionService, profiling, and table drops) at
# the dedicated test database for the duration of the test run. This must
# happen BEFORE any app module that creates an engine is imported: env vars
# take precedence over .env in pydantic-settings, so clearing the lru_cache
# after setting it makes every later get_settings() call -- including the one
# inside app.database -- resolve to souly_test. Without this, fixtures write
# tables into souly_test while the execution service queries `souly`, and the
# DB-dependent tests fail with UndefinedTable.
_BASE_URL = get_settings().database_url
TEST_DATABASE_URL = _BASE_URL.rsplit("/", 1)[0] + "/souly_test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
get_settings.cache_clear()

from app import models  # noqa: E402,F401  (import registers models on Base.metadata)
from app.database import Base  # noqa: E402
from app.dependencies import get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def db_engine():
    """Runs the real model metadata against PostgreSQL in a dedicated `souly_test` database.

    We deliberately do NOT use SQLite here -- the models rely on PostgreSQL-only
    features (UUID, JSONB, server-side now()), and the spec requires PostgreSQL for
    all testing. If Postgres (or the test database) isn't reachable, tests fail with
    a clear connection error rather than silently running against a different engine.
    """
    settings = get_settings()  # resolves to TEST_DATABASE_URL after the override above
    engine = create_engine(settings.database_url, future=True)

    admin_url = TEST_DATABASE_URL.rsplit("/", 1)[0] + "/postgres"
    admin_engine = create_engine(admin_url, future=True, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = 'souly_test'")).first()
        if not exists:
            conn.execute(text("CREATE DATABASE souly_test"))
    admin_engine.dispose()

    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


_TABLES_IN_DELETE_ORDER = [
    # Guest access (Phase 1D): children of guest_transfers first, then the
    # sessions that datasets reference. Listed explicitly so the reset does not
    # rely on TRUNCATE ... CASCADE discovering the guest ownership FK.
    "guest_transfer_items",
    "guest_transfers",
    "guest_access_audit",
    "guest_sessions",
    # Phase 25: investigation steps cascade from investigations
    "investigation_steps",
    "investigations",
    "conversation_messages",
    "conversations",
    "human_evaluations",
    "analyses",
    "data_columns",
    "dataset_profiles",
    # Phase 20: data-model metadata (lineage first: FK to datasets AND models)
    "derived_dataset_lineage",
    # Phase 23: AI modeling suggestions (cascade from data_models)
    "model_suggestions",
    "data_relationships",
    "data_model_tables",
    "data_models",
    # Phase 21: report blocks reference analyses (RESTRICT) and sections, so
    # blocks go before sections before reports; reports go before analyses.
    "report_blocks",
    "report_sections",
    # Phase 22: report distribution children (deliveries reference exports and
    # schedules by FK, schedules/exports/shares reference reports).
    "report_deliveries",
    "report_schedules",
    "report_exports",
    "report_shares",
    # Phase 24: AI report assistant actions (cascade from reports).
    "report_ai_actions",
    "reports",
    "datasets",
    # Application auth children, then their sessions, then users.
    "auth_refresh_tokens",
    "auth_password_resets",
    "auth_sessions",
    "workspace_members",
    "users",
    "workspaces",
]
def _reset_database(engine) -> None:
    """Truncate every app table (and drop every dynamic dataset data table)
    between tests. REQUIRED for correctness here: ingestion materializes real
    physical tables (souly_dataset_*) via its own engine connections and the
    SQL executor reads through a separate connection too, so a rolled-back
    savepoint strategy cannot make those tables (or their rows) visible across
    connections. Tests therefore commit for real, and isolation is provided by
    this explicit reset instead.
    """
    with engine.connect() as conn:
        data_tables = [
            row[0]
            for row in conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname='public' AND (tablename LIKE 'souly_dataset_%' "
                    "OR tablename LIKE 'souly_derived_%')"
                )
            )
        ]
        for table in data_tables:
            conn.exec_driver_sql(f'DROP TABLE IF EXISTS "{table}" CASCADE')
        conn.execute(
            text(
                "TRUNCATE TABLE "
                + ", ".join(f'"{t}"' for t in _TABLES_IN_DELETE_ORDER)
                + " RESTART IDENTITY CASCADE"
            )
        )
        conn.commit()


@pytest.fixture()
def db_session(db_engine) -> Session:
    """Yields a real, committing Session against the souly_test database.

    Deliberately NOT a rollback-based fixture (see _reset_database for why):
    ingestion materializes real physical tables through its own engine
    connections, and the SQL executor reads through another connection still --
    no rollback can make those visible to each other. Instead, tests run with
    real commits and every test starts from an empty database via the reset
    in this fixture's setup (plus a safety reset in teardown).
    """
    _reset_database(db_engine)
    session = sessionmaker(bind=db_engine, future=True)()
    yield session
    session.close()
    _reset_database(db_engine)


@pytest.fixture()
def client(db_session):
    """A TestClient whose requests run against the same rolled-back-at-teardown session."""
    from fastapi.testclient import TestClient

    def _override_get_db():
        yield db_session

    # Auth rate-limit buckets are in-process; never let one test's attempts
    # throttle the next test's sign-ins.
    from app.auth_rate_limit import reset_auth_rate_limits

    reset_auth_rate_limits()
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)
