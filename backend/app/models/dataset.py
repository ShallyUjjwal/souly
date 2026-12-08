import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.analysis import Analysis
    from app.models.conversation import Conversation
    from app.models.data_column import DataColumn
    from app.models.dataset_profile import DatasetProfile

SOURCE_TYPES = ("csv", "xlsx", "xls", "json")
DATASET_STATUSES = ("processing", "ready", "failed")


class Dataset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An uploaded dataset and the PostgreSQL table it has been materialized into."""

    __tablename__ = "datasets"
    __table_args__ = (
        CheckConstraint(f"source_type IN {SOURCE_TYPES}", name="ck_datasets_source_type"),
        CheckConstraint(f"status IN {DATASET_STATUSES}", name="ck_datasets_status"),
        # A dataset is owned by a workspace or by a guest session, never both.
        # Both NULL is only the legacy/AUTH_REQUIRED=false mode (Phase 4 tests).
        CheckConstraint(
            "NOT (workspace_id IS NOT NULL AND guest_session_id IS NOT NULL)",
            name="ck_datasets_owner_exclusive",
        ),
        Index("ix_datasets_status", "status"),
        Index("ix_datasets_workspace_created", "workspace_id", "created_at"),
        Index(
            "ix_datasets_guest_session_id",
            "guest_session_id",
            postgresql_where=text("guest_session_id IS NOT NULL"),
        ),
    )

    # Workspace tenancy (Phase 4). Legacy rows are backfilled by migration 0016;
    # every new row is created with the verified request workspace.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Guest ownership (Phase 1D). RESTRICT, never CASCADE: deleting a session
    # row while its datasets still exist must fail loudly rather than destroy
    # the only reference to a physical table. Cleanup captures relation names
    # from these rows first and does metadata + DDL in one transaction.
    guest_session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "guest_sessions.id",
            ondelete="RESTRICT",
            name="fk_datasets_guest_session_id",
        ),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(10), nullable=False)
    # Worksheet this dataset was imported from. Set only for multi-sheet
    # workbook imports; NULL for CSV/JSON and every pre-existing row.
    sheet_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Internal, system-generated SQL identifier -- never derived from user input.
    table_name: Mapped[str] = mapped_column(String(63), unique=True, nullable=False, index=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="processing")

    # Schema review (Phase 30). Detected, AI-suggested and user-final schemas are
    # deliberately separate snapshots. `final_schema` is the source of truth used
    # to build the physical table; the AI can never write it directly.
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    schema_status: Mapped[str] = mapped_column(String(20), nullable=False, default="detected")
    detected_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ai_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    final_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # All-text immutable snapshot of the uploaded values, used to validate and
    # rebuild the typed table after a manual schema change. Null for legacy rows.
    raw_table_name: Mapped[str | None] = mapped_column(String(63), nullable=True)
    processing_stage: Mapped[str | None] = mapped_column(String(40), nullable=True)
    processing_progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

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
