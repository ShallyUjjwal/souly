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
import re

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

# Single-table mode has no relationship allow-list to constrain a join against
# the dataset table itself, so a second reference in the same FROM/JOIN graph is
# a self-join or cross join that can multiply rows and inflate every aggregate
# computed over them.
_REPEATED_TABLE_REFERENCE = "REPEATED_TABLE_REFERENCE"

DIALECT = "postgres"

# Statement types that read data without ever modifying it. Anything that
# doesn't parse into one of these is rejected as NON_READ_ONLY -- this allow-list
# approach (rather than block-listing INSERT/UPDATE/DELETE/... by name) means an
# unrecognized or future statement type is rejected by default, not admitted.
_READ_ONLY_STATEMENT_TYPES = (exp.Select, exp.Union)
_MUTATING_NODE_TYPES = (exp.Insert, exp.Update, exp.Delete, exp.Merge)

# Schemas that never belong to a Souly dataset table. Access is rejected even
# before checking against the expected table name, for a clearer error category.
_SYSTEM_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}
# Only the application schema is allowed. PostgreSQL resolves unqualified names
# through search_path; the executor pins search_path to public, and explicit
# references to any other schema are rejected here.
_ALLOWED_SCHEMAS = {"public"}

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
    # sequence/session side effects (read-only transactions do not make these
    # side-effect free) and denial-of-service helpers
    "nextval", "setval", "currval", "lastval",
    "pg_sleep", "pg_sleep_for", "pg_sleep_until",
    "pg_advisory_lock", "pg_advisory_xact_lock", "pg_try_advisory_lock",
    "pg_try_advisory_xact_lock", "pg_advisory_unlock", "pg_advisory_unlock_all",
    # Functions that run a SQL *string* or serialize whole relations. The
    # relation they read never appears in the AST as a table reference, so the
    # table allow-list cannot see it: `SELECT query_to_xml('SELECT password_hash
    # FROM users', ...) FROM <dataset>` would otherwise read password hashes,
    # refresh-token hashes or another workspace's dataset. The *_to_xml family
    # is also caught by pattern below; listed here so the intent is explicit.
    "query_to_xml", "query_to_xmlschema", "query_to_xml_and_xmlschema",
    "table_to_xml", "table_to_xmlschema", "table_to_xml_and_xmlschema",
    "cursor_to_xml", "cursor_to_xmlschema",
    "schema_to_xml", "schema_to_xmlschema", "schema_to_xml_and_xmlschema",
    "database_to_xml", "database_to_xmlschema", "database_to_xml_and_xmlschema",
    "ts_stat", "ts_rewrite",
    # Server configuration, object discovery and connection metadata.
    "current_setting", "current_database", "current_schemas",
    "inet_server_addr", "inet_server_port", "inet_client_addr", "inet_client_port",
    "obj_description", "col_description", "shobj_description",
    "version",
}

# Whole families that never belong in a dataset analysis: every PostgreSQL
# administrative/catalog helper (pg_*), large objects (lo_*), remote access
# (dblink*, http* from the pgsql-http extension), transaction ids (txid_*),
# privilege probes (has_*_privilege) and catalog lookups (to_reg*).
_DANGEROUS_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink", "http", "txid_", "has_", "to_reg")
# Any XML serializer of a query, cursor, table, schema or database.
_DANGEROUS_FUNCTION_PATTERN = re.compile(r"_to_xml(schema)?$|_and_xmlschema$")


