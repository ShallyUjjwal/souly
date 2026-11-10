"""API-key authentication (Phase 17 hardening).

A single shared secret (SOULY_API_KEY) gates every business endpoint. The
health endpoints stay open for liveness checks. When the key is unset the API
is open -- local development and the test suite run exactly as before, and
deployment hardening is a one-line env change.
"""

import secrets

from fastapi import Security
from fastapi.security import APIKeyHeader

from app.config import get_settings
from app.utils.errors import SoulyError

API_KEY_HEADER = "X-API-Key"

# Declared as a security scheme so OpenAPI documents the requirement under
# securitySchemes instead of adding a parameter to every operation.
_api_key_scheme = APIKeyHeader(name=API_KEY_HEADER, auto_error=False)


def require_api_key(
    x_api_key: str | None = Security(_api_key_scheme),
) -> None:
    """FastAPI dependency enforcing the shared API key on business endpoints.

    Comparison is constant-time so response timing never leaks the key. Raised
    as a SoulyError so the response uses the backend's standard error envelope
    and the message stays safe to render verbatim in a friendly UI.
    """
    expected = get_settings().souly_api_key
    if not expected:
        # No key configured -> API intentionally open (dev/test default).
        return

    # Constant-time comparison even against a missing key, so an attacker
    # can't distinguish "no header" from "wrong header" by timing.
    provided = x_api_key or ""
    if not secrets.compare_digest(provided.encode(), expected.encode()):
        raise SoulyError(
            code="UNAUTHORIZED",
            message="A valid API key is required.",
            status_code=401,
        )
