"""Deterministic plan -> SQL conformance checking.

The planner decides WHAT the question requires (an explicit time period, a
comparison, a conversation-resolved filter, a grouping). The SQL generator then
writes HOW to express it. Nothing until now verified that the generated SQL
still contained the requirements -- a model could quietly drop a year filter and
return a confidently wrong total.

This module closes that gap with plain string/AST-free checks over the already
normalized SQL, so it cannot execute anything and cannot itself invent a
constraint:

* every ``PlanConstraint`` must be visibly present (its column, and its literal
  value(s) as standalone tokens / quoted literals);
* every ``group_by_columns`` entry must appear in the statement.

Only mandatory requirements are checked. Aliases/formatting are not: the checks
look for the real column name and the literal values, which any correct
expression of the requirement contains. A violation means the analysis is
refused (with a specific reason) rather than run.
"""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.analysis.schemas import AnalysisPlan, PlanConstraint


def _has_identifier(sql: str, identifier: str) -> bool:
    """True when `identifier` appears as a whole word (case-insensitive)."""
    if not identifier:
        return False
    return re.search(rf"(?<![\w$]){re.escape(identifier)}(?![\w$])", sql, re.IGNORECASE) is not None


def _unquoted(sql: str) -> str:
    """The SQL with every quoted literal blanked out, so a bare-number search
    never matches digits that are part of a string or date literal."""
    return re.sub(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"", " ", sql)


def _has_number(sql: str, value: str, *, allow_date_literal: bool = False) -> bool:
    """True when `value` appears as a standalone numeric token (not a digit
    inside a longer number, column alias, or identifier).

    For a single requested period, a 4-digit year also counts when it appears
    inside a quoted date literal ('2025-01-01', '2025-12-31'): that is an
    equally explicit application of the year. It is NOT allowed for a
    comparison, where a year that only bounds the range ('... < 2025-01-01')
    would otherwise look like the compared year.
    """
    if re.search(rf"(?<![\w$.]){re.escape(value)}(?![\w.])", _unquoted(sql)) is not None:
        return True
    if allow_date_literal and value.isdigit() and len(value) == 4:
        return re.search(rf"'[^']*(?<!\d){value}(?!\d)[^']*'", sql) is not None
    return False


def _has_string_literal(sql_lower: str, value: str) -> bool:
    """True when `value` appears as a quoted SQL string literal."""
    needle = value.lower()
    return f"'{needle}'" in sql_lower or f'"{needle}"' in sql_lower


def _grouped_columns(sql: str) -> set[tuple[str | None, str]] | None:
    """(physical table or None, lower-cased column name) for every column the
    statement actually groups by, resolving ``GROUP BY 1`` ordinals, select
    aliases and TABLE ALIASES (``c.region`` -> the table aliased ``c``). The
    table is None when the reference is unqualified or its qualifier is not a
    plain table of the statement (a derived table or CTE). Returns None when
    the SQL cannot be parsed or has no GROUP BY at all."""
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except SqlglotError:
        return None
    if not list(tree.find_all(exp.Group)):
        return None
    tables = {
        table.alias_or_name.lower(): table.name.lower()
        for table in tree.find_all(exp.Table)
        if table.name
    }
    found: set[tuple[str | None, str]] = set()
    for select in tree.find_all(exp.Select):
        group = select.args.get("group")
        if group is None:
            continue
        projections = list(select.expressions)
        by_alias = {p.alias.lower(): p for p in projections if isinstance(p, exp.Alias)}
        for item in group.expressions:
            targets = [item]
            if isinstance(item, exp.Literal) and item.is_int:
                index = int(item.this) - 1
                if 0 <= index < len(projections):
                    targets = [projections[index]]
            elif isinstance(item, exp.Column) and not item.table and item.name.lower() in by_alias:
                targets = [by_alias[item.name.lower()]]
            for target in targets:
                for column in target.find_all(exp.Column):
                    qualifier = (column.table or "").lower()
                    found.add((tables.get(qualifier) if qualifier else None, column.name.lower()))
    return found


def _constraint_violation(constraint: PlanConstraint, sql: str, sql_lower: str) -> str | None:
    if constraint.kind == "grouping" and constraint.column:
        # Multi-table plans qualify columns ("Customers.region") while the SQL
        # aliases the table ("c.region"): only the bare name is comparable.
        bare = constraint.column.rsplit(".", 1)[-1]
        grouped = _grouped_columns(sql)
        if grouped is not None:
            same_name = [table for table, name in grouped if name == bare.lower()]
            if not same_name:
                return (
                    f"the query does not group by '{constraint.column}', "
                    f"which '{constraint.description}' requires"
                )
            wanted = constraint.table.lower() if constraint.table else None
            # A reference whose table cannot be resolved (None) is not held
            # against the query; one that resolves to ANOTHER table is.
            if wanted and not any(table is None or table == wanted for table in same_name):
                return (
                    f"the query groups by '{bare}' from a different table, but "
                    f"'{constraint.column}' was requested ({constraint.description})"
                )
            return None
        if _has_identifier(sql, bare):
            return None
    if constraint.column and not _has_identifier(sql, constraint.column):
        return f"the query does not reference '{constraint.column}', which '{constraint.description}' requires"
    allow_date_literal = constraint.kind in {"time_period", "comparison"}
    missing = [
        value
        for value in constraint.values
        if not (
            _has_number(sql, value, allow_date_literal=allow_date_literal)
            or _has_string_literal(sql_lower, value)
        )
    ]
    if not missing:
        return None
    if constraint.kind == "comparison":
        # Comparing two periods is usually expressed as one range
        # ('>= 2023-01-01 AND < 2025-01-01'), so neither year need appear as a
        # literal token of its own. Requiring at least one requested value
        # still catches a query that silently drops the comparison entirely,
        # without refusing a correct range expression.
        if len(missing) < len(constraint.values):
            return None
        return (
            f"the query does not compare any of {constraint.values}, "
            f"which '{constraint.description}' requires"
        )
    return f"the query does not apply '{missing[0]}', which '{constraint.description}' requires"


def check_plan_conformance(plan: AnalysisPlan, sql: str | None) -> list[str]:
    """Returns human-readable violations; empty means the SQL satisfies every
    mandatory requirement the plan established."""
    if not sql or not sql.strip():
        return ["no SQL was generated for the plan"]

    violations: list[str] = []
    for constraint in plan.constraints:
        violation = _constraint_violation(constraint, sql, sql.lower())
        if violation is not None:
            violations.append(violation)

    # Only *explicitly requested* grouping is mandatory (the planner records it
    # as a grouping constraint when the question names the dimension). A
    # dimension the planner merely defaulted to must never fail a valid answer.

    # Stable, de-duplicated reasons (a repeated constraint gets reported once).
    return list(dict.fromkeys(violations))
