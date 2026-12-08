"""Souly-issued JWT verification and decoded-claim compatibility helpers.

The production path lives in :func:`app.auth_tokens.decode_access_token`. This
module keeps a narrow compatibility surface for existing unit tests that
exercise token expiry/issuer/audience behaviour without a database.
"""

from __future__ import annotations

import uuid
from typing import Any

import jwt

from app.auth_tokens import decode_access_token
from app.config import get_settings
from app.utils.errors import SoulyError


def _decode_token(token: str) -> dict[str, Any]:
    return decode_access_token(token)


__all__ = ["_decode_token"]
