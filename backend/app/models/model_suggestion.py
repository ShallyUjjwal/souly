"""AI modeling suggestions (Phase 23).

A ModelSuggestion is ONE proposal from the AI modeling service (or an edited
variant of one). Suggestions are UNTRUSTED metadata: they never influence SQL
generation, join paths, or the semantic layer until a user accepts them, and
only "apply" promotes them into the trusted model structures (DataRelationship
rows, table roles). Provenance is stored on the target objects when applied.

Lifecycle: pending -> accepted/rejected/modified (user review); a new
suggestion run expires the previous pending batch. "expired" suggestions are
kept for history but are dead: they can no longer be accepted.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

SUGGESTION_STATUSES = ("pending", "accepted", "rejected", "modified", "expired")
SUGGESTION_TYPES = (
    "table_role",
    "relationship",
    "measure",
    "dimension",
    "semantic_type",
    "date_field",
    "model_type",
)


class ModelSuggestion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One AI-proposed modeling suggestion awaiting (or past) user review."""

    __tablename__ = "model_suggestions"
    __table_args__ = (
        Index("ix_model_suggestions_data_model_id", "data_model_id"),
        Index("ix_model_suggestions_batch", "batch_id"),
        CheckConstraint(f"suggestion_type IN {SUGGESTION_TYPES}", name="ck_model_suggestions_type"),
        CheckConstraint(f"status IN {SUGGESTION_STATUSES}", name="ck_model_suggestions_status"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)", name="ck_model_suggestions_confidence"),
        CheckConstraint(
            "validation_score IS NULL OR (validation_score >= 0.0 AND validation_score <= 1.0)",
            name="ck_model_suggestions_validation_score",
        ),
    )

    data_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_models.id", ondelete="CASCADE"), nullable=False
    )
    suggestion_type: Mapped[str] = mapped_column(String(30), nullable=False)
    # Type-specific proposal content (e.g. from_table/from_column/cardinality for
    # relationships; name/expression/table for measures). AI output is NEVER
    # trusted directly -- the service rewrites payload fields with verified ids
    # and evidence before storing.
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    validation_score: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Groups the suggestions produced by one AI analysis run.
    batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # Provenance of the REVIEW decision (spec §19): who accepted/rejected/edited.
    reviewed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    data_model: Mapped["DataModel"] = relationship("DataModel", back_populates="suggestions")  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"ModelSuggestion(id={self.id!r}, type={self.suggestion_type!r}, "
            f"status={self.status!r})"
        )
