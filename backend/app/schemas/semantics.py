"""Contracts for semantic column detection and human review.

A column carries three distinct opinions about its meaning:

* detection -- rules over values/statistics/name, optionally refined by AI with
  calibrated confidence (``source`` says which).
* ai        -- the raw AI suggestion and whether calibration accepted it.
* override  -- the user's decision. Authoritative; ``effective_*`` resolves to
  it whenever it is set.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

SemanticTypeName = Literal[
    "id", "name", "email", "phone", "address", "date", "datetime", "boolean", "category",
    "currency", "percentage", "numeric_measure", "text", "geographic", "url", "unknown",
]
RoleName = Literal["identifier", "dimension", "measure", "time", "attribute"]


class SemanticAlternative(BaseModel):
    semantic_type: str
    confidence: float
    reason: str = ""


class SemanticDetection(BaseModel):
    semantic_type: SemanticTypeName
    label: str
    confidence: float = Field(ge=0, le=1)
    reason: str
    recommended_role: RoleName | None = None
    source: Literal["rules", "ai", "rules+ai"]
    alternatives: list[SemanticAlternative] = []


class SemanticAIRecord(BaseModel):
    semantic_type: str
    confidence: float
    reason: str = ""
    accepted: bool
    rejected_reason: str | None = None


class SemanticColumnState(BaseModel):
    id: str
    name: str
    storage_type: str
    detection: SemanticDetection
    ai: SemanticAIRecord | None = None
    override_semantic_type: SemanticTypeName | None = None
    override_role: RoleName | None = None
    effective_semantic_type: SemanticTypeName
    effective_role: RoleName | None = None
    profile_role: str | None = None
    sensitive: bool = False
    signals: dict[str, Any] = {}
    warnings: list[str] = []


class SemanticSummary(BaseModel):
    column_count: int
    measures: list[str]
    dimensions: list[str]
    identifiers: list[str]
    time_columns: list[str]
    sensitive_columns: list[str]
    unknown_columns: list[str]
    average_confidence: float | None
    low_confidence_count: int
    overridden_count: int


class DatasetSemanticsResponse(BaseModel):
    dataset_id: str
    columns: list[SemanticColumnState]
    summary: SemanticSummary
    ai_status: Literal["not_run", "applied", "unavailable", "not_configured"] = "not_run"
    ai_generated_at: str | None = None
    notice: str | None = None


class SemanticOverrideInput(BaseModel):
    column_id: str = Field(min_length=1)
    # null clears the override (falls back to detection).
    semantic_type: SemanticTypeName | None = None
    role: RoleName | None = None


class SemanticOverrideRequest(BaseModel):
    columns: list[SemanticOverrideInput] = Field(min_length=1, max_length=500)
