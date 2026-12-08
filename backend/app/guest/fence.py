"""Transaction-scoped advisory fencing for guest-owned datasets.

The fence is the safety boundary. It is not a lease and not an application
check: an ordinary guest operation takes a SHARED advisory lock on the guest
session's key, and a claim/purge takes the EXCLUSIVE lock. The ownership and
liveness predicates are evaluated in the same transaction, after the lock, so
there is no check-then-act window:

    pass predicate -> (pause) -> purge commits -> resume

cannot happen: the resumed statement is either in a transaction that already
holds the shared lock (purge is still blocked), or in a new transaction that
re-acquires the lock and re-reads the row before any table SQL executes.

Key derivation (two-int form, so `pg_locks` is joinable exactly):
    sha256(b"souly:guest-fence:" + session_id.bytes)[0:4] -> classid  (int32)
    sha256(...)[4:8]                                      -> objid    (int32)

Timeout layer, applied in the same transaction before the lock:
    SET LOCAL lock_timeout      (bounds every lock wait, including this one)
    SET LOCAL statement_timeout (bounds ordinary statements; COPY FROM STDIN
                                 is best-effort - see the P2 review)

Verified environment: PostgreSQL 18.6, SQLAlchemy QueuePool against a direct
PostgreSQL connection (no PgBouncer). Transaction pooling would break
transaction-scoped advisory locks and must not be introduced without review.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import GuestSession
from app.utils.errors import SoulyError

_FENCE_NAMESPACE = b"souly:guest-fence:"


def fence_key(session_id: uuid.UUID) -> tuple[int, int]:
    digest = hashlib.sha256(_FENCE_NAMESPACE + session_id.bytes).digest()
    hi = int.from_bytes(digest[0:4], "big", signed=True)
    lo = int.from_bytes(digest[4:8], "big", signed=True)
    return hi, lo


@dataclass(frozen=True)
class FenceState:
    session: GuestSession
    exclusive: bool


def _expired(session: GuestSession, now: datetime) -> bool:
    return session.expires_at <= now or session.idle_expires_at <= now


def _expired_error() -> SoulyError:
    return SoulyError(
        code="GUEST_SESSION_EXPIRED",
        message="This guest session has ended. Start a new session or sign in.",
        status_code=401,
    )


def acquire(
    db: Session,
    session_id: uuid.UUID,
    *,
    exclusive: bool,
    allow_states: tuple[str, ...] = ("active",),
    allow_expired: bool = False,
) -> FenceState:
    """Lock the guest session for this transaction and re-verify it.

    Must be called before any guest-owned dataset SQL in the same transaction.
    Raises before returning if the session is gone, expired, or in a state that
    forbids the requested operation.

    `allow_expired` exists for cleanup only: the purge is the operation that
    ends an expired session, so the normal expiry rule would make every expired
    session unpurgeable and leak its tables forever.
    """
    settings = get_settings()
    hi, lo = fence_key(session_id)
    connection = db.connection()

    # Bound the lock wait *before* acquiring, otherwise the acquire itself is
    # unbounded. Both are transaction-local.
    connection.execute(text(f"SET LOCAL lock_timeout = {int(settings.guest_fence_lock_timeout_ms)}"))
    statement_timeout = (
        settings.guest_ddl_statement_timeout_ms if exclusive else settings.guest_read_statement_timeout_ms
    )
    connection.execute(text(f"SET LOCAL statement_timeout = {int(statement_timeout)}"))

    verb = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    try:
        connection.execute(text(f"SELECT {verb}(:hi, :lo)"), {"hi": hi, "lo": lo})
    except Exception as exc:  # SQLSTATE 55P03 lock_not_available
        if getattr(getattr(exc, "orig", None), "pgcode", None) == "55P03":
            raise SoulyError(
                code="GUEST_OPERATION_BUSY",
                message="Guest data is being updated. Please retry in a moment.",
                status_code=409,
            ) from exc
        raise

    # Predicate AFTER the lock, same transaction.
    session = (
        db.query(GuestSession)
        .filter(GuestSession.id == session_id)
        .with_for_update(read=not exclusive)
        .one_or_none()
    )
    if session is None:
        raise _expired_error()
    if not allow_expired and _expired(session, datetime.now(session.expires_at.tzinfo)):
        raise _expired_error()
    if session.state not in allow_states:
        raise SoulyError(
            code="GUEST_TRANSFER_IN_PROGRESS",
            message="This guest session is being moved to an account. Please retry in a moment.",
            status_code=409,
        )
    return FenceState(session=session, exclusive=exclusive)


def acquire_for_connection(
    connection,
    session_id: uuid.UUID,
    *,
    statement_timeout_ms: int | None = None,
) -> None:
    """Shared fence for a non-ORM connection (the read-only SQL executor).

    The executor runs on its own connection, so the ORM session's fence does
    not cover it. Called inside the executor's transaction, after
    `SET TRANSACTION READ ONLY` and before the query. Advisory locks are not
    writes, so this is valid in a read-only transaction (verified by T-9).
    """
    settings = get_settings()
    hi, lo = fence_key(session_id)
    connection.execute(text(f"SET LOCAL lock_timeout = {int(settings.guest_fence_lock_timeout_ms)}"))
    if statement_timeout_ms is not None:
        connection.execute(text(f"SET LOCAL statement_timeout = {int(statement_timeout_ms)}"))
    connection.execute(text("SELECT pg_advisory_xact_lock_shared(:hi, :lo)"), {"hi": hi, "lo": lo})
    row = connection.execute(
        text(
            "SELECT state, idle_expires_at, expires_at FROM guest_sessions WHERE id = :id"
        ),
        {"id": session_id},
    ).first()
    if row is None or row.state != "active":
        raise SoulyError(
            code="GUEST_SESSION_EXPIRED",
            message="This guest session has ended. Start a new session or sign in.",
            status_code=401,
        )
