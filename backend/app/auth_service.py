"""Application-owned registration, login, refresh and password recovery."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import quote

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth_rate_limit import (
    allow_auth_email,
    check_login_allowed,
    clear_login_failures,
    record_login_failure,
)
from app.auth_tokens import (
    create_email_verification_token,
    create_session,
    decode_email_verification_token,
    hash_token,
    new_opaque_token,
    now,
    revoke_all_sessions,
)
from app.config import get_settings
from app.models.auth import AuthPasswordReset
from app.models.identity import User
from app.notifications.email import get_email_provider
from app.passwords import hash_password, password_needs_rehash, verify_dummy_password, verify_password
from app.services import identity_service
from app.utils.errors import SoulyError

MIN_PASSWORD_LENGTH = 12


def _invalid_credentials() -> SoulyError:
    return SoulyError(
        code="INVALID_CREDENTIALS",
        message="That email and password combination doesn't match an account.",
        status_code=401,
    )


def _invalid_reset() -> SoulyError:
    return SoulyError(
        code="INVALID_RESET_TOKEN",
        message="That password reset link is invalid or has expired.",
        status_code=400,
    )


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    display_name: str | None,
) -> tuple[User, str | None, str | None]:
    """Create the user, their personal workspace and (normally) a session.

    With AUTH_REQUIRE_EMAIL_VERIFICATION=true no session is issued: the
    returned tokens are None and the user must open the emailed link first.
    """
    settings = get_settings()
    normalised = identity_service.normalise_email(email)
    if identity_service.find_user_by_email(db, normalised) is not None:
        raise SoulyError(
            code="EMAIL_ALREADY_REGISTERED",
            message="An account with that email already exists. Sign in instead.",
            status_code=409,
        )
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SoulyError(
            code="WEAK_PASSWORD",
            message=f"Use a password with at least {MIN_PASSWORD_LENGTH} characters.",
            status_code=422,
        )

    user = User(
        email=normalised,
        display_name=(display_name or "").strip() or None,
        password_hash=hash_password(password),
        password_updated_at=now(),
        is_active=True,
    )
    db.add(user)
    access: str | None = None
    refresh: str | None = None
    try:
        db.flush()
        identity_service.ensure_personal_workspace(db, user)
        if not settings.auth_require_email_verification:
            access, refresh, _session = create_session(db, user, commit=False)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise SoulyError(
            code="EMAIL_ALREADY_REGISTERED",
            message="An account with that email already exists. Sign in instead.",
            status_code=409,
        ) from exc
    except Exception:
        db.rollback()
        raise
    db.refresh(user)
    send_verification_email(user)
    return user, access, refresh


def login_user(db: Session, *, email: str, password: str) -> tuple[User, str, str]:
    normalised = identity_service.normalise_email(email)
    # Per-address throttle on failed attempts, checked before any password work.
    check_login_allowed(normalised)
    user = identity_service.find_user_by_email(db, normalised)
    if user is None:
        verify_dummy_password(password)
        record_login_failure(normalised)
        raise _invalid_credentials()
    if not verify_password(password, user.password_hash):
        # Includes pre-migration accounts with no local password yet: they get
        # the same generic answer and must use the emailed reset flow.
        record_login_failure(normalised)
        raise _invalid_credentials()
    if not user.is_active:
        raise SoulyError(
            code="ACCOUNT_DISABLED",
            message="This account is disabled. Contact a workspace owner.",
            status_code=403,
        )
    clear_login_failures(normalised)
    if get_settings().auth_require_email_verification and user.email_verified_at is None:
        # Only reachable with the correct password, so it reveals nothing new.
        raise SoulyError(
            code="EMAIL_NOT_VERIFIED",
            message="Confirm your email address before signing in. Check your inbox for the link.",
            status_code=403,
        )
    if user.password_hash and password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        user.password_updated_at = now()
    access, refresh, _session = create_session(db, user)
    db.refresh(user)
    return user, access, refresh


def issue_password_reset_token(db: Session, user: User) -> str:
    """Create a fresh single-use reset token for `user`; returns the raw value.

    Any earlier unused token for the account is invalidated. Only the SHA-256
    hash is stored. Callers decide how the raw value reaches the owner (email,
    or the operator activation command) and must never log it.
    """
    settings = get_settings()
    db.query(AuthPasswordReset).filter(
        AuthPasswordReset.user_id == user.id,
        AuthPasswordReset.used_at.is_(None),
    ).delete(synchronize_session=False)
    raw = new_opaque_token()
    db.add(
        AuthPasswordReset(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=now() + timedelta(minutes=settings.auth_password_reset_minutes),
        )
    )
    db.commit()
    return raw


def password_reset_url(raw_token: str) -> str:
    base = get_settings().public_base_url.rstrip("/")
    return f"{base}/reset-password?token={quote(raw_token)}"


def request_password_reset(db: Session, *, email: str) -> None:
    """Issue a single-use reset token and email it.

    The caller always returns the same response, whether or not the address is
    registered. No token is returned to the client and no token is logged.
    """
    settings = get_settings()
    normalised = identity_service.normalise_email(email)
    user = identity_service.find_user_by_email(db, normalised)
    if user is None or not user.is_active:
        return
    if not allow_auth_email("reset", normalised):
        return

    provider = get_email_provider()
    if provider is None:
        # Email is intentionally optional. With no delivery channel nothing is
        # issued (and an operator-issued activation link is not invalidated);
        # there is deliberately no response/log fallback that would leak a token.
        return

    raw = issue_password_reset_token(db, user)
    reset_url = password_reset_url(raw)
    try:
        provider.send_email(
            to=user.email,
            subject="Reset your Souly password",
            body=(
                "Use the link below to choose a new Souly password. "
                f"The link expires in {settings.auth_password_reset_minutes} minutes.\n\n"
                f"{reset_url}\n\n"
                "If you did not request this, you can ignore this email."
            ),
        )
    except Exception:
        # Delivery is best-effort and must not reveal whether the account
        # existed. The token is not logged.
        return


def reset_password(db: Session, *, token: str, new_password: str) -> None:
    if len(new_password) < MIN_PASSWORD_LENGTH:
        raise SoulyError(
            code="WEAK_PASSWORD",
            message=f"Use a password with at least {MIN_PASSWORD_LENGTH} characters.",
            status_code=422,
        )
    row = (
        db.query(AuthPasswordReset)
        .filter(AuthPasswordReset.token_hash == hash_token(token))
        .with_for_update()
        .one_or_none()
    )
    current = now()
    if row is None or row.used_at is not None or row.expires_at <= current:
        raise _invalid_reset()
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise _invalid_reset()

    user.password_hash = hash_password(new_password)
    user.password_updated_at = current
    if user.email_verified_at is None:
        # The single-use link was delivered to this address, so completing it
        # proves control of the mailbox (this is how pre-migration accounts
        # activate and verify in one step).
        user.email_verified_at = current
    row.used_at = current
    # Every existing access/refresh token for this account is now invalid.
    revoke_all_sessions(db, user.id)
    db.commit()
    clear_login_failures(identity_service.normalise_email(user.email))


def send_verification_email(user: User) -> bool:
    """Best-effort verification email. Returns True if handed to a provider.

    Never raises: registration must not fail because email delivery did.
    """
    if user.email_verified_at is not None:
        return False
    provider = get_email_provider()
    if provider is None:
        return False
    settings = get_settings()
    token = create_email_verification_token(user_id=user.id, email=user.email)
    base = settings.public_base_url.rstrip("/")
    verify_url = f"{base}/verify-email?token={quote(token)}"
    try:
        provider.send_email(
            to=user.email,
            subject="Confirm your Souly email address",
            body=(
                "Confirm this address for your Souly account by opening the link below. "
                f"The link expires in {settings.auth_email_verification_hours} hours.\n\n"
                f"{verify_url}\n\n"
                "If you did not create a Souly account, you can ignore this email."
            ),
        )
    except Exception:
        return False
    return True


def verify_email(db: Session, *, token: str) -> User:
    user_id, email = decode_email_verification_token(token)
    user = db.get(User, user_id)
    if (
        user is None
        or not user.is_active
        or identity_service.normalise_email(user.email) != email
    ):
        raise SoulyError(
            code="INVALID_VERIFICATION_TOKEN",
            message="That verification link is invalid or has expired.",
            status_code=400,
        )
    if user.email_verified_at is None:
        user.email_verified_at = now()
        db.commit()
        db.refresh(user)
    return user


def resend_verification(db: Session, *, email: str) -> None:
    """Same response whether or not the address exists or is already verified."""
    normalised = identity_service.normalise_email(email)
    user = identity_service.find_user_by_email(db, normalised)
    if user is None or not user.is_active or user.email_verified_at is not None:
        return
    if not allow_auth_email("verify", normalised):
        return
    send_verification_email(user)
