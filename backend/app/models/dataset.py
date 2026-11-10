import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.analysis import Analysis
    from app.models.conversation import Conversation
    from app.models.data_column import DataColumn
    from app.models.dataset_profile import DatasetProfile

SOURCE_TYPES = ("csv", "xlsx", "xls")
DATASET_STATUSES = ("processing", "ready", "failed")


class Dataset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An uploaded dataset and the PostgreSQL table it has been materialized into."""

    __tablename__ = "datasets"
    __table_args__ = (
        CheckConstraint(f"source_type IN {SOURCE_TYPES}", name="ck_datasets_source_type"),
        CheckConstraint(f"status IN {DATASET_STATUSES}", name="ck_datasets_status"),
        Index("ix_datasets_status", "status"),
    )

    # Workspace tenancy (Phase 4). Legacy rows are backfilled by migration 0016;
    # every new row is created with the verified request workspace.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(10), nullable=False)
    # Internal, system-generated SQL identifier -- never derived from user input.
    table_name: Mapped[str] = mapped_column(String(63), unique=True, nullable=False, index=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="processing")

    columns: Mapped[list["DataColumn"]] = relationship(
        "DataColumn", back_populates="dataset", cascade="all, delete-orphan", passive_deletes=True
    )
    analyses: Mapped[list["Analysis"]] = relationship(
        "Analysis", back_populates="dataset", cascade="all, delete-orphan", passive_deletes=True
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        "Conversation", back_populates="dataset", cascade="all, delete-orphan", passive_deletes=True
    )
    profile: Mapped["DatasetProfile | None"] = relationship(
        "DatasetProfile",
        back_populates="dataset",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"Dataset(id={self.id!r}, name={self.name!r}, status={self.status!r})"
