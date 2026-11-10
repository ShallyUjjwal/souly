"""analyses.execution_status: replace the placeholder lifecycle with the real
generation/validation lifecycle (pending -> generated/needs_clarification/
generation_failed -> validated/validation_failed). Execution is a later phase.

Revision ID: 0003_analysis_lifecycle_statuses
Revises: 0002_dataset_profiles
Create Date: 2026-09-28

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0003_analysis_lifecycle_statuses"
down_revision: Union[str, None] = "0002_dataset_profiles"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_STATUSES = "('pending', 'running', 'success', 'failed')"
_NEW_STATUSES = (
    "('pending', 'generated', 'needs_clarification', 'generation_failed', "
    "'validated', 'validation_failed')"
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
