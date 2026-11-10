"""data models & relationships (Phase 20): logical multi-table models over
existing dataset tables. Metadata only -- no physical merges.

Revision ID: 0010_data_models
Revises: 0009_dashboards
Create Date: 2026-09-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010_data_models"
down_revision: Union[str, None] = "0009_dashboards"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_STATUSES = ("suggested", "accepted", "rejected", "manual")
_REL_TYPES = ("one_to_one", "one_to_many", "many_to_one", "many_to_many")
_JOIN_TYPES = ("inner", "left", "right", "full")
_TABLE_ROLES = ("fact", "dimension", "unknown")


def upgrade() -> None:
    op.create_table(
        "data_models",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    op.create_table(
        "data_model_tables",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "data_model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_models.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alias", sa.String(length=63), nullable=True),
        sa.Column("role", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("data_model_id", "dataset_id", name="uq_data_model_tables_model_dataset"),
        sa.CheckConstraint(f"role IN {_TABLE_ROLES}", name="ck_data_model_tables_role"),
    )
    op.create_index("ix_data_model_tables_data_model_id", "data_model_tables", ["data_model_id"])

    op.create_table(
        "data_relationships",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "data_model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_models.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_column_name", sa.String(length=255), nullable=False),
        sa.Column(
            "target_dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_column_name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="suggested"),
        sa.Column("relationship_type", sa.String(length=20), nullable=True),
        sa.Column("join_type", sa.String(length=10), nullable=False, server_default="left"),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint(
            "data_model_id", "source_dataset_id", "source_column_name", "target_dataset_id", "target_column_name",
            name="uq_data_relationships_pair",
        ),
        sa.CheckConstraint(f"status IN {_STATUSES}", name="ck_data_relationships_status"),
        sa.CheckConstraint(f"relationship_type IN {_REL_TYPES}", name="ck_data_relationships_type"),
        sa.CheckConstraint(f"join_type IN {_JOIN_TYPES}", name="ck_data_relationships_join_type"),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_data_relationships_confidence"),
    )
    op.create_index("ix_data_relationships_data_model_id", "data_relationships", ["data_model_id"])

    op.create_table(
        "derived_dataset_lineage",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "data_model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_models.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_dataset_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("relationship_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("transformation", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("dataset_id", name="uq_derived_dataset_lineage_dataset"),
    )
    op.create_index(
        "ix_derived_dataset_lineage_data_model_id", "derived_dataset_lineage", ["data_model_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_derived_dataset_lineage_data_model_id", table_name="derived_dataset_lineage")
    op.drop_table("derived_dataset_lineage")
    op.drop_index("ix_data_relationships_data_model_id", table_name="data_relationships")
    op.drop_table("data_relationships")
    op.drop_index("ix_data_model_tables_data_model_id", table_name="data_model_tables")
    op.drop_table("data_model_tables")
    op.drop_table("data_models")
