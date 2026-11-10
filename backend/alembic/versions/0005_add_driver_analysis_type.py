"""analyses.analysis_type: add 'driver_analysis' (Step 10 planning layer).
Existing rows are untouched -- this only widens the allowed set.

Revision ID: 0005_add_driver_analysis_type
Revises: 0004_analysis_execution_statuses
Create Date: 2026-09-28

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0005_add_driver_analysis_type"
down_revision: Union[str, None] = "0004_analysis_execution_statuses"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_TYPES = (
    "('kpi', 'aggregation', 'comparison', 'ranking', 'trend', 'distribution', "
    "'anomaly', 'segmentation', 'correlation', 'exploratory')"
)
_NEW_TYPES = (
    "('kpi', 'aggregation', 'comparison', 'ranking', 'trend', 'distribution', "
    "'anomaly', 'segmentation', 'correlation', 'driver_analysis', 'exploratory')"
)


def upgrade() -> None:
    op.drop_constraint("ck_analyses_analysis_type", "analyses", type_="check")
    op.create_check_constraint(
        "ck_analyses_analysis_type",
        "analyses",
        f"analysis_type IS NULL OR analysis_type IN {_NEW_TYPES}",
    )


def downgrade() -> None:
    op.drop_constraint("ck_analyses_analysis_type", "analyses", type_="check")
    op.create_check_constraint(
        "ck_analyses_analysis_type",
        "analyses",
        f"analysis_type IS NULL OR analysis_type IN {_OLD_TYPES}",
    )
