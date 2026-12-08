"""Phase 6 remediation (stage 1) regression tests.

Covers: trusted-proxy client identification, production docs gating, scheduler
env aliases, and fail-closed CORS/PUBLIC_BASE_URL validation.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import auth_rate_limit
from app.config import ConfigurationError, Settings, get_settings
from app.http_security import (
    RateLimitMiddleware,
    SlidingWindowRateLimiter,
    forwarded_client_ip,
    is_trusted_proxy,
    normalize_client_ip,
)
from app.main import docs_configuration


def _production_settings(**overrides) -> Settings:
    values = {
        "database_url": "postgresql+psycopg2://u:p@localhost:5432/souly_test",
        "environment": "production",
        "souly_api_key": "k" * 40,
        "auth_jwt_secret": "s" * 48,
        "auth_required": True,
        "cors_origins": "https://app.example.com",
        "public_base_url": "https://app.example.com",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _development_settings(**overrides) -> Settings:
    values = {
        "database_url": "postgresql+psycopg2://u:p@localhost:5432/souly_test",
        "environment": "development",
        "auth_jwt_secret": "s" * 48,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


# --------------------------------------------------------- client IP parsing


def test_normalize_client_ip_accepts_plain_and_port_forms():
    assert normalize_client_ip("203.0.113.9") == "203.0.113.9"
    assert normalize_client_ip(" 203.0.113.9 ") == "203.0.113.9"
    assert normalize_client_ip("[2001:db8::1]:443") == "2001:db8::1"
    assert normalize_client_ip("203.0.113.9:51234") == "203.0.113.9"


def test_normalize_client_ip_rejects_non_addresses():
    assert normalize_client_ip("") is None
    assert normalize_client_ip(None) is None
    assert normalize_client_ip("not-an-ip") is None
    assert normalize_client_ip("999.1.1.1") is None


def test_forwarded_client_ip_uses_rightmost_valid_hop():
    assert forwarded_client_ip("203.0.113.9") == "203.0.113.9"
    # A client-supplied prefix must never become the identity.
    assert forwarded_client_ip("1.1.1.1, 203.0.113.9") == "203.0.113.9"
    assert forwarded_client_ip("garbage, 203.0.113.9, nope") == "203.0.113.9"
    assert forwarded_client_ip("garbage") is None


def test_spoofed_forwarded_prefix_cannot_create_a_new_bucket():
    app = FastAPI()
    app.add_middleware(
        RateLimitMiddleware,
        limiter=SlidingWindowRateLimiter(limit=2, window_seconds=60),
        trust_proxy_headers=True,
    )

    @app.get("/thing")
    def thing():
        return {"ok": True}

    # The direct peer must be an allowed proxy for the header to count.
    client = TestClient(app, client=("127.0.0.1", 50000))
    # Same proxy-vouched address, different forged prefixes: one shared bucket.
    assert client.get("/thing", headers={"x-forwarded-for": "1.1.1.1, 203.0.113.9"}).status_code == 200
    assert client.get("/thing", headers={"x-forwarded-for": "2.2.2.2, 203.0.113.9"}).status_code == 200
    assert client.get("/thing", headers={"x-forwarded-for": "3.3.3.3, 203.0.113.9"}).status_code == 429
    # A genuinely different client gets its own bucket.
    assert client.get("/thing", headers={"x-forwarded-for": "3.3.3.3, 198.51.100.4"}).status_code == 200


def test_untrusted_proxy_header_is_ignored():
    app = FastAPI()
    app.add_middleware(
        RateLimitMiddleware,
        limiter=SlidingWindowRateLimiter(limit=1, window_seconds=60),
        trust_proxy_headers=False,
    )

    @app.get("/thing")
    def thing():
        return {"ok": True}

    client = TestClient(app)
    assert client.get("/thing", headers={"x-forwarded-for": "1.1.1.1"}).status_code == 200
    # A different claimed address does not buy a new bucket when not trusted.
    assert client.get("/thing", headers={"x-forwarded-for": "2.2.2.2"}).status_code == 429


def test_forwarded_headers_are_ignored_from_an_untrusted_peer():
    app = FastAPI()
    app.add_middleware(
        RateLimitMiddleware,
        limiter=SlidingWindowRateLimiter(limit=1, window_seconds=60),
        trust_proxy_headers=True,
    )

    @app.get("/thing")
    def thing():
        return {"ok": True}

    # Default TestClient peer ("testclient") is not an IP, hence not trusted.
    client = TestClient(app)
    assert client.get("/thing", headers={"x-forwarded-for": "1.1.1.1"}).status_code == 200
    assert client.get("/thing", headers={"x-forwarded-for": "2.2.2.2"}).status_code == 429


def test_trusted_proxy_detection():
    assert is_trusted_proxy("127.0.0.1") is True
    assert is_trusted_proxy("172.18.0.5") is True
    assert is_trusted_proxy("203.0.113.5") is False
    assert is_trusted_proxy("not-an-ip") is False
    assert is_trusted_proxy("203.0.113.5", "203.0.113.0/24") is True
    assert is_trusted_proxy("127.0.0.1", "203.0.113.0/24") is False


def test_client_ip_requires_trusted_peer():
    scope = {
        "type": "http",
        "headers": [(b"x-forwarded-for", b"1.1.1.1, 203.0.113.9")],
        "client": ("127.0.0.1", 50000),
    }
    assert RateLimitMiddleware._client_ip(scope, True) == "203.0.113.9"

    scope["client"] = ("203.0.113.5", 50000)
    # Untrusted peer: the header is ignored and the socket address is used.
    assert RateLimitMiddleware._client_ip(scope, True) == "203.0.113.5"
    # Explicit allow-list makes that peer trusted.
    assert RateLimitMiddleware._client_ip(scope, True, "203.0.113.5") == "203.0.113.9"


def test_auth_client_key_requires_trusted_peer(monkeypatch):
    patched = get_settings().model_copy(update={"trust_proxy_headers": True})
    monkeypatch.setattr(auth_rate_limit, "get_settings", lambda: patched)

    def make_request(peer: str) -> Request:
        return Request(
            {
                "type": "http",
                "method": "POST",
                "path": "/auth/login",
                "headers": [(b"x-forwarded-for", b"1.1.1.1, 203.0.113.9")],
                "client": (peer, 12345),
                "scheme": "http",
                "query_string": b"",
            }
        )

    assert auth_rate_limit.client_key(make_request("127.0.0.1")) == "203.0.113.9"
    assert auth_rate_limit.client_key(make_request("203.0.113.5")) == "203.0.113.5"


def test_auth_rate_limit_client_key_ignores_spoofed_prefix(monkeypatch):
    patched = get_settings().model_copy(update={"trust_proxy_headers": True})
    monkeypatch.setattr(auth_rate_limit, "get_settings", lambda: patched)

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/auth/login",
            "headers": [(b"x-forwarded-for", b"1.1.1.1, 203.0.113.9")],
            "client": ("10.0.0.5", 12345),
            "scheme": "http",
            "query_string": b"",
        }
    )

    assert auth_rate_limit.client_key(request) == "203.0.113.9"


# ----------------------------------------------------------- docs exposure


def test_docs_are_disabled_in_production_configuration():
    assert docs_configuration(_production_settings()) == {
        "docs_url": None,
        "redoc_url": None,
        "openapi_url": None,
    }


def test_docs_stay_available_outside_production():
    assert docs_configuration(_development_settings()) == {
        "docs_url": "/docs",
        "redoc_url": "/redoc",
        "openapi_url": "/openapi.json",
    }


def test_running_app_exposes_docs_in_test_environment(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


# -------------------------------------------------------------- scheduler


def test_scheduler_accepts_documented_names(monkeypatch):
    monkeypatch.setenv("SOULY_SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("SOULY_SCHEDULER_INTERVAL_SECONDS", "15")
    settings = _development_settings()
    assert settings.scheduler_enabled is True
    assert settings.scheduler_interval_seconds == 15


def test_scheduler_accepts_unprefixed_aliases(monkeypatch):
    monkeypatch.delenv("SOULY_SCHEDULER_ENABLED", raising=False)
    monkeypatch.delenv("SOULY_SCHEDULER_INTERVAL_SECONDS", raising=False)
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_INTERVAL_SECONDS", "30")
    settings = _development_settings()
    assert settings.scheduler_enabled is True
    assert settings.scheduler_interval_seconds == 30


def test_scheduler_is_off_by_default(monkeypatch):
    monkeypatch.delenv("SOULY_SCHEDULER_ENABLED", raising=False)
    monkeypatch.delenv("SCHEDULER_ENABLED", raising=False)
    assert _development_settings().scheduler_enabled is False


# ------------------------------------------------------ origins fail closed


def test_production_requires_public_base_url():
    with pytest.raises(ConfigurationError):
        _production_settings(public_base_url="")


def test_production_rejects_invalid_public_base_url():
    for value in (
        "app.example.com",
        "http://app.example.com",
        "https://app.example.com/reports",
        "https://app.example.com?next=1",
    ):
        with pytest.raises(ConfigurationError):
            _production_settings(public_base_url=value)


def test_production_requires_cors_origins():
    with pytest.raises(ConfigurationError):
        _production_settings(cors_origins="")


def test_production_rejects_non_origin_cors_values():
    for value in (
        "app.example.com",
        "http://app.example.com",
        "https://app.example.com/path",
        "https://app.example.com?next=1",
    ):
        with pytest.raises(ConfigurationError):
            _production_settings(cors_origins=value)


def test_production_accepts_https_origins_and_local_http():
    settings = _production_settings(
        cors_origins="https://app.example.com,https://www.app.example.com",
        public_base_url="https://app.example.com",
    )
    assert settings.cors_origins_list == [
        "https://app.example.com",
        "https://www.app.example.com",
    ]

    local = _production_settings(
        cors_origins="http://localhost:3000",
        public_base_url="http://localhost:3000",
    )
    assert local.public_base_url == "http://localhost:3000"


def test_invalid_trusted_proxy_entries_are_refused():
    for value in ("not-an-ip", "10.0.0.0/99", "127.0.0.1, nope"):
        with pytest.raises(ConfigurationError):
            _development_settings(trusted_proxy_ips=value)


def test_valid_trusted_proxy_entries_are_accepted():
    settings = _development_settings(trusted_proxy_ips="10.0.0.0/8, 203.0.113.5")
    assert settings.trusted_proxy_ips == "10.0.0.0/8, 203.0.113.5"


def test_development_keeps_local_origin_defaults():
    settings = _development_settings()
    assert settings.cors_origins_list == ["http://localhost:3000"]
    assert settings.public_base_url == "http://localhost:3000"
