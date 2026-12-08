"""Guest usage counters and UX-only session leases (additive correction).

Why this exists
---------------
Migration 0019 shipped the two ownership/audit tables that carry the security
model. Two approved structures were missing:

- `guest_usage` makes quota accounting durable and concurrency-safe. The quota
  cannot live in process memory: uploads/analyses happen against a database,
  multiple workers may serve the same guest, and a restart must not reset an
  abuser's allowance. One row per (session, metric, fixed window) plus an
  atomic `INSERT ... ON CONFLICT DO UPDATE ... WHERE count < limit` is the
  whole enforcement mechanism; it needs no advisory lock to be correct.

- `guest_session_leases` records "a request is actively serving this session"
  for UX and diagnostics only. It is deliberately NOT a safety fence: a lease
  can expire while a statement is still running, so no ownership decision may
  depend on it. Safety is the advisory fence plus the in-transaction predicates
  in `app.guest.fence`.

Neither table can weaken the ownership model: they hold no relation names and
are never consulted when deciding which physical table may be dropped.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0020_guest_usage_leases"
down_revision: Union[str, None] = "0019_guest_sessions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "guest_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("guest_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("metric", sa.String(length=20), nullable=False),
        # Fixed window start (UTC, truncated to the configured window). Fixed
        # buckets keep the counter row addressable by a unique key, which is
        # what makes the atomic upsert possible.
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["guest_session_id"],
            ["guest_sessions.id"],
            name="fk_guest_usage_session",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "guest_session_id",
            "metric",
            "window_start",
            name="uq_guest_usage_window",
        ),
        sa.CheckConstraint("metric IN ('upload','analysis')", name="ck_guest_usage_metric"),
        sa.CheckConstraint("count >= 0", name="ck_guest_usage_count"),
    )
    op.create_index(
        "ix_guest_usage_session_metric",
        "guest_usage",
        ["guest_session_id", "metric", "window_start"],
    )

    op.create_table(
        "guest_session_leases",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("guest_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        # Opaque per-request holder id (never a token, never a user id).
        sa.Column("holder_id", sa.String(length=64), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["guest_session_id"],
            ["guest_sessions.id"],
            name="fk_guest_session_leases_session",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("guest_session_id", "holder_id", name="uq_guest_session_leases_holder"),
    )
    op.create_index("ix_guest_session_leases_expires_at", "guest_session_leases", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_guest_session_leases_expires_at", table_name="guest_session_leases")
    op.drop_table("guest_session_leases")
    op.drop_index("ix_guest_usage_session_metric", table_name="guest_usage")
    op.drop_table("guest_usage")
