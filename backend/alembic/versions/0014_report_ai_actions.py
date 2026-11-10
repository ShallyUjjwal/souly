"""AI report actions (Phase 24): report_ai_actions -- the suggestion-first
audit foundation for the AI Report Assistant. One row per structured AI
proposal; only an explicit user Apply mutates the report (through the
existing Phase 21 report services), and the row records who approved what.

Revision ID: 0014_report_ai_actions
Revises: 0013_ai_model_suggestions
Create Date: 2026-10-01

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0014_report_ai_actions"
down_revision: Union[str, None] = "0013_ai_model_suggestions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "report_ai_actions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action_type", sa.String(length=30), nullable=False),
        sa.Column("input_context_hash", sa.String(length=64), nullable=True),
        sa.Column("request_text", sa.Text(), nullable=True),
        sa.Column(
            "proposed_changes", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"
        ),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="suggested"),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "action_type IN ('assistant', 'executive_summary', 'restructure', 'rewrite', "
            "'conclusion', 'check', 'missing_analysis')",
            name="ck_report_ai_actions_type",
        ),
        sa.CheckConstraint(
            "status IN ('suggested', 'applied', 'dismissed')",
            name="ck_report_ai_actions_status",
        ),
    )
    op.create_index("ix_report_ai_actions_report_id", "report_ai_actions", ["report_id"])


def downgrade() -> None:
    op.drop_index("ix_report_ai_actions_report_id", table_name="report_ai_actions")
    op.drop_table("report_ai_actions")
