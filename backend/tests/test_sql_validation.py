"""Unit tests for SQLValidationService. No database needed -- the validator only
parses and inspects SQL text, it never executes anything or touches PostgreSQL.
"""

import pytest

from app.services.sql_validation_service import SQLValidationService, TablePolicy

TABLE = "souly_dataset_abc123"


@pytest.fixture()
def validator() -> SQLValidationService:
    return SQLValidationService(expected_table_name=TABLE)


# ------------------------------------------------------------------------ valid


def test_valid_simple_select(validator):
    result = validator.validate(f"SELECT SUM(revenue) FROM {TABLE}")
    assert result.valid is True
    assert result.validation_errors == []
    assert result.referenced_tables == [TABLE]
    assert result.normalized_sql


def test_valid_group_by(validator):
    result = validator.validate(f"SELECT region, SUM(revenue) FROM {TABLE} GROUP BY region")
    assert result.valid is True


def test_valid_cte(validator):
    sql = f"""
    WITH monthly AS (
        SELECT DATE_TRUNC('month', order_date) AS month, SUM(revenue) AS revenue
        FROM {TABLE}
        GROUP BY month
    )
    SELECT * FROM monthly
    """
    result = validator.validate(sql)
    assert result.valid is True
    # the CTE alias must not itself be reported as a referenced real table
    assert result.referenced_tables == [TABLE]


def test_valid_subquery_same_dataset(validator):
    sql = f"SELECT * FROM (SELECT region, SUM(revenue) FROM {TABLE} GROUP BY region) x"
    result = validator.validate(sql)
    assert result.valid is True
    assert result.referenced_tables == [TABLE]


def test_select_star_allowed(validator):
    result = validator.validate(f"SELECT * FROM {TABLE} LIMIT 50")
    assert result.valid is True


def test_order_by_and_limit_allowed(validator):
    result = validator.validate(f"SELECT region, SUM(revenue) AS r FROM {TABLE} GROUP BY region ORDER BY r DESC LIMIT 10")
    assert result.valid is True


def test_nested_limit_over_the_cap_is_rejected(validator):
    """A LIMIT inside a derived table cannot be used to bypass max_query_rows."""
    from app.config import get_settings

    over = get_settings().max_query_rows + 1000
    result = validator.validate(f"SELECT * FROM (SELECT * FROM {TABLE} LIMIT {over}) x")
    assert result.valid is False
    assert "QUERY_TOO_LARGE" in result.validation_errors


def test_nested_and_cte_limits_within_the_cap_are_allowed(validator):
    assert validator.validate(f"SELECT * FROM (SELECT * FROM {TABLE} LIMIT 10) x").valid is True
    assert validator.validate(
        f"WITH recent AS (SELECT * FROM {TABLE} LIMIT 5) SELECT COUNT(*) FROM recent"
    ).valid is True


# ---------------------------------------------------------------------- invalid


def test_insert_rejected(validator):
    result = validator.validate(f"INSERT INTO {TABLE} VALUES (1)")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_update_rejected(validator):
    result = validator.validate(f"UPDATE {TABLE} SET revenue = 0")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_delete_rejected(validator):
    result = validator.validate(f"DELETE FROM {TABLE}")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_drop_rejected(validator):
    result = validator.validate(f"DROP TABLE {TABLE}")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_alter_rejected(validator):
    result = validator.validate(f"ALTER TABLE {TABLE} ADD COLUMN x INT")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_truncate_rejected(validator):
    result = validator.validate(f"TRUNCATE {TABLE}")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_create_rejected(validator):
    result = validator.validate(f"CREATE TABLE evil (x INT)")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_grant_rejected(validator):
    result = validator.validate(f"GRANT SELECT ON {TABLE} TO PUBLIC")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_copy_rejected(validator):
    result = validator.validate(f"COPY {TABLE} TO '/tmp/x.csv'")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_call_rejected(validator):
    result = validator.validate("CALL some_procedure()")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_multiple_statements_rejected_select_then_drop(validator):
    result = validator.validate(f"SELECT * FROM {TABLE}; DROP TABLE {TABLE};")
    assert result.valid is False
    assert "MULTIPLE_STATEMENTS" in result.validation_errors


def test_multiple_statements_rejected_select_then_delete(validator):
    result = validator.validate(f"SELECT * FROM {TABLE}; DELETE FROM {TABLE};")
    assert result.valid is False
    assert "MULTIPLE_STATEMENTS" in result.validation_errors


