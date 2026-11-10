"""HTTP abuse protections that do not depend on a reverse proxy.

Two deliberately small, dependency-free ASGI middlewares:

- BodySizeLimitMiddleware rejects obviously oversized requests from their
  Content-Length before FastAPI/multipart parsing touches them. Chunked bodies
  without a Content-Length still have the upload-specific cap in the dataset
  route (and JSON bodies are schema-bounded), but this stops the common
  memory/disk exhaustion case early.
- RateLimitMiddleware applies an in-process sliding window per client IP.
  It is best-effort per worker; multi-worker deployments should put a shared
  limiter (Redis/API gateway) in front. It never inspects or logs credentials.

Both emit the application's standard error envelope and are safe to use from
tests with custom limits.
"""

import json
import threading
import time
from collections import deque

from starlette.datastructures import Headers


def _json_response(status: int, payload: dict, extra_headers: list[tuple[bytes, bytes]] | None = None) -> tuple[list, bytes]:
    body = json.dumps(payload).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    return headers, body


async def _send_json(send, status: int, payload: dict, extra_headers: list[tuple[bytes, bytes]] | None = None) -> None:
    headers, body = _json_response(status, payload, extra_headers)
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class BodySizeLimitMiddleware:
    """Rejects requests whose declared Content-Length exceeds `max_bytes`."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max(1, int(max_bytes))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw = Headers(scope=scope).get("content-length")
        if raw is not None:
            try:
                declared = int(raw)
            except ValueError:
                declared = -1
            if declared > self.max_bytes:
                await _send_json(
                    send,
                    413,
                    {
                        "error": {
                            "code": "REQUEST_TOO_LARGE",
                            "message": "The request body is larger than this server accepts.",
                        }
                    },
                )
                return

        await self.app(scope, receive, send)


class SlidingWindowRateLimiter:
    """Per-key sliding window. Thread-safe and clock-injectable for tests."""

    def __init__(self, limit: int, window_seconds: int, *, clock=time.monotonic):
        self.limit = max(1, int(limit))
        self.window_seconds = max(1, int(window_seconds))
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        """Returns (allowed, retry_after_seconds)."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                retry_after = max(1, int(bucket[0] + self.window_seconds - now) + 1)
                return False, retry_after
            bucket.append(now)
            # Bound memory even under many distinct clients.
            if len(self._hits) > 10_000:
                for stale_key in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]:
                    self._hits.pop(stale_key, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RateLimitMiddleware:
    def __init__(self, app, limiter: SlidingWindowRateLimiter, *, trust_proxy_headers: bool = False):
        self.app = app
        self.limiter = limiter
        self.trust_proxy_headers = trust_proxy_headers

    @staticmethod
    def _client_ip(scope, trust_proxy_headers: bool) -> str:
        if trust_proxy_headers:
            forwarded = Headers(scope=scope).get("x-forwarded-for")
            if forwarded:
                candidate = forwarded.split(",", 1)[0].strip()
                if candidate:
                    return candidate
        client = scope.get("client")
        return client[0] if client else "unknown"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("method") == "OPTIONS" or str(scope.get("path", "")).startswith("/health"):
            await self.app(scope, receive, send)
            return

        allowed, retry_after = self.limiter.check(
            self._client_ip(scope, self.trust_proxy_headers)
        )
        if not allowed:
            await _send_json(
                send,
                429,
                {
                    "error": {
                        "code": "RATE_LIMITED",
                        "message": "Too many requests. Please wait a moment and try again.",
                    }
                },
                extra_headers=[(b"retry-after", str(retry_after).encode("ascii"))],
            )
            return

        await self.app(scope, receive, send)
