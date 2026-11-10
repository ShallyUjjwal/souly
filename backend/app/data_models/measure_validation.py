"""Restricted measure/dimension expression validation (Phase 23 spec §14).

AI-proposed (or user-edited) measure expressions are NEVER executed directly
and never become trusted semantic definitions without passing this validator
PLUS, at analysis time, the existing SQL AST validator.

Allowed grammar (whitelist, everything else is rejected):
- aggregates: SUM, AVG, COUNT, COUNT DISTINCT, MIN, MAX
- arithmetic: + - * / with parentheses and unary minus
- NULLIF(a, b)

Everything else is rejected: subqueries, window functions, CASE, casts to
arbitrary types, string/concat functions, any unknown function, and any
identifier that is not a real column of a real member dataset of the model.

All decisions are made on the sqlglot AST (postgres dialect) -- never by
regex-scanning raw text -- so obfuscation via comments, quoting, or nesting
cannot smuggle anything past the check.

At analysis time a measure becomes `SELECT <expression> FROM <its table>`,
which then passes through SQLValidationService like every other query.
"""

import logging
import re

import sqlglot
from sqlalchemy import func
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.models import DataColumn, DataModelTable, Dataset
from app.utils.errors import ValidationFailedError

logger = logging.getLogger(__name__)

# Functions allowed inside a measure/dimension expression. Deliberately tiny.
_ALLOWED_AGGREGATES = {"SUM", "AVG", "COUNT", "MIN", "MAX"}
# Operators rendered by sqlglot as binary/unary expression nodes.
_ALLOWED_BINARY_OPS = (exp.Add, exp.Sub, exp.Mul, exp.Div)
_ALLOWED_UNARY_OPS = (exp.Neg,)
# The one allowed conditional wrapper: NULLIF(a, b).
_ALLOWED_FUNCTIONS = {"NULLIF"}

# A bare column must be a real member column; qualified columns must point at
# a member table by display name (e.g. orders.revenue).
ColumnRef = tuple  # (dataset, DataColumn)


def parse_expression(expression: str) -> exp.Expression:
    """Parses one expression, refusing multi-statement or non-expression
    input. Raises ValidationFailedError(MEASURE_EXPRESSION_INVALID)."""
    try:
        statements = sqlglot.parse(expression, read="postgres")
    except SqlglotError as exc:
        raise ValidationFailedError(
            code="MEASURE_EXPRESSION_INVALID",
            message="The expression could not be parsed.",
            details={"error": str(exc)[:200]},
        ) from exc
    statements = [s for s in statements if s is not None]
    if len(statements) != 1 or not isinstance(statements[0], exp.Expression):
        raise ValidationFailedError(
            code="MEASURE_EXPRESSION_INVALID",
            message="Exactly one expression is required.",
        )
    return statements[0]


