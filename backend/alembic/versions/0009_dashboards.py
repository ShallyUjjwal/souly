"""dashboards + dashboard_items (Phase 19): persistent boards of verified
analyses. Items reference existing analyses (RESTRICT) and never copy them;
boards belong to exactly one dataset (CASCADE from datasets).

Revision ID: 0009_dashboards
Revises: 0008_add_investigations
Create Date: 2026-09-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0009_dashboards"
down_revision: Union[str, None] = "0008_add_investigations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ITEM_TYPES = ("kpi", "chart", "table", "insight")
_MIN_W, _MAX_W = 2, 12
_MIN_H, _MAX_H = 1, 12


def upgrade() -> None:
    op.create_table(
        "dashboards",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("char_length(name) > 0", name="ck_dashboards_name_not_blank"),
    )
    op.create_index("ix_dashboards_dataset_id", "dashboards", ["dataset_id"])

    op.create_table(
        "dashboard_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "dashboard_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("dashboards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "analysis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("analyses.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("item_type", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("position_x", sa.Integer(), nullable=False),
        sa.Column("position_y", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(f"item_type IN {_ITEM_TYPES}", name="ck_dashboard_items_item_type"),
        sa.CheckConstraint(
            f"width >= {_MIN_W} AND width <= {_MAX_W} AND "
            f"height >= {_MIN_H} AND height <= {_MAX_H}",
            name="ck_dashboard_items_bounds",
        ),
        sa.CheckConstraint(
            "position_x >= 0 AND position_y >= 0", name="ck_dashboard_items_position_non_negative"
        ),
    )
    op.create_index("ix_dashboard_items_dashboard_id", "dashboard_items", ["dashboard_id"])
    op.create_index("ix_dashboard_items_analysis_id", "dashboard_items", ["analysis_id"])


def downgrade() -> None:
    op.drop_index("ix_dashboard_items_analysis_id", table_name="dashboard_items")
    op.drop_index("ix_dashboard_items_dashboard_id", table_name="dashboard_items")
    op.drop_table("dashboard_items")
    op.drop_index("ix_dashboards_dataset_id", table_name="dashboards")
    op.drop_table("dashboards")
