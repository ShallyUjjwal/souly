"""Contracts for deterministic, statistical anomaly detection.

An anomaly is a measured deviation from a statistical baseline. It is never
presented as a confirmed business problem or a causal finding.
"""

from typing import Literal

from pydantic import BaseModel, Field

Granularity = Literal["day", "week", "month"]
Method = Literal["robust_zscore", "iqr"]


class AnomalyDetectionRequest(BaseModel):
    metric: str = Field(min_length=1, max_length=255)
    time_column: str = Field(min_length=1, max_length=255)
    granularity: Granularity = "month"
    method: Method = "robust_zscore"


class AnomalyPoint(BaseModel):
    period: str
    observed_value: float
    baseline_value: float
    deviation: float
    deviation_percentage: float | None = None
    direction: Literal["above", "below"]
    score: float
    explanation: str


class AnomalyDetectionResponse(BaseModel):
    dataset_id: str
    metric: str
    time_column: str
    granularity: Granularity
    method: Method
    points_analyzed: int
    baseline_value: float
    threshold: float
    anomalies: list[AnomalyPoint]
    limitations: list[str]
