"""Rate limits for sensitive authentication endpoints.

Two independent layers, both in-process (one bucket set per worker):

- Per-client request buckets for each sensitive endpoint (login, register,
  refresh, password reset, email verification). The client key is the socket
  peer, or the first X-Forwarded-For hop when TRUST_PROXY_HEADERS=true (the
  Next.js BFF forwards the browser address; without it every browser shares the
  BFF's bucket, which is safe but coarse).
- A per-email failed-login throttle, so password guessing against one account
  is slowed no matter how many client addresses the attacker uses. Successful
  sign-in clears it. Outbound auth emails (reset/verification) are capped per
  address the same way so the endpoints cannot be used to flood a mailbox.

Multi-worker deployments need a shared store (e.g. Redis) for exact limits.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import Request

from app.config import get_settings
from app.http_security import (
    SlidingWindowRateLimiter,
    forwarded_client_ip,
    is_trusted_proxy,
)
from app.utils.errors import SoulyError

# Outbound auth emails per address per failure window.
_EMAIL_SENDS_PER_WINDOW = 5


class AuthRateLimitedError(SoulyError):
    def __init__(self, retry_after: int):
        super().__init__(
            code="AUTH_RATE_LIMITED",
            message="Too many attempts. Wait a moment and try again.",
            status_code=429,
            details={"retry_after_seconds": int(retry_after)},
        )
        self.headers = {"Retry-After": str(int(retry_after))}


class FailureThrottle:
    """Counts events per key in a sliding window without counting checks."""

    def __init__(self, limit: int, window_seconds: int, *, clock=time.monotonic):
        self.limit = max(1, int(limit))
        self.window_seconds = max(1, int(window_seconds))
        self._clock = clock
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._events.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def retry_after(self, key: str) -> int:
        """0 when allowed, else seconds until the oldest event leaves the window."""
        now = self._clock()
        with self._lock:
            bucket = self._prune(key, now)
            if len(bucket) >= self.limit:
                return max(1, int(bucket[0] + self.window_seconds - now) + 1)
            return 0

    def record(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            self._prune(key, now).append(now)
            if len(self._events) > 10_000:
                cutoff = now - self.window_seconds
                for stale in [k for k, v in self._events.items() if not v or v[-1] <= cutoff]:
                    self._events.pop(stale, None)

    def clear(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)


_lock = threading.Lock()
_state: dict[str, object] = {"key": None}


def _limiters() -> tuple[SlidingWindowRateLimiter, FailureThrottle, FailureThrottle]:
    settings = get_settings()
    key = (
        settings.auth_rate_limit_requests,
        settings.auth_rate_limit_window_seconds,
        settings.auth_login_max_failures,
        settings.auth_login_failure_window_seconds,
    )
    with _lock:
        if _state.get("key") != key:
            _state["key"] = key
            _state["client"] = SlidingWindowRateLimiter(
                limit=settings.auth_rate_limit_requests,
                window_seconds=settings.auth_rate_limit_window_seconds,
            )
            _state["login"] = FailureThrottle(
                settings.auth_login_max_failures,
                settings.auth_login_failure_window_seconds,
            )
            _state["email"] = FailureThrottle(
                _EMAIL_SENDS_PER_WINDOW,
                settings.auth_login_failure_window_seconds,
            )
        return _state["client"], _state["login"], _state["email"]  # type: ignore[return-value]


def reset_auth_rate_limits() -> None:
    """Test helper: forget every bucket."""
    with _lock:
        _state.clear()
        _state["key"] = None


def _enabled() -> bool:
    return get_settings().auth_rate_limit_enabled


def client_key(request: Request) -> str:
    settings = get_settings()
    peer = request.client.host if request.client else None
    # Forwarded headers count only from an allowed proxy peer; the rightmost
    # hop is the address that proxy vouched for. Anything else is ignored.
    if settings.trust_proxy_headers and is_trusted_proxy(peer, settings.trusted_proxy_ips):
        candidate = forwarded_client_ip(request.headers.get("x-forwarded-for"))
        if candidate:
            return candidate
    return peer or "unknown"


def auth_rate_limit(scope: str):
    """FastAPI dependency factory: per-client bucket for one auth endpoint."""

    def dependency(request: Request) -> None:
        if not _enabled():
            return
        limiter, _, _ = _limiters()
        allowed, retry_after = limiter.check(f"{scope}:{client_key(request)}")
        if not allowed:
            raise AuthRateLimitedError(retry_after)

    return dependency


def check_login_allowed(email_key: str) -> None:
    if not _enabled():
        return
    _, login, _ = _limiters()
    retry_after = login.retry_after(email_key)
    if retry_after:
        raise AuthRateLimitedError(retry_after)


def record_login_failure(email_key: str) -> None:
    if _enabled():
        _limiters()[1].record(email_key)


def clear_login_failures(email_key: str) -> None:
    if _enabled():
        _limiters()[1].clear(email_key)


def allow_auth_email(kind: str, email_key: str) -> bool:
    """True if another reset/verification email may be sent to this address.

    Callers answer identically either way, so the cap never reveals whether an
    account exists.
    """
    if not _enabled():
        return True
    _, _, sends = _limiters()
    key = f"{kind}:{email_key}"
    if sends.retry_after(key):
        return False
    sends.record(key)
    return True
