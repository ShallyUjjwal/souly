"""Guest token derivation.

Only the SHA-256 hash of the cookie token is stored, exactly as the existing
`report_shares` capability token does. The audit reference is derived from the
session id through a separate namespace so an audit row can never be used to
look up or authenticate a session.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid

TOKEN_BYTES = 32
_TOKEN_PREFIX = b"souly:guest-token:"
_AUDIT_PREFIX = b"souly:guest-audit:"


def new_token() -> str:
    """A 256-bit URL-safe opaque token. Never logged, never stored."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def token_hash(token: str) -> str:
    return hashlib.sha256(_TOKEN_PREFIX + token.encode("utf-8")).hexdigest()


def token_matches(token: str, stored_hash: str) -> bool:
    """Constant-time comparison; the query itself is keyed by hash."""
    return hmac.compare_digest(token_hash(token), stored_hash)


def audit_ref(session_id: uuid.UUID) -> str:
    digest = hashlib.sha256(_AUDIT_PREFIX + session_id.bytes).hexdigest()
    return digest[:32]
