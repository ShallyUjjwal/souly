"""reports: document-style business reports over verified analyses (Phase 21).

Reports reference Analyses (never copy their data); sections and blocks are
ordered children that cascade with the report. The analysis FK is SET NULL so
deleting a referenced analysis severs the reference instead of blocking the
deletion or destroying the report: the block survives with a NULL analysis_id
and the API renders it as "Analysis unavailable" (spec §31). Workspace-level
deletion cascades reports away with their dataset. The analysis-backed block
rule (which block types must carry an analysis_id) is enforced in the service
layer, not the database, so a severed reference is representable.

Revision ID: 0011_reports
Revises: 0010_data_models
Create Date: 2026-09-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0011_reports"
down_revision: Union[str, None] = "0010_data_models"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_BLOCK_TYPES = (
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


def upgrade() -> None:
    op.create_table(
        "reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "data_model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_models.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("char_length(name) > 0", name="ck_reports_name_not_blank"),
        sa.CheckConstraint("char_length(status) > 0", name="ck_reports_status_not_blank"),
        sa.CheckConstraint(
            "(dataset_id IS NOT NULL) <> (data_model_id IS NOT NULL)",
            name="ck_reports_single_source",
        ),
    )
    op.create_index("ix_reports_dataset_id", "reports", ["dataset_id"])
    op.create_index("ix_reports_data_model_id", "reports", ["data_model_id"])

    op.create_table(
        "report_sections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("char_length(title) > 0", name="ck_report_sections_title_not_blank"),
        sa.CheckConstraint("position >= 0", name="ck_report_sections_position_non_negative"),
    )
    op.create_index("ix_report_sections_report_id", "report_sections", ["report_id"])

    op.create_table(
        "report_blocks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_sections.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("block_type", sa.String(length=20), nullable=False),
        sa.Column(
            "analysis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("analyses.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(f"block_type IN {_BLOCK_TYPES}", name="ck_report_blocks_block_type"),
        sa.CheckConstraint("position >= 0", name="ck_report_blocks_position_non_negative"),
    )
    op.create_index("ix_report_blocks_report_id", "report_blocks", ["report_id"])
    op.create_index("ix_report_blocks_section_id", "report_blocks", ["section_id"])
    op.create_index("ix_report_blocks_analysis_id", "report_blocks", ["analysis_id"])


def downgrade() -> None:
    op.drop_index("ix_report_blocks_analysis_id", table_name="report_blocks")
    op.drop_index("ix_report_blocks_section_id", table_name="report_blocks")
    op.drop_index("ix_report_blocks_report_id", table_name="report_blocks")
    op.drop_table("report_blocks")
    op.drop_index("ix_report_sections_report_id", table_name="report_sections")
    op.drop_table("report_sections")
    op.drop_index("ix_reports_data_model_id", table_name="reports")
    op.drop_index("ix_reports_dataset_id", table_name="reports")
    op.drop_table("reports")
