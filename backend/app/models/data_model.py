"""Multi-table data models & semantic layer (Phase 20).

A DataModel groups existing Datasets (one uploaded table each -- reused, not
duplicated) into a logical model. DataRelationships describe how their
physical tables relate; they are METADATA, never a physical merge. Analyses
join tables virtually through these relationships; the physical dataset tables
remain the single source of truth.

Relationship lifecycle: `suggested` (detector) -> `accepted`/`rejected` (user
review) -> usable in analysis; `manual` relationships are user-created and
accepted by definition.
"""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.dataset import Dataset

RELATIONSHIP_STATUSES = ("suggested", "accepted", "rejected", "manual")
RELATIONSHIP_TYPES = ("one_to_one", "one_to_many", "many_to_one", "many_to_many")
JOIN_TYPES = ("inner", "left", "right", "full")
COLUMN_ROLES = ("dimension", "measure", "identifier", "date", "categorical", "numeric", "text")
# Phase 23 provenance: where a trusted definition came from.
PROVENANCE_SOURCES = ("manual", "ai_suggestion")
TABLE_ROLES = ("fact", "dimension", "bridge", "lookup", "unknown")  # Phase 23: bridge/lookup


class DataModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A named logical model grouping one or more uploaded Datasets."""

    __tablename__ = "data_models"

    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    tables: Mapped[list["DataModelTable"]] = relationship(
        "DataModelTable",
        back_populates="data_model",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DataModelTable.created_at",
    )
    relationships: Mapped[list["DataRelationship"]] = relationship(
        "DataRelationship",
        back_populates="data_model",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    suggestions: Mapped[list["ModelSuggestion"]] = relationship(  # noqa: F821
        "ModelSuggestion",
        back_populates="data_model",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"DataModel(id={self.id!r}, name={self.name!r})"


class DataModelTable(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Association between a DataModel and an existing Dataset (alias/role are
    optional semantic metadata; users never have to classify anything)."""

    __tablename__ = "data_model_tables"
    __table_args__ = (
        UniqueConstraint("data_model_id", "dataset_id", name="uq_data_model_tables_model_dataset"),
        Index("ix_data_model_tables_data_model_id", "data_model_id"),
        CheckConstraint(f"role IN {TABLE_ROLES}", name="ck_data_model_tables_role"),
    )

    data_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_models.id", ondelete="CASCADE"), nullable=False
    )
    # Datasets cascade away with their model only if the model is deleted;
    # deleting a Dataset cascades here first via the DB (model membership dies
    # with the table), which is the correct lineage behavior.
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str | None] = mapped_column(String(63), nullable=True)
    role: Mapped[str | None] = mapped_column(String(20), nullable=True)

    data_model: Mapped["DataModel"] = relationship("DataModel", back_populates="tables")
    dataset: Mapped["Dataset"] = relationship("Dataset")  # noqa: F821


class DerivedDatasetLineage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Lineage record for a derived dataset (Phase 20): which DataModel created
    it, from which source datasets/relationships, and how (the exact SQL the
    materialization ran). The derived Dataset itself is a normal Dataset and
    analyzed exactly like any other; this row only explains where it came
    from. No scheduled refresh is implemented in this phase."""

    __tablename__ = "derived_dataset_lineage"
    __table_args__ = (
        Index("ix_derived_dataset_lineage_data_model_id", "data_model_id"),
        UniqueConstraint("dataset_id", name="uq_derived_dataset_lineage_dataset"),
    )

    # One lineage row per derived dataset. Uniqueness is enforced by the
    # explicit UniqueConstraint in __table_args__ (NOT column-level unique=True
    # -- that would create a second unnamed constraint and break alembic check).
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    data_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_models.id", ondelete="SET NULL"), nullable=True
    )
    # Which member datasets the derived table was built FROM. Dangling ids are
    # expected after a source is deleted -- lineage is history, not live state.
    source_dataset_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    relationship_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    transformation: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    def __repr__(self) -> str:  # pragma: no cover
        return f"DerivedDatasetLineage(dataset_id={self.dataset_id!r}, data_model_id={self.data_model_id!r})"


class DataRelationship(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A typed relationship between two columns of two member Datasets. Pure
    metadata: the physical tables are never merged because of it."""

    __tablename__ = "data_relationships"
    __table_args__ = (
        Index("ix_data_relationships_data_model_id", "data_model_id"),
        UniqueConstraint(
            "data_model_id", "source_dataset_id", "source_column_name", "target_dataset_id", "target_column_name",
            name="uq_data_relationships_pair",
        ),
        CheckConstraint(f"status IN {RELATIONSHIP_STATUSES}", name="ck_data_relationships_status"),
        CheckConstraint(f"relationship_type IN {RELATIONSHIP_TYPES}", name="ck_data_relationships_type"),
        CheckConstraint(f"join_type IN {JOIN_TYPES}", name="ck_data_relationships_join_type"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_data_relationships_confidence"),
    )

    data_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_models.id", ondelete="CASCADE"), nullable=False
    )

    source_dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    source_column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    target_dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    target_column_name: Mapped[str] = mapped_column(String(255), nullable=False)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="suggested")
    relationship_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    join_type: Mapped[str] = mapped_column(String(10), nullable=False, default="left")
    # 0..1 support-confidence for detector suggestions; NULL for manual ones.
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    reasons: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # Phase 23 provenance (spec §19): {source, approved_by, approved_at,
    # suggestion_id?}. Only meaningful once status is accepted/manual.
    provenance: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    data_model: Mapped["DataModel"] = relationship("DataModel", back_populates="relationships")
    source_dataset: Mapped["Dataset"] = relationship("Dataset", foreign_keys=[source_dataset_id])  # noqa: F821
    target_dataset: Mapped["Dataset"] = relationship("Dataset", foreign_keys=[target_dataset_id])  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"DataRelationship(id={self.id!r}, status={self.status!r}, "
            f"source={self.source_column_name!r}, target={self.target_column_name!r})"
        )
