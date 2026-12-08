"""Guest sessions, transfer claims and audit records (Phase 1D / P1).

A guest principal is a `GuestSession` row identified only by the SHA-256 hash of
an opaque cookie token. It owns datasets through `datasets.guest_session_id`;
conversations, analyses, columns, profiles and messages continue to derive their
ownership from the dataset, exactly as they do for a workspace, so no parallel
ownership column is introduced.

Invariants enforced by the database, not by convention:
- `workspace_id` and `guest_session_id` are mutually exclusive on a dataset;
- a guest session cannot be deleted while a dataset still references it
  (`ON DELETE RESTRICT`), so row-only deletion fails instead of orphaning a
  physical table;
- at most one live transfer claim exists per guest session;
- `state = 'transferring'` always carries a claim expiry.

Nothing here deletes relations by name. Physical cleanup must capture exact
relation names from the owning dataset rows first (see migration 0019).
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    pass

GUEST_DATASET_LIMIT = 3
GUEST_UPLOADS_PER_HOUR = 6
GUEST_ANALYSES_PER_HOUR = 40

GUEST_SESSION_STATES = ("active", "transferring", "transferred")
GUEST_TRANSFER_STATUSES = ("claimed", "completed", "failed", "expired")
GUEST_TRANSFER_ITEM_KINDS = ("dataset", "conversation")
GUEST_AUDIT_EVENTS = (
    "session_created",
    "session_expired",
    "session_purged",
    "purge_failed",
    "transfer_completed",
    "transfer_declined",
)


class GuestSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One browser-session-scoped guest identity.

    Lifetime is fixed at creation: `idle_expires_at` may move forward on use,
    `expires_at` never does (60-minute idle / 12-hour absolute).
    """

    __tablename__ = "guest_sessions"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_guest_sessions_token_hash"),
        CheckConstraint(
            "state IN ('active','transferring','transferred')",
            name="ck_guest_sessions_state",
        ),
        CheckConstraint("idle_expires_at <= expires_at", name="ck_guest_sessions_expiry_order"),
        CheckConstraint(
            "state <> 'transferring' OR transfer_claim_expires_at IS NOT NULL",
            name="ck_guest_sessions_claim_present",
        ),
        Index("ix_guest_sessions_expires_at", "expires_at"),
        Index("ix_guest_sessions_idle_expires_at", "idle_expires_at"),
    )

    # SHA-256 hex of the cookie token. The raw token is never persisted.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="active")

    # Held only while state = 'transferring'. Expiry alone is never a safety
    # fence; the exclusive advisory lock plus the in-transaction predicates are.
    transfer_claim_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    transfer_destination_workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "workspaces.id",
            ondelete="SET NULL",
            name="fk_guest_sessions_transfer_workspace",
        ),
        nullable=True,
    )
    transferred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - never print the token hash
        return f"GuestSession(id={self.id!r}, state={self.state!r})"


