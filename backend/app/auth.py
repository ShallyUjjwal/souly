"""Application-owned authentication context and request authorization.

The Next.js BFF forwards only a Souly-issued access token in the Authorization
header. Souly verifies its own signature, issuer, audience, type, expiry and
session revocation, then resolves the application User/Workspace. A client
cannot supply a user id or workspace identity.

The shared backend API key remains a second, server-to-server gate. It is not a
user identity and never authorizes workspace access on its own.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.auth_tokens import decode_access_token, validate_access_session
from app.config import get_settings
from app.database import get_db
from app.models.identity import User, Workspace
from app.utils.errors import SoulyError

_auth_context: ContextVar["AuthContext | None"] = ContextVar("souly_auth_context", default=None)


@dataclass(frozen=True)
class AuthContext:
    """The server-verified principal for one request.

    Exactly one of three shapes is valid:
      - authenticated user:  authenticated=True, user+workspace set, no guest
      - guest:               authenticated=False, guest_session set, no workspace
      - open (AUTH_REQUIRED=false): everything None, `principal` == "open"

    A guest is a first-class principal with its own ownership column, never a
    downgraded user and never an anonymous wildcard.
    """

    user: User | None
    workspace: Workspace | None
    role: str | None
    authenticated: bool
    guest_session: Any = None
    session_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        if self.guest_session is not None:
            if self.authenticated or self.user is not None or self.workspace is not None:
                raise ValueError(
                    "A guest principal cannot be authenticated, a user, or carry a workspace."
                )

    @property
    def principal(self) -> str:
        if self.guest_session is not None:
            return "guest"
        if self.authenticated:
            return "user"
        return "open"

    @property
    def user_id(self) -> uuid.UUID | None:
        return self.user.id if self.user is not None else None

    @property
    def workspace_id(self) -> uuid.UUID | None:
        return self.workspace.id if self.workspace is not None else None

    @property
    def guest_session_id(self) -> uuid.UUID | None:
        return self.guest_session.id if self.guest_session is not None else None

    @classmethod
    def anonymous(cls) -> "AuthContext":
        return cls(user=None, workspace=None, role=None, authenticated=False)

    @classmethod
    def for_guest(cls, guest_session: Any) -> "AuthContext":
        return cls(
            user=None,
            workspace=None,
            role=None,
            authenticated=False,
            guest_session=guest_session,
        )


def current_auth() -> AuthContext:
    """Context set by the router-level authentication dependency."""
    return _auth_context.get() or AuthContext.anonymous()


def set_current_auth(context: AuthContext) -> None:
    _auth_context.set(context)


def _unauthorized(message: str = "A valid sign-in is required.") -> SoulyError:
    return SoulyError(code="UNAUTHORIZED", message=message, status_code=401)


def get_auth_context(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthContext:
    """FastAPI dependency: verify the bearer token and resolve membership.

    With AUTH_REQUIRED=false (tests and explicitly configured local mode), the
    application runs in anonymous single-tenant mode. Production rejects that
    setting at startup.
    """
    settings = get_settings()
    if not settings.auth_required:
        context = AuthContext.anonymous()
        set_current_auth(context)
        return context

    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        # The Next.js proxy tells us when it could not resolve a session it
        # believed existed. That must fail closed: an unreadable token is never
        # an invitation to continue as a guest.
        if request.headers.get("x-souly-auth-error") == "1":
            raise _unauthorized()
        if settings.guest_access_enabled:
            guest = _resolve_guest(request, db)
            if guest is not None:
                context = AuthContext.for_guest(guest)
                set_current_auth(context)
                return context
        raise _unauthorized()
    token = header[7:].strip()
    if not token:
        raise _unauthorized()

    claims = decode_access_token(token)
    user_id = uuid.UUID(str(claims["sub"]))
    session_id = uuid.UUID(str(claims["sid"]))
    validate_access_session(db, session_id=session_id, user_id=user_id)

    from app.services.identity_service import resolve_context

    context = resolve_context(
        db,
        user_id=user_id,
        workspace_header=request.headers.get("x-workspace-id"),
    )
    # resolve_context returns a fresh frozen context; attach the verified
    # session id so downstream code can revoke it if needed.
    context = AuthContext(
        user=context.user,
        workspace=context.workspace,
        role=context.role,
        authenticated=context.authenticated,
        guest_session=None,
        session_id=session_id,
    )
    set_current_auth(context)
    return context


def _resolve_guest(request: Request, db: Session):
    """Resolve the guest cookie. Failure is always an explicit error, never an
    empty principal that other code could mistake for 'no filter'."""
    from app.guest.service import SESSION_COOKIE, resolve_session

    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        return None
    return resolve_session(db, raw)


def require_authentication(context: AuthContext = Depends(get_auth_context)) -> None:
    """Router-level dependency: resolve identity before the handler runs."""
    set_current_auth(context)