def test_multiple_statements_rejected_even_if_both_select(validator):
    result = validator.validate(f"SELECT * FROM {TABLE}; SELECT * FROM {TABLE};")
    assert result.valid is False
    assert "MULTIPLE_STATEMENTS" in result.validation_errors


def test_wrong_table_rejected(validator):
    result = validator.validate("SELECT * FROM users")
    assert result.valid is False
    assert "INVALID_TABLE" in result.validation_errors


def test_non_public_schema_rejected(validator):
    result = validator.validate(f"SELECT * FROM evil.{TABLE}")
    assert result.valid is False
    assert "INVALID_TABLE" in result.validation_errors


def test_public_schema_is_allowed(validator):
    result = validator.validate(f"SELECT * FROM public.{TABLE}")
    assert result.valid is True


def test_select_into_rejected(validator):
    result = validator.validate(f"SELECT * INTO stolen FROM {TABLE}")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_data_modifying_cte_rejected(validator):
    result = validator.validate(
        f"WITH deleted AS (DELETE FROM {TABLE} RETURNING *) SELECT * FROM deleted"
    )
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


def test_row_locking_select_rejected(validator):
    result = validator.validate(f"SELECT * FROM {TABLE} FOR UPDATE")
    assert result.valid is False
    assert "NON_READ_ONLY" in result.validation_errors


@pytest.mark.parametrize("fn_call", ["nextval('s')", "setval('s', 2)", "pg_sleep(5)", "pg_advisory_lock(1)"])
def test_side_effect_functions_rejected(validator, fn_call):
    result = validator.validate(f"SELECT {fn_call}")
    assert result.valid is False
    assert "DANGEROUS_FUNCTION" in result.validation_errors


def test_another_dataset_table_rejected(validator):
    result = validator.validate("SELECT * FROM souly_dataset_other999")
    assert result.valid is False
    assert "INVALID_TABLE" in result.validation_errors


def test_information_schema_rejected(validator):
    result = validator.validate("SELECT * FROM information_schema.tables")
    assert result.valid is False
    assert "SYSTEM_TABLE_ACCESS" in result.validation_errors


def test_pg_catalog_rejected(validator):
    result = validator.validate("SELECT * FROM pg_catalog.pg_tables")
    assert result.valid is False
    assert "SYSTEM_TABLE_ACCESS" in result.validation_errors


def test_pg_toast_rejected(validator):
    result = validator.validate("SELECT * FROM pg_toast.pg_toast_12345")
    assert result.valid is False
    assert "SYSTEM_TABLE_ACCESS" in result.validation_errors


@pytest.mark.parametrize(
    "fn_call",
    [
        "pg_read_file('/etc/passwd')",
        "pg_read_binary_file('/etc/passwd')",
        "lo_import('/etc/passwd')",
        "lo_export(12345, '/tmp/x')",
        "dblink('host=evil.com', 'SELECT 1')",
        "dblink_connect('host=evil.com')",
        "set_config('log_statement', 'none', false)",
        "pg_terminate_backend(123)",
        "pg_ls_dir('/etc')",
        "pg_execute_server_program('id')",
    ],
)
def test_dangerous_functions_rejected(validator, fn_call):
    result = validator.validate(f"SELECT {fn_call}")
    assert result.valid is False
    assert "DANGEROUS_FUNCTION" in result.validation_errors


def test_empty_sql_rejected(validator):
    result = validator.validate("")
    assert result.valid is False
    assert "EMPTY_QUERY" in result.validation_errors


def test_whitespace_only_sql_rejected(validator):
    result = validator.validate("    \n\t  ")
    assert result.valid is False
    assert "EMPTY_QUERY" in result.validation_errors


def test_none_sql_rejected(validator):
    result = validator.validate(None)  # type: ignore[arg-type]
    assert result.valid is False
    assert "EMPTY_QUERY" in result.validation_errors


def test_invalid_sql_is_parse_error(validator):
    result = validator.validate("this is not valid $$$ sql at all (((")
    assert result.valid is False
    assert "PARSE_ERROR" in result.validation_errors


def test_structurally_broken_sql_is_parse_error(validator):
    result = validator.validate(f"SELECT * FROM {TABLE} WHERE (")
    assert result.valid is False
    assert "PARSE_ERROR" in result.validation_errors


