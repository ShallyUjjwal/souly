"""analyses.execution_status: add the execution lifecycle (validated -> executing
-> completed/execution_failed) on top of the generation/validation lifecycle from
migration 0003.

Revision ID: 0004_analysis_execution_statuses
Revises: 0003_analysis_lifecycle_statuses
Create Date: 2026-09-28

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0004_analysis_execution_statuses"
down_revision: Union[str, None] = "0003_analysis_lifecycle_statuses"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_STATUSES = (
    "('pending', 'generated', 'needs_clarification', 'generation_failed', "
    "'validated', 'validation_failed')"
)
_NEW_STATUSES = (
    "('pending', 'generated', 'needs_clarification', 'generation_failed', "
    "'validated', 'validation_failed', 'executing', 'completed', 'execution_failed')"
)


def upgrade() -> None:
    op.drop_constraint("ck_analyses_execution_status", "analyses", type_="check")
    op.create_check_constraint(
        "ck_analyses_execution_status",
        "analyses",
        f"execution_status IN {_NEW_STATUSES}",
    )


def downgrade() -> None:
    op.drop_constraint("ck_analyses_execution_status", "analyses", type_="check")
    op.create_check_constraint(
        "ck_analyses_execution_status",
        "analyses",
        f"execution_status IN {_OLD_STATUSES}",
    )
