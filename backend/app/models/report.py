"""Report models (Phase 21): document-style business reports over existing
verified Analyses.

Architecture rules enforced by this schema design:
- A Report NEVER copies analytical data. Every analytical block (kpi, chart,
  table, insight, possible_driver, analysis) stores `analysis_id` and renders
  from the referenced Analysis's verified result at read time. Only
  presentation-only blocks (title, text, divider) carry their own `content`.
- Reports are document-structured: Report → ordered ReportSections → ordered
  ReportBlocks. Deleting a Report cascades to both. Deleting an Analysis must
  NOT delete the block: the FK is RESTRICT at the DB level, so an Analysis
  still referenced by a report block cannot be deleted directly; workspace
  deletion (dataset delete) cascades analyses and leaves blocks with dangling
  references, which the API renders as "Analysis unavailable" + [Remove Block]
  (spec §31) rather than breaking the report.
- `updated_at` bumps on every mutation (TimestampMixin) so a future versioning
  phase can diff states without a schema change.

Source model (spec §3): a report belongs to exactly one source — a Dataset,
a DataModel, or a Derived Dataset (which IS a Dataset, flagged by lineage) —
exactly one of dataset_id / data_model_id is set. Analysis references are
validated against that source (spec §12, §30).
"""

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.analysis import Analysis
    from app.models.data_model import DataModel
    from app.models.dataset import Dataset

REPORT_STATUSES = ("draft", "final")
# block_type vocabulary (spec §5). "analysis" is the generic embed; kpi/chart/
# table/insight/possible_driver are focused renderers over the same reference.
REPORT_BLOCK_TYPES = (
    "title",
    "text",
    "kpi",
    "chart",
    "table",
    "insight",
    "possible_driver",
    "analysis",
    "divider",
)
# Block types that must reference an existing Analysis (spec §6).
ANALYSIS_BACKED_BLOCK_TYPES = ("kpi", "chart", "table", "insight", "possible_driver", "analysis")


class Report(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A named business report over one verified-analysis source."""

    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("char_length(name) > 0", name="ck_reports_name_not_blank"),
        CheckConstraint(
            "char_length(status) > 0", name="ck_reports_status_not_blank"
        ),
        Index("ix_reports_dataset_id", "dataset_id"),
        Index("ix_reports_data_model_id", "data_model_id"),
        # Exactly one source reference must be present.
        CheckConstraint(
            "(dataset_id IS NOT NULL) <> (data_model_id IS NOT NULL)",
            name="ck_reports_single_source",
        ),
    )

    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=True,
    )
    data_model_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_models.id", ondelete="CASCADE"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")

    dataset: Mapped["Dataset | None"] = relationship("Dataset")  # noqa: F821
    data_model: Mapped["DataModel | None"] = relationship("DataModel")  # noqa: F821
    sections: Mapped[list["ReportSection"]] = relationship(
        "ReportSection",
        back_populates="report",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ReportSection.position",
    )
    blocks: Mapped[list["ReportBlock"]] = relationship(
        "ReportBlock",
        back_populates="report",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ReportBlock.position",
    )
    # Phase 22 distribution children (exports, share, schedules, deliveries).
    shares: Mapped[list["ReportShare"]] = relationship(  # noqa: F821
        "ReportShare",
        back_populates="report",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    exports: Mapped[list["ReportExport"]] = relationship(  # noqa: F821
        "ReportExport",
        back_populates="report",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    schedules: Mapped[list["ReportSchedule"]] = relationship(  # noqa: F821
        "ReportSchedule",
        back_populates="report",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    deliveries: Mapped[list["ReportDelivery"]] = relationship(  # noqa: F821
        "ReportDelivery",
        back_populates="report",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    # Phase 24: AI assistant proposals (suggestion-first; never auto-applied).
    ai_actions: Mapped[list["ReportAIAction"]] = relationship(  # noqa: F821
        "ReportAIAction",
        back_populates="report",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"Report(id={self.id!r}, name={self.name!r})"


class ReportSection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An ordered, named group of blocks inside one report."""

    __tablename__ = "report_sections"
    __table_args__ = (
        Index("ix_report_sections_report_id", "report_id"),
        CheckConstraint("char_length(title) > 0", name="ck_report_sections_title_not_blank"),
        CheckConstraint("position >= 0", name="ck_report_sections_position_non_negative"),
    )

    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    report: Mapped["Report"] = relationship("Report", back_populates="sections")
    blocks: Mapped[list["ReportBlock"]] = relationship(
        "ReportBlock",
        back_populates="section",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ReportBlock.position",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"ReportSection(id={self.id!r}, title={self.title!r})"


class ReportBlock(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One content unit on the report canvas.

    `analysis_id` is SET NULL: deleting a referenced analysis neither fails the
delete nor destroys the report's structure. The block survives with a NULL
reference and the API renders it as "Analysis unavailable" with a Remove
action (spec §31). Whether a block type must carry an analysis_id is enforced
in the service layer at creation time, not here, so a severed reference is
representable in the database.
    """

    __tablename__ = "report_blocks"
    __table_args__ = (
        Index("ix_report_blocks_report_id", "report_id"),
        Index("ix_report_blocks_section_id", "section_id"),
        Index("ix_report_blocks_analysis_id", "analysis_id"),
        CheckConstraint(f"block_type IN {REPORT_BLOCK_TYPES}", name="ck_report_blocks_block_type"),
        CheckConstraint("position >= 0", name="ck_report_blocks_position_non_negative"),
    )

    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("report_sections.id", ondelete="CASCADE"), nullable=True
    )
    block_type: Mapped[str] = mapped_column(String(20), nullable=False)
    # SET NULL (not RESTRICT/CASCADE): deletion of the analysis must neither
    # fail the delete nor silently destroy the report's structure (spec §31).
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("analyses.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Presentation-only content (text/body, title text, AI narrative). NEVER
    # an authoritative analytical value -- analytical blocks read from the
    # referenced Analysis instead (spec §6).
    content: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    width: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    configuration: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    report: Mapped["Report"] = relationship("Report", back_populates="blocks")
    section: Mapped["ReportSection | None"] = relationship("ReportSection", back_populates="blocks")
    analysis: Mapped["Analysis | None"] = relationship("Analysis")  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return f"ReportBlock(id={self.id!r}, block_type={self.block_type!r})"
