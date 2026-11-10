"""The authoritative security boundary between AI-generated SQL and any future
execution of it. The AI prompt (app/ai/prompts.py) is only a generation aid --
this validator does not trust it, and does not trust the SQL it produces.

Why a real parser and not regex/string matching: SQL can hide a dangerous
statement behind comments, string literals, quoted identifiers, or nesting that
a naive `"DROP" in sql` check would miss (or false-positive on, e.g. a column
literally named "dropdown_rate"). Every security decision here is made from the
parsed AST, never from searching the raw SQL text.

Parser: sqlglot (https://github.com/tobymao/sqlglot), with the "postgres" read
dialect. Chosen because it's a pure-Python, actively maintained SQL parser with
first-class PostgreSQL dialect support, full AST access (statement type,
table/function/subquery/CTE inspection), reliable multi-statement parsing, and
no external/native build dependency (unlike libpg_query-based parsers, which
need a C toolchain -- a real concern for a dev machine without one installed).
"""

import logging

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from dataclasses import dataclass

from app.config import get_settings
from app.schemas.sql_validation import SQLValidationResult

logger = logging.getLogger(__name__)

# AI-generated JOIN conditions are NEVER trusted: for multi-table queries the
# caller supplies the set of relationship-verified join column pairs (derived
# from ACCEPTED relationships only -- see app/data_models/join_path.py), and
# every equality in every ON clause must match one of them exactly. Missing or
# altered conditions are UNSAFE_JOIN, not a silent cross join.
_UNSAFE_JOIN = "UNSAFE_JOIN"

DIALECT = "postgres"

# Statement types that read data without ever modifying it. Anything that
# doesn't parse into one of these is rejected as NON_READ_ONLY -- this allow-list
# approach (rather than block-listing INSERT/UPDATE/DELETE/... by name) means an
# unrecognized or future statement type is rejected by default, not admitted.
_READ_ONLY_STATEMENT_TYPES = (exp.Select, exp.Union)

# Schemas that never belong to a Souly dataset table. Access is rejected even
# before checking against the expected table name, for a clearer error category.
_SYSTEM_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}

# Explicit, documented block-list of PostgreSQL functions that can reach the
# filesystem, run administrative/configuration actions, manipulate large objects,
# or otherwise act outside "read this one table's data". Not exhaustive by
# construction (PostgreSQL doesn't provide a closed list), but every function
# here is closely related to the categories called out in the spec: filesystem
# access, server-side file operations, command execution / external connections,
# configuration changes, large-object manipulation, and admin/backend control.
_DANGEROUS_FUNCTIONS = {
    # filesystem / server-side file access
    "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_ls_logdir", "pg_ls_waldir",
    "pg_ls_archive_statusdir", "pg_ls_tmpdir", "pg_stat_file",
    # large-object manipulation
    "lo_import", "lo_export", "lo_create", "lo_creat", "lo_unlink", "lo_open",
    "lo_write", "lo_read", "lo_put", "lo_get", "lo_from_bytea",
    # external connections / command execution
    "dblink", "dblink_connect", "dblink_connect_u", "dblink_exec", "dblink_send_query",
    "dblink_fdw_validator",
    # administrative / configuration / server control
    "pg_reload_conf", "pg_rotate_logfile", "set_config", "pg_terminate_backend",
    "pg_cancel_backend", "pg_create_restore_point", "pg_switch_wal", "pg_promote",
    "pg_backup_start", "pg_backup_stop", "pg_start_backup", "pg_stop_backup",
    "pg_execute_server_program", "pg_signal_backend",
}

_REASONS = {
    "EMPTY_QUERY": "The generated SQL is empty.",
    "PARSE_ERROR": "The SQL could not be parsed.",
    "MULTIPLE_STATEMENTS": "Only a single SQL statement is permitted.",
    "NON_READ_ONLY": "Only read-only SELECT queries are permitted.",
    "SYSTEM_TABLE_ACCESS": "The generated query attempts to access a PostgreSQL system schema.",
    "INVALID_TABLE": "The generated query references a table outside the selected dataset.",
    "DANGEROUS_FUNCTION": "The generated query calls a disallowed administrative or system function.",
    "QUERY_TOO_LARGE": "The requested LIMIT exceeds the maximum allowed row count.",
    "UNSAFE_JOIN": "The generated query contains a JOIN that does not correspond to a verified relationship.",
    "INVALID_COLUMN": "The generated query references a column that does not exist in the queried table(s).",
}


