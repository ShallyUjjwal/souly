import uuid
from decimal import Decimal

import pytest

from app.config import get_settings
from app.models import Dataset
from app.services.ingestion_service import DatasetIngestionService
from app.services.sql_execution_service import SQLExecutionService
from app.utils.errors import SoulyError

pytestmark = pytest.mark.usefixtures("db_engine")


@pytest.fixture()
def sales_dataset(db_session) -> Dataset:
    # South's revenue/is_active are blank -> NaN -> NULL after ingestion.
    csv = (
        "order_date,region,revenue,is_active\n"
        "2024-01-05,North,1200.50,true\n"
        "2024-02-10,South,,\n"
        "2024-03-15,North,999,true\n"
        "2024-04-20,East,450.25,false\n"
    )
    return DatasetIngestionService(db_session).ingest("sales.csv", csv.encode("utf-8"))


def test_simple_aggregation(sales_dataset):
    svc = SQLExecutionService()
    result, meta = svc.execute(sales_dataset, f'SELECT SUM(revenue) AS total_revenue FROM "{sales_dataset.table_name}"')

    assert result.row_count == 1
    assert result.columns[0].name == "total_revenue"
    assert result.columns[0].type == "numeric"
    # 1200.50 + 999 + 450.25 = 2649.75 (NULL row excluded by SUM)
    assert Decimal(result.rows[0]["total_revenue"]) == Decimal("2649.75")
    assert meta.row_count == 1
    assert meta.truncated is False
    assert meta.execution_time_ms >= 0


def test_group_by(sales_dataset):
    svc = SQLExecutionService()
    sql = (
        f'SELECT region, SUM(revenue) AS revenue FROM "{sales_dataset.table_name}" '
        f"GROUP BY region ORDER BY region"
    )
    result, meta = svc.execute(sales_dataset, sql)

    assert result.row_count == 3  # East, North, South
    by_region = {row["region"]: row["revenue"] for row in result.rows}
    assert Decimal(by_region["North"]) == Decimal("2199.50")
    assert Decimal(by_region["East"]) == Decimal("450.25")


def test_date_aggregation(sales_dataset):
    svc = SQLExecutionService()
    sql = (
        f"SELECT DATE_TRUNC('month', order_date) AS month, COUNT(*) AS n "
        f'FROM "{sales_dataset.table_name}" GROUP BY month ORDER BY month'
    )
    result, meta = svc.execute(sales_dataset, sql)

    assert result.row_count == 4
    assert result.columns[0].type == "datetime"
    assert result.rows[0]["month"].startswith("2024-01-01")


def test_empty_result_is_completed_not_failed(sales_dataset):
    svc = SQLExecutionService()
    sql = f'SELECT * FROM "{sales_dataset.table_name}" WHERE region = \'Nonexistent\''
    result, meta = svc.execute(sales_dataset, sql)

    assert result.row_count == 0
    assert result.rows == []
    assert result.truncated is False
    assert len(result.columns) > 0  # column metadata preserved even with 0 rows


def test_null_values_preserved(sales_dataset):
    svc = SQLExecutionService()
    sql = f'SELECT region, revenue FROM "{sales_dataset.table_name}" WHERE region = \'South\''
    result, meta = svc.execute(sales_dataset, sql)

    assert result.rows[0]["revenue"] is None


def test_decimal_precision_preserved(sales_dataset):
    svc = SQLExecutionService()
    sql = f'SELECT AVG(revenue) AS avg_revenue FROM "{sales_dataset.table_name}"'
    result, meta = svc.execute(sales_dataset, sql)

    avg_str = result.rows[0]["avg_revenue"]
    assert isinstance(avg_str, str)  # Decimal -> exact string, never float
    assert Decimal(avg_str) == Decimal("2649.75") / Decimal("3")


def test_datetime_iso_serialization(sales_dataset):
    svc = SQLExecutionService()
    sql = f'SELECT order_date FROM "{sales_dataset.table_name}" ORDER BY order_date LIMIT 1'
    result, meta = svc.execute(sales_dataset, sql)

    assert result.rows[0]["order_date"] == "2024-01-05"


def test_uuid_serialization(sales_dataset):
    svc = SQLExecutionService()
    sql = f'SELECT gen_random_uuid()::uuid AS id FROM "{sales_dataset.table_name}" LIMIT 1'
    result, meta = svc.execute(sales_dataset, sql)

    value = result.rows[0]["id"]
    assert isinstance(value, str)
    assert uuid.UUID(value)  # parses as a valid UUID string


