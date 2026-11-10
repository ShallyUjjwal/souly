import uuid

from pydantic import BaseModel, Field

from app.analysis.types import AnalysisType

__all__ = [
    "AnalysisType",
    "AnalysisIntent",
    "SQLGenerationResult",
    "AnalysisQueryRequest",
    "AnalysisErrorDetail",
]


class AnalysisIntent(BaseModel):
    """What the AI understood the user to be asking, before any SQL is generated."""

    supported: bool
    analysis_type: AnalysisType
    confidence: float = Field(ge=0.0, le=1.0)
    required_columns: list[str] = []
    clarification_needed: bool = False
    clarification_question: str | None = None
    reasoning_summary: str = Field(default="", max_length=280)


class SQLGenerationResult(BaseModel):
    """What the SQL generator returns -- strongly typed, validated on the way in
    from the AI provider so a malformed response never silently becomes bad SQL."""

    supported: bool
    analysis_type: AnalysisType
    confidence: float = Field(ge=0.0, le=1.0)
    sql: str | None = None
    clarification_needed: bool = False
    clarification_question: str | None = None


class AnalysisQueryRequest(BaseModel):
    dataset_id: uuid.UUID
    question: str = Field(min_length=1, max_length=500)


class AnalysisErrorDetail(BaseModel):
    code: str
    message: str
