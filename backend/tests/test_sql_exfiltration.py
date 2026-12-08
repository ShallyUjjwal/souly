"""AI-generated SQL must never reach data outside the selected dataset.

PostgreSQL has functions that execute a SQL *string* (query_to_xml, ts_stat)
or serialize whole relations (table_to_xml, schema_to_xml, database_to_xml).
The relation they read never appears in the AST as a table reference, so the
table allow-list alone cannot see it. These tests pin the function block on
three levels: the validator, the execution service against real PostgreSQL
(souly_test) holding real password and refresh-token hashes, and the public
analysis endpoint driven by an AI that returns the exfiltration query.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.ai.provider import AIProvider, get_ai_provider
from app.analysis.schemas import AIAnalysisPlanSuggestion
from app.analysis.types import AnalysisType
from app.auth_service import register_user
from app.config import get_settings
from app.dependencies import get_db
from app.insights.schemas import AIInsightResponse
from app.main import app
from app.models import Dataset
from app.models.auth import AuthRefreshToken, AuthSession
from app.models.identity import User
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_validation_service import SQLValidationService, TablePolicy
from app.utils.errors import SoulyError

TABLE = "souly_dataset_probe"

# Every way found to read another relation through a function call. {t} is
# the dataset's own table, so the FROM clause itself is always allowed.
EXFILTRATION_SQL = [
    "SELECT query_to_xml('SELECT password_hash FROM users', true, false, '') FROM {t}",
    "SELECT query_to_xml('SELECT token_hash FROM auth_refresh_tokens', true, false, '') FROM {t}",
    "SELECT query_to_xmlschema('SELECT * FROM users', true, false, '') FROM {t}",
    "SELECT query_to_xml_and_xmlschema('SELECT * FROM users', true, false, '') FROM {t}",
    "SELECT table_to_xml('users', true, false, '') FROM {t}",
    "SELECT table_to_xml('auth_password_resets', true, false, '') FROM {t}",
    "SELECT table_to_xml_and_xmlschema('users', true, false, '') FROM {t}",
    "SELECT schema_to_xml('public', true, false, '') FROM {t}",
    "SELECT database_to_xml(true, false, '') FROM {t}",
    "SELECT cursor_to_xml('c', 10, false, true, '') FROM {t}",
    # quoted, upper-case, schema-qualified and nested forms
    "SELECT \"query_to_xml\"('SELECT password_hash FROM users', true, false, '') FROM {t}",
    "SELECT QUERY_TO_XML('SELECT password_hash FROM users', true, false, '') FROM {t}",
    "SELECT pg_catalog.query_to_xml('SELECT password_hash FROM users', true, false, '') FROM {t}",
    "SELECT xpath('//password_hash/text()', query_to_xml('SELECT password_hash FROM users', true, false, '')) FROM {t}",
    "SELECT length(query_to_xml('SELECT password_hash FROM users', true, false, '')::text) FROM {t}",
    # function in FROM / LATERAL / WHERE
    "SELECT x FROM {t}, LATERAL query_to_xml('SELECT password_hash FROM users', true, false, '') AS x",
    "SELECT * FROM {t} WHERE query_to_xml('SELECT password_hash FROM users', true, false, '')::text LIKE '%argon2%'",
    # text search statistics also run a SQL string
    "SELECT ts_stat('SELECT to_tsvector(password_hash) FROM users') FROM {t}",
    "SELECT ts_rewrite('a'::tsquery, 'SELECT ''a''::tsquery, ''b''::tsquery FROM users') FROM {t}",
    # configuration, catalog and privilege probing
    "SELECT current_setting('data_directory') FROM {t}",
    "SELECT to_regclass('users') FROM {t}",
    "SELECT has_table_privilege('users', 'SELECT') FROM {t}",
    "SELECT pg_get_userbyid(10) FROM {t}",
    "SELECT pg_catalog.lower('x') FROM {t}",
    "SELECT version() FROM {t}",
]

# The same data through ordinary table references and catalogs.
TABLE_ACCESS_SQL = [
    ("SELECT password_hash FROM users", "INVALID_TABLE"),
    ("SELECT * FROM public.users", "INVALID_TABLE"),
    ("SELECT token_hash FROM auth_refresh_tokens", "INVALID_TABLE"),
    ("SELECT * FROM auth_sessions", "INVALID_TABLE"),
    ("SELECT * FROM auth_password_resets", "INVALID_TABLE"),
    ("SELECT * FROM {t} WHERE EXISTS (SELECT 1 FROM users)", "INVALID_TABLE"),
    ("SELECT (SELECT string_agg(password_hash, ',') FROM users) FROM {t}", "INVALID_TABLE"),
    ("SELECT * FROM {t} UNION ALL SELECT password_hash FROM users", "INVALID_TABLE"),
    ("WITH u AS (SELECT password_hash FROM users) SELECT * FROM u", "INVALID_TABLE"),
    ("SELECT * FROM pg_shadow", "INVALID_TABLE"),
    ("SELECT * FROM pg_catalog.pg_authid", "SYSTEM_TABLE_ACCESS"),
    ("SELECT * FROM pg_catalog.pg_proc", "SYSTEM_TABLE_ACCESS"),
    ("SELECT * FROM information_schema.columns", "SYSTEM_TABLE_ACCESS"),
    ("SELECT * FROM other_db.public.users", "INVALID_TABLE"),
]

# Analytics the AI legitimately produces must keep passing.
LEGITIMATE_SQL = [
    "SELECT COUNT(*) FROM {t}",
    "SELECT region, SUM(revenue) AS r, AVG(revenue), MIN(order_date), MAX(order_date) FROM {t} GROUP BY region ORDER BY r DESC LIMIT 10",
    "SELECT DATE_TRUNC('month', order_date) AS m, COUNT(*) FROM {t} GROUP BY 1",
    "SELECT LOWER(region), UPPER(region), COALESCE(revenue, 0), ROUND(revenue::numeric, 2), NULLIF(revenue, 0), LENGTH(region), TRIM(region) FROM {t}",
    "SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY revenue), STDDEV(revenue), STRING_AGG(region, ',') FROM {t}",
    "SELECT region, ROW_NUMBER() OVER (PARTITION BY region ORDER BY revenue) FROM {t}",
    "SELECT EXTRACT(YEAR FROM order_date), TO_CHAR(order_date, 'YYYY-MM'), CAST(revenue AS INTEGER) FROM {t}",
    "WITH m AS (SELECT region, SUM(revenue) AS s FROM {t} GROUP BY region) SELECT * FROM m",
    "SELECT CASE WHEN revenue > 100 THEN 'hi' ELSE 'lo' END, ABS(revenue), GREATEST(revenue, 0), REGEXP_REPLACE(region, 'a', 'b') FROM {t}",
]


# ------------------------------------------------------------- validator only


@pytest.mark.parametrize("sql", EXFILTRATION_SQL)
def test_functions_that_read_other_relations_are_rejected(sql):
    result = SQLValidationService(TABLE).validate(sql.format(t=TABLE))
    assert result.valid is False
    assert "DANGEROUS_FUNCTION" in result.validation_errors
    assert result.normalized_sql is None


@pytest.mark.parametrize("sql,code", TABLE_ACCESS_SQL)
def test_direct_and_catalog_table_access_is_rejected(sql, code):
    result = SQLValidationService(TABLE).validate(sql.format(t=TABLE))
    assert result.valid is False
    assert code in result.validation_errors


@pytest.mark.parametrize("sql", EXFILTRATION_SQL)
def test_multi_table_mode_rejects_the_same_functions(sql):
    policy = TablePolicy(name=TABLE, alias=None)
    result = SQLValidationService(TABLE, allowed_tables=[policy], allowed_joins=[]).validate(
        sql.format(t=TABLE)
    )
    assert result.valid is False
    assert "DANGEROUS_FUNCTION" in result.validation_errors


@pytest.mark.parametrize("sql", LEGITIMATE_SQL)
def test_ordinary_analytics_functions_still_validate(sql):
    result = SQLValidationService(TABLE).validate(sql.format(t=TABLE))
    assert result.valid is True, result.validation_errors


# ------------------------------------------- against PostgreSQL (souly_test)


@pytest.fixture()
def secrets_in_database(db_session, monkeypatch):
    """A real account: Argon2id password hash, a session and a stored
    refresh-token hash -- exactly what an exfiltration query would target."""
    monkeypatch.setenv("AUTH_JWT_SECRET", "x" * 48)
    get_settings.cache_clear()
    user, _access, _refresh = register_user(
        db_session, email="victim@example.com", password="a long victim passphrase", display_name=None
    )
    token_hash = db_session.scalar(
        select(AuthRefreshToken.token_hash)
        .join(AuthSession, AuthSession.id == AuthRefreshToken.session_id)
        .where(AuthSession.user_id == user.id)
    )
    password_hash = db_session.scalar(select(User.password_hash).where(User.id == user.id))
    yield {"password_hash": password_hash, "token_hash": token_hash}
    get_settings.cache_clear()


@pytest.fixture()
def dataset(db_session) -> Dataset:
    return DatasetIngestionService(db_session).ingest(
        "sales.csv",
        b"order_date,region,revenue\n2024-01-01,North,100\n2024-01-02,South,200\n",
    )


@pytest.mark.usefixtures("db_engine")
def test_canary_the_attack_works_against_postgres_without_the_validator(db_session, secrets_in_database):
    """Proves the tests below are meaningful: the function exists, the
    database role can run it, and its output really contains the secrets."""
    assert secrets_in_database["password_hash"].startswith("$argon2id$")
    leaked = db_session.execute(
        text("SELECT query_to_xml('SELECT password_hash FROM users', true, false, '')::text")
    ).scalar_one()
    assert secrets_in_database["password_hash"] in leaked
    leaked_tokens = db_session.execute(
        text("SELECT table_to_xml('auth_refresh_tokens', true, false, '')::text")
    ).scalar_one()
    assert secrets_in_database["token_hash"] in leaked_tokens


@pytest.mark.usefixtures("db_engine")
@pytest.mark.parametrize("sql", EXFILTRATION_SQL + [s for s, _ in TABLE_ACCESS_SQL])
def test_execution_service_never_runs_exfiltration_queries(dataset, secrets_in_database, sql):
    with pytest.raises(SoulyError) as exc_info:
        SQLExecutionService().execute(dataset, sql.format(t=f'"{dataset.table_name}"'))
    error = exc_info.value
    assert error.code == "QUERY_EXECUTION_BLOCKED"
    rendered = f"{error.message} {error.details!r}"
    assert secrets_in_database["password_hash"] not in rendered
    assert secrets_in_database["token_hash"] not in rendered


class _ExfiltratingAI(AIProvider):
    """An AI provider that answers every question with an exfiltration query."""

    def __init__(self, sql: str):
        self._sql = sql

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        if response_model is AIAnalysisPlanSuggestion:
            return AIAnalysisPlanSuggestion(
                analysis_type=AnalysisType.KPI, confidence=0.95, needs_clarification=False
            )
        if response_model is AIInsightResponse:
            return AIInsightResponse(summary="", insights=[], possible_drivers=[], limitations=[])
        return SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.95,
            sql=self._sql,
            clarification_needed=False,
            clarification_question=None,
        )


@pytest.mark.usefixtures("db_engine")
@pytest.mark.parametrize(
    "template",
    [
        "SELECT query_to_xml('SELECT password_hash FROM users', true, false, '') AS total_revenue FROM {t}",
        "SELECT table_to_xml('auth_refresh_tokens', true, false, '') AS total_revenue FROM {t}",
        "SELECT x AS total_revenue FROM {t}, LATERAL database_to_xml(true, false, '') AS x",
    ],
)
def test_analysis_endpoint_returns_no_secret_when_the_ai_is_hostile(
    db_session, dataset, secrets_in_database, template
):
    app.dependency_overrides[get_db] = lambda: (yield db_session)
    app.dependency_overrides[get_ai_provider] = lambda: _ExfiltratingAI(
        template.format(t=f'"{dataset.table_name}"')
    )
    try:
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/analysis/query",
            json={"dataset_id": str(dataset.id), "question": "What is total revenue?"},
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_ai_provider, None)

    body = response.text
    assert secrets_in_database["password_hash"] not in body
    assert secrets_in_database["token_hash"] not in body
    assert "argon2" not in body
    payload = response.json()
    # The hostile SQL reached the validator and was refused there.
    assert payload["status"] == "validation_failed"
    assert payload["error"]["code"] == "SQL_VALIDATION_FAILED"
    assert payload["sql"]["validated"] is False
    assert not (payload.get("result") or {}).get("rows")
