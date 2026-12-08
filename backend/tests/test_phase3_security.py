"""Phase 3 security tests: configuration, abuse limits, redaction, CORS.

Each test maps to an implemented control. Ownership/multi-tenancy is explicitly
NOT tested here because the application still has a single shared API key; that
gap is documented in the Phase 3 report rather than papered over.
"""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import security
from app.analysis.context import build_dataset_context, sanitize_sample_value
from app.config import ConfigurationError, Settings, get_settings
from app.http_security import BodySizeLimitMiddleware, RateLimitMiddleware, SlidingWindowRateLimiter
from app.schemas.profile import (
    CategoricalStatistics,
    CategoricalTopValue,
    ColumnProfile,
    DataQualityProfile,
    DatasetProfileData,
    DatasetProfileSummary,
)

TEST_KEY = "phase3-test-key-0123456789abcdef"


# ------------------------------------------------------------------ config


def _production_settings(**overrides) -> Settings:
    values = {
        "database_url": "postgresql+psycopg2://u:p@localhost:5432/souly",
        "environment": "production",
        "souly_api_key": "x" * 40,
        "cors_origins": "https://app.example.com",
        "auth_required": True,
        "auth_jwt_secret": "s" * 48,
        "public_base_url": "https://app.example.com",
    }
    values.update(overrides)
    return Settings(**values)


def test_production_refuses_to_start_without_api_key():
    with pytest.raises(ConfigurationError):
        _production_settings(souly_api_key="")


def test_production_refuses_short_api_key():
    with pytest.raises(ConfigurationError):
        _production_settings(souly_api_key="too-short")


def test_production_refuses_wildcard_or_empty_cors():
    for origins in ("*", "", "https://app.example.com,*"):
        with pytest.raises(ConfigurationError):
            _production_settings(cors_origins=origins)


def test_production_accepts_explicit_secure_configuration():
    settings = _production_settings()
    assert settings.is_production is True
    assert settings.rate_limiting_enabled is True
    assert settings.cors_origins_list == ["https://app.example.com"]


def test_production_requires_a_single_application_process():
    # Rate limits, the scheduler, guest purge and BFF refresh coordination are
    # in-process, so a second worker silently breaks them.
    with pytest.raises(ConfigurationError):
        _production_settings(web_concurrency=4)
    assert _production_settings().web_concurrency == 1


def test_database_timeouts_must_be_positive():
    assert _production_settings().db_connect_timeout_seconds == 10
    assert _production_settings().db_pool_timeout_seconds == 15
    for overrides in (
        {"db_connect_timeout_seconds": 0},
        {"db_pool_timeout_seconds": 0},
    ):
        with pytest.raises(ConfigurationError):
            _production_settings(**overrides)


def test_config_errors_never_echo_secret_values():
    key_secret = "too-short-but-still-secret"
    db_secret = "db-password-sentinel"
    with pytest.raises(ConfigurationError) as excinfo:
        _production_settings(
            souly_api_key=key_secret,
            database_url=f"postgresql+psycopg2://u:{db_secret}@localhost:5432/souly",
        )
    rendered = str(excinfo.value)
    assert key_secret not in rendered
    assert db_secret not in rendered


def test_development_can_stay_open_for_local_work():
    settings = Settings(
        database_url="postgresql+psycopg2://u:p@localhost:5432/souly",
        environment="development",
        souly_api_key="",
    )
    assert settings.rate_limiting_enabled is False


# ------------------------------------------------------------- body limits


def test_oversized_declared_request_rejected_before_parsing():
    app = FastAPI()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=64)

    @app.post("/echo")
    def echo(payload: dict):  # pragma: no cover - never reached for the big body
        return payload

    client = TestClient(app)
    response = client.post("/echo", json={"data": "x" * 200})

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"


