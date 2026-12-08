"""schema review: versioned detected, AI and final schemas.

Revision ID: 0018_schema_configuration
Revises: 0017_dashboard_builder
Create Date: 2026-11-22

Additive only. Existing datasets keep their current typed table and receive a
schema_version of 1; raw_table_name is null until they are re-uploaded or a raw
snapshot is available, so manual editing remains possible for new uploads without
breaking legacy rows.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0018_schema_configuration"
down_revision: Union[str, None] = "0017_dashboard_builder"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "datasets",
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "datasets",
        sa.Column("schema_status", sa.String(length=20), nullable=False, server_default="detected"),
    )
    op.add_column("datasets", sa.Column("detected_schema", postgresql.JSONB(), nullable=True))
    op.add_column("datasets", sa.Column("ai_schema", postgresql.JSONB(), nullable=True))
    op.add_column("datasets", sa.Column("final_schema", postgresql.JSONB(), nullable=True))
    op.add_column("datasets", sa.Column("raw_table_name", sa.String(length=63), nullable=True))
    op.add_column("datasets", sa.Column("processing_stage", sa.String(length=40), nullable=True))
    op.add_column(
        "datasets",
        sa.Column("processing_progress", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("datasets", sa.Column("processing_error", sa.Text(), nullable=True))
    op.add_column("datasets", sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("datasets", sa.Column("processing_completed_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("data_columns", sa.Column("original_name", sa.String(length=255), nullable=True))
    op.add_column("data_columns", sa.Column("final_type", sa.String(length=20), nullable=True))
    op.add_column("data_columns", sa.Column("ai_suggested_type", sa.String(length=20), nullable=True))
    op.add_column("data_columns", sa.Column("type_confidence", sa.Float(), nullable=True))
    op.add_column("data_columns", sa.Column("inference_details", postgresql.JSONB(), nullable=True))
    op.add_column(
        "data_columns",
        sa.Column("is_primary_key", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "data_columns",
        sa.Column("is_unique", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "data_columns",
        sa.Column("is_excluded", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("data_columns", sa.Column("ordinal", sa.Integer(), nullable=True))

    # The original check constraint only admitted the analytical vocabulary.
    # Detected types now retain storage-specific choices (BIGINT/DECIMAL/TEXT/
    # TIMESTAMP) so the review UI can distinguish them from the initial guess.
    op.drop_constraint("ck_data_columns_detected_type", "data_columns", type_="check")
    op.create_check_constraint(
        "ck_data_columns_detected_type",
        "data_columns",
        "detected_type IN ('integer','bigint','float','decimal','numeric','string','text','boolean','date','timestamp','datetime')",
    )

    op.create_index(
        "ix_datasets_workspace_created",
        "datasets",
        ["workspace_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_analyses_dataset_created",
        "analyses",
        ["dataset_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_analyses_dataset_created", table_name="analyses")
    op.drop_index("ix_datasets_workspace_created", table_name="datasets")

    op.drop_constraint("ck_data_columns_detected_type", "data_columns", type_="check")
    op.create_check_constraint(
        "ck_data_columns_detected_type",
        "data_columns",
        "detected_type IN ('integer','float','numeric','string','boolean','date','datetime')",
    )
    op.drop_column("data_columns", "ordinal")
    op.drop_column("data_columns", "is_excluded")
    op.drop_column("data_columns", "is_unique")
    op.drop_column("data_columns", "is_primary_key")
    op.drop_column("data_columns", "inference_details")
    op.drop_column("data_columns", "type_confidence")
    op.drop_column("data_columns", "ai_suggested_type")
    op.drop_column("data_columns", "final_type")
    op.drop_column("data_columns", "original_name")

    op.drop_column("datasets", "processing_completed_at")
    op.drop_column("datasets", "processing_started_at")
    op.drop_column("datasets", "processing_error")
    op.drop_column("datasets", "processing_progress")
    op.drop_column("datasets", "processing_stage")
    op.drop_column("datasets", "raw_table_name")
    op.drop_column("datasets", "final_schema")
    op.drop_column("datasets", "ai_schema")
    op.drop_column("datasets", "detected_schema")
    op.drop_column("datasets", "schema_status")
    op.drop_column("datasets", "schema_version")
