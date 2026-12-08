"""dashboard builder: dashboard-wide structured filters.

Revision ID: 0017_dashboard_builder
Revises: 0016_identity_workspaces
Create Date: 2026-11-22

The dashboard item JSONB column already exists; widget specifications are
stored there. This migration adds only the dashboard-level filter list.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0017_dashboard_builder"
down_revision: Union[str, None] = "0016_identity_workspaces"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "dashboards",
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("dashboards", "filters")
