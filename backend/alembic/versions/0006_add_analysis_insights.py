"""analyses.insights: JSONB column storing the generated BusinessInsightResponse
(Step 12). Nullable, additive -- existing rows are untouched.

Revision ID: 0006_add_analysis_insights
Revises: 0005_add_driver_analysis_type
Create Date: 2026-09-28

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006_add_analysis_insights"
down_revision: Union[str, None] = "0005_add_driver_analysis_type"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "analyses",
        sa.Column("insights", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("analyses", "insights")
