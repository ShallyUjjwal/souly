"""AI Analyst investigations (Phase 25, §38): migration 0015.

- investigations: add nullable data_model_id + title, make dataset_id nullable
  (exactly one source via CHECK), extend the status CHECK with the Phase 25
  lifecycle (draft/awaiting_approval/paused), and add the status index.
- investigation_steps (NEW): explicit persisted step rows (previously JSONB
  state only) so step progress, dependencies and analysis links are
  queryable/auditable and pause/resume survives server restarts. Existing
  investigations keep their JSONB state; steps are also mirrored there.

Revision ID: 0015_investigation_workspace
Revises: 0014_report_ai_actions
Create Date: 2026-10-01

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0015_investigation_workspace"
down_revision: Union[str, None] = "0014_report_ai_actions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_STATUSES = (
    "planning",
    "running",
    "waiting_for_clarification",
    "completed",
    "failed",
    "cancelled",
)
_NEW_STATUSES = (
    "draft",
    "planning",
    "awaiting_approval",
    "running",
    "paused",
    "waiting_for_clarification",
    "completed",
    "failed",
    "cancelled",
)


def upgrade() -> None:
    op.add_column(
        "investigations",
        sa.Column(
            "data_model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_models.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.add_column(
        "investigations",
        sa.Column("title", sa.String(length=255), nullable=True),
    )
    # dataset_id becomes nullable (a multi-table investigation targets a model
    # instead). Existing rows keep their dataset_id untouched.
    op.alter_column("investigations", "dataset_id", nullable=True)
    op.create_index("ix_investigations_data_model_id", "investigations", ["data_model_id"])
    op.create_index("ix_investigations_status", "investigations", ["status"])
    op.create_check_constraint(
        "ck_investigations_single_source",
        "investigations",
        "(dataset_id IS NOT NULL) <> (data_model_id IS NOT NULL)",
    )
    # Widen the status CHECK (drop + recreate in PostgreSQL).
    op.drop_constraint("ck_investigations_status", "investigations", type_="check")
    op.create_check_constraint(
        "ck_investigations_status",
        "investigations",
        f"status IN {_NEW_STATUSES}",
    )

    op.create_table(
        "investigation_steps",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "investigation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("investigations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("step_type", sa.String(length=30), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("objective", sa.Text(), nullable=True),
        sa.Column("question", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "analysis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("analyses.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("depends_on", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("result_summary", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("origin", sa.String(length=20), nullable=False, server_default="plan"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "step_type IN ('analysis', 'comparison', 'trend', 'segmentation', 'anomaly_check', "
            "'driver_analysis', 'synthesis')",
            name="ck_investigation_steps_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'skipped', 'cancelled')",
            name="ck_investigation_steps_status",
        ),
        sa.CheckConstraint("position >= 0", name="ck_investigation_steps_position_non_negative"),
    )
    op.create_index("ix_investigation_steps_investigation_id", "investigation_steps", ["investigation_id"])
    op.create_index("ix_investigation_steps_analysis_id", "investigation_steps", ["analysis_id"])
    op.create_index("ix_investigation_steps_status", "investigation_steps", ["status"])


def downgrade() -> None:
    op.drop_table("investigation_steps")
    op.drop_constraint("ck_investigations_status", "investigations", type_="check")
    op.create_check_constraint(
        "ck_investigations_status",
        "investigations",
        f"status IN {_OLD_STATUSES}",
    )
    op.drop_constraint("ck_investigations_single_source", "investigations", type_="check")
    op.drop_index("ix_investigations_status", table_name="investigations")
    op.drop_index("ix_investigations_data_model_id", table_name="investigations")
    op.alter_column("investigations", "dataset_id", nullable=False)
    op.drop_column("investigations", "title")
    op.drop_column("investigations", "data_model_id")