def test_query_timeout(sales_dataset, monkeypatch):
    # Deterministic slow read-only query that needs no repeated table reference
    # and no blocked function: a recursive CTE that would have to generate a
    # billion rows. (pg_sleep is deliberately blocked by the validator as a DoS
    # primitive, and a 15-way CROSS JOIN of the same table is now rejected as a
    # row-multiplying self-join, so the query generates its own rows instead.)
    monkeypatch.setattr(get_settings(), "max_query_execution_seconds", 1)
    svc = SQLExecutionService()
    sql = (
        "WITH RECURSIVE seq(n) AS ("
        "SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < 1000000000"
        ") SELECT COUNT(*) AS n FROM seq"
    )

    with pytest.raises(SoulyError) as exc_info:
        svc.execute(sales_dataset, sql)
    assert exc_info.value.code == "QUERY_TIMEOUT"

    # The connection pool must still be usable afterward -- not left broken.
    result, _ = svc.execute(sales_dataset, f'SELECT COUNT(*) AS n FROM "{sales_dataset.table_name}"')
    assert result.rows[0]["n"] == 4


def test_self_join_blocked_before_execution(sales_dataset):
    """A self cross join would multiply COUNT(*) by the table's own row count;
    validation must stop it before it reaches the database."""
    svc = SQLExecutionService()
    table = sales_dataset.table_name

    with pytest.raises(SoulyError) as exc_info:
        svc.execute(sales_dataset, f'SELECT COUNT(*) AS n FROM "{table}" a CROSS JOIN "{table}" b')
    assert exc_info.value.code == "QUERY_EXECUTION_BLOCKED"

    result, _ = svc.execute(sales_dataset, f'SELECT COUNT(*) AS n FROM "{table}"')
    assert result.rows[0]["n"] == 4


def test_database_error_returns_execution_failed(sales_dataset):
    svc = SQLExecutionService()
    # Valid per our validator (single read-only SELECT against the right table),
    # but PostgreSQL itself rejects it at runtime.
    sql = f'SELECT 1/0 FROM "{sales_dataset.table_name}" LIMIT 1'

    with pytest.raises(SoulyError) as exc_info:
        svc.execute(sales_dataset, sql)
    assert exc_info.value.code == "QUERY_EXECUTION_FAILED"

    # Connection remains usable afterward.
    result, _ = svc.execute(sales_dataset, f'SELECT COUNT(*) AS n FROM "{sales_dataset.table_name}"')
    assert result.rows[0]["n"] == 4


def test_validation_bypass_impossible(sales_dataset):
    svc = SQLExecutionService()
    for bad_sql in [
        f'DELETE FROM "{sales_dataset.table_name}"',
        f'UPDATE "{sales_dataset.table_name}" SET revenue = 0',
        f'DROP TABLE "{sales_dataset.table_name}"',
        "SELECT * FROM users",
        "",
    ]:
        with pytest.raises(SoulyError) as exc_info:
            svc.execute(sales_dataset, bad_sql)
        assert exc_info.value.code == "QUERY_EXECUTION_BLOCKED"

    # None of the above ever touched the table -- still 4 rows.
    result, _ = svc.execute(sales_dataset, f'SELECT COUNT(*) AS n FROM "{sales_dataset.table_name}"')
    assert result.rows[0]["n"] == 4


def test_wrong_dataset_table_rejected(db_session, sales_dataset):
    other = DatasetIngestionService(db_session).ingest("other.csv", b"secret\nX\nY\n")
    svc = SQLExecutionService()

    with pytest.raises(SoulyError) as exc_info:
        # sales_dataset's expected table, but SQL referencing a *different* dataset's table
        svc.execute(sales_dataset, f'SELECT * FROM "{other.table_name}"')
    assert exc_info.value.code == "QUERY_EXECUTION_BLOCKED"


def test_read_only_transaction_rejects_write_even_if_somehow_validated(sales_dataset, monkeypatch):
    """Defense in depth: even if the AST validator were somehow bypassed, the
    database-level READ ONLY transaction independently blocks a write."""
    from app.services import sql_validation_service as validation_module

    class AlwaysValidResult:
        valid = True
        normalized_sql = f'DELETE FROM "{sales_dataset.table_name}"'

    monkeypatch.setattr(
        validation_module.SQLValidationService, "validate", lambda self, sql: AlwaysValidResult()
    )

    svc = SQLExecutionService()
    with pytest.raises(SoulyError) as exc_info:
        svc.execute(sales_dataset, "irrelevant, validator is mocked")
    assert exc_info.value.code == "QUERY_EXECUTION_FAILED"

    # Data must be untouched.
    monkeypatch.undo()
    result, _ = svc.execute(sales_dataset, f'SELECT COUNT(*) AS n FROM "{sales_dataset.table_name}"')
    assert result.rows[0]["n"] == 4