def test_request_within_limit_passes():
    app = FastAPI()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=4096)

    @app.post("/echo")
    def echo(payload: dict):
        return payload

    response = TestClient(app).post("/echo", json={"ok": True})

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_upload_route_caps_reads_before_ingestion(client, monkeypatch):
    from app.routers import datasets as datasets_router

    tiny = get_settings().model_copy(update={"max_upload_size_mb": 0})
    monkeypatch.setattr(datasets_router, "get_settings", lambda: tiny)

    response = client.post(
        "/datasets/upload",
        files={"file": ("data.csv", b"a,b\n1,2\n", "text/csv")},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


# ------------------------------------------------------------ rate limiting


def test_rate_limiter_enforces_sliding_window_and_reports_retry():
    now = [100.0]
    limiter = SlidingWindowRateLimiter(limit=2, window_seconds=10, clock=lambda: now[0])

    assert limiter.check("ip-1") == (True, 0)
    assert limiter.check("ip-1") == (True, 0)
    allowed, retry_after = limiter.check("ip-1")
    assert allowed is False
    assert retry_after >= 1

    # A different client has its own bucket.
    assert limiter.check("ip-2")[0] is True

    now[0] += 11
    assert limiter.check("ip-1")[0] is True


def test_rate_limit_middleware_returns_429_and_skips_health():
    app = FastAPI()
    app.add_middleware(
        RateLimitMiddleware,
        limiter=SlidingWindowRateLimiter(limit=2, window_seconds=60),
    )

    @app.get("/thing")
    def thing():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    client = TestClient(app)
    assert client.get("/thing").status_code == 200
    assert client.get("/thing").status_code == 200
    blocked = client.get("/thing")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert blocked.headers["retry-after"]

    for _ in range(5):
        assert client.get("/health").status_code == 200


# ------------------------------------------------------- LLM context hygiene


def _profile(columns: list[ColumnProfile]) -> DatasetProfileData:
    return DatasetProfileData(
        dataset=DatasetProfileSummary(
            rows=10,
            columns=len(columns),
            numeric_columns=0,
            categorical_columns=len(columns),
            date_columns=0,
            boolean_columns=0,
            missing_value_count=0,
            duplicate_row_count=0,
        ),
        quality=DataQualityProfile(
            missing_values=0, duplicate_rows=0, duplicate_percentage=0.0
        ),
        column_profiles=columns,
        generated_at=datetime.now(timezone.utc),
    )


def _column(name: str, *, role="text", samples=None, top_values=None) -> ColumnProfile:
    return ColumnProfile(
        name=name,
        type="text",
        role=role,
        row_count=10,
        non_null_count=10,
        null_count=0,
        null_percentage=0,
        unique_count=10,
        unique_percentage=100,
        sample_values=samples or [],
        categorical_statistics=(
            CategoricalStatistics(top_values=top_values) if top_values else None
        ),
    )


def test_sample_pii_is_redacted_before_prompting():
    assert sanitize_sample_value("alice@example.com", 40) == "[redacted email]"
    assert sanitize_sample_value("4111 1111 1111 1111", 40) == "[redacted card number]"
    assert sanitize_sample_value("+1 (555) 123-4567", 40) == "[redacted phone]"
    assert sanitize_sample_value("123-45-6789", 40) == "[redacted ssn]"
    # Ordinary business values are untouched.
    assert sanitize_sample_value("North", 40) == "North"
    assert sanitize_sample_value(950, 40) == 950


def test_prompt_context_omits_sensitive_columns_and_redacts_values():
    profile = _profile(
        [
            _column(
                "region",
                samples=["North", "South"],
                top_values=[CategoricalTopValue(value="North", count=5, percentage=50.0)],
            ),
            _column("customer_email", samples=["alice@example.com"]),
            _column("customer_id", role="likely_identifier", samples=["C-0001"]),
            _column("notes", samples=["x" * 200]),
        ]
    )

    context = build_dataset_context(SimpleNamespace(name="sales", row_count=10), profile)

    assert "alice@example.com" not in context
    assert "C-0001" not in context
    assert "omitted: sensitive column" in context
    assert "North" in context
    assert "x" * 41 not in context  # truncated to 40 chars + ellipsis
    assert "…" in context


def test_prompt_context_redacts_email_in_an_ordinary_text_column():
    profile = _profile([_column("contact", samples=["bob@example.com"])])

    context = build_dataset_context(SimpleNamespace(name="crm", row_count=10), profile)

    assert "bob@example.com" not in context
    assert "[redacted email]" in context


# ---------------------------------------------------------------------- CORS


def test_cors_allows_only_configured_origins(client):
    allowed = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"

    blocked = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in blocked.headers


# ------------------------------------------------------------------- auth


@pytest.fixture()
def keyed_client(client, monkeypatch):
    patched = get_settings().model_copy(update={"souly_api_key": TEST_KEY})
    monkeypatch.setattr(security, "get_settings", lambda: patched)
    return client


def test_business_routes_reject_missing_key(keyed_client):
    paths = [
        ("GET", "/datasets"),
        ("GET", f"/analysis/{uuid.uuid4()}"),
        ("GET", "/analyses"),
        ("GET", f"/reports/{uuid.uuid4()}"),
        ("GET", f"/reports/{uuid.uuid4()}/exports"),
        ("GET", "/conversations"),
        ("GET", "/dashboards"),
        ("GET", "/data-models"),
    ]
    for method, path in paths:
        response = keyed_client.request(method, path)
        assert response.status_code == 401, (method, path, response.text)
        assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_invalid_key_is_rejected_without_echoing_it(keyed_client):
    supplied = "attacker-supplied-key-value"
    response = keyed_client.get("/datasets", headers={"X-API-Key": supplied})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    assert supplied not in response.text


# ------------------------------------------------------- error sanitization


def test_unhandled_errors_do_not_expose_internals(client, monkeypatch):
    from app.routers import datasets as datasets_router

    def _boom(self):
        raise RuntimeError("database password=hunter2 host=internal-db")

    monkeypatch.setattr(datasets_router.DatasetService, "list_datasets", _boom)
    response = client.get("/datasets")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
    text = response.text
    assert "hunter2" not in text
    assert "internal-db" not in text
    assert "Traceback" not in text
    assert "RuntimeError" not in text
    assert body["error"]["details"]["request_id"]