@dataclass(frozen=True)
class TablePolicy:
    """What one allowed physical table contributes to validation: its real
    name, the alias SQL may use for it, and the set of real column names (from
    profiling metadata). Column existence is enforced for multi-table queries
    (spec §17); alias-qualified references are matched against the alias map."""

    name: str
    alias: str | None
    columns: frozenset[str] | None = None

    @property
    def accepted_names(self) -> frozenset[str]:
        return frozenset({self.name.lower(), self.alias.lower()}) if self.alias else frozenset({self.name.lower()})


class SQLValidationService:
    """Validates one piece of SQL against exactly one expected (trusted) table
    name, or -- multi-table mode -- against a set of relationship-verified
    tables with enforced JOIN conditions.

    The caller resolves dataset_id -> Dataset.table_name itself; this service
    never resolves a table name on its own, and never accepts one that didn't
    come from that verified lookup. Multi-table policies come from the data
    model's ACCEPTED relationships (JoinPathResolver output), never from the AI.

    Single-table constructor kept byte-for-byte compatible: every existing
    caller (analyst.py, sql_execution_service.py, tests) passes one string.
    """

    def __init__(
        self,
        expected_table_name: str,
        allowed_tables: list[TablePolicy] | None = None,
        allowed_joins: list[tuple[str, str, str, str]] | None = None,
    ):
        self._expected_table = expected_table_name
        self._multi_table = allowed_tables is not None
        if allowed_tables is not None:
            self._tables = list(allowed_tables)
            # alias-or-name -> policy, for resolving "c.customer_id" references.
            self._by_ref: dict[str, TablePolicy] = {}
            for t in self._tables:
                self._by_ref[t.name.lower()] = t
                if t.alias:
                    self._by_ref[t.alias.lower()] = t
        else:
            self._tables = []
            self._by_ref = {}
        # {(source_table, source_column, target_table, target_column)} -- the
        # relationship-verified join conditions, in BOTH orientations. Values
        # are stringified defensively: callers may pass UUID dataset ids.
        self._allowed_joins: set[tuple[str, str, str, str]] = set()
        for (s_t, s_c, t_t, t_c) in allowed_joins or []:
            s_t, t_t = str(s_t).lower(), str(t_t).lower()
            self._allowed_joins.add((s_t, str(s_c).lower(), t_t, str(t_c).lower()))
            self._allowed_joins.add((t_t, str(t_c).lower(), s_t, str(s_c).lower()))

    def validate(self, sql: str) -> SQLValidationResult:
        if not sql or not sql.strip():
            return self._reject("EMPTY_QUERY")

        try:
            statements = [s for s in sqlglot.parse(sql, read=DIALECT) if s is not None]
        except SqlglotError:
            # Covers both ParseError (structurally invalid SQL) and TokenError
            # (e.g. unterminated string/dollar-quote) -- any malformed input that
            # keeps the parser from producing a usable AST is a PARSE_ERROR.
            return self._reject("PARSE_ERROR")

        if len(statements) == 0:
            return self._reject("EMPTY_QUERY")
        if len(statements) > 1:
            return self._reject("MULTIPLE_STATEMENTS")

        statement = statements[0]

        if not isinstance(statement, _READ_ONLY_STATEMENT_TYPES):
            return self._reject("NON_READ_ONLY")

        errors: list[str] = []
        referenced_tables = self._check_tables(statement, errors)
        self._check_dangerous_functions(statement, errors)
        self._check_result_size(statement, errors)
        if self._multi_table:
            # Alias resolution (spec §17: every JOIN must correspond to an
            # accepted relationship): the SQL may reference tables through
            # aliases ("FROM orders o JOIN customers c ON o.customer_id = ...").
            # Build alias_or_table -> physical-table map FIRST, so join and
            # column checks compare against physical table names. AI-declared
            # aliases can never widen the allowed set: an alias is only valid
            # if it was declared over a policy table, and it maps back to it.
            self._alias_map: dict[str, str] = {}
            for select in statement.find_all(exp.Select):
                for table in select.find_all(exp.Table):
                    physical = table.name.lower()
                    if physical in self._by_ref and table.alias:
                        self._alias_map[table.alias.lower()] = physical
            self._check_join_conditions(statement, errors)
            self._check_columns(statement, errors)

        if errors:
            # de-dupe while preserving first-seen order, for a stable primary reason
            errors = list(dict.fromkeys(errors))
            return SQLValidationResult(
                valid=False,
                reason=_REASONS.get(errors[0], "The generated query failed validation."),
                referenced_tables=referenced_tables,
                validation_errors=errors,
            )

        return SQLValidationResult(
            valid=True,
            reason=None,
            normalized_sql=statement.sql(dialect=DIALECT),
            referenced_tables=referenced_tables,
            validation_errors=[],
        )

    # ------------------------------------------------------------------ checks

    def _check_tables(self, statement: exp.Expression, errors: list[str]) -> list[str]:
        # CTE aliases must never be treated as external tables -- a `WITH monthly
        # AS (...) SELECT * FROM monthly` reference to "monthly" is not a real
        # table, even though sqlglot represents it as an exp.Table node too.
        cte_names = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}

        referenced_tables: list[str] = []
        for table in statement.find_all(exp.Table):
            if table.name.lower() in cte_names:
                continue

            schema = table.db
            if schema and schema.lower() in _SYSTEM_SCHEMAS:
                errors.append("SYSTEM_TABLE_ACCESS")
                continue

            referenced_tables.append(table.name)
            if self._multi_table:
                # The physical table name must be in the model's verified set.
                if table.name.lower() not in self._by_ref:
                    errors.append("INVALID_TABLE")
            elif table.name != self._expected_table:
                errors.append("INVALID_TABLE")

        return list(dict.fromkeys(referenced_tables))

    # ------------------------------------------------------- multi-table checks

    def _check_join_conditions(self, statement: exp.Expression, errors: list[str]) -> None:
        """Every JOIN's ON clause must equal (a conjunction of) relationship-
        verified column equalities. Anything else -- an ON comparing different
        columns, an ON TRUE, or a comma cross join -- is UNSAFE_JOIN. A JOIN
        with no ON at all is UNSAFE_JOIN for inner/left/right (a silent cross
        join); FULL JOIN without ON is rejected too for the same reason."""
        # Comma joins (SELECT ... FROM a, b) are cross joins with no condition:
        # reject outright -- none of our join paths ever produce one.
        for select in statement.find_all(exp.Select):
            from_clause = select.args.get("from")
            if from_clause is None:
                continue
            joins = select.args.get("joins") or []
            for join in joins:
                self._check_one_join(join, errors)

    def _resolve_table_ref(self, ref: str) -> str | None:
        """Maps a column's qualifier (alias or table name) to the physical
        table it references. Returns None for unknown qualifiers."""
        ref = ref.lower()
        return self._alias_map.get(ref) or (ref if ref in self._by_ref else None)

    def _check_one_join(self, join: exp.Join, errors: list[str]) -> None:
        on = join.args.get("on")
        if on is None:
            errors.append(_UNSAFE_JOIN)
            return
        # Collect the equality pairs ANDed together in the ON expression.
        pairs: list[tuple[str, str, str, str]] = []
        for eq in on.find_all(exp.EQ):
            left, right = eq.this, eq.expression
            col_a = self._qualified_column(left)
            col_b = self._qualified_column(right)
            if col_a is None or col_b is None:
                errors.append(_UNSAFE_JOIN)
                return
            (table_a, column_a), (table_b, column_b) = col_a, col_b
            if table_a is None or table_b is None:
                # An unqualified equality (ON x = y) cannot be proven to bind
                # to verified tables -- reject rather than resolve heuristically.
                errors.append(_UNSAFE_JOIN)
                return
            phys_a, phys_b = self._resolve_table_ref(table_a), self._resolve_table_ref(table_b)
            if phys_a is None or phys_b is None:
                errors.append("INVALID_TABLE")
                return
            pairs.append((phys_a, column_a, phys_b, column_b))

        if not pairs:
            # ON with no equality (e.g. ON a.flag) -- not a verified join.
            errors.append(_UNSAFE_JOIN)
            return

        for pair in pairs:
            if pair not in self._allowed_joins:
                errors.append(_UNSAFE_JOIN)
                return

        # Any non-equality boolean logic in ON (OR, NOT, functions) beyond the
        # conjunction of equalities is not a verified relationship condition.
        # Column leaves are trusted only because each equality pair above was
        # already matched against the accepted-relationship allow-list.
        allowed_nodes = (exp.EQ, exp.Paren, exp.And)
        for node in on.walk():
            if isinstance(node, (exp.Column, exp.Identifier, exp.Literal)):
                continue
            if not isinstance(node, allowed_nodes):
                errors.append(_UNSAFE_JOIN)
                return

    @staticmethod
    def _qualified_column(node: exp.Expression) -> tuple[str | None, str | None] | None:
        """Extracts (table_ref, column_name) from a column reference; table_ref
        is None for unqualified columns. Returns None for non-column operands."""
        if not isinstance(node, exp.Column):
            return None
        table_ref = node.table
        column_name = node.name
        return (table_ref or None, column_name)

    def _check_columns(self, statement: exp.Expression, errors: list[str]) -> None:
        """Column-existence check (spec §17) for multi-table queries: every
        qualified column reference must name a real profiling column of the
        referenced table (or its alias). Unqualified references are resolved
        against the query's table set and rejected only when they match NO
        table -- exact binding is the executor's/PG's job, ambiguity is caught
        by unique-enough aliases in practice."""
        for column in statement.find_all(exp.Column):
            column_name = column.name.lower()
            table_ref = (column.table or "").lower()
            if table_ref:
                physical = self._resolve_table_ref(table_ref)
                if physical is None:
                    errors.append("INVALID_TABLE")
                    return
                policy = self._by_ref[physical]
                if policy.columns is not None and column_name not in policy.columns:
                    errors.append("INVALID_COLUMN")
                    return
            else:
                known = [
                    p for p in self._tables
                    if p.columns is None or column_name in p.columns
                ]
                if not known:
                    errors.append("INVALID_COLUMN")
                    return

    def _check_dangerous_functions(self, statement: exp.Expression, errors: list[str]) -> None:
        # Every function in the block-list is PostgreSQL-specific/administrative,
        # so sqlglot parses all of them as exp.Anonymous (it has no built-in
        # Func subclass for any of them) -- this covers the whole list without
        # needing to separately handle sqlglot's named Func subclasses.
        for func in statement.find_all(exp.Anonymous):
            if (func.name or "").lower() in _DANGEROUS_FUNCTIONS:
                errors.append("DANGEROUS_FUNCTION")

    def _check_result_size(self, statement: exp.Expression, errors: list[str]) -> None:
        # We do not inject a LIMIT (that can silently change the meaning of an
        # aggregate query), we only reject a query that explicitly asks for more
        # rows than the configured ceiling. A query with no LIMIT at all is left
        # to the executor (a later phase) to cap.
        limit = statement.args.get("limit") if isinstance(statement, exp.Select) else None
        if limit is None:
            return
        value = limit.expression
        if isinstance(value, exp.Literal) and value.is_number:
            try:
                if int(value.this) > get_settings().max_query_rows:
                    errors.append("QUERY_TOO_LARGE")
            except (TypeError, ValueError):
                pass

    def _reject(self, code: str) -> SQLValidationResult:
        return SQLValidationResult(valid=False, reason=_REASONS[code], validation_errors=[code])