def _is_dangerous_function_name(name: str) -> bool:
    lowered = name.strip().strip('"').lower()
    return (
        lowered in _DANGEROUS_FUNCTIONS
        or lowered.startswith(_DANGEROUS_FUNCTION_PREFIXES)
        or _DANGEROUS_FUNCTION_PATTERN.search(lowered) is not None
    )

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
    _REPEATED_TABLE_REFERENCE: (
        "The generated query references the dataset table more than once, which can duplicate "
        "rows and distort aggregates. Aggregate the table once, or build on a common table expression."
    ),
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
        self._check_read_only_semantics(statement, errors)
        referenced_tables = self._check_tables(statement, errors)
        self._check_repeated_dataset_references(statement, errors)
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

    def _check_read_only_semantics(self, statement: exp.Expression, errors: list[str]) -> None:
        """Reject SELECT forms that still mutate state or lock rows. The
        executor's read-only transaction is a second defense, not a substitute
        for telling the user their query was rejected as unsafe."""
        for select in statement.find_all(exp.Select):
            if select.args.get("into") is not None:
                errors.append("NON_READ_ONLY")
            if select.args.get("locks"):
                errors.append("NON_READ_ONLY")
        # PostgreSQL permits data-modifying CTEs whose top-level node is a
        # SELECT. The read-only transaction would reject them at execution,
        # but validation must reject them too rather than relying on that
        # second line of defense.
        for node in statement.walk():
            if isinstance(node, _MUTATING_NODE_TYPES):
                errors.append("NON_READ_ONLY")

    def _check_tables(self, statement: exp.Expression, errors: list[str]) -> list[str]:
        # CTE aliases must never be treated as external tables -- a `WITH monthly
        # AS (...) SELECT * FROM monthly` reference to "monthly" is not a real
        # table, even though sqlglot represents it as an exp.Table node too.
        cte_names = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}

        referenced_tables: list[str] = []
        for table in statement.find_all(exp.Table):
            if table.name.lower() in cte_names:
                continue

            if getattr(table, "catalog", None):
                errors.append("INVALID_TABLE")
                continue
            schema = table.db
            if schema and schema.lower() in _SYSTEM_SCHEMAS:
                errors.append("SYSTEM_TABLE_ACCESS")
                continue
            if schema and schema.lower() not in _ALLOWED_SCHEMAS:
                errors.append("INVALID_TABLE")
                continue

            referenced_tables.append(table.name)
            if self._multi_table:
                # The physical table name must be in the model's verified set.
                if table.name.lower() not in self._by_ref:
                    errors.append("INVALID_TABLE")
            elif table.name != self._expected_table:
                errors.append("INVALID_TABLE")

        return list(dict.fromkeys(referenced_tables))

    def _check_repeated_dataset_references(self, statement: exp.Expression, errors: list[str]) -> None:
        """Single-table mode: the dataset table may appear at most once in any
        one FROM/JOIN graph.

        A second reference is a self-join or cross join with no
        relationship-verified condition (that allow-list only exists in
        multi-table mode), so it silently multiplies rows and inflates every
        aggregate over them -- e.g. SUM over a 15-way CROSS JOIN of the same
        table. Derived tables are part of the enclosing FROM graph on purpose:
        `FROM t a JOIN (SELECT ... FROM t) b` multiplies exactly like
        `FROM t a JOIN t b`. Expression subqueries (WHERE/HAVING/SELECT list)
        are not counted: they add no rows to the outer query, so patterns like
        `WHERE revenue > (SELECT AVG(revenue) FROM t)` stay usable.

        CTE references are never counted, so `WITH m AS (SELECT ... FROM t)
        SELECT * FROM m` remains valid.
        """
        if self._multi_table:
            # Multi-table mode enforces verified join conditions instead; the
            # allow-list already rejects every self-join it hasn't proven.
            return
        cte_names = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}
        expected_table = self._expected_table.lower()
        for select in statement.find_all(exp.Select):
            if self._from_graph_reference_count(select, expected_table, cte_names) > 1:
                errors.append(_REPEATED_TABLE_REFERENCE)
                return

    @staticmethod
    def _from_graph_reference_count(
        select: exp.Select, expected_table: str, cte_names: set[str]
    ) -> int:
        """How many times `expected_table` appears in one SELECT's FROM/JOIN
        clause, including tables inside derived tables (which are the same row
        source graph), but not CTE definitions or expression subqueries."""
        sources: list[exp.Expression] = []
        from_clause = select.args.get("from")
        if from_clause is not None:
            sources.append(from_clause)
        sources.extend(select.args.get("joins") or [])

        count = 0
        for source in sources:
            for table in source.find_all(exp.Table):
                name = table.name.lower()
                if name == expected_table and name not in cte_names:
                    count += 1
        return count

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

    @staticmethod
    def _select_aliases(select: exp.Select) -> set[str]:
        """Output aliases of one SELECT (``SUM(amount) AS total`` -> total)."""
        return {
            projection.alias.lower()
            for projection in select.expressions
            if isinstance(projection, exp.Alias) and projection.alias
        }

    @staticmethod
    def _is_select_alias_reference(column: exp.Column) -> bool:
        """True for an alias used where PostgreSQL resolves output names.

        ``ORDER BY total`` / ``GROUP BY band`` / ``HAVING total > 1`` are valid
        SQL even though ``total`` is not a physical column. The same name in
        WHERE is not (PostgreSQL rejects it), so it must still be checked.
        """
        node = column.parent
        while node is not None and not isinstance(node, exp.Select):
            if isinstance(node, (exp.Order, exp.Group, exp.Having)):
                return True
            node = node.parent
        return False

    def _check_columns(self, statement: exp.Expression, errors: list[str]) -> None:
        """Column-existence check (spec §17) for multi-table queries: every
        qualified column reference must name a real profiling column of the
        referenced table (or its alias). Unqualified references are resolved
        against the query's table set and rejected only when they match NO
        table -- exact binding is the executor's/PG's job, ambiguity is caught
        by unique-enough aliases in practice. Output aliases referenced in
        ORDER BY / GROUP BY / HAVING are valid SQL and are not physical
        columns, so they are accepted without weakening source-column checks."""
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
                select = column.find_ancestor(exp.Select)
                if (
                    select is not None
                    and self._is_select_alias_reference(column)
                    and column_name in self._select_aliases(select)
                ):
                    continue
                known = [
                    p for p in self._tables
                    if p.columns is None or column_name in p.columns
                ]
                # No matching table -> unknown column. More than one -> the
                # reference is ambiguous in PostgreSQL (e.g. both tables have
                # `id`), so reject it here instead of deferring to execution.
                if len(known) != 1:
                    errors.append("INVALID_COLUMN")
                    return

    def _check_dangerous_functions(self, statement: exp.Expression, errors: list[str]) -> None:
        # Every function node is inspected -- sqlglot's unknown-function nodes
        # (exp.Anonymous / anonymous aggregates) by their literal name, and its
        # named Func subclasses by their SQL name -- wherever it appears:
        # select list, FROM/LATERAL, WHERE, nested inside another call, quoted
        # or not.
        for func in statement.find_all(exp.Func):
            if _is_dangerous_function_name(self._function_name(func)):
                errors.append("DANGEROUS_FUNCTION")
            # `pg_catalog.lower(x)` / `public.f(x)`: a schema-qualified call can
            # reach functions outside the analysis vocabulary (or a shadowing
            # one) and is never needed for a dataset query.
            parent = func.parent
            if isinstance(parent, exp.Dot) and parent.expression is func:
                errors.append("DANGEROUS_FUNCTION")

    @staticmethod
    def _function_name(func: exp.Func) -> str:
        if type(func).__name__.startswith("Anonymous"):
            this = func.args.get("this")
            if isinstance(this, exp.Expression):
                return this.name or ""
            return str(this or "")
        return func.sql_name()

    def _check_result_size(self, statement: exp.Expression, errors: list[str]) -> None:
        # We do not inject a LIMIT (that can silently change the meaning of an
        # aggregate query), we only reject a query that explicitly asks for more
        # rows than the configured ceiling. A query with no LIMIT at all is left
        # to the executor to cap.
        #
        # Every SELECT (and a set operation's own LIMIT) is checked, not just the
        # top-level one: `SELECT * FROM (SELECT ... LIMIT 11000) x` would
        # otherwise sail past the ceiling while still making the database
        # materialize 11,000 rows. Legitimate smaller subquery limits -- the
        # usual "latest N per group" pattern -- stay allowed.
        ceiling = get_settings().max_query_rows
        candidates = [statement, *statement.find_all(exp.Select)]
        for node in candidates:
            limit = node.args.get("limit")
            if limit is None:
                continue
            value = limit.expression
            if isinstance(value, exp.Literal) and value.is_number:
                try:
                    if int(value.this) > ceiling:
                        errors.append("QUERY_TOO_LARGE")
                        return
                except (TypeError, ValueError):
                    pass

    def _reject(self, code: str) -> SQLValidationResult:
        return SQLValidationResult(valid=False, reason=_REASONS[code], validation_errors=[code])