# -------------------------------------------------------------------- normalize


def test_normalized_sql_preserves_semantics(validator):
    result = validator.validate(f"select   region,sum(revenue) as rev from {TABLE} GROUP by region")
    assert result.valid is True
    assert "SUM(revenue)" in result.normalized_sql
    assert TABLE in result.normalized_sql
    assert "GROUP BY" in result.normalized_sql


def test_trailing_semicolon_does_not_break_validation(validator):
    result = validator.validate(f"SELECT * FROM {TABLE};")
    assert result.valid is True


# ------------------------------------------------------------------ query size


def test_limit_within_max_rows_allowed(validator):
    result = validator.validate(f"SELECT * FROM {TABLE} LIMIT 100")
    assert result.valid is True


def test_limit_exceeding_max_rows_rejected(validator):
    result = validator.validate(f"SELECT * FROM {TABLE} LIMIT 99999999")
    assert result.valid is False
    assert "QUERY_TOO_LARGE" in result.validation_errors


def test_count_query_without_limit_not_penalized(validator):
    # COUNT(*) has no LIMIT and needs none -- must not be flagged QUERY_TOO_LARGE.
    result = validator.validate(f"SELECT COUNT(*) FROM {TABLE}")
    assert result.valid is True


# ------------------------------------------------------- repeated references


def test_self_join_on_true_rejected(validator):
    result = validator.validate(f"SELECT * FROM {TABLE} a JOIN {TABLE} b ON TRUE")
    assert result.valid is False
    assert "REPEATED_TABLE_REFERENCE" in result.validation_errors


def test_comma_self_join_rejected(validator):
    result = validator.validate(f"SELECT COUNT(*) FROM {TABLE} a, {TABLE} b")
    assert result.valid is False
    assert "REPEATED_TABLE_REFERENCE" in result.validation_errors


def test_non_equality_self_join_rejected(validator):
    result = validator.validate(f"SELECT * FROM {TABLE} a LEFT JOIN {TABLE} b ON a.revenue > b.revenue")
    assert result.valid is False
    assert "REPEATED_TABLE_REFERENCE" in result.validation_errors


def test_derived_table_self_join_rejected(validator):
    result = validator.validate(f"SELECT * FROM {TABLE} a JOIN (SELECT * FROM {TABLE}) b ON TRUE")
    assert result.valid is False
    assert "REPEATED_TABLE_REFERENCE" in result.validation_errors


def test_cross_join_chain_rejected(validator):
    # The shape the timeout test used to generate load: 15 references used to
    # inflate COUNT(*), and nothing in single-table mode constrained them.
    joins = " ".join(f"CROSS JOIN {TABLE} t{i}" for i in range(1, 16))
    result = validator.validate(f"SELECT COUNT(*) FROM {TABLE} t0 {joins}")
    assert result.valid is False
    assert "REPEATED_TABLE_REFERENCE" in result.validation_errors


def test_cte_built_on_dataset_table_remains_valid(validator):
    sql = f"""
    WITH monthly AS (
        SELECT DATE_TRUNC('month', order_date) AS month, SUM(revenue) AS revenue
        FROM {TABLE}
        GROUP BY month
    )
    SELECT * FROM monthly ORDER BY month
    """
    result = validator.validate(sql)
    assert result.valid is True
    assert result.validation_errors == []


def test_cte_joined_to_itself_is_not_a_repeated_dataset_reference(validator):
    # The dataset table itself appears once; the CTE is a separate row source.
    sql = f"""
    WITH monthly AS (SELECT DATE_TRUNC('month', order_date) AS month, SUM(revenue) AS revenue FROM {TABLE} GROUP BY month)
    SELECT a.month, a.revenue, b.revenue FROM monthly a JOIN monthly b ON a.month = b.month
    """
    result = validator.validate(sql)
    assert result.valid is True


def test_expression_subquery_on_same_table_remains_valid(validator):
    # Subqueries in WHERE add no rows to the outer query, so the common
    # "compare a row against the table's own average" pattern stays usable.
    sql = f"SELECT region, revenue FROM {TABLE} WHERE revenue > (SELECT AVG(revenue) FROM {TABLE})"
    result = validator.validate(sql)
    assert result.valid is True


# ------------------------------------------------------------------ isolation


