"""Defensive reading and exact formatting of verified result values for
document exports (PDF / PPTX).

Exports consume stored analysis results, which are JSON and may come from
older pipeline versions: columns or rows can be missing, oddly typed or
malformed. These helpers never raise on such input; they skip what cannot be
read and report how much was skipped so the document can say so.

Formatting mirrors the UI (frontend `formatResultValue` / `resultKpi`):
values of numeric columns gain thousands separators but keep their exact
decimal digits (no rounding, no compact "1.3M"); text columns print exactly
as stored, so identifiers such as "00710" are never reformatted.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Any

NUMERIC_TYPES = frozenset({"numeric", "integer", "float", "decimal", "int", "double", "number"})
DATE_TYPES = frozenset({"date", "datetime", "timestamp"})
EMPTY_VALUE = "—"

_PLAIN_NUMBER = re.compile(r"(-?)(0|[1-9]\d*)(?:\.(\d+))?")


def result_columns(result: Any) -> list[tuple[str, str]]:
    """(name, type) for every readable column; malformed entries are skipped."""
    columns = result.get("columns") if isinstance(result, dict) else None
    out: list[tuple[str, str]] = []
    for column in columns if isinstance(columns, list) else []:
        if not isinstance(column, dict):
            continue
        name = column.get("name")
        if not isinstance(name, str) or not name:
            continue
        kind = column.get("type")
        out.append((name, kind if isinstance(kind, str) else ""))
    return out


def result_rows(result: Any) -> tuple[list[dict[str, Any]], int]:
    """(rows that are objects, number of rows that were not)."""
    rows = result.get("rows") if isinstance(result, dict) else None
    if not isinstance(rows, list):
        return [], 0
    good = [row for row in rows if isinstance(row, dict)]
    return good, len(rows) - len(good)


def to_float(value: Any) -> float | None:
    """Presentation-only conversion of an exact value to a plotting number."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        number = float(value)
    else:
        try:
            number = float(str(value).replace(",", "").strip())
        except ValueError:
            return None
    return number if math.isfinite(number) else None


def format_number(value: Any) -> str:
    """Exact numeric display: grouped integer part, decimals untouched."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        if not math.isfinite(value):
            return str(value)
        if value.is_integer() and abs(value) < 1e15:
            return f"{int(value):,}"
        text = repr(value)
    else:
        text = str(value).strip()
    match = _PLAIN_NUMBER.fullmatch(text)
    if not match:
        return str(value)  # not a plain number: show exactly as stored
    magnitude = abs(float(text))
    if magnitude != 0 and (magnitude >= 1e15 or magnitude < 1e-6):
        return text  # keep the exact form, like the UI
    sign, integer, decimals = match.groups()
    grouped = f"{int(integer):,}"
    return f"{sign}{grouped}.{decimals}" if decimals else f"{sign}{grouped}"


def format_value(value: Any, column_type: str | None = None) -> str:
    """The display text of one result value for a column of `column_type`.
    Without a type, Python numbers are formatted as numbers and everything
    else is shown as stored."""
    if value is None:
        return EMPTY_VALUE
    if isinstance(value, bool) or column_type == "boolean":
        return "true" if value else "false"
    if column_type in NUMERIC_TYPES or (column_type is None and isinstance(value, (int, float, Decimal))):
        return format_number(value)
    if isinstance(value, (dict, list)):
        return str(value)
    return str(value)


def kpi_metrics(result: Any) -> list[str]:
    """Numeric columns a KPI can show: only for a one-row result."""
    rows, skipped = result_rows(result)
    if len(rows) != 1 or skipped:
        return []
    return [name for name, kind in result_columns(result) if kind in NUMERIC_TYPES]


def kpi_value(result: Any, metric: Any = None) -> tuple[str, str] | None:
    """(label, display value) for a KPI: the metric the author chose, or the
    only numeric measure. Several measures and no valid choice -> None (no
    value is guessed). Mirrors the frontend's `resultKpi`."""
    metrics = kpi_metrics(result)
    if isinstance(metric, str) and metric in metrics:
        name = metric
    elif len(metrics) == 1:
        name = metrics[0]
    else:
        return None
    rows, _ = result_rows(result)
    raw = rows[0].get(name)
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float, Decimal)):
        return None
    return name, format_number(raw)


def row_limit_note(shown: int, result: Any) -> str | None:
    """How a document states that it shows fewer rows than exist. `row_count`
    is the number of stored rows; `truncated` means the analysis itself hit
    the row limit, so the source data has more rows than were stored."""
    rows, _ = result_rows(result)
    stored = len(rows)
    row_count = result.get("row_count") if isinstance(result, dict) else None
    if isinstance(row_count, int) and not isinstance(row_count, bool) and row_count > stored:
        stored = row_count
    capped = bool(result.get("truncated")) if isinstance(result, dict) else False
    parts: list[str] = []
    if shown < stored:
        parts.append(f"Showing the first {shown:,} of {stored:,} rows.")
    if capped:
        parts.append(
            "The analysis result was capped at the row limit, so the full data has more rows than shown here."
        )
    if not parts:
        return None
    parts.append("The complete result is available in Souly.")
    return " ".join(parts)
