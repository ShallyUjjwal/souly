"""Pure helper functions used by recommender.py's decision tree: column
classification, human-readable titles, and format inference. No I/O, no AI --
every function here is independently unit-testable and deterministic.
"""

from app.schemas.analysis_result import AnalysisResult, ResultColumn

NUMERIC_TYPES = ("integer", "numeric")
DATE_TYPES = ("date", "datetime")
# "boolean"/"string"/"unknown" are treated as categorical for charting purposes.

_LONG_LABEL_THRESHOLD = 15  # chars; beyond this, prefer horizontal_bar over bar


def humanize(column_name: str) -> str:
    return column_name.replace("_", " ")


def title_case(column_name: str) -> str:
    return humanize(column_name).title()


def numeric_columns(result: AnalysisResult) -> list[ResultColumn]:
    return [c for c in result.columns if c.type in NUMERIC_TYPES]


def date_columns(result: AnalysisResult) -> list[ResultColumn]:
    return [c for c in result.columns if c.type in DATE_TYPES]


def categorical_columns(result: AnalysisResult) -> list[ResultColumn]:
    return [c for c in result.columns if c.type not in NUMERIC_TYPES and c.type not in DATE_TYPES]


def infer_format(column: ResultColumn) -> str:
    """Never infers "currency" -- Souly has no reliable signal for a currency
    unit anywhere in the dataset metadata, and guessing one would be exactly
    the kind of unsupported claim this project avoids. Revenue-like columns
    stay "number" unless a future phase adds real currency metadata."""
    name = column.name.lower()
    if "percent" in name or "pct" in name or name.endswith("_rate"):
        return "percentage"
    if column.type == "integer":
        return "integer"
    if column.type == "numeric":
        return "decimal"
    if column.type == "date":
        return "date"
    if column.type == "datetime":
        return "datetime"
    return "number"


def has_long_labels(result: AnalysisResult, category_column: str) -> bool:
    labels = [str(row.get(category_column, "")) for row in result.rows]
    if not labels:
        return False
    return (sum(len(label) for label in labels) / len(labels)) > _LONG_LABEL_THRESHOLD


def category_cardinality(result: AnalysisResult, category_column: str) -> int:
    return len({row.get(category_column) for row in result.rows if row.get(category_column) is not None})
