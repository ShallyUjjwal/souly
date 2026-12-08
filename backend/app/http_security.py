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

import ipaddress
import json
import threading
import time
from collections import deque
from functools import lru_cache

from starlette.datastructures import Headers


def normalize_client_ip(raw: str | None) -> str | None:
    """Return a canonical IP address, or None for anything that is not an IP.

    Accepts optional brackets/ports ("[2001:db8::1]:443", "203.0.113.9:51234").
    Invalid values are rejected so a forged header can never become a limiter key.
    """
    if not raw:
        return None
    candidate = raw.strip().strip('"')
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.index("]")]
    elif candidate.count(":") == 1:
        host, _, port = candidate.rpartition(":")
        if port.isdigit():
            candidate = host
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def forwarded_client_ip(header: str | None) -> str | None:
    """The rightmost valid X-Forwarded-For hop.

    The nearest trusted proxy appends (or replaces) the address it observed, so
    the rightmost value is the one that proxy vouches for. Anything to its left
    was supplied by the client and must not become a rate-limit identity.
    """
    if not header:
        return None
    for hop in reversed(header.split(",")):
        normalized = normalize_client_ip(hop)
        if normalized:
            return normalized
    return None


# Peers allowed to supply X-Forwarded-For when TRUST_PROXY_HEADERS=true.
# Loopback plus RFC1918/ULA private space covers the documented topology:
# Caddy -> Next.js BFF -> backend, all on one host / Compose network.
DEFAULT_TRUSTED_PROXY_NETWORKS = (
    "127.0.0.0/8",
    "::1/128",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "fc00::/7",
)


@lru_cache(maxsize=16)
def _trusted_networks(trusted_proxies: str) -> tuple:
    entries = [entry.strip() for entry in trusted_proxies.split(",") if entry.strip()]
    if not entries:
        entries = list(DEFAULT_TRUSTED_PROXY_NETWORKS)
    networks = []
    for entry in entries:
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            continue
    return tuple(networks)


def is_trusted_proxy(peer: str | None, trusted_proxies: str = "") -> bool:
    """True when the direct socket peer is an allowed proxy.

    Forwarded headers are only meaningful when the hop that supplied them is
    trusted. A forged X-Forwarded-For from anywhere else is ignored entirely.
    """
    normalized = normalize_client_ip(peer)
    if not normalized:
        return False
    address = ipaddress.ip_address(normalized)
    return any(address in network for network in _trusted_networks(trusted_proxies))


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
    def __init__(
        self,
        app,
        limiter: SlidingWindowRateLimiter,
        *,
        trust_proxy_headers: bool = False,
        trusted_proxies: str = "",
    ):
        self.app = app
        self.limiter = limiter
        self.trust_proxy_headers = trust_proxy_headers
        self.trusted_proxies = trusted_proxies

    @staticmethod
    def _client_ip(scope, trust_proxy_headers: bool, trusted_proxies: str = "") -> str:
        client = scope.get("client")
        peer = client[0] if client else None
        if trust_proxy_headers and is_trusted_proxy(peer, trusted_proxies):
            forwarded = Headers(scope=scope).get("x-forwarded-for")
            candidate = forwarded_client_ip(forwarded)
            if candidate:
                return candidate
        return peer or "unknown"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("method") == "OPTIONS" or str(scope.get("path", "")).startswith("/health"):
            await self.app(scope, receive, send)
            return

        allowed, retry_after = self.limiter.check(
            self._client_ip(scope, self.trust_proxy_headers, self.trusted_proxies)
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
