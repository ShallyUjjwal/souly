"""guest access: session-scoped ownership, transfer claims, audit.

Revision ID: 0019_guest_sessions
Revises: 0018_schema_configuration
Create Date: 2026-11-24

Scope (P1 only): schema for a guest principal. No runtime behaviour is enabled
by this migration, and no cleanup sweep is introduced.

Ownership model
---------------
A guest dataset is owned by exactly one `guest_sessions` row through
`datasets.guest_session_id`. Conversations, analyses, messages, columns and
profiles keep deriving their ownership from the dataset (they already cascade
from it), so no second owner column is added and no existing ownership path
changes. `workspace_id` and `guest_session_id` are mutually exclusive; both may
be NULL only for the existing AUTH_REQUIRED=false test/legacy mode.

Cleanup model
-------------
There is deliberately NO prefix-based orphan sweep. A physical table's name
(`souly_dataset_*` / `souly_derived_*`) carries no ownership information and is
shared by registered and guest datasets, so deleting relations by name or by
the absence of a metadata row could destroy registered-user data. Cleanup must
capture exact relation names from the owning dataset rows before deleting them
and perform metadata deletion plus DDL in one transaction (PostgreSQL DDL is
transactional). `ON DELETE RESTRICT` on `datasets.guest_session_id` makes a
row-only session delete fail loudly instead of orphaning a table.

Downgrade
---------
Refuses to run while any guest data exists, and verifies that the ownership FK
still uses RESTRICT, so a downgrade can never silently detach a physical table
from its only owner reference.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0019_guest_sessions"
down_revision: Union[str, None] = "0018_schema_configuration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DATASET_FK = "fk_datasets_guest_session_id"
_OWNER_CHECK = "NOT (workspace_id IS NOT NULL AND guest_session_id IS NOT NULL)"


def upgrade() -> None:
    op.create_table(
        "guest_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        # SHA-256 hex of the opaque cookie token. The raw token is never stored.
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        # 60-minute idle deadline, refreshed on use.
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        # 12-hour absolute deadline; never extended.
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="active"),
        # Set only while state = 'transferring'; the claim is what fences a
        # concurrent operation out (see the advisory-lock design).
        sa.Column("transfer_claim_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("transfer_destination_workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("transferred_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["transfer_destination_workspace_id"],
            ["workspaces.id"],
            name="fk_guest_sessions_transfer_workspace",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("token_hash", name="uq_guest_sessions_token_hash"),
        sa.CheckConstraint(
            "state IN ('active','transferring','transferred')",
            name="ck_guest_sessions_state",
        ),
        sa.CheckConstraint(
            "idle_expires_at <= expires_at",
            name="ck_guest_sessions_expiry_order",
        ),
        sa.CheckConstraint(
            "state <> 'transferring' OR transfer_claim_expires_at IS NOT NULL",
            name="ck_guest_sessions_claim_present",
        ),
    )
    op.create_index("ix_guest_sessions_expires_at", "guest_sessions", ["expires_at"])
    op.create_index("ix_guest_sessions_idle_expires_at", "guest_sessions", ["idle_expires_at"])

    op.create_table(
        "guest_transfers",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        # SET NULL, never CASCADE: transfer history is audit evidence and must
        # outlive the session row that is deleted after purge.
        sa.Column("guest_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("destination_workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        # SHA-256 hex of the client idempotency token, never the token itself.
        sa.Column("idempotency_key_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="claimed"),
        sa.Column("claimed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dataset_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("conversation_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["guest_session_id"],
            ["guest_sessions.id"],
            name="fk_guest_transfers_session",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["destination_workspace_id"],
            ["workspaces.id"],
            name="fk_guest_transfers_workspace",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('claimed','completed','failed','expired')",
            name="ck_guest_transfers_status",
        ),
        sa.CheckConstraint(
            "dataset_count >= 0 AND conversation_count >= 0",
            name="ck_guest_transfers_counts",
        ),
        sa.UniqueConstraint(
            "guest_session_id",
            "destination_workspace_id",
            "idempotency_key_hash",
            name="uq_guest_transfers_idempotency",
        ),
    )
    # At most one live (claimed or completed) transfer per guest session. This
    # is the database half of "all-or-nothing, never two batches at once".
    op.create_index(
        "ux_guest_transfers_session_live",
        "guest_transfers",
        ["guest_session_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('claimed','completed')"),
    )

    op.create_table(
        "guest_transfer_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("transfer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        # Rows are re-owned in place, so destination_id equals source_id for the
        # current transfer strategy; both are recorded so the moved set stays
        # durable and auditable regardless of that strategy.
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("destination_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["transfer_id"],
            ["guest_transfers.id"],
            name="fk_guest_transfer_items_transfer",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transfer_id", "kind", "source_id", name="uq_guest_transfer_items_source"),
        sa.CheckConstraint("kind IN ('dataset','conversation')", name="ck_guest_transfer_items_kind"),
    )
    op.create_index("ix_guest_transfer_items_transfer_id", "guest_transfer_items", ["transfer_id"])

    op.create_table(
        "guest_access_audit",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event", sa.String(length=30), nullable=False),
        # Derived, non-reversible session reference (never the token hash, so an
        # audit row can never be used to look up or authenticate a session).
        sa.Column("session_ref", sa.String(length=32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        # Operational facts only. Must never contain dataset values, prompts,
        # messages, filenames, tokens or any other user content.
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "event IN ('session_created','session_expired','session_purged',"
            "'purge_failed','transfer_completed','transfer_declined')",
            name="ck_guest_access_audit_event",
        ),
    )
    op.create_index("ix_guest_access_audit_session_ref", "guest_access_audit", ["session_ref"])
    op.create_index("ix_guest_access_audit_occurred_at", "guest_access_audit", ["occurred_at"])

    # Dataset ownership. Nullable so every existing (workspace-owned) row stays
    # valid; the CHECK makes the two owner kinds mutually exclusive.
    op.add_column(
        "datasets",
        sa.Column("guest_session_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        _DATASET_FK,
        "datasets",
        "guest_sessions",
        ["guest_session_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint("ck_datasets_owner_exclusive", "datasets", _OWNER_CHECK)
    op.create_index(
        "ix_datasets_guest_session_id",
        "datasets",
        ["guest_session_id"],
        unique=False,
        postgresql_where=sa.text("guest_session_id IS NOT NULL"),
    )


def _assert_downgrade_is_safe(bind: sa.Connection) -> None:
    """Refuse a downgrade that would drop the only owner reference of live data.

    Six preconditions:
      1. no dataset row carries guest ownership;
      2. no guest session exists;
      3. no transfer record exists;
      4. no transfer item exists;
      5. no audit record exists;
      6. the ownership FK still enforces RESTRICT (structural integrity).
    """
    counts = {
        "datasets.guest_session_id": bind.execute(
            sa.text("SELECT count(*) FROM datasets WHERE guest_session_id IS NOT NULL")
        ).scalar_one(),
        "guest_sessions": bind.execute(sa.text("SELECT count(*) FROM guest_sessions")).scalar_one(),
        "guest_transfers": bind.execute(sa.text("SELECT count(*) FROM guest_transfers")).scalar_one(),
        "guest_transfer_items": bind.execute(sa.text("SELECT count(*) FROM guest_transfer_items")).scalar_one(),
        "guest_access_audit": bind.execute(sa.text("SELECT count(*) FROM guest_access_audit")).scalar_one(),
    }
    offenders = {name: int(count) for name, count in counts.items() if int(count) > 0}
    if offenders:
        raise RuntimeError(
            "Refusing to downgrade 0019_guest_sessions while guest data exists "
            f"(row counts: {offenders}). Purge or migrate guest sessions first; "
            "dropping the ownership column would leave their physical tables "
            "unattributable."
        )

    delete_rule = bind.execute(
        sa.text("SELECT confdeltype FROM pg_constraint WHERE conname = :name"),
        {"name": _DATASET_FK},
    ).scalar_one_or_none()
    if delete_rule != "r":
        raise RuntimeError(
            "Refusing to downgrade 0019_guest_sessions: the dataset ownership "
            "constraint is not ON DELETE RESTRICT, so the schema is not in the "
            "state this migration created."
        )


def downgrade() -> None:
    _assert_downgrade_is_safe(op.get_bind())

    op.drop_index("ix_datasets_guest_session_id", table_name="datasets")
    op.drop_constraint("ck_datasets_owner_exclusive", "datasets", type_="check")
    op.drop_constraint(_DATASET_FK, "datasets", type_="foreignkey")
    op.drop_column("datasets", "guest_session_id")

    op.drop_index("ix_guest_access_audit_occurred_at", table_name="guest_access_audit")
    op.drop_index("ix_guest_access_audit_session_ref", table_name="guest_access_audit")
    op.drop_table("guest_access_audit")

    op.drop_index("ix_guest_transfer_items_transfer_id", table_name="guest_transfer_items")
    op.drop_table("guest_transfer_items")

    op.drop_index("ux_guest_transfers_session_live", table_name="guest_transfers")
    op.drop_table("guest_transfers")

    op.drop_index("ix_guest_sessions_idle_expires_at", table_name="guest_sessions")
    op.drop_index("ix_guest_sessions_expires_at", table_name="guest_sessions")
    op.drop_table("guest_sessions")
