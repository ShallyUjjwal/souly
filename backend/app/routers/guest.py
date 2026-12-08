"""Guest session endpoints.

Only this router mints guest identities. Every other endpoint receives one
through the cookie and resolves it in `app.auth.get_auth_context`; none accepts
a guest id from a body, query string or header.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context
from app.authorization import assert_workspace_access
from app.config import get_settings
from app.dependencies import get_db, require_api_key
from app.guest import service as guest_service
from app.guest.service import SESSION_COOKIE
from app.models import GuestSession
from app.utils.errors import SoulyError

router = APIRouter(prefix="/guest", tags=["guest"], dependencies=[Depends(require_api_key)])


class GuestLimits(BaseModel):
    datasets_used: int
    datasets_limit: int
    uploads_used: int
    uploads_limit: int
    analyses_used: int
    analyses_limit: int
    idle_expires_at: datetime
    expires_at: datetime
    idle_minutes: int
    absolute_hours: int


class GuestSessionResponse(BaseModel):
    active: bool
    expires_at: datetime
    idle_expires_at: datetime
    state: str
    limits: GuestLimits


class GuestConfigResponse(BaseModel):
    enabled: bool
    idle_minutes: int
    absolute_hours: int


class GuestTransferPreview(BaseModel):
    dataset_count: int
    conversation_count: int
    analysis_count: int
    dataset_names: list[str]
    state: str
    transferable: bool


class GuestTransferRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=200)
    workspace_id: uuid.UUID | None = None


class GuestTransferResponse(BaseModel):
    transfer_id: uuid.UUID
    status: str
    dataset_count: int
    conversation_count: int
    idempotent_replay: bool


def _cookie_secure() -> bool:
    settings = get_settings()
    if settings.guest_cookie_secure is not None:
        return settings.guest_cookie_secure
    return settings.environment.lower() == "production"


def _set_cookie(response: Response, token: str) -> None:
    # Browser-session cookie: no Max-Age and no Expires. Losing the cookie is
    # sufficient to lose access; the server still enforces expiry.
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def _snapshot(db: Session, session: GuestSession) -> GuestSessionResponse:
    data = guest_service.usage_snapshot(db, session)
    return GuestSessionResponse(
        active=True,
        expires_at=session.expires_at,
        idle_expires_at=session.idle_expires_at,
        state=session.state,
        limits=GuestLimits(**data),  # type: ignore[arg-type]
    )


def current_guest(request: Request, db: Session = Depends(get_db)) -> GuestSession:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        raise SoulyError(
            code="GUEST_SESSION_REQUIRED",
            message="Start a guest session to continue.",
            status_code=401,
        )
    return guest_service.resolve_session(db, raw)


def _require_account(context: AuthContext) -> None:
    if context.guest_session is not None or not context.authenticated:
        raise SoulyError(
            code="UNAUTHORIZED",
            message="Sign in to move your guest work into an account.",
            status_code=401,
        )


@router.get("/config", response_model=GuestConfigResponse)
def guest_config() -> GuestConfigResponse:
    """Public capability probe used by the app shell before it offers guest mode."""
    settings = get_settings()
    return GuestConfigResponse(
        enabled=settings.guest_access_enabled,
        idle_minutes=settings.guest_idle_minutes,
        absolute_hours=settings.guest_absolute_hours,
    )


@router.post("/session", response_model=GuestSessionResponse, status_code=201)
def start_guest_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> GuestSessionResponse:
    """Create a guest session, or continue the live one this browser holds.

    Reusing the live session is what makes a reload restore history instead of
    forking it. A transferred or expired cookie is never reused.
    """
    if not get_settings().guest_access_enabled:
        raise SoulyError(
            code="GUEST_ACCESS_DISABLED",
            message="Guest access is not enabled on this server.",
            status_code=403,
        )
    previous = request.cookies.get(SESSION_COOKIE)
    if previous:
        existing = guest_service.resolve_optional(db, previous)
        if existing is not None and existing.state == "active":
            _set_cookie(response, previous)
            return _snapshot(db, existing)

    session, token = guest_service.create_session(db)
    guest_service.acquire_lease(db, session.id, holder_id=f"bootstrap:{uuid.uuid4()}")
    db.commit()
    _set_cookie(response, token)
    return _snapshot(db, session)


@router.get("/session", response_model=GuestSessionResponse)
def read_guest_session(
    session: GuestSession = Depends(current_guest),
    db: Session = Depends(get_db),
) -> GuestSessionResponse:
    return _snapshot(db, session)


@router.delete("/session", status_code=204)
def end_guest_session(
    session: GuestSession = Depends(current_guest),
    db: Session = Depends(get_db),
) -> Response:
    guest_service.purge_session(db, session.id)
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


@router.get("/transfer-preview", response_model=GuestTransferPreview)
def transfer_preview(
    session: GuestSession = Depends(current_guest),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> GuestTransferPreview:
    _require_account(context)
    data = guest_service.transfer_preview(db, session)
    return GuestTransferPreview(**data)  # type: ignore[arg-type]


@router.post("/transfer", response_model=GuestTransferResponse)
def transfer_guest_work(
    payload: GuestTransferRequest,
    session: GuestSession = Depends(current_guest),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> GuestTransferResponse:
    """Move guest work into the signed-in user's workspace, on explicit consent."""
    _require_account(context)
    workspace_id = payload.workspace_id or context.workspace_id
    if workspace_id is None:
        raise SoulyError(
            code="WORKSPACE_ACCESS_DENIED",
            message="No workspace is available for this account.",
            status_code=403,
        )
    assert_workspace_access(db, workspace_id, "editor")
    result = guest_service.execute_transfer(
        db,
        session_id=session.id,
        destination_workspace_id=workspace_id,
        idempotency_key=payload.idempotency_key,
        user_id=context.user_id,  # type: ignore[arg-type]
    )
    return GuestTransferResponse(**result)  # type: ignore[arg-type]


@router.post("/transfer/decline", status_code=204)
def decline_transfer(
    session: GuestSession = Depends(current_guest),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    """Explicit decline. Nothing moves and the guest session stays intact."""
    _require_account(context)
    guest_service.audit_event(db, session.id, "transfer_declined")
    return Response(status_code=204)
