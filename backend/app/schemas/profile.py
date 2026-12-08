"""Structured profile schemas.

These are what gets stored (as JSON, inside DatasetProfile.profile_data) and what
gets returned from GET /datasets/{id}/profile. They are also, later, exactly what
gets handed to the AI as context -- so every field here is a fact or a clearly
labeled heuristic, never a narrative sentence.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ColumnRole = Literal[
    "likely_identifier",
    "likely_measure",
    "likely_dimension",
    "categorical",
    "text",
    "date",
    "boolean",
]


class NumericStatistics(BaseModel):
    min: float | None = None
    max: float | None = None
    mean: float | None = None
    median: float | None = None
    stddev: float | None = None
    sum: float | None = None
    p25: float | None = None
    p50: float | None = None
    p75: float | None = None
    zero_count: int = 0
    negative_count: int = 0
    outlier_count: int = 0


class CategoricalTopValue(BaseModel):
    value: str
    count: int
    percentage: float


class CategoricalStatistics(BaseModel):
    top_values: list[CategoricalTopValue] = []


class DateStatistics(BaseModel):
    min_date: str | None = None
    max_date: str | None = None
    distinct_dates: int = 0
    likely_granularity: Literal["daily", "weekly", "monthly", "quarterly", "yearly"] | None = None


class BooleanStatistics(BaseModel):
    true_count: int = 0
    false_count: int = 0
    null_count: int = 0


class ColumnProfile(BaseModel):
    name: str
    type: str
    role: ColumnRole
    row_count: int
    non_null_count: int
    null_count: int
    null_percentage: float
    unique_count: int
    unique_percentage: float
    sample_values: list[Any] = []
    # Semantic meaning (user override first, then detection). Optional so
    # profiles stored before migration 0021 still validate.
    semantic_type: str | None = None
    semantic_confidence: float | None = None

    numeric_statistics: NumericStatistics | None = None
    categorical_statistics: CategoricalStatistics | None = None
    date_statistics: DateStatistics | None = None
    boolean_statistics: BooleanStatistics | None = None


class DuplicateInfo(BaseModel):
    duplicate_rows: int
    duplicate_percentage: float


class DataQualityProfile(BaseModel):
    missing_values: int
    duplicate_rows: int
    duplicate_percentage: float
    constant_columns: list[str] = []
    high_null_columns: list[str] = []
    high_cardinality_columns: list[str] = []
    suspected_mixed_type_columns: list[str] = []

    # Heuristic 0-100 score. Optional so profiles stored before this field was
    # added still validate; new profiles always populate it. It is a summary of
    # measured quality flags, not a certification or a prediction of business
    # correctness -- see ProfilingService._quality for the exact formula.
    quality_score: float | None = Field(default=None, ge=0, le=100)
    quality_band: Literal["good", "fair", "poor"] | None = None


class DatasetProfileSummary(BaseModel):
    rows: int
    columns: int
    numeric_columns: int
    categorical_columns: int
    date_columns: int
    boolean_columns: int
    missing_value_count: int
    duplicate_row_count: int
    likely_measures: list[str] = []
    likely_dimensions: list[str] = []
    likely_date_columns: list[str] = []
    likely_identifiers: list[str] = []


class DatasetProfileData(BaseModel):
    """The full structured profile -- this whole object is what's persisted as JSONB."""

    dataset: DatasetProfileSummary
    quality: DataQualityProfile
    column_profiles: list[ColumnProfile]
    generated_at: datetime


class DatasetProfileResponse(BaseModel):
    dataset_id: uuid.UUID
    profile: DatasetProfileData
