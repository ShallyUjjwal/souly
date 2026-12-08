"""Souly-issued JWTs and rotating refresh-token sessions.

Access tokens are short-lived HS256 JWTs. Refresh tokens are opaque random
values stored only as SHA-256 hashes. Every access token names its session, so
logout and password reset revoke the access token immediately rather than
waiting for it to expire.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.auth import AuthRefreshToken, AuthSession
from app.models.identity import User
from app.utils.errors import SoulyError

ACCESS_TOKEN_TYPE = "access"
EMAIL_VERIFICATION_TOKEN_TYPE = "email_verification"
_REFRESH_BYTES = 48
_PASSWORD_RESET_BYTES = 48


def now() -> datetime:
    return datetime.now(timezone.utc)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_opaque_token(bytes_count: int = _REFRESH_BYTES) -> str:
    return secrets.token_urlsafe(bytes_count)


def create_access_token(*, user_id: uuid.UUID, session_id: uuid.UUID) -> tuple[str, int]:
    settings = get_settings()
    issued = now()
    expires = issued + timedelta(minutes=settings.auth_access_token_minutes)
    claims = {
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": ACCESS_TOKEN_TYPE,
        "iss": settings.auth_jwt_issuer,
        "aud": settings.auth_jwt_audience,
        "iat": issued,
        "exp": expires,
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(
        claims,
        settings.auth_jwt_secret,
        algorithm=settings.auth_jwt_algorithm,
    )
    return token, int((expires - issued).total_seconds())


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.auth_jwt_secret,
            algorithms=[settings.auth_jwt_algorithm],
            audience=settings.auth_jwt_audience,
            issuer=settings.auth_jwt_issuer,
            options={"require": ["exp", "iat", "sub", "aud", "iss", "sid", "typ"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise SoulyError(
            code="TOKEN_EXPIRED",
            message="Your session has expired. Please sign in again.",
            status_code=401,
        ) from exc
    except jwt.PyJWTError as exc:
        raise SoulyError(
            code="UNAUTHORIZED",
            message="Your sign-in token is invalid.",
            status_code=401,
        ) from exc
    if claims.get("typ") != ACCESS_TOKEN_TYPE:
        raise SoulyError(
            code="UNAUTHORIZED",
            message="Your sign-in token is invalid.",
            status_code=401,
        )
    try:
        uuid.UUID(str(claims["sub"]))
        uuid.UUID(str(claims["sid"]))
    except (ValueError, KeyError) as exc:
        raise SoulyError(
            code="UNAUTHORIZED",
            message="Your sign-in token is invalid.",
            status_code=401,
        ) from exc
    return claims


def create_email_verification_token(*, user_id: uuid.UUID, email: str) -> str:
    """Stateless, purpose-bound verification link token.

    It names the address it verifies, so changing the email invalidates any
    outstanding link. It has no `sid`, so it can never pass as an access token.
    """
    settings = get_settings()
    issued = now()
    claims = {
        "sub": str(user_id),
        "email": email.strip().lower(),
        "typ": EMAIL_VERIFICATION_TOKEN_TYPE,
        "iss": settings.auth_jwt_issuer,
        "aud": settings.auth_jwt_audience,
        "iat": issued,
        "exp": issued + timedelta(hours=settings.auth_email_verification_hours),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, settings.auth_jwt_secret, algorithm=settings.auth_jwt_algorithm)


def decode_email_verification_token(token: str) -> tuple[uuid.UUID, str]:
    settings = get_settings()
    invalid = SoulyError(
        code="INVALID_VERIFICATION_TOKEN",
        message="That verification link is invalid or has expired.",
        status_code=400,
    )
    try:
        claims = jwt.decode(
            token,
            settings.auth_jwt_secret,
            algorithms=[settings.auth_jwt_algorithm],
            audience=settings.auth_jwt_audience,
            issuer=settings.auth_jwt_issuer,
            options={"require": ["exp", "iat", "sub", "aud", "iss", "typ", "email"]},
        )
    except jwt.PyJWTError as exc:
        raise invalid from exc
    if claims.get("typ") != EMAIL_VERIFICATION_TOKEN_TYPE:
        raise invalid
    try:
        user_id = uuid.UUID(str(claims["sub"]))
    except (ValueError, KeyError) as exc:
        raise invalid from exc
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise invalid
    return user_id, email


def create_session(
    db: Session,
    user: User,
    *,
    commit: bool = True,
) -> tuple[str, str, AuthSession]:
    """Create a login session and its first refresh token.

    `commit=False` lets registration write the user, workspace, membership and
    session atomically in one transaction.
    """
    settings = get_settings()
    issued = now()
    session = AuthSession(
        user_id=user.id,
        last_seen_at=issued,
        expires_at=issued + timedelta(days=settings.auth_refresh_token_days),
    )
    db.add(session)
    db.flush()
    raw_refresh = new_opaque_token()
    db.add(
        AuthRefreshToken(
            session_id=session.id,
            token_hash=hash_token(raw_refresh),
            expires_at=session.expires_at,
        )
    )
    db.flush()
    access, _ = create_access_token(user_id=user.id, session_id=session.id)
    if commit:
        db.commit()
        db.refresh(session)
    return access, raw_refresh, session


def _revoke_session(db: Session, session_id: uuid.UUID, at: datetime) -> None:
    session = db.get(AuthSession, session_id)
    if session is not None and session.revoked_at is None:
        session.revoked_at = at
    for token in db.query(AuthRefreshToken).filter(AuthRefreshToken.session_id == session_id).all():
        if token.revoked_at is None:
            token.revoked_at = at


def revoke_session(db: Session, session_id: uuid.UUID, *, commit: bool = True) -> None:
    _revoke_session(db, session_id, now())
    if commit:
        db.commit()


def revoke_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    at = now()
    for session in db.query(AuthSession).filter(AuthSession.user_id == user_id).all():
        _revoke_session(db, session.id, at)


def revoke_refresh_token(db: Session, raw_refresh: str) -> None:
    if not raw_refresh:
        return
    row = (
        db.query(AuthRefreshToken)
        .filter(AuthRefreshToken.token_hash == hash_token(raw_refresh))
        .one_or_none()
    )
    if row is not None:
        _revoke_session(db, row.session_id, now())
    db.commit()


def rotate_refresh_token(db: Session, raw_refresh: str) -> tuple[str, str, AuthSession, User]:
    settings = get_settings()
    if not raw_refresh:
        raise _invalid_refresh()
    row = (
        db.query(AuthRefreshToken)
        .filter(AuthRefreshToken.token_hash == hash_token(raw_refresh))
        .with_for_update()
        .one_or_none()
    )
    if row is None:
        raise _invalid_refresh()

    current = now()
    if row.used_at is not None or row.revoked_at is not None:
        # A previously rotated token was presented again: treat it as theft and
        # revoke every token in the family. This is the reuse-detection path.
        _revoke_session(db, row.session_id, current)
        db.commit()
        raise SoulyError(
            code="REFRESH_TOKEN_REUSED",
            message="This sign-in session is no longer valid. Please sign in again.",
            status_code=401,
        )

    session = db.get(AuthSession, row.session_id)
    if (
        session is None
        or session.revoked_at is not None
        or session.expires_at <= current
        or row.expires_at <= current
    ):
        raise _invalid_refresh()

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise _invalid_refresh()

    row.used_at = current
    raw_next = new_opaque_token()
    next_row = AuthRefreshToken(
        session_id=session.id,
        token_hash=hash_token(raw_next),
        expires_at=row.expires_at,
    )
    db.add(next_row)
    db.flush()
    row.replaced_by_id = next_row.id
    session.last_seen_at = current
    db.commit()

    access, _ = create_access_token(user_id=user.id, session_id=session.id)
    return access, raw_next, session, user


def validate_access_session(
    db: Session,
    *,
    session_id: uuid.UUID,
    user_id: uuid.UUID,
) -> AuthSession:
    session = db.get(AuthSession, session_id)
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.expires_at <= now()
    ):
        raise SoulyError(
            code="UNAUTHORIZED",
            message="Your sign-in session is no longer valid. Please sign in again.",
            status_code=401,
        )
    return session


def _invalid_refresh() -> SoulyError:
    return SoulyError(
        code="INVALID_REFRESH_TOKEN",
        message="This sign-in session is no longer valid. Please sign in again.",
        status_code=401,
    )
