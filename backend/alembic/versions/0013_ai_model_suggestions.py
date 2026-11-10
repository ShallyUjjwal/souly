"""AI modeling suggestions (Phase 23): model_suggestions table, extended table
roles (bridge/lookup), and relationship provenance.

Suggestions are UNTRUSTED AI proposals: they never participate in join paths
or SQL generation until a user accepts them. The role CHECK on
data_model_tables is widened (not narrowed) so existing rows stay valid;
provenance is a nullable JSONB addition to data_relationships.

Revision ID: 0013_ai_model_suggestions
Revises: 0012_report_distribution
Create Date: 2026-10-01

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0013_ai_model_suggestions"
down_revision: Union[str, None] = "0012_report_distribution"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "model_suggestions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "data_model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_models.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("suggestion_type", sa.String(length=30), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("validation_score", sa.Numeric(4, 3), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_by", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "suggestion_type IN ('table_role', 'relationship', 'measure', 'dimension', "
            "'semantic_type', 'date_field', 'model_type')",
            name="ck_model_suggestions_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'modified', 'expired')",
            name="ck_model_suggestions_status",
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)",
            name="ck_model_suggestions_confidence",
        ),
        sa.CheckConstraint(
            "validation_score IS NULL OR (validation_score >= 0.0 AND validation_score <= 1.0)",
            name="ck_model_suggestions_validation_score",
        ),
    )
    op.create_index("ix_model_suggestions_data_model_id", "model_suggestions", ["data_model_id"])
    op.create_index("ix_model_suggestions_batch", "model_suggestions", ["batch_id"])

    # Phase 23 table roles: bridge (many-to-many connector) and lookup (code
    # tables). Widening a CHECK requires drop+recreate in PostgreSQL.
    op.drop_constraint("ck_data_model_tables_role", "data_model_tables", type_="check")
    op.create_check_constraint(
        "ck_data_model_tables_role",
        "data_model_tables",
        "role IN ('fact', 'dimension', 'bridge', 'lookup', 'unknown')",
    )

    # Provenance for trusted relationship definitions (spec §19).
    op.add_column(
        "data_relationships",
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("data_relationships", "provenance")
    op.drop_constraint("ck_data_model_tables_role", "data_model_tables", type_="check")
    op.create_check_constraint(
        "ck_data_model_tables_role",
        "data_model_tables",
        "role IN ('fact', 'dimension', 'unknown')",
    )
    op.drop_index("ix_model_suggestions_batch", table_name="model_suggestions")
    op.drop_index("ix_model_suggestions_data_model_id", table_name="model_suggestions")
    op.drop_table("model_suggestions")
