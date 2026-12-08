"""Dashboard models (Phase 19): persistent boards of verified analyses.

A Dashboard belongs to exactly one Dataset (no cross-dataset contamination).
A DashboardItem is a grid position + presentation title + item type that
REFERENCES an existing Analysis -- it never copies the analysis's SQL, result
rows, or insights. The Analysis remains the single source of truth; rendering
a board simply embeds the analysis brief (the same shape conversation turns
embed), built from the persisted analysis record with no re-execution.

Deleting a Dashboard cascades to its items (they have no meaning without the
board) but NEVER deletes the referenced Analyses -- those belong to the
dataset's auditable analytical history.
"""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.analysis import Analysis
    from app.models.dataset import Dataset

DASHBOARD_ITEM_TYPES = ("kpi", "chart", "table", "insight")

# Logical grid bounds (NOT pixels). Enforced at the service boundary with
# configurable settings AND at the database with CHECK constraints as a hard
# backstop. X grows rightward from 0; Y grows downward from 0.
MIN_ITEM_WIDTH = 2
MAX_ITEM_WIDTH = 12
MIN_ITEM_HEIGHT = 1
MAX_ITEM_HEIGHT = 12


class Dashboard(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A named board of verified analyses for exactly one dataset."""

    __tablename__ = "dashboards"
    __table_args__ = (
        Index("ix_dashboards_dataset_id", "dataset_id"),
        CheckConstraint("char_length(name) > 0", name="ck_dashboards_name_not_blank"),
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Dashboard-wide filters are validated against the dataset profile before
    # they are saved, then applied when widgets are refreshed. They are a
    # specification, never SQL text.
    filters: Mapped[list[dict] | None] = mapped_column(JSONB, nullable=True, default=list)

    dataset: Mapped["Dataset"] = relationship("Dataset")  # noqa: F821
    items: Mapped[list["DashboardItem"]] = relationship(
        "DashboardItem",
        back_populates="dashboard",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DashboardItem.position_y, DashboardItem.position_x",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"Dashboard(id={self.id!r}, name={self.name!r})"


class DashboardItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One card on a board: a reference to an existing Analysis plus grid
    position and presentation-level configuration (JSONB). No analytical data
    is ever copied here. Carries updated_at because items are moved/resized."""

    __tablename__ = "dashboard_items"
    __table_args__ = (
        Index("ix_dashboard_items_dashboard_id", "dashboard_id"),
        Index("ix_dashboard_items_analysis_id", "analysis_id"),
        CheckConstraint(f"item_type IN {DASHBOARD_ITEM_TYPES}", name="ck_dashboard_items_item_type"),
        CheckConstraint(
            f"width >= {MIN_ITEM_WIDTH} AND width <= {MAX_ITEM_WIDTH} AND "
            f"height >= {MIN_ITEM_HEIGHT} AND height <= {MAX_ITEM_HEIGHT}",
            name="ck_dashboard_items_bounds",
        ),
        CheckConstraint("position_x >= 0 AND position_y >= 0", name="ck_dashboard_items_position_non_negative"),
    )

    dashboard_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dashboards.id", ondelete="CASCADE"), nullable=False
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        # RESTRICT (not CASCADE/SET NULL): a dashboard card must never expose a
        # broken reference, and deleting an Analysis must not silently rewrite
        # boards. Dataset deletion removes datasets, analyses, dashboards and
        # items together via the dataset CASCADE chain.
        ForeignKey("analyses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    item_type: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    position_x: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    position_y: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    width: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    configuration: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    dashboard: Mapped["Dashboard"] = relationship("Dashboard", back_populates="items")
    analysis: Mapped["Analysis"] = relationship("Analysis")  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return f"DashboardItem(id={self.id!r}, item_type={self.item_type!r})"
