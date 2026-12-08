"""Phase 17 hardening tests: request IDs, error-envelope normalization,
validation-error sanitization, log redaction, and graceful database-health
degradation."""

import logging

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.middleware import redact_path_for_log


def test_request_id_echoed(client: TestClient):
    res = client.get("/health", headers={"X-Request-ID": "my-test-id-123"})
    assert res.headers.get("X-Request-ID") == "my-test-id-123"


def test_unsafe_request_id_replaced(client: TestClient):
    res = client.get("/health", headers={"X-Request-ID": "bad id with spaces!"})
    rid = res.headers.get("X-Request-ID", "")
    assert rid != "bad id with spaces!"
    assert rid  # a fresh safe ID was generated


def test_request_id_generated_when_missing(client: TestClient):
    res = client.get("/health")
    assert res.headers.get("X-Request-ID")


def test_http_exception_uses_error_envelope(client: TestClient, monkeypatch):
    """A framework-raised HTTPException still yields {error:{code,message}}."""

    from fastapi import HTTPException

    from app.routers import datasets as datasets_router

    def _boom(self, *args, **kwargs):
        raise HTTPException(status_code=418, detail="I'm a teapot")

    monkeypatch.setattr(datasets_router.DatasetService, "list_datasets", _boom)
    res = client.get("/datasets")
    assert res.status_code == 418
    body = res.json()
    assert body["error"]["code"] == "HTTP_418"
    assert body["error"]["message"] == "I'm a teapot"


def test_validation_errors_sanitized(client: TestClient):
    """422 details must carry location/message only -- never echoed raw input."""
    # POST /conversations has no AI dependency, so a bad body reaches the
    # RequestValidationError handler instead of failing earlier.
    res = client.post("/conversations", json={"title": "no dataset id here"})
    assert res.status_code == 422
    errors = res.json()["error"]["details"]["errors"]
    assert errors and all(set(e.keys()) <= {"loc", "msg", "type"} for e in errors)


def test_unhandled_error_includes_request_id(client: TestClient):
    def _boom_db():
        raise RuntimeError("kaboom")

    app.dependency_overrides[get_db] = _boom_db
    try:
        res = client.get("/health/db", headers={"X-Request-ID": "aid-42"})
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert res.status_code == 500
    assert res.json()["error"]["details"]["request_id"] == "aid-42"


def test_health_db_degrades_cleanly(client: TestClient):
    class _Broken:
        def execute(self, *_a, **_k):
            raise RuntimeError("connection refused")

    def _broken_db():
        yield _Broken()

    app.dependency_overrides[get_db] = _broken_db
    try:
        res = client.get("/health/db")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert res.status_code == 503
    assert res.json() == {"status": "degraded", "database": "unreachable"}


def test_capability_tokens_are_redacted_from_log_paths():
    assert redact_path_for_log("/shared/reports/super-secret-token") == (
        "/shared/reports/[redacted]"
    )
    assert redact_path_for_log("/reports/shared/super-secret-token") == (
        "/reports/shared/[redacted]"
    )
    assert redact_path_for_log("/datasets") == "/datasets"


def test_share_token_is_not_written_to_access_log(client: TestClient, caplog):
    token = "super-secret-share-token"
    with caplog.at_level(logging.INFO, logger="souly.access"):
        client.get(f"/shared/reports/{token}")
    # The test client's own httpx logger is not an application log sink; assert
    # on the middleware/error-handler records the production process owns.
    owned = [
        record.getMessage()
        for record in caplog.records
        if record.name in {"souly.access", "app.main"}
    ]
    assert owned
    assert token not in "\n".join(owned)
    assert any("[redacted]" in message for message in owned)
