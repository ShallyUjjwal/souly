"""Deterministic, LLM-free calculations over an already-executed AnalysisResult.

Souly's core design principle: the AI never does arithmetic. SQL aggregates
compute the verified numbers (SUM/AVG/COUNT/MIN/MAX), and everything in this
module operates only on those already-verified result values -- ranking,
percentage change, trend direction, and human-readable number formatting are
all plain Python, not model output. Nothing here invents a value that isn't
already present in the result.
"""

from datetime import date, datetime, timezone
from typing import Any, Literal

TrendDirection = Literal["increasing", "decreasing", "flat", "insufficient_data"]


def to_number(value: Any) -> float | None:
    """Parses an already-JSON-safe result value (int/float/Decimal-as-string)
    into a float for calculation/display purposes only. Never touches or
    replaces the raw, exact value stored in the result itself."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def total(values: list[float | None]) -> float | None:
    numbers = [v for v in values if v is not None]
    return sum(numbers) if numbers else None


def minimum(values: list[float | None]) -> float | None:
    numbers = [v for v in values if v is not None]
    return min(numbers) if numbers else None


def maximum(values: list[float | None]) -> float | None:
    numbers = [v for v in values if v is not None]
    return max(numbers) if numbers else None


def average(values: list[float | None]) -> float | None:
    numbers = [v for v in values if v is not None]
    return (sum(numbers) / len(numbers)) if numbers else None


def count(values: list[Any]) -> int:
    return len(values)


def difference(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return a - b


def percentage_change(old_value: float | None, new_value: float | None) -> float | None:
    """(new - old) / old * 100.

    Returns None -- never raises, never divides by zero -- when old_value is
    None or exactly 0. There is no meaningful percentage change from a zero (or
    unknown) baseline; reporting one anyway would be a fabricated number.
    """
    if old_value is None or new_value is None:
        return None
    if old_value == 0:
        return None
    return (new_value - old_value) / old_value * 100


def rank_rows_descending(rows: list[dict[str, Any]], value_key: str) -> list[dict[str, Any]]:
    """Sorts rows by value_key descending. Rows whose value isn't numeric are
    dropped rather than sorted arbitrarily -- never guess at a ranking."""
    scored = [(to_number(row.get(value_key)), row) for row in rows]
    numeric_only = [(value, row) for value, row in scored if value is not None]
    numeric_only.sort(key=lambda pair: pair[0], reverse=True)
    return [row for _, row in numeric_only]


def parse_date_value(value: Any) -> datetime | None:
    """Parses an already-JSON-safe result value into a comparable datetime, or
    None when it isn't a date this module can interpret.

    Result rows carry dates as ISO strings (see ResultProcessingService), but
    datetime/date objects are accepted too so callers holding raw rows work the
    same way. Timezone-aware values are normalized to naive UTC so that a
    result mixing offsets ("...Z" and "...+00:00") still compares.
    """
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, date):
        moment = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith(("Z", "z")):
            text = f"{text[:-1]}+00:00"
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is not None:
        return moment.astimezone(timezone.utc).replace(tzinfo=None)
    return moment


def order_rows_by_date(rows: list[dict[str, Any]], date_key: str) -> list[dict[str, Any]] | None:
    """Rows sorted chronologically by date_key, or None when a chronological
    order cannot be established.

    SQL result order is not a time series: the generated query may sort
    descending, sort by something else, or not sort at all. Reading the first
    and last row as "before" and "after" is only sound once the rows are ordered
    by the date column itself.

    Returns None -- never a guessed order -- when any row's date is missing or
    unparseable, or when two rows share a timestamp (then which one is the
    endpoint is ambiguous). Callers must not compute a trend in that case.
    """
    parsed: list[tuple[datetime, dict[str, Any]]] = []
    for row in rows:
        moment = parse_date_value(row.get(date_key))
        if moment is None:
            return None
        parsed.append((moment, row))

    moments = [moment for moment, _ in parsed]
    if len(set(moments)) != len(moments):
        return None

    parsed.sort(key=lambda pair: pair[0])
    return [row for _, row in parsed]


def trend_direction(values: list[float | None]) -> TrendDirection:
    numbers = [v for v in values if v is not None]
    if len(numbers) < 2:
        return "insufficient_data"
    first, last = numbers[0], numbers[-1]
    if last > first:
        return "increasing"
    if last < first:
        return "decreasing"
    return "flat"


def category_count(rows: list[dict[str, Any]], category_key: str) -> int:
    categories = {row.get(category_key) for row in rows if row.get(category_key) is not None}
    return len(categories)


def category_share(rows: list[dict[str, Any]], category_key: str, value_key: str) -> dict[str, float]:
    """What percentage of the total each category represents. Rows with a
    non-numeric value are excluded from both the per-category number and the
    total, rather than silently treated as zero. Returns {} if the total is
    zero/unknown -- there's no meaningful share of nothing."""
    per_category: dict[str, float] = {}
    for row in rows:
        category = row.get(category_key)
        value = to_number(row.get(value_key))
        if category is None or value is None:
            continue
        per_category[category] = per_category.get(category, 0.0) + value

    grand_total = sum(per_category.values())
    if not grand_total:
        return {}
    return {category: (value / grand_total * 100) for category, value in per_category.items()}


def format_number(value: float) -> str:
    """Precision/display policy: thousands separators, at most 2 decimal places,
    no trailing ".00" on whole numbers. 125000 -> "125,000"; 125000.5678 ->
    "125,000.57". This is a DISPLAY-only formatting -- the raw numeric/Decimal
    value in the structured result is never replaced or rounded by this."""
    if value == int(value):
        return f"{int(value):,}"
    return f"{value:,.2f}"
