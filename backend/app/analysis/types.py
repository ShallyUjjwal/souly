"""Canonical analysis-type/time-granularity vocabulary.

This is the single definition -- app/schemas/analysis.py imports AnalysisType
from here rather than redefining it, so the planner, the AI's SQLGenerationResult,
and the stored Analysis.analysis_type column are always talking about the same
set of values. Values are lowercase to match the existing Analysis.analysis_type
column and every AI-facing schema built since Step 6; only the Python member
names are uppercase, by ordinary Enum convention (AnalysisType.KPI == "kpi").
"""

from enum import Enum


class AnalysisType(str, Enum):
    KPI = "kpi"
    AGGREGATION = "aggregation"
    COMPARISON = "comparison"
    RANKING = "ranking"
    TREND = "trend"
    DISTRIBUTION = "distribution"
    SEGMENTATION = "segmentation"
    ANOMALY = "anomaly"
    CORRELATION = "correlation"
    DRIVER_ANALYSIS = "driver_analysis"
    EXPLORATORY = "exploratory"


class TimeGranularity(str, Enum):
    YEAR = "year"
    QUARTER = "quarter"
    MONTH = "month"
    WEEK = "week"
    DAY = "day"
