"""Insight schemas. The critical distinction this module encodes:

    FACT -> OBSERVATION -> INTERPRETATION -> POSSIBLE DRIVER

None of these are interchangeable, and a POSSIBLE_DRIVER is never a proven
cause -- it is always framed as an observed association / candidate
explanation / area for further investigation. See app/insights/prompts.py for
how this distinction is enforced in the LLM prompt, and evidence.py for how
it's enforced again afterward, in code, regardless of what the LLM said.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.analysis.types import AnalysisType

InsightType = Literal[
    "fact",
    "change",
    "trend",
    "comparison",
    "ranking",
    "distribution",
    "observation",
    "possible_driver",
    "data_quality",
]


class InsightEvidence(BaseModel):
    """Traces an insight back to the analysis result. Kept compact -- a small
    number of referenced columns/values, never a copy of the full result."""

    columns: list[str] = []
    values: dict[str, str | float | int | bool | None] = {}
    calculation: str | None = None


class Insight(BaseModel):
    type: InsightType
    title: str
    statement: str
    evidence: InsightEvidence = InsightEvidence()
    # 0.0-1.0: confidence that this interpretation is SUPPORTED BY THE
    # AVAILABLE EVIDENCE -- not a statistical probability, and never simply
    # "how sure the LLM sounded". See insight_service.py for how it's derived.
    confidence: float = Field(ge=0.0, le=1.0)
    limitations: list[str] = []


class SuggestedAnalysis(BaseModel):
    """A deterministically-derived follow-up question -- never executed
    automatically. Comes from the plan's own candidate_dimensions/metrics that
    weren't actually part of the current analysis, not from the LLM."""

    question: str
    reason: str
    analysis_type: AnalysisType


class BusinessInsightResponse(BaseModel):
    summary: str
    key_insights: list[Insight] = []
    # Every entry here has type == "possible_driver" and must never be read as
    # a proven cause -- see the module docstring.
    possible_drivers: list[Insight] = []
    suggested_analyses: list[SuggestedAnalysis] = []
    limitations: list[str] = []
    # False when insight generation was skipped/failed (no AI configured, AI
    # error, low confidence, every candidate insight failed validation, ...).
    # The underlying Analysis result is unaffected either way -- see
    # app/ai/analyst.py for why a failed insight pass never flips a completed
    # analysis to failed.
    generated: bool


# --------------------------------------------------------- AI-facing contract


class AIInsightSuggestion(BaseModel):
    """One raw insight suggestion from the LLM, before evidence validation.
    Never returned to the client directly -- see evidence.py."""

    type: InsightType
    title: str
    statement: str
    evidence_columns: list[str] = []
    confidence: float = Field(ge=0.0, le=1.0)


class AIPossibleDriverSuggestion(BaseModel):
    title: str
    statement: str
    evidence_columns: list[str] = []
    confidence: float = Field(ge=0.0, le=1.0)


class AIInsightResponse(BaseModel):
    """The full structured JSON requested from the AI provider in one call."""

    summary: str
    insights: list[AIInsightSuggestion] = []
    possible_drivers: list[AIPossibleDriverSuggestion] = []
    limitations: list[str] = []
