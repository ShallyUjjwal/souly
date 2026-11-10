"""Supabase-backed authentication and request authorization context.

The browser never sends a user id or a backend credential. The Next.js BFF
forwards the user's Supabase access token in the Authorization header; this
module verifies its signature against the provider's JWKS, checks issuer,
audience and expiry, and only then resolves the application User/Workspace.

The shared backend API key remains a second, server-to-server gate. It is not
a user identity and never authorizes workspace access on its own.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

import jwt
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.identity import User, Workspace
from app.utils.errors import SoulyError

_auth_context: ContextVar["AuthContext | None"] = ContextVar("souly_auth_context", default=None)
_jwks_clients: dict[str, jwt.PyJWKClient] = {}


@dataclass(frozen=True)
class AuthContext:
    """The server-verified identity and selected workspace for one request."""

    user: User | None
    workspace: Workspace | None
    role: str | None
    authenticated: bool

    @property
    def user_id(self) -> uuid.UUID | None:
        return self.user.id if self.user is not None else None

    @property
    def workspace_id(self) -> uuid.UUID | None:
        return self.workspace.id if self.workspace is not None else None

    @classmethod
    def anonymous(cls) -> "AuthContext":
        return cls(user=None, workspace=None, role=None, authenticated=False)


def current_auth() -> AuthContext:
    """Context set by the router-level authentication dependency."""
    return _auth_context.get() or AuthContext.anonymous()


def set_current_auth(context: AuthContext) -> None:
    _auth_context.set(context)


def _unauthorized(message: str = "A valid sign-in is required.") -> SoulyError:
    return SoulyError(code="UNAUTHORIZED", message=message, status_code=401)


def _auth_not_configured() -> SoulyError:
    return SoulyError(
        code="AUTH_NOT_CONFIGURED",
        message="Sign-in is not configured on this server yet.",
        status_code=503,
    )


def _jwks_url() -> str:
    settings = get_settings()
    if settings.supabase_jwks_url:
        return settings.supabase_jwks_url
    base = settings.supabase_url.rstrip("/")
    if not base:
        raise _auth_not_configured()
    return f"{base}/auth/v1/.well-known/jwks.json"


def _issuer() -> str:
    settings = get_settings()
    if settings.supabase_jwt_issuer:
        return settings.supabase_jwt_issuer
    base = settings.supabase_url.rstrip("/")
    if not base:
        raise _auth_not_configured()
    return f"{base}/auth/v1"


def _decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        if settings.supabase_jwt_secret:
            # Legacy HS256 projects only. New Supabase projects use asymmetric
            # signing keys and are verified through JWKS below.
            return jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience=settings.supabase_jwt_audience,
                issuer=_issuer(),
                options={"require": ["exp", "sub", "aud", "iss"]},
            )

        url = _jwks_url()
        client = _jwks_clients.get(url)
        if client is None:
            client = jwt.PyJWKClient(
                url,
                cache_keys=True,
                lifespan=settings.auth_jwks_cache_seconds,
            )
            _jwks_clients[url] = client
        signing_key = client.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256", "RS256"],
            audience=settings.supabase_jwt_audience,
            issuer=_issuer(),
            options={"require": ["exp", "sub", "aud", "iss"]},
        )
    except SoulyError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Your session has expired. Please sign in again.") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("Your sign-in token is invalid or expired.") from exc
    except Exception as exc:
        # Network/JWKS failures must not degrade into anonymous access.
        raise _auth_not_configured() from exc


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
        raise _unauthorized()
    token = header[7:].strip()
    if not token:
        raise _unauthorized()

    claims = _decode_token(token)
    from app.services.identity_service import resolve_context

    context = resolve_context(
        db,
        subject=str(claims["sub"]),
        email=str(claims.get("email") or ""),
        display_name=_display_name_from_claims(claims),
        workspace_header=request.headers.get("x-workspace-id"),
    )
    set_current_auth(context)
    return context


def require_authentication(context: AuthContext = Depends(get_auth_context)) -> None:
    """Router-level dependency: resolve identity before the handler runs."""
    set_current_auth(context)


def _display_name_from_claims(claims: dict[str, Any]) -> str | None:
    metadata = claims.get("user_metadata")
    if isinstance(metadata, dict):
        for key in ("full_name", "name", "display_name"):
            value = metadata.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:255]
    value = claims.get("name")
    return value.strip()[:255] if isinstance(value, str) and value.strip() else None
