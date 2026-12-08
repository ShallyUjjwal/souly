"""Judge-facing and result-facing schemas.

``AIJudgeResponse`` is the structured output requested from the model. Every
other model in this module is produced by *code*, after the deterministic
safeguards in ``safeguards.py`` have had the final say -- a judge response is
never returned to a caller unverified.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.evaluation.judge.rubric import RUBRIC_VERSION

AIJudgeVerdict = Literal["pass", "needs_review", "fail", "insufficient_evidence"]
JudgeVerdict = Literal["pass", "needs_review", "fail", "unscored"]
DeterministicCheck = Literal["supported", "unsupported", "no_numbers"]


class AIJudgeClaim(BaseModel):
    """One claim the model extracted from the answer."""

    text: str = Field(min_length=1)
    supported: bool
    evidence: str = ""


class AIJudgeResponse(BaseModel):
    """Exactly what the model is asked to return (one JSON object)."""

    verdict: AIJudgeVerdict
    factual_accuracy: int = Field(ge=1, le=5)
    relevance: int = Field(ge=1, le=5)
    evidence_groundedness: int = Field(ge=1, le=5)
    # None when the prompt says no reference answer is available.
    completeness: int | None = Field(default=None, ge=1, le=5)
    clarity: int = Field(ge=1, le=5)
    rationale: dict[str, str] = Field(default_factory=dict)
    claims: list[AIJudgeClaim] = Field(default_factory=list)
    # Advisory only: recomputed by code, never trusted as-is.
    unsupported_claims: int = Field(default=0, ge=0)
    confidence: float = Field(ge=0.0, le=1.0)
    rubric_version: str = RUBRIC_VERSION


class JudgeScores(BaseModel):
    """Scores after code-side caps. ``None`` means intentionally unscored."""

    factual_accuracy: int | None = None
    relevance: int | None = None
    evidence_groundedness: int | None = None
    completeness: int | None = None
    clarity: int | None = None

    def as_dict(self) -> dict[str, int | None]:
        return self.model_dump()


class JudgeClaimVerdict(BaseModel):
    """A claim after independent deterministic re-checking."""

    text: str
    judge_supported: bool
    deterministic_check: DeterministicCheck
    evidence: str = ""


class JudgeResult(BaseModel):
    """The final, code-produced judgement for one case."""

    case_id: str
    # When this result belongs to a real (production) analysis, set from the
    # runner's observation. Golden/scripted cases stay None.
    analysis_id: str | None = None
    rubric_version: str = RUBRIC_VERSION
    verdict: JudgeVerdict
    scores: JudgeScores = Field(default_factory=JudgeScores)
    weighted_score: float | None = None
    rationale: dict[str, str] = Field(default_factory=dict)
    claims: list[JudgeClaimVerdict] = Field(default_factory=list)
    # Recomputed by code: judge-claimed-supported claims that failed, plus
    # answer-level numbers that no verified fact supports.
    unsupported_claims: int = 0
    deterministic_unsupported_claims: int = 0
    judge_reported_unsupported: int | None = None
    caps_applied: list[str] = Field(default_factory=list)
    insufficient_evidence: list[str] = Field(default_factory=list)
    # What the model said, kept for audit; never the effective verdict.
    judge_verdict: str | None = None
    judge_rubric_version: str | None = None
    confidence: float | None = None
    error_code: str | None = None
    error_message: str | None = None
    latency_ms: int = 0
    judged_at: datetime.datetime
    provider: str | None = None
    model: str | None = None

    @property
    def scored(self) -> bool:
        return self.verdict != "unscored"


class JudgeCaseEntry(BaseModel):
    """One entry in the judge artifact: judged, skipped or unscored."""

    case_id: str
    suite: str | None = None
    pipeline_status: str | None = None
    skipped_reason: str | None = None
    result: JudgeResult | None = None
    analysis_id: str | None = None
    run_id: uuid.UUID | None = None


class JudgeArtifact(BaseModel):
    """The JSON artifact written by ``python -m app.evaluation.cli judge``.

    Deliberately carries no programmatic check fields: the two result sets must
    never be readable as one another.
    """

    kind: Literal["llm_judge"] = "llm_judge"
    run_id: uuid.UUID | None = None
    rubric_version: str = RUBRIC_VERSION
    generated_at: datetime.datetime
    judge_provider: str | None = None
    judge_model: str | None = None
    scripted: bool = False
    dataset: str | None = None
    cases: list[JudgeCaseEntry] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


__all__ = [
    "AIJudgeClaim",
    "AIJudgeResponse",
    "AIJudgeVerdict",
    "DeterministicCheck",
    "JudgeArtifact",
    "JudgeCaseEntry",
    "JudgeClaimVerdict",
    "JudgeResult",
    "JudgeScores",
    "JudgeVerdict",
]
