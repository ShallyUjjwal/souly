"""JSON datasets and worksheet-scoped Excel imports.

Revision ID: 0022_json_and_sheets
Revises: 0021_semantic_columns
Create Date: 2026-12-02

Two additive changes:

* Widen the `datasets.source_type` check constraint to include `json`. The old
  constraint predates JSON uploads and would reject them at INSERT time.
* Add nullable `datasets.sheet_name`. A multi-sheet workbook import creates one
  dataset per selected worksheet; this records which worksheet a dataset came
  from. NULL for CSV/JSON uploads and every existing row.

Downgrade refuses while JSON datasets still exist: narrowing the constraint
would fail on those rows, and silently deleting or re-typing user data is not a
migration's decision to make.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022_json_and_sheets"
down_revision: Union[str, None] = "0021_semantic_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_SOURCE_TYPES = "'csv','xlsx','xls'"
_NEW_SOURCE_TYPES = "'csv','xlsx','xls','json'"


def upgrade() -> None:
    op.drop_constraint("ck_datasets_source_type", "datasets", type_="check")
    op.create_check_constraint(
        "ck_datasets_source_type",
        "datasets",
        f"source_type IN ({_NEW_SOURCE_TYPES})",
    )
    op.add_column("datasets", sa.Column("sheet_name", sa.String(length=255), nullable=True))


def downgrade() -> None:
    remaining = op.get_bind().execute(
        sa.text("SELECT count(*) FROM datasets WHERE source_type = 'json'")
    ).scalar_one()
    if remaining:
        raise RuntimeError(
            "Cannot downgrade 0022_json_and_sheets while JSON datasets exist. "
            "Delete or re-import them first."
        )
    op.drop_column("datasets", "sheet_name")
    op.drop_constraint("ck_datasets_source_type", "datasets", type_="check")
    op.create_check_constraint(
        "ck_datasets_source_type",
        "datasets",
        f"source_type IN ({_OLD_SOURCE_TYPES})",
    )
