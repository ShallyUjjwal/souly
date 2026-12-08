"""semantic column detection: detected meaning, AI record and user overrides.

Revision ID: 0021_semantic_columns
Revises: 0020_guest_usage_leases
Create Date: 2026-11-30

Additive only. Every new column is nullable, so existing datasets are
untouched; their semantics are computed on demand (rules only) until saved.

* semantic_type / semantic_confidence / semantic_source -- the calibrated
  detection (rules, optionally refined by AI). Never written by the user.
* semantic_details -- reason, label, signals, alternatives and the raw AI
  record, for the review UI and evaluation.
* semantic_override / role_override -- the user's decision. Authoritative:
  profiling uses role_override for the column's analytical role.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0021_semantic_columns"
down_revision: Union[str, None] = "0020_guest_usage_leases"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SEMANTIC_TYPES = (
    "'id','name','email','phone','address','date','datetime','boolean','category',"
    "'currency','percentage','numeric_measure','text','geographic','url','unknown'"
)
_ROLES = "'identifier','dimension','measure','time','attribute'"


def upgrade() -> None:
    op.add_column("data_columns", sa.Column("semantic_type", sa.String(length=32), nullable=True))
    op.add_column("data_columns", sa.Column("semantic_confidence", sa.Float(), nullable=True))
    op.add_column("data_columns", sa.Column("semantic_source", sa.String(length=16), nullable=True))
    op.add_column("data_columns", sa.Column("semantic_details", postgresql.JSONB(), nullable=True))
    op.add_column("data_columns", sa.Column("semantic_override", sa.String(length=32), nullable=True))
    op.add_column("data_columns", sa.Column("role_override", sa.String(length=16), nullable=True))
    op.create_check_constraint(
        "ck_data_columns_semantic_type",
        "data_columns",
        f"semantic_type IS NULL OR semantic_type IN ({_SEMANTIC_TYPES})",
    )
    op.create_check_constraint(
        "ck_data_columns_semantic_override",
        "data_columns",
        f"semantic_override IS NULL OR semantic_override IN ({_SEMANTIC_TYPES})",
    )
    op.create_check_constraint(
        "ck_data_columns_role_override",
        "data_columns",
        f"role_override IS NULL OR role_override IN ({_ROLES})",
    )
    op.create_check_constraint(
        "ck_data_columns_semantic_confidence",
        "data_columns",
        "semantic_confidence IS NULL OR (semantic_confidence >= 0 AND semantic_confidence <= 1)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_data_columns_semantic_confidence", "data_columns", type_="check")
    op.drop_constraint("ck_data_columns_role_override", "data_columns", type_="check")
    op.drop_constraint("ck_data_columns_semantic_override", "data_columns", type_="check")
    op.drop_constraint("ck_data_columns_semantic_type", "data_columns", type_="check")
    op.drop_column("data_columns", "role_override")
    op.drop_column("data_columns", "semantic_override")
    op.drop_column("data_columns", "semantic_details")
    op.drop_column("data_columns", "semantic_source")
    op.drop_column("data_columns", "semantic_confidence")
    op.drop_column("data_columns", "semantic_type")