def test_dataset_isolation_a_cannot_reference_b():
    validator_a = SQLValidationService(expected_table_name="souly_dataset_AAA")
    result = validator_a.validate("SELECT * FROM souly_dataset_BBB")
    assert result.valid is False
    assert "INVALID_TABLE" in result.validation_errors


def test_dataset_isolation_matching_table_is_valid():
    validator_a = SQLValidationService(expected_table_name="souly_dataset_AAA")
    result = validator_a.validate("SELECT COUNT(*) FROM souly_dataset_AAA")
    assert result.valid is True


def test_cte_alias_not_treated_as_external_table(validator):
    sql = f"""
    WITH recent AS (SELECT * FROM {TABLE} WHERE order_date > '2024-01-01')
    SELECT COUNT(*) FROM recent
    """
    result = validator.validate(sql)
    assert result.valid is True
    assert result.referenced_tables == [TABLE]


def test_subquery_referencing_wrong_table_rejected(validator):
    sql = "SELECT * FROM (SELECT * FROM users) x"
    result = validator.validate(sql)
    assert result.valid is False
    assert "INVALID_TABLE" in result.validation_errors


# -------------------------------------------------------------- multi-table mode


def _multi_table_validator() -> SQLValidationService:
    orders = TablePolicy(
        name="orders", alias=None, columns=frozenset({"id", "customer_id", "amount"})
    )
    customers = TablePolicy(
        name="customers", alias=None, columns=frozenset({"id", "name"})
    )
    return SQLValidationService(
        "orders",
        allowed_tables=[orders, customers],
        allowed_joins=[("orders", "customer_id", "customers", "id")],
    )


_SAFE_JOIN = "FROM orders o JOIN customers c ON o.customer_id = c.id"


def test_multi_table_order_by_select_alias_is_valid():
    # Regression: "total_revenue" is an output alias, not a profiling column.
    sql = (
        f"SELECT c.name, SUM(o.amount) AS total_revenue {_SAFE_JOIN} "
        "GROUP BY c.name ORDER BY total_revenue DESC"
    )
    result = _multi_table_validator().validate(sql)
    assert result.valid is True, result.validation_errors


def test_multi_table_group_by_select_alias_is_valid():
    sql = (
        "SELECT CASE WHEN o.amount > 100 THEN 'high' ELSE 'low' END AS band, "
        f"COUNT(*) {_SAFE_JOIN} GROUP BY band ORDER BY band"
    )
    result = _multi_table_validator().validate(sql)
    assert result.valid is True, result.validation_errors


def test_multi_table_alias_cannot_hide_an_unknown_where_column():
    # PostgreSQL does not resolve SELECT aliases in WHERE, so this must remain
    # an invalid column rather than being admitted by the alias exception.
    sql = f"SELECT SUM(o.amount) AS total {_SAFE_JOIN} WHERE total > 1 GROUP BY c.name"
    result = _multi_table_validator().validate(sql)
    assert result.valid is False
    assert "INVALID_COLUMN" in result.validation_errors


def test_multi_table_unknown_qualified_column_still_rejected():
    sql = f"SELECT c.missing_column {_SAFE_JOIN} GROUP BY c.name"
    result = _multi_table_validator().validate(sql)
    assert result.valid is False
    assert "INVALID_COLUMN" in result.validation_errors


def test_multi_table_qualified_columns_are_accepted():
    sql = f"SELECT o.id, c.name, SUM(o.amount) {_SAFE_JOIN} GROUP BY o.id, c.name"
    result = _multi_table_validator().validate(sql)
    assert result.valid is True, result.validation_errors


def test_multi_table_ambiguous_unqualified_column_rejected():
    # Both tables have `id`; leaving it unqualified is invalid SQL.
    sql = f"SELECT id {_SAFE_JOIN}"
    result = _multi_table_validator().validate(sql)
    assert result.valid is False
    assert "INVALID_COLUMN" in result.validation_errors


def test_multi_table_invalid_alias_rejected():
    sql = "SELECT nope.name FROM orders o JOIN customers c ON o.customer_id = c.id"
    result = _multi_table_validator().validate(sql)
    assert result.valid is False
    assert "INVALID_TABLE" in result.validation_errors


def test_multi_table_unverified_join_still_rejected():
    sql = "SELECT c.name FROM orders o JOIN customers c ON o.id = c.id"
    result = _multi_table_validator().validate(sql)
    assert result.valid is False
    assert "UNSAFE_JOIN" in result.validation_errors
