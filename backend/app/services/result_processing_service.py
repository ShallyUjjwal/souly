"""Turns raw DBAPI row values into the JSON-safe, bounded AnalysisResult the API
returns. Kept separate from SQLExecutionService so type-conversion/truncation
policy is independently testable without a database connection.

Decimal serialization policy: PostgreSQL returns NUMERIC for common aggregates
over exact numeric columns (e.g. SUM(bigint_column) -> NUMERIC, AVG(...) ->
NUMERIC), which psycopg2 maps to Python Decimal. Decimals are serialized as
exact decimal strings (not float) -- converting to float here would silently
lose precision on financial/business metrics, which is exactly the kind of
value Souly is built to report on.
"""

import json
import uuid as uuid_module
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Sequence

from app.schemas.analysis_result import AnalysisResult, ResultColumn


def to_json_safe(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, uuid_module.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        # None of Souly's generated columns are binary, but guard rather than
        # ever try to JSON-serialize raw bytes.
        return None
    return value


def _infer_column_type(values: list[Any]) -> str:
    for value in values:
        if value is None:
            continue
        if isinstance(value, bool):
            return "boolean"
        if isinstance(value, int):
            return "integer"
        if isinstance(value, (float, Decimal)):
            return "numeric"
        if isinstance(value, datetime):
            return "datetime"
        if isinstance(value, date):
            return "date"
        return "string"
    return "unknown"


class ResultProcessingService:
    def __init__(self, max_rows: int, max_bytes: int):
        self._max_rows = max_rows
        self._max_bytes = max_bytes

    def process(self, column_names: list[str], raw_rows: Sequence[Sequence[Any]]) -> AnalysisResult:
        truncated_by_row_count = len(raw_rows) > self._max_rows
        candidate_rows = raw_rows[: self._max_rows]

        converted_rows: list[dict[str, Any]] = []
        raw_typed_values: list[Sequence[Any]] = []
        truncated_by_bytes = False
        running_bytes = 0

        for raw_row in candidate_rows:
            row_dict = {name: to_json_safe(value) for name, value in zip(column_names, raw_row)}
            row_bytes = len(json.dumps(row_dict, default=str).encode("utf-8"))

            if converted_rows and (running_bytes + row_bytes) > self._max_bytes:
                truncated_by_bytes = True
                break

            converted_rows.append(row_dict)
            raw_typed_values.append(raw_row)
            running_bytes += row_bytes

        columns = [
            ResultColumn(
                name=name,
                type=_infer_column_type([row[i] for row in raw_typed_values]),
            )
            for i, name in enumerate(column_names)
        ]

        return AnalysisResult(
            columns=columns,
            rows=converted_rows,
            row_count=len(converted_rows),
            truncated=truncated_by_row_count or truncated_by_bytes,
        )
