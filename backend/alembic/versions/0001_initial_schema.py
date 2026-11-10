"""initial schema: datasets, data_columns, analyses, conversations, conversation_messages

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-09-28

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "datasets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("source_type", sa.String(length=10), nullable=False),
        sa.Column("table_name", sa.String(length=63), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("column_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("source_type IN ('csv', 'xlsx', 'xls')", name="ck_datasets_source_type"),
        sa.CheckConstraint("status IN ('processing', 'ready', 'failed')", name="ck_datasets_status"),
        sa.UniqueConstraint("table_name", name="uq_datasets_table_name"),
    )
    op.create_index("ix_datasets_table_name", "datasets", ["table_name"])
    op.create_index("ix_datasets_status", "datasets", ["status"])

    op.create_table(
        "data_columns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("column_name", sa.String(length=255), nullable=False),
        sa.Column("detected_type", sa.String(length=20), nullable=False),
        sa.Column("nullable", sa.Boolean(), nullable=False),
        sa.Column("null_count", sa.Integer(), nullable=False),
        sa.Column("unique_count", sa.Integer(), nullable=False),
        sa.Column("sample_values", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("dataset_id", "column_name", name="uq_data_columns_dataset_column"),
        sa.CheckConstraint(
            "detected_type IN ('integer', 'float', 'numeric', 'string', 'boolean', 'date', 'datetime')",
            name="ck_data_columns_detected_type",
        ),
    )
    op.create_index("ix_data_columns_dataset_id", "data_columns", ["dataset_id"])

    op.create_table(
        "analyses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_question", sa.Text(), nullable=False),
        sa.Column("generated_sql", sa.Text(), nullable=True),
        sa.Column("analysis_type", sa.String(length=20), nullable=True),
        sa.Column("execution_status", sa.String(length=20), nullable=False),
        sa.Column("result_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "execution_status IN ('pending', 'running', 'success', 'failed')",
            name="ck_analyses_execution_status",
        ),
        sa.CheckConstraint(
            "analysis_type IS NULL OR analysis_type IN "
            "('kpi', 'aggregation', 'comparison', 'ranking', 'trend', 'distribution', "
            "'anomaly', 'segmentation', 'correlation', 'exploratory')",
            name="ck_analyses_analysis_type",
        ),
    )
    op.create_index("ix_analyses_dataset_id", "analyses", ["dataset_id"])

    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_conversations_dataset_id", "conversations", ["dataset_id"])

    op.create_table(
        "conversation_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="SET NULL"),
        sa.CheckConstraint("role IN ('user', 'assistant', 'system')", name="ck_conversation_messages_role"),
    )
    op.create_index("ix_conversation_messages_conversation_id", "conversation_messages", ["conversation_id"])


def downgrade() -> None:
    op.drop_table("conversation_messages")
    op.drop_table("conversations")
    op.drop_table("analyses")
    op.drop_table("data_columns")
    op.drop_table("datasets")
