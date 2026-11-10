"""Visualization is presentation metadata describing how a UI *could* render an
already-executed AnalysisResult -- it never changes result.rows/result.columns,
and every column it references must genuinely exist in that result (enforced
in recommender.py, not just assumed here).
"""

from enum import Enum
from typing import Literal

from pydantic import BaseModel

FormatType = Literal["number", "integer", "decimal", "percentage", "date", "datetime"]
SortSpec = Literal["asc", "desc", "chronological"]


class VisualizationType(str, Enum):
    KPI = "kpi"
    TABLE = "table"
    BAR = "bar"
    HORIZONTAL_BAR = "horizontal_bar"
    LINE = "line"
    AREA = "area"
    PIE = "pie"
    DONUT = "donut"
    SCATTER = "scatter"
    HISTOGRAM = "histogram"


class VisualizationRecommendation(BaseModel):
    type: VisualizationType
    title: str
    description: str | None = None
    x_axis: str | None = None
    y_axis: str | None = None
    series: list[str] = []
    aggregation: str | None = None
    sort: SortSpec | None = None
    limit: int | None = None
    format: FormatType | None = None
    # Deterministic-rule justification -- never "the AI thought this looked
    # right". Kept factual (what shape the result has), never interpretive.
    reason: str
    # 0.0-1.0: confidence in the RECOMMENDATION fitting the result's shape,
    # not a claim that the underlying analysis itself is meaningful or correct.
    confidence: float


class VisualizationResponse(BaseModel):
    """One primary recommendation plus a small number of reasonable
    alternatives (table is nearly always a safe alternative)."""

    primary: VisualizationRecommendation
    alternatives: list[VisualizationRecommendation] = []
