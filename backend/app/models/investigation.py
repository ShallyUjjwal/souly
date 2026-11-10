import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

INVESTIGATION_STATUSES = (
    "draft",
    "planning",
    "awaiting_approval",
    "running",
    "paused",
    "waiting_for_clarification",
    "completed",
    "failed",
    "cancelled",
)


class Investigation(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One bounded agentic investigation (Step 14; AI Analyst workspace Phase
    25): an orchestrator runs up to `max_steps` analytical steps, EVERY one of
    which goes through the existing Planner -> SQL Generator -> Validator ->
    Executor pipeline. The agent never touches the database directly and can
    never bypass validation.

    Steps and findings are stored as JSONB (simple, auditable, no graph DB):
    every finding carries the analysis_id it is backed by, giving an evidence
    graph of  Finding -> Analysis -> validated SQL -> executed result  using
    ordinary relational links. The persisted state is also the pause/resume
    foundation (Phase 25 §37): a server restart resumes from the stored state,
    it never restarts the investigation.

    Phase 25: an investigation targets EXACTLY ONE source -- a Dataset (single
    table) or a DataModel (multi-table; dataset_id then NULL) -- plus a user
    facing title. Statuses include the approval gate (awaiting_approval) and
    paused/cancelled lifecycle states; completed analyses are NEVER deleted on
    cancellation (spec §36).
    """

    __tablename__ = "investigations"
    __table_args__ = (
        CheckConstraint(f"status IN {INVESTIGATION_STATUSES}", name="ck_investigations_status"),
        # Exactly one source reference (dataset or data model).
        CheckConstraint(
            "(dataset_id IS NOT NULL) <> (data_model_id IS NOT NULL)",
            name="ck_investigations_single_source",
        ),
        Index("ix_investigations_status", "status"),
    )

    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=True, index=True
    )
    data_model_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_models.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    original_question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="planning")
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False)
    # Structured state: steps[], verified findings (each with its analysis_id),
    # pending clarification question, and the final answer.
    state: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    dataset: Mapped["Dataset | None"] = relationship("Dataset")  # noqa: F821
    data_model: Mapped["DataModel | None"] = relationship("DataModel")  # noqa: F821
    steps: Mapped[list["InvestigationStep"]] = relationship(  # noqa: F821
        "InvestigationStep",
        back_populates="investigation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="InvestigationStep.position",
    )
