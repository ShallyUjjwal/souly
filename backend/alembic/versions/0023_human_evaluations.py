"""Human evaluations of generated analyses.

Revision ID: 0023_human_evaluations
Revises: 0022_json_and_sheets
Create Date: 2026-12-03

One additive table. Nothing existing is altered:

* ``human_evaluations`` stores a reviewer's verdict (correctness + quality
  rating + optional feedback) about one persisted analysis.
* ``workspace_id`` is denormalised for indexed listing and is always derived
  server-side from analysis -> dataset -> workspace; it is never client input.
* ``(analysis_id, reviewer_user_id)`` is unique: one opinion per reviewer per
  analysis, no silent rewrites.
* ``submission_token`` is unique so an accidental repeated submit replays the
  stored row instead of creating a duplicate.
* ``judge_run_id`` / ``judge_case_id`` are nullable join keys for the offline
  human-vs-judge comparison; they are never populated by inference.

Downgrade drops only this new table.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0023_human_evaluations"
down_revision: Union[str, None] = "0022_json_and_sheets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "human_evaluations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reviewer_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reviewer_role", sa.String(length=20), nullable=True),
        sa.Column("correctness", sa.String(length=20), nullable=False),
        sa.Column("quality_rating", sa.SmallInteger(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("rubric_version", sa.String(length=20), nullable=False, server_default="1.0"),
        sa.Column("submission_token", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("judge_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("judge_case_id", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewer_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "correctness IN ('correct', 'partially_correct', 'incorrect', 'cannot_determine')",
            name="ck_human_evaluations_correctness",
        ),
        sa.CheckConstraint(
            "quality_rating BETWEEN 1 AND 5",
            name="ck_human_evaluations_quality_rating",
        ),
        sa.UniqueConstraint(
            "analysis_id",
            "reviewer_user_id",
            name="uq_human_evaluations_analysis_reviewer",
        ),
        sa.UniqueConstraint(
            "submission_token",
            name="uq_human_evaluations_submission_token",
        ),
    )
    op.create_index(
        "ix_human_evaluations_workspace_created",
        "human_evaluations",
        ["workspace_id", "created_at"],
    )
    op.create_index("ix_human_evaluations_analysis_id", "human_evaluations", ["analysis_id"])
    op.create_index(
        "ix_human_evaluations_reviewer_created",
        "human_evaluations",
        ["reviewer_user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_human_evaluations_reviewer_created", table_name="human_evaluations")
    op.drop_index("ix_human_evaluations_analysis_id", table_name="human_evaluations")
    op.drop_index("ix_human_evaluations_workspace_created", table_name="human_evaluations")
    op.drop_table("human_evaluations")
