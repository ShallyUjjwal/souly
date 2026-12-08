import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.dataset import Dataset

EXECUTION_STATUSES = (
    "pending",
    "generated",
    "needs_clarification",
    "generation_failed",
    "validated",
    "validation_failed",
    "executing",
    "completed",
    "execution_failed",
)
ANALYSIS_TYPES = (
    "kpi",
    "aggregation",
    "comparison",
    "ranking",
    "trend",
    "distribution",
    "anomaly",
    "segmentation",
    "correlation",
    "driver_analysis",
    "exploratory",
)


class Analysis(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A single natural-language question asked against a Dataset: its AI-generated
    SQL, that SQL's validation outcome, and (if validated) its execution result
    in result_metadata. The result is bounded at execution time (row/byte limits)
    and persisted under result_metadata["result"] -- GET /analysis/{id} rebuilds
    the public response from it without re-running SQL.

    `insights` holds the (optional) generated BusinessInsightResponse. Insight
    generation failing never flips a successfully executed analysis to a failed
    state -- execution_status stays "completed"; insights.generated=false with a
    limitation note is how that's reflected instead (see app/ai/analyst.py)."""

    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint(f"execution_status IN {EXECUTION_STATUSES}", name="ck_analyses_execution_status"),
        CheckConstraint(
            f"analysis_type IS NULL OR analysis_type IN {ANALYSIS_TYPES}", name="ck_analyses_analysis_type"
        ),
        Index("ix_analyses_dataset_created", "dataset_id", "created_at"),
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_question: Mapped[str] = mapped_column(Text, nullable=False)
    generated_sql: Mapped[str | None] = mapped_column(Text, nullable=True)
    analysis_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    execution_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    result_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    insights: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="analyses")

    def __repr__(self) -> str:  # pragma: no cover
        return f"Analysis(id={self.id!r}, execution_status={self.execution_status!r})"
