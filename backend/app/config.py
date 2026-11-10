from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigurationError(RuntimeError):
    """Unsafe production configuration; the message never includes submitted values."""


class Settings(BaseSettings):
    """Central application configuration, sourced from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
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

    # API-key auth (Phase 17 hardening). Shared secret required on every
    # business endpoint via the X-API-Key header. When empty, the API is open
    # (local development / test default). Compare in constant time; never log it.
    souly_api_key: str = ""

    # Phase 4 identity. Supabase Auth access tokens are verified against the
    # provider JWKS; the backend never trusts a client-supplied user id.
    # AUTH_REQUIRED=false is a test/local-only escape hatch and is rejected in
    # production.
    auth_required: bool = True
    supabase_url: str = ""
    supabase_jwt_audience: str = "authenticated"
    supabase_jwt_issuer: str = ""
    supabase_jwks_url: str = ""
    # Legacy HS256 projects only; asymmetric projects use JWKS.
    supabase_jwt_secret: str = ""
    auth_jwks_cache_seconds: int = 300
    # Email of the user who receives existing pre-Phase-4 data. Migration 0016
    # uses this when creating the legacy owner row.
    bootstrap_owner_email: str = "legacy-owner@souly.local"

    # CORS. Production must list explicit browser origins; "*" is rejected.
    cors_origins: str = "http://localhost:3000"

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

    # Bounded retries for transient provider failures (429 / 5xx / timeouts /
    # transport errors). Non-retryable errors (400/401/403/404) fail immediately.
    ai_max_retries: int = 2
    ai_retry_base_delay_seconds: float = 0.5
    ai_retry_max_delay_seconds: float = 8.0

    # Uploads
    max_upload_size_mb: int = 50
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
    # Generated export cleanup policy (days). 0 disables retention-based
    # cleanup entirely. Cleanup is best-effort and never deletes a file whose
    # export row is referenced by an active share/download.
    export_retention_days: int = 0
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
    public_base_url: str = "http://localhost:3000"
    # In-process report scheduler (spec §27/§29). Off by default: no threads,
    # no external task system; enable with SOULY_SCHEDULER_ENABLED=true.
    scheduler_enabled: bool = False
    scheduler_interval_seconds: int = 60
    # Bounds for the report builder's analysis picker / export inputs.
    max_report_export_blocks: int = 400

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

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
        if not self.is_production:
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
        if not (self.supabase_url.strip() or self.supabase_jwks_url.strip()):
            raise ConfigurationError(
                "Production requires SUPABASE_URL or SUPABASE_JWKS_URL for token verification."
            )
        origins = self.cors_origins_list
        if not origins or any(origin == "*" for origin in origins):
            raise ConfigurationError(
                "Production requires an explicit CORS_ORIGINS list; "
                "wildcard or empty origins are not allowed."
            )
        if self.max_upload_size_mb < 1:
            raise ConfigurationError("MAX_UPLOAD_SIZE_MB must be at least 1 in production.")
        if self.max_request_bytes < self.max_upload_size_mb * 1024 * 1024:
            raise ConfigurationError("MAX_REQUEST_BYTES must be at least MAX_UPLOAD_SIZE_MB.")
        if self.rate_limit_requests < 1 or self.rate_limit_window_seconds < 1:
            raise ConfigurationError("Rate-limit settings must be positive in production.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
