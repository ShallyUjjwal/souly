"""Align unique constraints/indexes with the ORM metadata.

Migration 0001 created BOTH a unique constraint (uq_datasets_table_name /
uq_dataset_profiles_dataset_id) and a separate plain index
(ix_datasets_table_name / ix_dataset_profiles_dataset_id) on the same columns.
The models declare `unique=True, index=True`, which SQLAlchemy represents as a
single UNIQUE index -- so `alembic check` (first runnable once a live Postgres
existed) flagged drift. This migration consolidates each pair into exactly the
unique index the metadata expects. Uniqueness semantics are unchanged.

Revision ID: 0007_align_unique_indexes
Revises: 0006_add_analysis_insights
Create Date: 2026-09-30

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0007_align_unique_indexes"
down_revision: Union[str, None] = "0006_add_analysis_insights"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("uq_datasets_table_name", "datasets", type_="unique")
    op.drop_index("ix_datasets_table_name", table_name="datasets")
    op.create_index("ix_datasets_table_name", "datasets", ["table_name"], unique=True)

    op.drop_constraint("uq_dataset_profiles_dataset_id", "dataset_profiles", type_="unique")
    op.drop_index("ix_dataset_profiles_dataset_id", table_name="dataset_profiles")
    op.create_index(
        "ix_dataset_profiles_dataset_id", "dataset_profiles", ["dataset_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_dataset_profiles_dataset_id", table_name="dataset_profiles")
    op.create_index("ix_dataset_profiles_dataset_id", "dataset_profiles", ["dataset_id"], unique=False)
    op.create_unique_constraint("uq_dataset_profiles_dataset_id", "dataset_profiles", ["dataset_id"])

    op.drop_index("ix_datasets_table_name", table_name="datasets")
    op.create_index("ix_datasets_table_name", "datasets", ["table_name"], unique=False)
    op.create_unique_constraint("uq_datasets_table_name", "datasets", ["table_name"])