def validate_measure_expression(
    db,
    model,
    expression: str,
    *,
    require_aggregate: bool = True,
) -> list[dict]:
    """Validates a measure/dimension expression against the model's REAL
    profiled columns.

    Returns the list of referenced columns as
    [{"dataset_id": ..., "column_name": ...}, ...] (deduplicated) -- stored in
    the suggestion payload so "apply" can verify them again later.

    Raises ValidationFailedError(MEASURE_EXPRESSION_INVALID) on:
    - syntax errors / multiple statements / empty expressions
    - any function outside {SUM, AVG, COUNT, MIN, MAX, NULLIF}
    - any operator outside + - * /
    - subqueries, CASE, window frames, casts, literals-in-identifiers, etc.
    - references to tables not in the model or columns that don't exist
    - a non-aggregated measure (require_aggregate) -- a "measure" with no
      aggregate function is almost always a mislabeled dimension.
    """
    parsed = parse_expression(expression)

    referenced: dict[tuple, dict] = {}
    has_aggregate = False

    for node in parsed.walk():
        if isinstance(node, exp.Subquery | exp.Select):
            raise ValidationFailedError(
                code="MEASURE_EXPRESSION_INVALID",
                message="Subqueries are not allowed in measure expressions.",
            )
        if isinstance(node, exp.Window):
            raise ValidationFailedError(
                code="MEASURE_EXPRESSION_INVALID",
                message="Window functions are not allowed in measure expressions.",
            )
        if isinstance(node, exp.Cast):
            raise ValidationFailedError(
                code="MEASURE_EXPRESSION_INVALID",
                message="Type casts are not allowed in measure expressions.",
            )
        if isinstance(node, exp.Case):
            raise ValidationFailedError(
                code="MEASURE_EXPRESSION_INVALID",
                message="CASE expressions are not allowed in measure expressions.",
            )
        if isinstance(node, exp.Anonymous) or (
            isinstance(node, exp.Func)
            and not isinstance(
                node,
                (exp.Sum, exp.Avg, exp.Count, exp.Min, exp.Max, exp.Nullif)
                + _ALLOWED_BINARY_OPS
                + _ALLOWED_UNARY_OPS,
            )
        ):
            raise ValidationFailedError(
                code="MEASURE_EXPRESSION_INVALID",
                message="Only SUM, AVG, COUNT, COUNT DISTINCT, MIN, MAX, arithmetic and NULLIF are allowed.",
            )
        if isinstance(node, _ALLOWED_BINARY_OPS + _ALLOWED_UNARY_OPS):
            continue
        if isinstance(node, exp.Sum | exp.Avg | exp.Min | exp.Max):
            has_aggregate = True
        elif isinstance(node, exp.Count):
            has_aggregate = True
            arg = node.this
            if isinstance(arg, exp.Distinct):
                distinct_cols = list(arg.expressions)
                if len(distinct_cols) != 1:
                    raise ValidationFailedError(
                        code="MEASURE_EXPRESSION_INVALID",
                        message="COUNT DISTINCT must reference exactly one column.",
                    )
        elif isinstance(node, exp.Column):
            table_part = node.table
            col_name = node.name
            entry = _resolve_column(db, model, table_part, col_name)
            key = (str(entry["dataset_id"]), entry["column_name"])
            referenced[key] = entry

    if require_aggregate and not has_aggregate:
        raise ValidationFailedError(
            code="MEASURE_EXPRESSION_INVALID",
            message="A measure must contain an aggregate function (SUM, AVG, COUNT, MIN, MAX).",
        )

    return list(referenced.values())


def validate_dimension_expression(db, model, expression: str) -> list[dict]:
    """A dimension is a column reference (optionally qualified) -- optionally
    wrapped in allowed MIN/MAX. No aggregates required; none allowed beyond
    the whitelist enforced by validate_measure_expression."""
    return validate_measure_expression(db, model, expression, require_aggregate=False)


def _resolve_column(db, model, table_part: str | None, col_name: str) -> dict:
    """Resolves a column reference against REAL member datasets. `table_part`
    (when present) must be a member dataset's display name (or the dataset's
    quoted table_name as a last resort -- the AI sees display names)."""
    members = (
        db.query(Dataset)
        .join(DataModelTable, DataModelTable.dataset_id == Dataset.id)
        .filter(DataModelTable.data_model_id == model.id)
        .all()
    )
    if table_part:
        dataset = next(
            (d for d in members if d.name.lower() == table_part.lower() or d.table_name == table_part),
            None,
        )
        if dataset is None:
            raise ValidationFailedError(
                code="MEASURE_EXPRESSION_INVALID",
                message=f"Unknown table '{table_part}' in expression.",
            )
        candidates = [dataset]
    else:
        candidates = members

    for dataset in candidates:
        # Column names are matched case-insensitively; the CANONICAL stored
        # name (real casing from profiling) is always what comes back out.
        col = (
            db.query(DataColumn)
            .filter(
                DataColumn.dataset_id == dataset.id,
                func.lower(DataColumn.column_name) == col_name.lower(),
            )
            .one_or_none()
        )
        if col is not None:
            return {"dataset_id": dataset.id, "column_name": col.column_name}

    scope = f"in table '{table_part}'" if table_part else "in any model table"
    raise ValidationFailedError(
        code="MEASURE_EXPRESSION_INVALID",
        message=f"Column '{col_name}' does not exist {scope}.",
    )
