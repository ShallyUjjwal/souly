import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.dataset import Dataset

DETECTED_TYPES = (
    "integer",
    "bigint",
    "float",
    "decimal",
    "numeric",
    "string",
    "text",
    "boolean",
    "date",
    "timestamp",
    "datetime",
)


# Mirrors app/services/semantic_detection.SEMANTIC_TYPES / ROLES and migration
# 0021 (kept literal here so the model has no service-layer import).
SEMANTIC_TYPE_VALUES = (
    "id", "name", "email", "phone", "address", "date", "datetime", "boolean", "category",
    "currency", "percentage", "numeric_measure", "text", "geographic", "url", "unknown",
)
ROLE_VALUES = ("identifier", "dimension", "measure", "time", "attribute")


class DataColumn(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Profiling metadata for a single column of a Dataset's materialized table."""

    __tablename__ = "data_columns"
    __table_args__ = (
        UniqueConstraint("dataset_id", "column_name", name="uq_data_columns_dataset_column"),
        CheckConstraint(f"detected_type IN {DETECTED_TYPES}", name="ck_data_columns_detected_type"),
        CheckConstraint(
            f"semantic_type IS NULL OR semantic_type IN {SEMANTIC_TYPE_VALUES}",
            name="ck_data_columns_semantic_type",
        ),
        CheckConstraint(
            f"semantic_override IS NULL OR semantic_override IN {SEMANTIC_TYPE_VALUES}",
            name="ck_data_columns_semantic_override",
        ),
        CheckConstraint(
            f"role_override IS NULL OR role_override IN {ROLE_VALUES}",
            name="ck_data_columns_role_override",
        ),
        CheckConstraint(
            "semantic_confidence IS NULL OR (semantic_confidence >= 0 AND semantic_confidence <= 1)",
            name="ck_data_columns_semantic_confidence",
        ),
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detected_type: Mapped[str] = mapped_column(String(20), nullable=False)
    # The user-approved type is authoritative. It can be one of the extended
    # schema types (bigint/decimal/timestamp/text); effective_type normalizes it
    # to the analytical vocabulary used by profiling and SQL planning.
    final_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ai_suggested_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    type_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    inference_details: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    is_primary_key: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_unique: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_excluded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ordinal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Semantic meaning (migration 0021). semantic_* is the calibrated detection
    # (rules, optionally refined by AI); *_override is the user's decision and
    # is authoritative for the analytical role used by profiling.
    semantic_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    semantic_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    semantic_source: Mapped[str | None] = mapped_column(String(16), nullable=True)
    semantic_details: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    semantic_override: Mapped[str | None] = mapped_column(String(32), nullable=True)
    role_override: Mapped[str | None] = mapped_column(String(16), nullable=True)
    nullable: Mapped[bool] = mapped_column(nullable=False, default=True)
    null_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Small representative sample only (see MAX_SAMPLE_VALUES) -- never the full column.
    sample_values: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="columns")

    @property
    def effective_type(self) -> str:
        """The final type mapped to the profile/query vocabulary.

        The physical table is materialized from final_type; this mapping is the
        single place that translates storage-specific choices (BIGINT, DECIMAL,
        TIMESTAMP, TEXT) into the analytical families the planner understands.
        """
        selected = (self.final_type or self.detected_type or "string").lower()
        return {
            "bigint": "integer",
            "decimal": "float",
            "timestamp": "datetime",
            "text": "string",
        }.get(selected, selected)

    def __repr__(self) -> str:  # pragma: no cover
        return f"DataColumn(id={self.id!r}, column_name={self.column_name!r}, detected_type={self.detected_type!r})"
