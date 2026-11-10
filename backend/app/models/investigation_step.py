"""Investigation steps (Phase 25, §6/§38).

One persisted row per planned/executed analytical step of an Investigation.
Every step that executes carries `analysis_id` pointing at the ordinary
verified Analysis produced by the EXISTING pipeline — steps never hold results
themselves. `depends_on` lists step ids (JSONB) so dependency/cycle validation
and the bounded scheduler are deterministic backend code.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

STEP_TYPES = (
    "analysis",
    "comparison",
    "trend",
    "segmentation",
    "anomaly_check",
    "driver_analysis",
    "synthesis",
)
STEP_STATUSES = ("pending", "running", "completed", "failed", "skipped", "cancelled")
STEP_ORIGINS = ("plan", "adaptive", "follow_up")


class InvestigationStep(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One step of an investigation's plan (or an adaptive/follow-up addition)."""

    __tablename__ = "investigation_steps"
    __table_args__ = (
        Index("ix_investigation_steps_investigation_id", "investigation_id"),
        Index("ix_investigation_steps_analysis_id", "analysis_id"),
        Index("ix_investigation_steps_status", "status"),
        CheckConstraint(f"step_type IN {STEP_TYPES}", name="ck_investigation_steps_type"),
        CheckConstraint(f"status IN {STEP_STATUSES}", name="ck_investigation_steps_status"),
        CheckConstraint("position >= 0", name="ck_investigation_steps_position_non_negative"),
    )

    investigation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False
    )
    step_type: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The concrete analysis question this step runs (AI-proposed, backend-
    # validated against the real schema by the planner).
    question: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # The verified Analysis this step produced (SET NULL if the analysis row
    # is removed; the step keeps its audit trail).
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True
    )
    # step_ids this step depends on (["step_1", ...]).
    depends_on: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    result_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # plan = from the approved plan; adaptive = AI follow-up grounded in a
    # verified result (bounded by max_adaptive_steps); follow_up = user ask.
    origin: Mapped[str] = mapped_column(String(20), nullable=False, default="plan")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    investigation: Mapped["Investigation"] = relationship("Investigation", back_populates="steps")  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"InvestigationStep(id={self.id!r}, title={self.title!r}, "
            f"status={self.status!r})"
        )
