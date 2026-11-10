import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.dataset import Dataset

DETECTED_TYPES = ("integer", "float", "numeric", "string", "boolean", "date", "datetime")


class DataColumn(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Profiling metadata for a single column of a Dataset's materialized table."""

    __tablename__ = "data_columns"
    __table_args__ = (
        UniqueConstraint("dataset_id", "column_name", name="uq_data_columns_dataset_column"),
        CheckConstraint(f"detected_type IN {DETECTED_TYPES}", name="ck_data_columns_detected_type"),
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    detected_type: Mapped[str] = mapped_column(String(20), nullable=False)
    nullable: Mapped[bool] = mapped_column(nullable=False, default=True)
    null_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Small representative sample only (see MAX_SAMPLE_VALUES) -- never the full column.
    sample_values: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="columns")

    def __repr__(self) -> str:  # pragma: no cover
        return f"DataColumn(id={self.id!r}, column_name={self.column_name!r}, detected_type={self.detected_type!r})"
