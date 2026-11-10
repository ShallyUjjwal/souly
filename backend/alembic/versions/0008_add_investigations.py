"""investigations table (Step 14): one row per bounded agentic investigation.

Revision ID: 0008_add_investigations
Revises: 0007_align_unique_indexes
Create Date: 2026-09-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008_add_investigations"
down_revision: Union[str, None] = "0007_align_unique_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("original_question", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("max_steps", sa.Integer(), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('planning', 'running', 'waiting_for_clarification', 'completed', 'failed', 'cancelled')",
            name="ck_investigations_status",
        ),
    )
    op.create_index("ix_investigations_conversation_id", "investigations", ["conversation_id"])
    op.create_index("ix_investigations_dataset_id", "investigations", ["dataset_id"])


def downgrade() -> None:
    op.drop_index("ix_investigations_dataset_id", table_name="investigations")
    op.drop_index("ix_investigations_conversation_id", table_name="investigations")
    op.drop_table("investigations")
