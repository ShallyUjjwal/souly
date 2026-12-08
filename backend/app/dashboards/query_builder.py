"""Deterministic SQL builder for dashboard widgets.

This is deliberately not an LLM SQL path. A dashboard widget is a small,
validated specification (metric, aggregation, dimension, time bucket, filters).
The builder maps that specification onto one safe PostgreSQL SELECT against the
selected dataset's physical table, then hands it to the existing
SQLValidationService and SQLExecutionService.

Safety properties:
- identifiers come only from the dataset profile, never from the browser or AI;
- filter values are rendered as escaped SQL literals, never concatenated raw;
- only the allow-listed aggregate functions and DATE_TRUNC are emitted;
- the generated SQL still passes through SQLGlot validation and the read-only
  executor, exactly like an AI-generated analysis.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlglot import exp

from app.analysis.schemas import AnalysisPlan
from app.analysis.types import AnalysisType, TimeGranularity
from app.config import get_settings
from app.dashboards.schemas import DashboardFilter, DashboardWidgetSpec
from app.models import Dataset
from app.schemas.profile import ColumnProfile, DatasetProfileData
from app.utils.errors import ValidationFailedError
from app.utils.sql_identifiers import quote_identifier

_NUMERIC_TYPES = {"integer", "float", "numeric"}
_DATE_TYPES = {"date", "datetime"}
_ALLOWED_AGGREGATIONS = {"sum", "avg", "count", "count_distinct", "min", "max"}
_DERIVED = {"profit", "margin"}
_MAX_FILTERS = 20
_MAX_IN_VALUES = 50
_MAX_LIMIT = 200

_GRANULARITY = {
    "day": "day",
    "week": "week",
    "month": "month",
    "quarter": "quarter",
    "year": "year",
}

_ANALYSIS_GRANULARITY = {
    "day": TimeGranularity.DAY,
    "week": TimeGranularity.WEEK,
    "month": TimeGranularity.MONTH,
    "quarter": TimeGranularity.QUARTER,
    "year": TimeGranularity.YEAR,
}


@dataclass(frozen=True)
class WidgetQuery:
    sql: str
    plan: AnalysisPlan
    question: str
    metric_alias: str
    group_alias: str | None


def _fail(code: str, message: str, **details: Any) -> None:
    raise ValidationFailedError(code=code, message=message, details=details)


def _columns(profile: DatasetProfileData) -> dict[str, ColumnProfile]:
    return {column.name: column for column in profile.column_profiles}


def _require_column(columns: dict[str, ColumnProfile], name: str | None, *, code: str, label: str) -> ColumnProfile:
    if not name or name not in columns:
        _fail(code, f"{label} '{name or ''}' is not a column in this dataset.", column=name)
    return columns[name]


def _is_numeric(column: ColumnProfile) -> bool:
    return column.type in _NUMERIC_TYPES


def _is_date(column: ColumnProfile) -> bool:
    return column.type in _DATE_TYPES


def _sql_literal(value: Any, column: ColumnProfile) -> str:
    """Render one validated filter value as an escaped PostgreSQL literal.

    The column type determines the accepted Python type. Strings are escaped by
    SQLGlot itself, so quotes, comments and semicolons inside a value remain data
    and can never become SQL syntax.
    """
    if value is None:
        _fail("INVALID_WIDGET_FILTER", "A filter value is required for this operator.", column=column.name)
    if isinstance(value, bool):
        if column.type != "boolean":
            _fail("INVALID_WIDGET_FILTER", f"Filter on '{column.name}' expects a {column.type} value.", column=column.name)
        return "TRUE" if value else "FALSE"
    if _is_numeric(column):
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            _fail("INVALID_WIDGET_FILTER", f"Filter on '{column.name}' expects a number.", column=column.name)
        number = float(value)
        if not math.isfinite(number):
            _fail("INVALID_WIDGET_FILTER", f"Filter on '{column.name}' must be a finite number.", column=column.name)
        return exp.Literal.number(value).sql(dialect="postgres")
    if isinstance(value, (dict, list, tuple)):
        _fail("INVALID_WIDGET_FILTER", f"Filter on '{column.name}' expects a single value.", column=column.name)
    text = str(value)
    if len(text) > 500:
        _fail("INVALID_WIDGET_FILTER", f"Filter value for '{column.name}' is too long.", column=column.name)
    if _is_date(column):
        try:
            datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                date.fromisoformat(text)
            except ValueError:
                _fail(
                    "INVALID_WIDGET_FILTER",
                    f"Filter on '{column.name}' expects an ISO date, for example 2024-01-31.",
                    column=column.name,
                )
    return exp.Literal.string(text).sql(dialect="postgres")


def _filter_sql(filter_spec: DashboardFilter, columns: dict[str, ColumnProfile]) -> str:
    column = _require_column(columns, filter_spec.column, code="INVALID_WIDGET_FILTER", label="Filter column")
    name = quote_identifier(column.name)
    operator = filter_spec.operator
    value = filter_spec.value

    if operator == "is_null":
        return f"{name} IS NULL"
    if operator == "not_null":
        return f"{name} IS NOT NULL"
    if operator == "in":
        if not isinstance(value, (list, tuple)) or not value:
            _fail("INVALID_WIDGET_FILTER", f"'in' filter on '{column.name}' needs a non-empty list.", column=column.name)
        if len(value) > _MAX_IN_VALUES:
            _fail("INVALID_WIDGET_FILTER", f"'in' filter on '{column.name}' has too many values.", column=column.name)
        rendered = ", ".join(_sql_literal(item, column) for item in value)
        return f"{name} IN ({rendered})"
    if operator == "between":
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            _fail("INVALID_WIDGET_FILTER", f"'between' filter on '{column.name}' needs two values.", column=column.name)
        return f"{name} BETWEEN {_sql_literal(value[0], column)} AND {_sql_literal(value[1], column)}"

    op = {"eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}.get(operator)
    if op is None:
        _fail("INVALID_WIDGET_FILTER", f"Unsupported filter operator '{operator}'.", column=column.name)
    return f"{name} {op} {_sql_literal(value, column)}"


def validate_filters(
    profile: DatasetProfileData,
    filters: list[DashboardFilter],
) -> None:
    if len(filters) > _MAX_FILTERS:
        _fail("INVALID_WIDGET_FILTER", f"A dashboard can have at most {_MAX_FILTERS} filters.")
    columns = _columns(profile)
    for item in filters:
        _filter_sql(item, columns)


def _metric_expression(
    spec: DashboardWidgetSpec,
    columns: dict[str, ColumnProfile],
) -> tuple[str, str]:
    """Return (aggregate SQL expression, result alias)."""
    aggregation = spec.aggregation
    if aggregation not in _ALLOWED_AGGREGATIONS:
        _fail("INVALID_WIDGET_AGGREGATION", f"Unsupported aggregation '{aggregation}'.")

    if spec.metric == "*":
        if aggregation != "count":
            _fail("INVALID_WIDGET_AGGREGATION", "'*' only supports the count aggregation.")
        return "COUNT(*)", "count"

    # A real column named profit/margin wins over the derived definition; the
    # derived path is only used when the dataset has no such direct column.
    if spec.metric.lower() in _DERIVED and spec.metric not in columns:
        revenue = _require_column(columns, "revenue", code="UNSUPPORTED_WIDGET_METRIC", label="Required revenue column")
        cost = _require_column(columns, "cost", code="UNSUPPORTED_WIDGET_METRIC", label="Required cost column")
        if not _is_numeric(revenue) or not _is_numeric(cost):
            _fail("UNSUPPORTED_WIDGET_METRIC", "Profit and margin require numeric revenue and cost columns.")
        revenue_sql = quote_identifier(revenue.name)
        cost_sql = quote_identifier(cost.name)
        if spec.metric.lower() == "profit":
            if aggregation not in {"sum", "avg"}:
                _fail("INVALID_WIDGET_AGGREGATION", "Profit supports sum or average aggregation.")
            function = "SUM" if aggregation == "sum" else "AVG"
            return f"{function}({revenue_sql} - {cost_sql})", "profit"
        if aggregation != "sum":
            _fail("INVALID_WIDGET_AGGREGATION", "Margin uses sum aggregation over revenue and cost.")
        return (
            f"(SUM({revenue_sql} - {cost_sql}) * 100.0 / NULLIF(SUM({revenue_sql}), 0))",
            "margin",
        )

    metric = _require_column(columns, spec.metric, code="INVALID_WIDGET_METRIC", label="Metric")
    name = quote_identifier(metric.name)

    if aggregation in {"sum", "avg", "min", "max"} and not _is_numeric(metric):
        _fail("INVALID_WIDGET_METRIC", f"{aggregation} requires a numeric metric column.", column=metric.name)
    if aggregation == "count":
        return f"COUNT({name})", metric.name
    if aggregation == "count_distinct":
        return f"COUNT(DISTINCT {name})", metric.name
    if aggregation == "sum":
        return f"SUM({name})", metric.name
    if aggregation == "avg":
        return f"AVG({name})", metric.name
    if aggregation == "min":
        return f"MIN({name})", metric.name
    return f"MAX({name})", metric.name


def _group_expression(
    spec: DashboardWidgetSpec,
    columns: dict[str, ColumnProfile],
) -> tuple[str | None, str | None]:
    """Return (expression, result alias) for the single supported grouping."""
    if spec.time_column and spec.dimension and spec.time_column != spec.dimension:
        _fail(
            "INVALID_WIDGET_DIMENSION",
            "A widget may group by a dimension or a time column, not both.",
        )

    if spec.time_column:
        column = _require_column(columns, spec.time_column, code="INVALID_WIDGET_DIMENSION", label="Time column")
        if not _is_date(column):
            _fail("INVALID_WIDGET_DIMENSION", f"Time column '{column.name}' must be a date or datetime column.")
        granularity = _GRANULARITY.get(spec.time_granularity)
        if granularity is None:
            _fail("INVALID_WIDGET_CONFIGURATION", f"Unsupported time granularity '{spec.time_granularity}'.")
        return (
            f"DATE_TRUNC('{granularity}', {quote_identifier(column.name)})",
            column.name,
        )

    if spec.dimension:
        column = _require_column(columns, spec.dimension, code="INVALID_WIDGET_DIMENSION", label="Dimension")
        return quote_identifier(column.name), column.name

    return None, None


def _analysis_type(spec: DashboardWidgetSpec, has_group: bool) -> AnalysisType:
    if spec.widget_type == "kpi":
        return AnalysisType.KPI
    if spec.widget_type in {"line", "area"} and spec.time_column:
        return AnalysisType.TREND
    if has_group:
        return AnalysisType.AGGREGATION
    return AnalysisType.KPI


def _question(spec: DashboardWidgetSpec, group_alias: str | None) -> str:
    metric = "rows" if spec.metric == "*" else spec.metric.replace("_", " ")
    aggregation = spec.aggregation.replace("_", " ")
    if spec.widget_type == "kpi":
        return f"{aggregation.capitalize()} of {metric}"
    if group_alias:
        return f"{aggregation.capitalize()} of {metric} by {group_alias.replace('_', ' ')}"
    return f"{aggregation.capitalize()} of {metric}"


def build_widget_query(
    dataset: Dataset,
    profile: DatasetProfileData,
    spec: DashboardWidgetSpec,
    *,
    dashboard_filters: list[DashboardFilter] | None = None,
) -> WidgetQuery:
    """Validate a widget specification and build its safe, parameterless SQL."""
    columns = _columns(profile)
    if spec.dataset_id is not None and spec.dataset_id != dataset.id:
        _fail("INVALID_WIDGET_DATASET", "This widget belongs to a different dataset.")

    widget_type = spec.widget_type
    if widget_type not in {"kpi", "line", "bar", "pie", "donut", "area", "table"}:
        _fail("INVALID_WIDGET_TYPE", f"Unsupported widget type '{widget_type}'.")

    metric_sql, metric_alias = _metric_expression(spec, columns)
    group_sql, group_alias = _group_expression(spec, columns)

    if widget_type == "kpi" and group_alias is not None:
        _fail("INVALID_WIDGET_CONFIGURATION", "A KPI widget cannot have a dimension or time column.")
    if widget_type in {"line", "area"} and group_alias is None:
        _fail("INVALID_WIDGET_CONFIGURATION", f"A {widget_type} chart needs a time column or dimension.")
    if widget_type in {"bar", "pie", "donut"} and group_alias is None:
        _fail("INVALID_WIDGET_CONFIGURATION", f"A {widget_type} chart needs a dimension or time column.")

    filters = [*(dashboard_filters or []), *spec.filters]
    validate_filters(profile, filters)
    where = " AND ".join(_filter_sql(item, columns) for item in filters)

    settings = get_settings()
    default_limit = 10 if widget_type in {"pie", "donut"} else 20
    if widget_type == "line" or widget_type == "area":
        default_limit = 200
    limit = min(spec.chart_configuration.limit or default_limit, settings.max_query_rows)
    metric_alias_sql = quote_identifier(metric_alias)

    if group_sql is not None and group_alias is not None:
        group_alias_sql = quote_identifier(group_alias)
        select = f"SELECT {group_sql} AS {group_alias_sql}, {metric_sql} AS {metric_alias_sql}"
        group_by = f" GROUP BY {group_sql}"
        if spec.widget_type in {"line", "area"} and spec.time_column:
            order_by = f" ORDER BY {group_alias_sql} ASC"
        else:
            direction = "ASC" if spec.chart_configuration.sort == "asc" else "DESC"
            order_by = f" ORDER BY {metric_alias_sql} {direction}"
        sql = f"{select} FROM {quote_identifier(dataset.table_name)}{' WHERE ' + where if where else ''}{group_by}{order_by} LIMIT {limit}"
    else:
        sql = f"SELECT {metric_sql} AS {metric_alias_sql} FROM {quote_identifier(dataset.table_name)}"
        if where:
            sql += f" WHERE {where}"
        sql += f" LIMIT {limit}"

    plan = AnalysisPlan(
        analysis_type=_analysis_type(spec, group_sql is not None),
        supported=True,
        confidence=1.0,
        question=_question(spec, group_alias),
        metric_columns=[spec.metric],
        group_by_columns=[spec.dimension] if spec.dimension else [],
        time_column=spec.time_column,
        time_granularity=(
            _ANALYSIS_GRANULARITY.get(spec.time_granularity) if spec.time_column else None
        ),
        filters=[f"{f.column} {f.operator}" for f in filters],
        sort_direction=spec.chart_configuration.sort if group_alias else None,
        limit=limit if group_alias else None,
    )
    return WidgetQuery(
        sql=sql,
        plan=plan,
        question=plan.question,
        metric_alias=metric_alias,
        group_alias=group_alias,
    )


def widget_item_type(widget_type: str) -> str:
    return "chart" if widget_type in {"line", "bar", "pie", "donut", "area"} else widget_type