class GuestTransfer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A consented, all-or-nothing transfer of one guest session's work.

    Idempotency is keyed on (guest session, destination workspace, hash of the
    client's idempotency token) - never on dataset names - so a retried or
    double-submitted request resolves to the same claim instead of duplicating
    rows.
    """

    __tablename__ = "guest_transfers"
    __table_args__ = (
        CheckConstraint(
            "status IN ('claimed','completed','failed','expired')",
            name="ck_guest_transfers_status",
        ),
        CheckConstraint(
            "dataset_count >= 0 AND conversation_count >= 0",
            name="ck_guest_transfers_counts",
        ),
        UniqueConstraint(
            "guest_session_id",
            "destination_workspace_id",
            "idempotency_key_hash",
            name="uq_guest_transfers_idempotency",
        ),
        Index(
            "ux_guest_transfers_session_live",
            "guest_session_id",
            unique=True,
            postgresql_where=text("status IN ('claimed','completed')"),
        ),
    )

    # SET NULL so the record survives the post-purge session deletion.
    guest_session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("guest_sessions.id", ondelete="SET NULL", name="fk_guest_transfers_session"),
        nullable=True,
    )
    destination_workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="SET NULL", name="fk_guest_transfers_workspace"),
        nullable=True,
    )
    idempotency_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="claimed")
    claimed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    claim_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dataset_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conversation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    def __repr__(self) -> str:  # pragma: no cover
        return f"GuestTransfer(id={self.id!r}, status={self.status!r})"


class GuestTransferItem(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """The exact set of rows one transfer moved.

    Rows are re-owned in place, so `destination_id` currently equals
    `source_id`; both are stored so the moved set remains durable evidence.
    """

    __tablename__ = "guest_transfer_items"
    __table_args__ = (
        UniqueConstraint("transfer_id", "kind", "source_id", name="uq_guest_transfer_items_source"),
        CheckConstraint("kind IN ('dataset','conversation')", name="ck_guest_transfer_items_kind"),
        Index("ix_guest_transfer_items_transfer_id", "transfer_id"),
    )

    transfer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "guest_transfers.id",
            ondelete="CASCADE",
            name="fk_guest_transfer_items_transfer",
        ),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    destination_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover
        return f"GuestTransferItem(id={self.id!r}, kind={self.kind!r})"


class GuestUsage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Durable fixed-window quota counter for one guest session.

    The unique key is what makes enforcement atomic: one statement inserts the
    first unit or increments while below the limit, so concurrent requests
    cannot both consume the last unit.
    """

    __tablename__ = "guest_usage"
    __table_args__ = (
        UniqueConstraint(
            "guest_session_id",
            "metric",
            "window_start",
            name="uq_guest_usage_window",
        ),
        CheckConstraint("metric IN ('upload','analysis')", name="ck_guest_usage_metric"),
        CheckConstraint("count >= 0", name="ck_guest_usage_count"),
        Index("ix_guest_usage_session_metric", "guest_session_id", "metric", "window_start"),
    )

    guest_session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("guest_sessions.id", ondelete="CASCADE", name="fk_guest_usage_session"),
        nullable=False,
    )
    metric: Mapped[str] = mapped_column(String(20), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    def __repr__(self) -> str:  # pragma: no cover
        return f"GuestUsage(metric={self.metric!r}, count={self.count!r})"


class GuestSessionLease(UUIDPrimaryKeyMixin, Base):
    """UX-only evidence that a request is serving a guest session.

    Deliberately not a safety fence: a lease can expire while its statement is
    still running, so no ownership decision may depend on it. Safety is
    `guest_sessions` + the advisory fence.
    """

    __tablename__ = "guest_session_leases"
    __table_args__ = (
        UniqueConstraint(
            "guest_session_id", "holder_id", name="uq_guest_session_leases_holder"
        ),
        Index("ix_guest_session_leases_expires_at", "expires_at"),
    )

    guest_session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("guest_sessions.id", ondelete="CASCADE", name="fk_guest_session_leases_session"),
        nullable=False,
    )
    holder_id: Mapped[str] = mapped_column(String(64), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"GuestSessionLease(holder_id={self.holder_id!r})"


class GuestAccessAudit(Base):
    """Terminal, content-free guest lifecycle record.

    `session_ref` is a derived, non-reversible reference - deliberately not the
    token hash - so this table can never be used to look up or authenticate a
    session. `detail` holds operational facts only (counts, durations, error
    codes): never dataset values, prompts, messages or filenames.
    """

    __tablename__ = "guest_access_audit"
    __table_args__ = (
        CheckConstraint(
            "event IN ('session_created','session_expired','session_purged',"
            "'purge_failed','transfer_completed','transfer_declined')",
            name="ck_guest_access_audit_event",
        ),
        Index("ix_guest_access_audit_session_ref", "session_ref"),
        Index("ix_guest_access_audit_occurred_at", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event: Mapped[str] = mapped_column(String(30), nullable=False)
    session_ref: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


    def __repr__(self) -> str:  # pragma: no cover
        return f"GuestAccessAudit(id={self.id!r}, event={self.event!r})"
