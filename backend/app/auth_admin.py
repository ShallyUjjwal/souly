"""Operator commands for application-owned accounts.

Existing accounts created before Souly owned authentication have no local
password (``password_hash IS NULL``). They activate through the normal
single-use password-reset link. When outbound email is configured, the owner
simply uses "Forgot password". When it is not, an operator with database access
can issue the same single-use link for one known address and deliver it
out-of-band:

    python -m app.auth_admin status
    python -m app.auth_admin issue-activation-link --email owner@example.com

Guarantees:
- never assigns, generates or prints a password;
- never creates, duplicates or re-links a user or workspace;
- the link expires after AUTH_PASSWORD_RESET_MINUTES and works once; only its
  SHA-256 hash is stored; issuing a new one invalidates the previous one;
- the raw link is written to this terminal only (never logged). Treat it like
  a password and do not paste it into tickets or chat.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import func

from app.auth_service import issue_password_reset_token, password_reset_url
from app.database import SessionLocal
from app.models.identity import User
from app.services import identity_service


def account_status(db) -> dict[str, int]:
    total = db.query(func.count(User.id)).scalar() or 0
    without_password = (
        db.query(func.count(User.id)).filter(User.password_hash.is_(None)).scalar() or 0
    )
    inactive = db.query(func.count(User.id)).filter(User.is_active.is_(False)).scalar() or 0
    unverified = (
        db.query(func.count(User.id)).filter(User.email_verified_at.is_(None)).scalar() or 0
    )
    return {
        "users": int(total),
        "awaiting_activation": int(without_password),
        "inactive": int(inactive),
        "email_unverified": int(unverified),
    }


def issue_activation_link(db, email: str) -> str:
    """Return a single-use reset URL for an existing, active account."""
    user = identity_service.find_user_by_email(db, email)
    if user is None:
        raise LookupError("No account exists with that email address.")
    if not user.is_active:
        raise PermissionError("That account is disabled; activate it before issuing a link.")
    return password_reset_url(issue_password_reset_token(db, user))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.auth_admin")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="Count accounts awaiting activation (no emails printed).")
    issue = commands.add_parser(
        "issue-activation-link",
        help="Issue a single-use password link for one existing account.",
    )
    issue.add_argument("--email", required=True)
    args = parser.parse_args(argv)

    db = SessionLocal()
    try:
        if args.command == "status":
            for key, value in account_status(db).items():
                print(f"{key}: {value}")
            return 0
        try:
            url = issue_activation_link(db, args.email)
        except (LookupError, PermissionError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print("Single-use activation link (deliver privately; expires and works once):")
        print(url)
        return 0
    finally:
        db.close()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
