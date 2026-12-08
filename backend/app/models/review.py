"""Human evaluations of AI-generated analyses (Phase 2).

A human evaluation is an independent reviewer opinion about one persisted
``Analysis``. It never mutates that analysis, never copies its result, and never
touches LLM-as-a-Judge artifacts: the two evaluation layers stay separate.

Isolation rules encoded here:

* ``workspace_id`` is denormalised for safe, indexed listing, but it is always
  derived server-side from ``analysis -> dataset -> workspace``. Clients never
  supply it.
* ``reviewer_user_id`` always comes from the verified auth context.
* One reviewer may evaluate an analysis once (unique pair). A later attempt is
  rejected, not merged, so a stored opinion is never silently rewritten.
* ``submission_token`` is client-generated per submit action, so an accidental
  double click returns the row that already exists instead of creating another.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.analysis import Analysis
    from app.models.identity import User, Workspace

CORRECTNESS_VALUES = (
    "correct",
    "partially_correct",
    "incorrect",
    "cannot_determine",
)
HUMAN_RUBRIC_VERSION = "1.0"
FEEDBACK_MAX_LENGTH = 4000


class HumanEvaluation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One reviewer's verdict on one completed analysis."""

    __tablename__ = "human_evaluations"
    __table_args__ = (
        CheckConstraint(
            f"correctness IN {CORRECTNESS_VALUES}",
            name="ck_human_evaluations_correctness",
        ),
        CheckConstraint(
            "quality_rating BETWEEN 1 AND 5",
            name="ck_human_evaluations_quality_rating",
        ),
        UniqueConstraint(
            "analysis_id",
            "reviewer_user_id",
            name="uq_human_evaluations_analysis_reviewer",
        ),
        UniqueConstraint(
            "submission_token",
            name="uq_human_evaluations_submission_token",
        ),
        Index(
            "ix_human_evaluations_workspace_created",
            "workspace_id",
            "created_at",
        ),
        Index("ix_human_evaluations_analysis_id", "analysis_id"),
        Index(
            "ix_human_evaluations_reviewer_created",
            "reviewer_user_id",
            "created_at",
        ),
    )

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Snapshot of the reviewer's workspace role at submit time (audit trail).
    reviewer_role: Mapped[str | None] = mapped_column(String(20), nullable=True)

    correctness: Mapped[str] = mapped_column(String(20), nullable=False)
    quality_rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    rubric_version: Mapped[str] = mapped_column(String(20), nullable=False, default=HUMAN_RUBRIC_VERSION)

    submission_token: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    # Optional join keys for the offline human-vs-judge comparison. They stay
    # NULL for ordinary product analyses; no id is ever inferred.
    judge_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    judge_case_id: Mapped[str | None] = mapped_column(String(120), nullable=True)

    analysis: Mapped["Analysis"] = relationship("Analysis")
    workspace: Mapped["Workspace"] = relationship("Workspace")
    reviewer: Mapped["User"] = relationship("User")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"HumanEvaluation(id={self.id!r}, analysis_id={self.analysis_id!r}, "
            f"correctness={self.correctness!r}, quality_rating={self.quality_rating!r})"
        )
