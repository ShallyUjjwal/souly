"""Guest session lifecycle, quotas, transfer and purge.

Every mutating entry point takes the transaction fence first (`app.guest.fence`)
and only then reads or writes guest-owned rows. Nothing here trusts a guest id
from a request body: the id always comes from the resolved cookie session.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.guest.fence import acquire
from app.guest.tokens import audit_ref, new_token, token_hash
from app.models import (
    Analysis,
    Conversation,
    Dataset,
    GuestAccessAudit,
    GuestSession,
    GuestTransfer,
    GuestTransferItem,
    GuestUsage,
    Workspace,
)
from app.models.guest import (
    GUEST_DATASET_LIMIT,
    GUEST_UPLOADS_PER_HOUR,
    GUEST_ANALYSES_PER_HOUR,
)
from app.utils.errors import SoulyError
from app.utils.sql_identifiers import quote_identifier

SESSION_COOKIE = "souly_guest"

# Only system-generated relation names are ever dropped. A row whose name does
# not match is treated as corruption: the purge aborts rather than skipping it
# and deleting the only reference.
#
# `souly_dataset_raw_*` is the staging table ingestion writes before it builds
# the typed table, so a guest dataset owns one of each. Omitting the raw form
# from this pattern made every real guest purge fail closed, which is safe but
# means nothing was ever cleaned up.
# Typed/derived tables are "souly_dataset_" + 20 hex; the raw staging table
# ingestion creates is "souly_dataset_raw_" + 18 hex.
_RELATION = re.compile(
    r"^souly_(?:dataset|derived)_[0-9a-f]{20}$|^souly_dataset_raw_[0-9a-f]{18}$"
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _expired_session() -> SoulyError:
    return SoulyError(
        code="GUEST_SESSION_EXPIRED",
        message="This guest session has ended. Start a new session or sign in.",
        status_code=401,
    )


# --------------------------------------------------------------------- create


def create_session(db: Session) -> tuple[GuestSession, str]:
    settings = get_settings()
    now = _now()
    token = new_token()
    session = GuestSession(
        token_hash=token_hash(token),
        last_seen_at=now,
        idle_expires_at=now + timedelta(minutes=settings.guest_idle_minutes),
        expires_at=now + timedelta(hours=settings.guest_absolute_hours),
        state="active",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    _audit(db, session.id, "session_created")
    return session, token


def resolve_optional(db: Session, token: str) -> GuestSession | None:
    """Resolve a cookie without raising; used by session bootstrap only."""
    try:
        return resolve_session(db, token)
    except SoulyError:
        db.rollback()
        return None


def resolve_session(db: Session, token: str) -> GuestSession:
    """Look up a live session by cookie token and slide its idle deadline.

    The absolute deadline never moves. An expired session is reported as
    `GUEST_SESSION_EXPIRED` so the UI can explain what happened.
    """
    if not token or len(token) < 20:
        raise _expired_session()
    session = db.query(GuestSession).filter(GuestSession.token_hash == token_hash(token)).one_or_none()
    if session is None:
        raise _expired_session()
    now = _now()
    if session.state not in ("active", "transferring", "transferred"):
        raise _expired_session()
    if session.expires_at <= now or session.idle_expires_at <= now:
        raise _expired_session()
    settings = get_settings()
    if session.state == "active":
        # Sliding idle window, capped by the fixed absolute deadline.
        session.last_seen_at = now
        session.idle_expires_at = min(
            session.expires_at, now + timedelta(minutes=settings.guest_idle_minutes)
        )
        db.commit()
    return session


# ---------------------------------------------------------------------- usage


def _window_start(now: datetime | None = None) -> datetime:
    current = now or _now()
    return current.replace(minute=0, second=0, microsecond=0)


def consume_quota(db: Session, session_id: uuid.UUID, metric: str) -> int:
    """Atomically consume one unit of a fixed-window quota.

    One statement, so two concurrent requests can never both observe the last
    remaining unit: the `WHERE count < limit` predicates the UPDATE, and the
    conflict branch returns no row when the allowance is exhausted.
    """
    limit = GUEST_UPLOADS_PER_HOUR if metric == "upload" else GUEST_ANALYSES_PER_HOUR
    row = db.execute(
        text(
            "INSERT INTO guest_usage (id, guest_session_id, metric, window_start, count) "
            "VALUES (:id, :sid, :metric, :window_start, 1) "
            "ON CONFLICT (guest_session_id, metric, window_start) "
            "DO UPDATE SET count = guest_usage.count + 1, updated_at = now() "
            "WHERE guest_usage.count < :limit "
            "RETURNING count"
        ),
        {
            "id": uuid.uuid4(),
            "sid": session_id,
            "metric": metric,
            "window_start": _window_start(),
            "limit": limit,
        },
    ).first()
    if row is None:
        raise SoulyError(
            code="GUEST_QUOTA_EXCEEDED",
            message=(
                "You've reached this guest session's hourly limit. "
                "Create a free account to keep going."
            ),
            status_code=429,
        )
    return int(row[0])


def ensure_dataset_capacity(db: Session, session_id: uuid.UUID, requested: int = 1) -> None:
    """Refuse an import that would exceed the guest dataset cap.

    `requested` is how many datasets this operation wants to create (1 for a
    single upload, N for a multi-sheet workbook), so the check is decided before
    any row is written rather than after the cap has already been exceeded.
    """
    needed = max(1, int(requested))
    used = db.query(func.count(Dataset.id)).filter(Dataset.guest_session_id == session_id).scalar()
    if int(used) + needed > GUEST_DATASET_LIMIT:
        raise SoulyError(
            code="GUEST_DATASET_LIMIT",
            message=(
                f"A guest session can hold {GUEST_DATASET_LIMIT} datasets. "
                "Delete one, or create an account to keep more."
            ),
            status_code=429,
            details={"limit": GUEST_DATASET_LIMIT, "used": int(used), "requested": needed},
        )


def usage_snapshot(db: Session, session: GuestSession) -> dict[str, object]:
    window = _window_start()
    rows = (
        db.query(GuestUsage)
        .filter(GuestUsage.guest_session_id == session.id, GuestUsage.window_start == window)
        .all()
    )
    used = {row.metric: row.count for row in rows}
    datasets_used = (
        db.query(func.count(Dataset.id)).filter(Dataset.guest_session_id == session.id).scalar()
    )
    settings = get_settings()
    return {
        "datasets_used": int(datasets_used),
        "datasets_limit": GUEST_DATASET_LIMIT,
        "uploads_used": int(used.get("upload", 0)),
        "uploads_limit": GUEST_UPLOADS_PER_HOUR,
        "analyses_used": int(used.get("analysis", 0)),
        "analyses_limit": GUEST_ANALYSES_PER_HOUR,
        "idle_expires_at": session.idle_expires_at,
        "expires_at": session.expires_at,
        "idle_minutes": settings.guest_idle_minutes,
        "absolute_hours": settings.guest_absolute_hours,
    }


# --------------------------------------------------------------------- leases


def acquire_lease(db: Session, session_id: uuid.UUID, holder_id: str, seconds: int = 120) -> None:
    """Record that a request is serving this session.

    UX/diagnostics only. Expiry of a lease never authorizes anything and never
    causes cleanup; the advisory fence remains the only safety boundary.
    """
    db.execute(
        text(
            "INSERT INTO guest_session_leases (id, guest_session_id, holder_id, expires_at) "
            "VALUES (:id, :sid, :holder, :expires_at) "
            "ON CONFLICT (guest_session_id, holder_id) "
            "DO UPDATE SET expires_at = EXCLUDED.expires_at"
        ),
        {
            "id": uuid.uuid4(),
            "sid": session_id,
            "holder": holder_id[:64],
            "expires_at": _now() + timedelta(seconds=seconds),
        },
    )


def release_lease(db: Session, session_id: uuid.UUID, holder_id: str) -> None:
    try:
        db.execute(
            text(
                "DELETE FROM guest_session_leases "
                "WHERE guest_session_id = :sid AND holder_id = :holder"
            ),
            {"sid": session_id, "holder": holder_id[:64]},
        )
        db.commit()
    except Exception:
        db.rollback()


# ----------------------------------------------------------------------- audit


def audit_event(db: Session, session_id: uuid.UUID, event: str) -> None:
    _audit(db, session_id, event)


def _audit(db: Session, session_id: uuid.UUID, event: str, detail: dict | None = None) -> None:
    """Content-free lifecycle record. `detail` must hold operational facts only."""
    db.add(
        GuestAccessAudit(
            event=event,
            session_ref=audit_ref(session_id),
            detail=detail,
        )
    )
    db.commit()


# ----------------------------------------------------------------------- purge


def purge_session(db: Session, session_id: uuid.UUID) -> dict[str, int]:
    """Delete a guest session and exactly the physical tables it owned.

    Names are captured from verified guest-owned dataset rows *before* any
    deletion, validated against the system-generated pattern, checked against
    every registered dataset, and dropped in the same transaction as the row
    deletion. There is no prefix scan and no orphan sweep.
    """
    try:
        acquire(
            db,
            session_id,
            exclusive=True,
            allow_states=("active", "transferring", "transferred"),
            allow_expired=True,
        )
    except SoulyError as exc:
        if exc.code == "GUEST_SESSION_EXPIRED":
            db.rollback()
            return {"datasets": 0, "conversations": 0, "tables": 0}
        raise

    datasets = (
        db.query(Dataset)
        .filter(Dataset.guest_session_id == session_id)
        .with_for_update()
        .all()
    )
    names: list[str] = []
    for dataset in datasets:
        for candidate in (dataset.table_name, dataset.raw_table_name):
            if candidate is None:
                continue
            if not _RELATION.match(candidate):
                db.rollback()
                raise SoulyError(
                    code="GUEST_PURGE_UNSAFE",
                    message="Guest cleanup stopped because a dataset relation name was not recognized.",
                    status_code=500,
                )
            if candidate not in names:
                names.append(candidate)

    if names:
        # Registered datasets must never be candidates. This is an assertion,
        # not a filter: a hit means the ownership model is inconsistent and the
        # purge must not guess.
        referenced = (
            db.query(func.count(Dataset.id))
            .filter(
                Dataset.workspace_id.isnot(None),
                (Dataset.table_name.in_(names)) | (Dataset.raw_table_name.in_(names)),
            )
            .scalar()
        )
        if int(referenced) > 0:
            db.rollback()
            raise SoulyError(
                code="GUEST_PURGE_UNSAFE",
                message="Guest cleanup stopped because a relation is also referenced by an account dataset.",
                status_code=500,
            )

    conversation_count = (
        db.query(func.count(Conversation.id))
        .join(Dataset, Dataset.id == Conversation.dataset_id)
        .filter(Dataset.guest_session_id == session_id)
        .scalar()
    )

    for name in names:
        db.execute(text(f"DROP TABLE IF EXISTS {quote_identifier(name)}"))

    # Conversations, analyses, columns, profiles and messages cascade from the
    # dataset rows; transfer history keeps its row with a NULL session.
    db.query(Dataset).filter(Dataset.guest_session_id == session_id).delete(synchronize_session=False)
    db.query(GuestUsage).filter(GuestUsage.guest_session_id == session_id).delete(synchronize_session=False)
    db.add(
        GuestAccessAudit(
            event="session_purged",
            session_ref=audit_ref(session_id),
            detail={"datasets": len(datasets), "conversations": int(conversation_count), "tables": len(names)},
        )
    )
    db.query(GuestSession).filter(GuestSession.id == session_id).delete(synchronize_session=False)
    db.commit()
    return {
        "datasets": len(datasets),
        "conversations": int(conversation_count),
        "tables": len(names),
    }


# -------------------------------------------------------------------- transfer


def sweep_expired(db: Session, limit: int = 25) -> dict[str, int]:
    """Purge expired or transferred guest sessions, newest deadline first.

    Each session is purged in its own fenced transaction, so one failure does
    not block the rest and the sweep is safe to retry on the next tick.
    """
    now = _now()
    candidates = (
        db.query(GuestSession.id)
        .filter(
            (GuestSession.idle_expires_at <= now)
            | (GuestSession.expires_at <= now)
            | (GuestSession.state == "transferred")
        )
        .order_by(GuestSession.idle_expires_at)
        .limit(limit)
        .all()
    )
    purged = 0
    failed = 0
    for (session_id,) in candidates:
        try:
            result = purge_session(db, session_id)
            if result["datasets"] or result["tables"]:
                purged += 1
            else:
                # Already gone (or another worker purged it first).
                db.rollback()
        except Exception:
            failed += 1
            db.rollback()
            try:
                _audit(db, session_id, "purge_failed")
            except Exception:
                db.rollback()
    return {"candidates": len(candidates), "purged": purged, "failed": failed}


def transfer_preview(db: Session, session: GuestSession) -> dict[str, object]:
    datasets = (
        db.query(Dataset).filter(Dataset.guest_session_id == session.id).order_by(Dataset.created_at).all()
    )
    conversations = (
        db.query(Conversation)
        .join(Dataset, Dataset.id == Conversation.dataset_id)
        .filter(Dataset.guest_session_id == session.id)
        .all()
    )
    analyses = (
        db.query(func.count(Analysis.id))
        .join(Dataset, Dataset.id == Analysis.dataset_id)
        .filter(Dataset.guest_session_id == session.id)
        .scalar()
    )
    return {
        "dataset_count": len(datasets),
        "conversation_count": len(conversations),
        "analysis_count": int(analyses),
        "dataset_names": [dataset.name for dataset in datasets],
        "state": session.state,
        "transferable": session.state == "active" and bool(datasets or conversations),
    }


def _disambiguate(db: Session, workspace_id: uuid.UUID, name: str) -> str:
    taken = {
        row[0]
        for row in db.query(Dataset.name).filter(Dataset.workspace_id == workspace_id).all()
    }
    if name not in taken:
        return name
    candidate = f"{name} (guest)"[:255]
    suffix = 2
    while candidate in taken:
        candidate = f"{name} (guest {suffix})"[:255]
        suffix += 1
    return candidate


def execute_transfer(
    db: Session,
    *,
    session_id: uuid.UUID,
    destination_workspace_id: uuid.UUID,
    idempotency_key: str,
    user_id: uuid.UUID,
) -> dict[str, object]:
    """Move this guest session's work into the destination workspace.

    One transaction: claim row, dataset re-ownership, transfer items, session
    state and audit either all commit or none of them do. The idempotency key is
    hashed and stored, so a retried request resolves to the same completed
    transfer instead of duplicating anything.
    """
    workspace = db.get(Workspace, destination_workspace_id)
    if workspace is None:
        raise SoulyError(
            code="WORKSPACE_ACCESS_DENIED",
            message="That workspace is not available.",
            status_code=403,
        )

    key_hash = token_hash(f"{session_id}:{destination_workspace_id}:{idempotency_key}")

    # Replay is resolved before taking the fence: a completed transfer leaves the
    # session in `transferred`, which no new operation may re-enter.
    existing = (
        db.query(GuestTransfer)
        .filter(
            GuestTransfer.guest_session_id == session_id,
            GuestTransfer.destination_workspace_id == destination_workspace_id,
            GuestTransfer.idempotency_key_hash == key_hash,
        )
        .one_or_none()
    )
    if existing is not None and existing.status == "completed":
        return {
            "transfer_id": existing.id,
            "status": existing.status,
            "dataset_count": existing.dataset_count,
            "conversation_count": existing.conversation_count,
            "idempotent_replay": True,
        }

    state = acquire(db, session_id, exclusive=True, allow_states=("active",))
    session = state.session

    datasets = (
        db.query(Dataset)
        .filter(Dataset.guest_session_id == session_id)
        .with_for_update()
        .all()
    )
    conversations = (
        db.query(Conversation)
        .join(Dataset, Dataset.id == Conversation.dataset_id)
        .filter(Dataset.guest_session_id == session_id)
        .with_for_update(of=Conversation)
        .all()
    )
    if not datasets and not conversations:
        raise SoulyError(
            code="GUEST_TRANSFER_EMPTY",
            message="There is no guest work to move.",
            status_code=409,
        )

    transfer = GuestTransfer(
        guest_session_id=session_id,
        destination_workspace_id=destination_workspace_id,
        idempotency_key_hash=key_hash,
        status="claimed",
        claim_expires_at=_now() + timedelta(minutes=5),
    )
    db.add(transfer)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise SoulyError(
            code="GUEST_TRANSFER_BUSY",
            message="This guest work is already being moved. Please retry in a moment.",
            status_code=409,
        ) from exc

    for dataset in datasets:
        dataset.name = _disambiguate(db, destination_workspace_id, dataset.name)
        dataset.workspace_id = destination_workspace_id
        dataset.guest_session_id = None
        dataset.created_by_user_id = user_id
        db.add(
            GuestTransferItem(
                transfer_id=transfer.id,
                kind="dataset",
                source_id=dataset.id,
                destination_id=dataset.id,
            )
        )
    for conversation in conversations:
        db.add(
            GuestTransferItem(
                transfer_id=transfer.id,
                kind="conversation",
                source_id=conversation.id,
                destination_id=conversation.id,
            )
        )

    session.state = "transferred"
    session.transferred_at = _now()
    session.transfer_destination_workspace_id = destination_workspace_id
    session.transfer_claim_expires_at = None

    transfer.status = "completed"
    transfer.completed_at = _now()
    transfer.dataset_count = len(datasets)
    transfer.conversation_count = len(conversations)

    db.add(
        GuestAccessAudit(
            event="transfer_completed",
            session_ref=audit_ref(session_id),
            detail={
                "datasets": len(datasets),
                "conversations": len(conversations),
                "workspace_id": str(destination_workspace_id),
            },
        )
    )
    db.commit()
    return {
        "transfer_id": transfer.id,
        "status": "completed",
        "dataset_count": len(datasets),
        "conversation_count": len(conversations),
        "idempotent_replay": False,
    }
