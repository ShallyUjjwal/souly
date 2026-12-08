"""Contracts for the schema-adaptive dataset dashboard ("overview").

Everything here is derived deterministically: KPIs and quality from the stored
profile, chart recommendations from semantic roles + profile statistics, and
insights from read-only queries executed through the SQL validator. No number
in this payload comes from a language model.
"""

from typing import Any, Literal

from pydantic import BaseModel

from app.dashboards.schemas import DashboardFilter, DashboardWidgetSpec


class OverviewKPIs(BaseModel):
    rows: int
    columns: int
    quality_score: float | None = None
    quality_band: str | None = None
    missing_pct: float
    duplicate_pct: float
    detection_confidence: float | None = None
    dimensions: int
    measures: int
    time_columns: int
    sensitive_columns: int
    needs_review: int


class MetricKPI(BaseModel):
    column: str
    label: str
    aggregation: Literal["sum", "avg", "count"]
    value: float | None
    semantic_type: str | None = None


class QualityColumn(BaseModel):
    name: str
    storage_type: str
    semantic_label: str | None = None
    completeness_pct: float
    null_count: int
    invalid_count: int
    unique_pct: float
    outlier_count: int | None = None


class OverviewQuality(BaseModel):
    columns: list[QualityColumn]
    type_distribution: dict[str, int]
    duplicate_rows: int
    duplicate_pct: float
    flags: dict[str, list[str]]
    score_formula: str


class Slicer(BaseModel):
    column: str
    label: str
    kind: Literal["category", "date_range", "numeric_range"]
    options: list[dict[str, Any]] = []  # category: [{value, count}]
    options_truncated: bool = False
    min: Any | None = None
    max: Any | None = None


class ChartRecommendation(BaseModel):
    id: str
    title: str
    kind: Literal["trend", "breakdown", "share", "comparison", "distribution", "geographic"]
    rationale: str
    widget: DashboardWidgetSpec
    cross_filter_column: str | None = None
    drill_column: str | None = None


class InsightEvidence(BaseModel):
    metric: str | None = None
    aggregation: str | None = None
    period: str | None = None
    filter_context: list[str] = []
    source_columns: list[str] = []
    calculation: str
    values: dict[str, Any] = {}
    sql: str | None = None


class EvidenceInsight(BaseModel):
    id: str
    kind: Literal["trend", "driver", "concentration", "correlation", "quality"]
    statement: str
    evidence: InsightEvidence
    confidence: float
    caveats: list[str] = []
    generated_by: Literal["deterministic"] = "deterministic"


class DatasetOverviewResponse(BaseModel):
    dataset_id: str
    dataset_name: str
    kpis: OverviewKPIs
    metric_kpis: list[MetricKPI]
    quality: OverviewQuality
    slicers: list[Slicer]
    recommendations: list[ChartRecommendation]
    insights: list[EvidenceInsight]
    filters: list[DashboardFilter] = []
    notes: list[str] = []
    cached: bool = False
