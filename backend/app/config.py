import ipaddress
import secrets
from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigurationError(RuntimeError):
    """Unsafe production configuration; the message never includes submitted values."""


_LOCAL_ORIGIN_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _http_origin_host(value: str) -> str | None:
    """Return the hostname when *value* is a bare http(s) origin.

    Used for CORS origins and PUBLIC_BASE_URL: an origin has a scheme, a host,
    no credentials, no path/query/fragment, and must use HTTPS unless it is a
    loopback host (the documented local production-like stack).
    """
    candidate = value.strip()
    if not candidate:
        return None
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    if parts.username or parts.password:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    host = (parts.hostname or "").lower()
    if not host:
        return None
    if parts.scheme == "http" and host not in _LOCAL_ORIGIN_HOSTS:
        return None
    return host


class Settings(BaseSettings):
    """Central application configuration, sourced from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Accept both the environment alias and the Python field name when the
        # Settings object is constructed directly (tests, tooling).
        populate_by_name=True,
        # Never echo submitted settings (API keys, DB URLs) in a startup
        # ValidationError traceback.
        hide_input_in_errors=True,
    )

    # Application
    app_name: str = "souly-ai"
    environment: str = "development"
    log_level: str = "INFO"

    # Database
    database_url: str
    # Bounded connection handling: a request fails fast instead of hanging
    # when PostgreSQL is unreachable or the pool is exhausted.
    db_connect_timeout_seconds: int = 10
    db_pool_timeout_seconds: int = 15

    # API-key auth (Phase 17 hardening). Shared secret required on every
    # business endpoint via the X-API-Key header. When empty, the API is open
    # (local development / test default). Compare in constant time; never log it.
    souly_api_key: str = ""

    # Application-owned identity. Access tokens are issued and verified only by
    # Souly; a client-supplied user id is never trusted. AUTH_REQUIRED=false is
    # a test/local-only escape hatch and is rejected in production.
    auth_required: bool = True
    # HS256 with a 256-bit-or-larger secret. Production refuses a missing or
    # short secret; development generates an ephemeral secret so a fresh clone
    # can start without any external identity provider.
    auth_jwt_secret: str = ""
    auth_jwt_algorithm: str = "HS256"
    auth_jwt_issuer: str = "souly"
    auth_jwt_audience: str = "souly-api"
    auth_access_token_minutes: int = 15
    auth_refresh_token_days: int = 30
    auth_password_reset_minutes: int = 30
    # Email verification. Verification links are sent whenever an email
    # provider is configured. Setting AUTH_REQUIRE_EMAIL_VERIFICATION=true also
    # blocks password login until the address is verified; it requires
    # EMAIL_PROVIDER (otherwise no one could ever verify).
    auth_require_email_verification: bool = False
    auth_email_verification_hours: int = 48
    # Sensitive auth endpoints (login, register, refresh, password reset,
    # verification) are always rate limited, in every environment. Per-client
    # buckets use X-Forwarded-For only when TRUST_PROXY_HEADERS=true (the
    # Next.js BFF forwards the browser address). Failed logins are also
    # throttled per email address. In-process, per worker.
    auth_rate_limit_enabled: bool = True
    auth_rate_limit_requests: int = 20
    auth_rate_limit_window_seconds: int = 60
    auth_login_max_failures: int = 10
    auth_login_failure_window_seconds: int = 900
    # Email of the user who receives existing pre-Phase-4 data. Migration 0016
    # uses this when creating the legacy owner row.
    bootstrap_owner_email: str = "legacy-owner@souly.local"

    # Guest access (Phase 1D). OFF by default and never implied by
    # AUTH_REQUIRED=false: guest mode is a distinct principal with its own
    # ownership column, not a disabled authorization layer.
    guest_access_enabled: bool = False
    # Lifetime: 60-minute sliding idle deadline, 12-hour fixed absolute one.
    guest_idle_minutes: int = 60
    guest_absolute_hours: int = 12
    # Fence timeouts. lock_timeout bounds every advisory-lock and relation-lock
    # wait; statement_timeout bounds ordinary statements in the fenced
    # transaction (COPY FROM STDIN is best-effort - documented in app.guest.fence).
    guest_fence_lock_timeout_ms: int = 5_000
    guest_read_statement_timeout_ms: int = 30_000
    guest_ddl_statement_timeout_ms: int = 120_000
    # Secure cookie flag. Empty = automatic (secure in production only).
    guest_cookie_secure: bool | None = None
    # Expired-session purge loop (only runs when guest_access_enabled).
    guest_purge_interval_seconds: int = 300

    # CORS. Production must list explicit browser origins; "*" is rejected and
    # startup fails when the value is missing. Development falls back to the
    # local Next.js origin so a fresh clone still works without configuration.
    cors_origins: str = ""

    # Transport / abuse limits. The body cap is enforced before FastAPI parses
    # a request; the upload cap is also applied while reading the file.
    max_request_bytes: int = 60 * 1024 * 1024
    # In-process sliding-window limiter. Enabled automatically in production;
    # set RATE_LIMIT_ENABLED explicitly to override in other environments.
    # For multi-process deployments use a shared limiter (e.g. Redis) instead.
    rate_limit_enabled: bool | None = None
    rate_limit_requests: int = 120
    rate_limit_window_seconds: int = 60
    # Only enable when the app is behind a trusted reverse proxy that sets
    # X-Forwarded-For; otherwise clients could spoof their rate-limit key.
    trust_proxy_headers: bool = False
    # Forwarded headers are honored only when the immediate peer is in one of
    # these networks. Empty means loopback + RFC1918 private ranges, which is
    # exactly the Next.js BFF / Compose network. Comma-separated IPs or CIDRs.
    trusted_proxy_ips: str = ""
    # Startup migrations take a PostgreSQL advisory lock first so two
    # containers can never apply DDL concurrently; the second waits at most
    # this long before failing loudly. See app/migrate.py.
    migration_lock_timeout_seconds: int = 300
    # Single-process invariant. Rate limits, the report scheduler, guest purge
    # and the BFF's refresh/guest-bootstrap coordination are in-process state,
    # so a second worker or replica silently breaks them (see
    # docs/deployment/DEPLOYMENT.md). Production refuses to start when a process manager
    # declares more than one worker. The Docker entrypoint passes --workers 1.
    web_concurrency: int = Field(
        default=1,
        validation_alias=AliasChoices("WEB_CONCURRENCY", "UVICORN_WORKERS"),
    )

    # AI provider selection. "openai_compatible" keeps the original behaviour;
    # "gemini" uses the official Google Gen AI SDK; "auto" picks Gemini when a
    # Gemini key is present and falls back to OpenAI-compatible otherwise.
    ai_provider: str = "openai_compatible"

    # AI provider (provider-agnostic, OpenAI-compatible)
    ai_api_key: str = ""
    ai_base_url: str = ""
    ai_model: str = ""
    ai_timeout_seconds: int = 60
    ai_max_tokens: int = 4000

    # Google Gemini (server-side only). GEMINI_API_KEY must never reach the
    # browser; the backend never returns it in a response or logs it.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Langfuse Cloud observability (optional). Empty keys disable tracing
    # completely: no client, no background threads, and every AI request
    # behaves exactly as before. Content capture is minimized (truncated and
    # PII-masked) and can be switched off entirely.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_capture_content: bool = True
    langfuse_max_content_chars: int = 4000

    # Bounded retries for transient provider failures (429 / 5xx / timeouts /
    # transport errors). Non-retryable errors (400/401/403/404) fail immediately.
    ai_max_retries: int = 2
    ai_retry_base_delay_seconds: float = 0.5
    ai_retry_max_delay_seconds: float = 8.0

    # Uploads. Uploads are read into memory once (a 50 MB file becomes hundreds
    # of MB once parsed), so only a few are processed at a time. A process-wide
    # gate returns 429 UPLOAD_BUSY instead of queueing unbounded memory.
    max_upload_size_mb: int = 50
    max_concurrent_uploads: int = 2
    upload_dir: str = "storage/uploads"
    max_sample_values: int = 5
    dataset_table_prefix: str = "souly_dataset_"

    # LLM context hygiene: values are truncated, and email/phone/card/SSN-like
    # samples plus clearly sensitive columns are redacted before any provider
    # call. Set LLM_REDACT_SENSITIVE_VALUES=false only for a private, trusted
    # model that is contractually allowed to receive raw values.
    llm_redact_sensitive_values: bool = True
    llm_sample_max_chars: int = 40

    # Query limits (enforced by the SQL validator and, now, the executor)
    max_query_rows: int = 10000
    max_query_execution_seconds: int = 30
    max_result_bytes: int = 5_000_000

    # Visualization recommendation thresholds
    max_chart_categories: int = 20
    max_pie_categories: int = 8
    max_series: int = 8

    # Insight generation
    insight_min_confidence: float = 0.5
    insight_max_context_rows: int = 10

    # Conversation context (Step 13) -- bounded so a long thread can never blow
    # up the prompt: only the most recent N messages are included, and the whole
    # conversation context block is capped by a character budget.
    max_conversation_messages: int = 20
    max_conversation_context_chars: int = 30_000

    # Agentic investigations (Step 14) -- the agent orchestrates multi-step
    # analysis but is ALWAYS bounded: max analysis steps per investigation, and
    # max retries (through the full validation pipeline) per failed step.
    max_agent_steps: int = 5
    max_agent_retries: int = 1

    # AI Analyst investigations (Phase 25). The analyst is a BOUNDED
    # orchestration layer over the existing verified pipeline: hard caps on
    # plan size, adaptive follow-ups, and wall-clock runtime. It never gains
    # privileges beyond those of a normal analysis request.
    max_investigation_steps: int = 12
    max_adaptive_steps: int = 5
    max_parallel_steps: int = 2
    max_investigation_runtime_seconds: int = 600

    # Dashboard boards (Phase 19) -- logical grid bounds and per-board size
    # limits. Grid units, not pixels; the DB also carries CHECK-constraint
    # backstops for the same bounds.
    max_dashboard_items: int = 24
    min_dashboard_item_width: int = 2
    max_dashboard_item_width: int = 12
    min_dashboard_item_height: int = 1
    max_dashboard_item_height: int = 12

    # Data models / multi-table (Phase 20). Detection is BOUNDED: value overlap
    # probes read at most this many distinct values per column, never a full
    # table. Model size limits keep join planning and detection fast.
    max_data_model_tables: int = 25
    detection_probe_values: int = 50
    max_relationship_suggestions: int = 25

    # AI modeling (Phase 23) -- configurable confidence bands (spec §7).
    # Backend validation_score >= high -> "High confidence";
    # >= medium -> "Medium"; below -> "Needs review". Thresholds only affect
    # LABELS and review UX: nothing is ever auto-accepted at any score.
    ai_confidence_high: float = 0.90
    ai_confidence_medium: float = 0.75

    # Report distribution (Phase 22) -- everything here is OPTIONAL: the app
    # starts, serves, exports, and shares with none of it configured.
    # File storage for generated exports (FileStorage abstraction; local dir
    # in development, object storage via env in production).
    export_storage_dir: str = "storage/exports"
    # Generated export retention (days). 0 disables cleanup entirely (the
    # default: nothing is ever deleted). When enabled, an in-process loop runs
    # purge_expired_exports; it never deletes an export referenced by a
    # delivery or the newest export of a report (see app/reports/retention.py).
    export_retention_days: int = 0
    export_cleanup_interval_seconds: int = 21_600
    # Email delivery: "" (disabled), "logging" (dev: log instead of send), or
    # "smtp" (standard-library SMTP -- no vendor SDK required).
    email_provider: str = ""
    email_from: str = "souly@localhost"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    # Public base URL used to build share links and email "View Report" links.
    # Required in production (an absolute http(s) origin, HTTPS unless local).
    # Development falls back to the local Next.js origin.
    public_base_url: str = ""
    # In-process report scheduler (spec §27/§29). Off by default: no threads,
    # no external task system; enable with SOULY_SCHEDULER_ENABLED=true.
    # Both the documented SOULY_* names and the unprefixed names are accepted;
    # the unprefixed forms predate the documented examples and stay working.
    scheduler_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "SOULY_SCHEDULER_ENABLED", "SCHEDULER_ENABLED"
        ),
    )
    scheduler_interval_seconds: int = Field(
        default=60,
        validation_alias=AliasChoices(
            "SOULY_SCHEDULER_INTERVAL_SECONDS", "SCHEDULER_INTERVAL_SECONDS"
        ),
    )
    # Bounds for the report builder's analysis picker / export inputs.
    max_report_export_blocks: int = 400

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        if origins:
            return origins
        # Development convenience only; production validation rejects the
        # empty value before this fallback can matter.
        return [] if self.is_production else ["http://localhost:3000"]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def rate_limiting_enabled(self) -> bool:
        if self.rate_limit_enabled is not None:
            return self.rate_limit_enabled
        return self.is_production

    def model_post_init(self, __context: object) -> None:
        """Fail closed: production must never silently run open or misconfigured.

        These checks run at startup (Settings construction). Messages never
        include the secret value itself.
        """
        if not self.auth_jwt_secret.strip():
            if self.is_production:
                raise ConfigurationError(
                    "Production requires AUTH_JWT_SECRET with at least 32 characters."
                )
            # Ephemeral development fallback: never a hardcoded key. Tokens do
            # not survive a restart unless AUTH_JWT_SECRET is configured.
            object.__setattr__(self, "auth_jwt_secret", secrets.token_urlsafe(48))
        if self.is_production and len(self.auth_jwt_secret.strip()) < 32:
            raise ConfigurationError(
                "Production requires AUTH_JWT_SECRET with at least 32 characters."
            )
        if self.auth_jwt_algorithm != "HS256":
            raise ConfigurationError("AUTH_JWT_ALGORITHM must be HS256.")
        if not self.auth_jwt_issuer.strip() or not self.auth_jwt_audience.strip():
            raise ConfigurationError("AUTH_JWT_ISSUER and AUTH_JWT_AUDIENCE must be set.")
        if self.auth_access_token_minutes < 1 or self.auth_refresh_token_days < 1:
            raise ConfigurationError("Auth token lifetimes must be positive.")
        if self.auth_email_verification_hours < 1 or self.auth_password_reset_minutes < 1:
            raise ConfigurationError("Auth link lifetimes must be positive.")
        if self.web_concurrency < 1:
            raise ConfigurationError("WEB_CONCURRENCY must be at least 1.")
        if self.db_connect_timeout_seconds < 1 or self.db_pool_timeout_seconds < 1:
            raise ConfigurationError("Database timeout settings must be positive.")
        if self.max_concurrent_uploads < 1:
            raise ConfigurationError("MAX_CONCURRENT_UPLOADS must be at least 1.")
        if self.export_retention_days < 0:
            raise ConfigurationError("EXPORT_RETENTION_DAYS must be 0 (disabled) or positive.")
        if self.export_cleanup_interval_seconds < 60:
            raise ConfigurationError("EXPORT_CLEANUP_INTERVAL_SECONDS must be at least 60.")
        if self.migration_lock_timeout_seconds < 1:
            raise ConfigurationError("MIGRATION_LOCK_TIMEOUT_SECONDS must be positive.")
        if self.is_production and self.web_concurrency > 1:
            raise ConfigurationError(
                "Souly must run as a single application process (workers=1): rate "
                "limits, the report scheduler, guest purge and BFF refresh "
                "coordination are in-process. See docs/deployment/DEPLOYMENT.md."
            )
        if self.auth_require_email_verification and not self.email_provider.strip():
            raise ConfigurationError(
                "AUTH_REQUIRE_EMAIL_VERIFICATION=true requires EMAIL_PROVIDER; "
                "otherwise no account could ever be verified."
            )
        if (
            self.auth_rate_limit_requests < 1
            or self.auth_rate_limit_window_seconds < 1
            or self.auth_login_max_failures < 1
            or self.auth_login_failure_window_seconds < 1
        ):
            raise ConfigurationError("Auth rate-limit settings must be positive.")
        for entry in self.trusted_proxy_ips.split(","):
            candidate = entry.strip()
            if not candidate:
                continue
            try:
                ipaddress.ip_network(candidate, strict=False)
            except ValueError:
                raise ConfigurationError(
                    "TRUSTED_PROXY_IPS must be a comma-separated list of IP "
                    "addresses or CIDR ranges."
                ) from None
        if not self.is_production:
            if not self.public_base_url.strip():
                object.__setattr__(self, "public_base_url", "http://localhost:3000")
            return
        if len(self.souly_api_key.strip()) < 32:
            raise ConfigurationError(
                "Production requires SOULY_API_KEY with at least 32 characters; "
                "refusing to start with an open or weak API."
            )
        if not self.auth_required:
            raise ConfigurationError(
                "Production requires AUTH_REQUIRED=true; anonymous access is not allowed."
            )
        origins = self.cors_origins_list
        if not origins or any(origin == "*" for origin in origins):
            raise ConfigurationError(
                "Production requires an explicit CORS_ORIGINS list; "
                "wildcard or empty origins are not allowed."
            )
        if any(_http_origin_host(origin) is None for origin in origins):
            raise ConfigurationError(
                "CORS_ORIGINS must list absolute http(s) origins without paths, "
                "and HTTPS outside localhost."
            )
        if not self.public_base_url.strip():
            raise ConfigurationError(
                "Production requires PUBLIC_BASE_URL (the exact browser origin)."
            )
        if _http_origin_host(self.public_base_url) is None:
            raise ConfigurationError(
                "PUBLIC_BASE_URL must be an absolute http(s) origin without a "
                "path, and HTTPS outside localhost."
            )
        if self.max_upload_size_mb < 1:
            raise ConfigurationError("MAX_UPLOAD_SIZE_MB must be at least 1 in production.")
        if self.max_request_bytes < self.max_upload_size_mb * 1024 * 1024:
            raise ConfigurationError("MAX_REQUEST_BYTES must be at least MAX_UPLOAD_SIZE_MB.")
        if self.rate_limit_requests < 1 or self.rate_limit_window_seconds < 1:
            raise ConfigurationError("Rate-limit settings must be positive in production.")
        if not self.auth_rate_limit_enabled:
            raise ConfigurationError(
                "Production requires AUTH_RATE_LIMIT_ENABLED=true for sign-in endpoints."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
