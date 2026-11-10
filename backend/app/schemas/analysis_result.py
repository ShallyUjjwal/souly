from typing import Any

from pydantic import BaseModel


class ResultColumn(BaseModel):
    name: str
    type: str


class AnalysisResult(BaseModel):
    """The actual query result: bounded, JSON-safe, and exactly what the
    validated SQL returned -- never more (no auto-appended columns/tables)."""

    columns: list[ResultColumn]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool


class ExecutionMetadata(BaseModel):
    """What gets stored in Analysis.result_metadata -- metadata about the
    result, never a cache of the result rows themselves."""

    row_count: int
    column_count: int
    columns: list[ResultColumn]
    execution_time_ms: int
    truncated: bool
