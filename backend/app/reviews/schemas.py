"""Request/response contracts for human evaluations.

The create payload deliberately has no ``analysis_id``, ``workspace_id`` or
``reviewer_user_id``: those are resolved server-side from the path and the
verified auth context. A client cannot claim an identity or a workspace.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.review import FEEDBACK_MAX_LENGTH, HUMAN_RUBRIC_VERSION

Correctness = Literal["correct", "partially_correct", "incorrect", "cannot_determine"]


class HumanEvaluationCreate(BaseModel):
    correctness: Correctness
    quality_rating: int = Field(ge=1, le=5)
    feedback: str | None = Field(default=None, max_length=FEEDBACK_MAX_LENGTH)
    rubric_version: str = Field(default=HUMAN_RUBRIC_VERSION, max_length=20)
    # Client-generated once per submit action; replaying it returns the stored
    # evaluation instead of creating a second one.
    submission_token: uuid.UUID

    @field_validator("feedback")
    @classmethod
    def _blank_feedback_is_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class ReviewerSummary(BaseModel):
    user_id: uuid.UUID
    display_name: str | None = None
    role: str | None = None


class HumanEvaluationDetail(BaseModel):
    id: uuid.UUID
    analysis_id: uuid.UUID
    correctness: Correctness
    quality_rating: int
    feedback: str | None = None
    rubric_version: str
    reviewer: ReviewerSummary
    created_at: datetime.datetime
    updated_at: datetime.datetime


class HumanEvaluationListResponse(BaseModel):
    evaluations: list[HumanEvaluationDetail]


class CorrectnessBreakdown(BaseModel):
    correct: int = 0
    partially_correct: int = 0
    incorrect: int = 0
    cannot_determine: int = 0


class HumanEvaluationSummary(BaseModel):
    total: int
    correctness: CorrectnessBreakdown
    mean_quality_rating: float | None = None
    reviewers: int
    reviewed_analyses: int
    completed_analyses: int
    coverage: float
    pending_for_reviewer: int


class PendingReviewEntry(BaseModel):
    analysis_id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str
    question: str
    analysis_type: str | None = None
    created_at: datetime.datetime


class PendingReviewListResponse(BaseModel):
    analyses: list[PendingReviewEntry]


__all__ = [
    "Correctness",
    "CorrectnessBreakdown",
    "HumanEvaluationCreate",
    "HumanEvaluationDetail",
    "HumanEvaluationListResponse",
    "HumanEvaluationSummary",
    "PendingReviewEntry",
    "PendingReviewListResponse",
    "ReviewerSummary",
]
