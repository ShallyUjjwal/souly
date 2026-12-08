"""Request context + access logging (Phase 17 hardening).

Every request gets an X-Request-ID (client-supplied IDs are honored and
re-sanitized; anything unsafe is replaced). The ID is echoed on the response,
attached to log records, and included in unhandled-error responses so a user
can report an ID that maps directly to a server log line.

Implementation notes:
- Pure ASGI middleware (not BaseHTTPMiddleware): the downstream app -- including
  exception handlers -- runs in the SAME task, so the contextvar is visible to
  the unhandled-exception handler and log records always carry the right ID.
- The contextvar is deliberately never reset in-request: the 500 handler runs
  in the outer ServerErrorMiddleware, after this frame has exited, and each
  ASGI request gets its own task/context anyway.
- The ID is also written to scope["state"], which is what handlers should read.
- The access log deliberately records method, path, status, and duration only --
  never headers, query strings, bodies, or auth material.
"""

import logging
import re
import time
import uuid
from contextvars import ContextVar

from starlette.datastructures import Headers, MutableHeaders

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

logger = logging.getLogger("souly.access")

# Capability tokens must never reach access or error logs. Share links put the
# token in the path, so logging the raw path would defeat their secrecy.
_SENSITIVE_PATH_PREFIXES = (
    "/shared/reports/",
    "/reports/shared/",
    "/api/backend/shared/reports/",
)


def redact_path_for_log(path: str) -> str:
    for prefix in _SENSITIVE_PATH_PREFIXES:
        if path.startswith(prefix):
            return f"{prefix}[redacted]"
    return path

# Safe request-ID vocabulary; longer IDs are truncated, anything else replaced.
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def sanitize_request_id(raw: str | None) -> str:
    if raw:
        candidate = raw.strip()[:64]
        if _SAFE_ID.fullmatch(candidate):
            return candidate
    return uuid.uuid4().hex[:16]


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = sanitize_request_id(
            Headers(scope=scope).get("x-request-id")
        )
        # scope["state"] is shared with Request.state downstream.
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        request_id_ctx.set(request_id)

        started = time.perf_counter()
        status_holder = {"status": 500}

        async def send_with_request_id(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                MutableHeaders(scope=message).append("X-Request-ID", request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = (time.perf_counter() - started) * 1000
            client = scope.get("client")
            logger.info(
                '%s "%s %s" %s %.1fms',
                client[0] if client else "-",
                scope.get("method", "-"),
                redact_path_for_log(scope.get("path", "-")),
                status_holder["status"],
                duration_ms,
            )


def current_request_id() -> str:
    """The request ID for logging ("-" outside a request)."""
    return request_id_ctx.get()


def request_id_from(request) -> str:
    """The authoritative request ID for a Request, falling back to the contextvar."""
    return getattr(request.state, "request_id", None) or current_request_id()
