"""Provider-agnostic AI abstraction.

Nothing outside this module should import an AI vendor SDK directly. The rest of
the application talks to `AIProvider` only, so swapping OpenAI for Groq (or a
future local model gateway) is a matter of environment variables, not code.

All failure modes are SoulyError subclasses so they flow straight through the
existing global exception handler (see app/main.py) into a clean, sanitized JSON
error response -- never a raw stack trace, and never the API key.
"""

import json
import logging
import re
from abc import ABC, abstractmethod
from urllib.parse import urlparse
from collections.abc import Callable
from functools import lru_cache
from typing import TypeVar

from openai import APIError as OpenAIAPIError
from openai import APIStatusError as OpenAIStatusError
from openai import APITimeoutError as OpenAITimeoutError
from openai import AsyncOpenAI
from openai import RateLimitError as OpenAIRateLimitError
from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.observability import tracing
from app.utils.errors import SoulyError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# JSON Schema keywords Groq's strict structured-output mode accepts. Anything
# outside this subset (free-form objects, `format`, `pattern`, ...) makes the
# schema ineligible for strict mode, so that call falls back to JSON object
# mode instead of risking a permanent 400.
_STRICT_SCHEMA_KEYWORDS = frozenset(
    {
        "$defs",
        "$ref",
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "anyOf",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "title",
        "description",
        "default",
    }
)


class _StrictSchemaUnsupported(Exception):
    """The Pydantic schema cannot be expressed as a strict JSON schema."""


_STRICT_UNION_TYPES = frozenset(
    {"string", "number", "integer", "boolean", "object", "array", "null"}
)


def _any_of_branches_are_disambiguated(branches) -> bool:
    """Whether Groq's strict validator can tell the union branches apart.

    Every branch must declare its own concrete ``type`` and no two branches may
    share one. A branch that is only ``$ref`` (Pydantic's shape for
    ``SomeEnum | None``) has no type at the branch level, so Groq rejects the
    whole schema as ambiguous -- that call must use JSON object mode instead.
    """
    if not isinstance(branches, list) or not branches:
        return False

    seen_types: set[str] = set()
    for branch in branches:
        if not isinstance(branch, dict):
            return False
        branch_type = branch.get("type")
        if not isinstance(branch_type, str) or branch_type not in _STRICT_UNION_TYPES:
            return False
        if any(key in branch for key in ("$ref", "anyOf", "allOf", "oneOf")):
            return False
        if branch_type in seen_types:
            return False
        seen_types.add(branch_type)
    return True


class AIConfigurationError(SoulyError):
    def __init__(self, message: str = "The AI provider is not configured (AI_API_KEY/AI_BASE_URL/AI_MODEL)."):
        super().__init__(code="AI_NOT_CONFIGURED", message=message, status_code=503)


class AITimeoutError(SoulyError):
    def __init__(self, message: str = "The AI provider timed out."):
        super().__init__(code="AI_TIMEOUT", message=message, status_code=504)


class AIProviderError(SoulyError):
    def __init__(self, message: str = "The AI provider returned an error."):
        super().__init__(code="AI_PROVIDER_ERROR", message=message, status_code=502)


class AIResponseError(SoulyError):
    def __init__(self, message: str = "The AI provider returned a response that didn't match the expected structure."):
        super().__init__(code="AI_INVALID_RESPONSE", message=message, status_code=502)


class AIResponseTruncatedError(AIResponseError):
    """The provider stopped mid-response (finish_reason="length").

    A subclass of AIResponseError so every existing caller that already treats
    a malformed response as a recoverable, user-facing outcome keeps working --
    while logs and stored error codes still say precisely what happened.
    """

    def __init__(self, message: str = "The AI provider's response was cut off before it finished."):
        SoulyError.__init__(self, code="AI_RESPONSE_TRUNCATED", message=message, status_code=502)


class AIRateLimitError(AIProviderError):
    """The provider kept rate-limiting after bounded retries.

    Subclasses AIProviderError so every existing call site that already treats
    provider failures as a recoverable, user-facing outcome keeps working.
    """

    def __init__(self, message: str = "The AI provider is rate-limiting requests. Please retry shortly."):
        SoulyError.__init__(self, code="AI_RATE_LIMITED", message=message, status_code=429)


def _normalize_strict_schema(node):
    """Rewrites a Pydantic JSON schema into Groq's strict-mode shape.

    Strict mode requires every object to set ``additionalProperties: false``
    and list *all* of its properties as ``required`` (optionality is expressed
    as ``anyOf`` with ``null``, which Pydantic already emits for ``X | None``).
    Unsupported keywords raise instead of being silently dropped, so the caller
    can fall back to JSON object mode without weakening validation.
    """
    if isinstance(node, list):
        return [_normalize_strict_schema(item) for item in node]
    if not isinstance(node, dict):
        return node

    out: dict = {}
    for key, value in node.items():
        if key == "const":
            # Semantically identical, and `enum` is in the supported subset.
            out["enum"] = [value]
            continue
        if key not in _STRICT_SCHEMA_KEYWORDS:
            raise _StrictSchemaUnsupported(key)
        if key in {"properties", "$defs"}:
            out[key] = {name: _normalize_strict_schema(sub) for name, sub in (value or {}).items()}
        elif key == "items":
            out[key] = _normalize_strict_schema(value)
        elif key == "anyOf":
            branches = _normalize_strict_schema(value)
            if not _any_of_branches_are_disambiguated(branches):
                raise _StrictSchemaUnsupported("ambiguous anyOf branches")
            out[key] = branches
        else:
            out[key] = value

    if out.get("type") == "object" or "properties" in out:
        properties = out.get("properties")
        if not isinstance(properties, dict):
            # e.g. dict[str, X]: strict mode has no way to express free-form keys.
            raise _StrictSchemaUnsupported("free-form object")
        out["required"] = list(properties)
        out["additionalProperties"] = False

    return out


@lru_cache(maxsize=64)
def _response_format_for(response_model: type[BaseModel]) -> tuple[dict, bool, dict]:
    """Returns (response_format, strict, schema_used_in_prompt).

    The prompt always mirrors the schema actually sent to the provider. When a
    model cannot be expressed in strict mode, this falls back to JSON object
    mode with the original Pydantic schema -- never a weakened one.
    """
    schema = response_model.model_json_schema()
    try:
        strict_schema = _normalize_strict_schema(schema)
    except _StrictSchemaUnsupported as exc:
        logger.debug(
            "Strict JSON schema unsupported for %s (%s); using JSON object mode",
            response_model.__name__,
            exc,
        )
        return {"type": "json_object"}, False, schema

    name = re.sub(r"[^A-Za-z0-9_-]", "_", response_model.__name__)[:64] or "souly_output"
    return (
        {
            "type": "json_schema",
            "json_schema": {"name": name, "strict": True, "schema": strict_schema},
        },
        True,
        strict_schema,
    )


def _error_body(exc: OpenAIStatusError) -> dict | None:
    """The provider's structured error object, if it sent one."""
    response = getattr(exc, "response", None)
    if response is None:
        return None
    try:
        payload = response.json()
    except Exception:
        return None
    error = payload.get("error") if isinstance(payload, dict) else None
    return error if isinstance(error, dict) else None


def _sanitize_provider_message(message: object) -> str | None:
    """Single-line, bounded provider text. Never includes request input."""
    if not isinstance(message, str):
        return None
    text = re.sub(r"\s+", " ", message).strip()
    return text[:200] or None


def _provider_error_details(exc: OpenAIStatusError) -> dict:
    """Machine-readable, secret-free diagnostic fields for one failed call.

    Status/code/type/param identify *why* the provider rejected a request
    without recording prompts, headers, keys or generated content.
    """
    details: dict = {
        "exception": type(exc).__name__,
        "status_code": getattr(exc, "status_code", None),
    }
    body = _error_body(exc)
    if body is not None:
        for key in ("type", "code", "param"):
            value = body.get(key)
            if isinstance(value, str) and value:
                details[key] = value
        message = _sanitize_provider_message(body.get("message"))
        if message:
            details["message"] = message
    response = getattr(exc, "response", None)
    request_id = response.headers.get("x-request-id") if response is not None else None
    if request_id:
        details["request_id"] = request_id
    return details


def _classify_status_error(exc: OpenAIStatusError, *, strict_requested: bool) -> SoulyError:
    """Maps an HTTP error to the precise Souly outcome.

    Groq validates JSON-mode output server-side and answers a token-capped
    generation with HTTP 400 ``json_validate_failed`` (there is no
    ``finish_reason`` for the client to read). Under strict constrained
    decoding the provider guarantees syntactically valid JSON for a completed
    generation, so an output-validation failure on a strict request means the
    generation was cut off. That is the only 400 classified as truncation:
    schema rejections carry ``param=response_format``/``schema_kind`` and stay
    provider errors, and any other 400 remains AI_PROVIDER_ERROR.
    """
    if getattr(exc, "status_code", None) == 400:
        error = _error_body(exc)
        if error is not None:
            code = error.get("code")
            is_output_validation = (
                code == "json_validate_failed"
                and "failed_generation" in error
                and error.get("param") != "response_format"
            )
            if is_output_validation:
                return AIResponseTruncatedError() if strict_requested else AIResponseError()
    return AIProviderError()


class AIProvider(ABC):
    """What the rest of the app is allowed to know about "the AI": ask it a
    question, get back a value shaped like a given Pydantic model. Nothing else."""

    @abstractmethod
    async def generate_structured_output(
        self, *, system_prompt: str, user_prompt: str, response_model: type[T]
    ) -> T:
        """Runs one generation call and returns a `response_model` instance.

        Raises AITimeoutError / AIProviderError / AIResponseError on failure.
        Never raises the vendor SDK's own exception types.
        """
        raise NotImplementedError


class OpenAICompatibleProvider(AIProvider):
    """Talks to any OpenAI-compatible Chat Completions API (OpenAI, Groq, a local
    gateway, ...) purely via AI_BASE_URL/AI_MODEL -- no vendor-specific branching.

    Retries: delegated to the official SDK, bounded by AI_MAX_RETRIES. The SDK
    retries 408/409/429/5xx and connection errors with exponential backoff
    (0.5s base, 8s cap -- the same defaults as AI_RETRY_*) and honours the
    provider's Retry-After header, which Groq sends on rate limits. Only the
    final outcome is mapped to a SoulyError:
      429 -> AI_RATE_LIMITED (429), timeout -> AI_TIMEOUT (504),
      anything else -> AI_PROVIDER_ERROR (502).

    Client lifecycle: one client per call, opened and closed with `async with`,
    so no connection pool outlives the event loop that created it (the provider
    itself is constructed per request by get_ai_provider()).
    """

    def __init__(
        self,
        *,
        settings=None,
        client_factory: Callable[..., AsyncOpenAI] | None = None,
    ) -> None:
        settings = settings or get_settings()
        if not settings.ai_api_key or not settings.ai_base_url or not settings.ai_model:
            raise AIConfigurationError()

        self._model = settings.ai_model
        self._max_tokens = settings.ai_max_tokens
        # Host only (no path/query/credentials) for safe diagnostics.
        self._endpoint_host = urlparse(settings.ai_base_url).hostname or ""
        self._client_kwargs = {
            "api_key": settings.ai_api_key,
            "base_url": settings.ai_base_url,
            "timeout": settings.ai_timeout_seconds,
            "max_retries": max(0, int(getattr(settings, "ai_max_retries", 2))),
        }
        self._client_factory = client_factory or AsyncOpenAI

    async def generate_structured_output(
        self, *, system_prompt: str, user_prompt: str, response_model: type[T]
    ) -> T:
        response_format, strict_requested, prompt_schema = _response_format_for(response_model)
        schema_hint = json.dumps(prompt_schema)
        full_user_prompt = (
            f"{user_prompt}\n\n"
            "Respond with ONLY a single JSON object matching this JSON schema. "
            "No prose, no markdown code fences, no extra keys.\n"
            f"Schema:\n{schema_hint}"
        )

        retries = self._client_kwargs["max_retries"]
        operation = tracing.operation_name(response_model)
        # One generation observation per real provider call. Usage comes only
        # from the provider's own payload; content is optional and minimized.
        with tracing.observation(
            name=operation,
            as_type="generation",
            model=self._model,
            input=tracing.capture_text(f"{system_prompt}\n\n{full_user_prompt}"),
            metadata={
                "provider": "openai_compatible",
                "operation": operation,
                "response_schema": response_model.__name__,
                "response_format": "json_schema" if strict_requested else "json_object",
            },
            model_parameters={"temperature": 0, "max_tokens": self._max_tokens},
        ) as generation:
            try:
                async with self._client_factory(**self._client_kwargs) as client:
                    completion = await client.chat.completions.create(
                        model=self._model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": full_user_prompt},
                        ],
                        response_format=response_format,
                        max_tokens=self._max_tokens,
                        temperature=0,
                    )
            except OpenAITimeoutError as exc:
                error = AITimeoutError()
                tracing.mark_error(generation, error)
                logger.warning("AI provider timed out after %s retries", retries)
                raise error from exc
            except OpenAIRateLimitError as exc:
                error = AIRateLimitError()
                tracing.mark_error(generation, error)
                logger.warning("AI provider rate-limited the request after %s retries", retries)
                raise error from exc
            except OpenAIStatusError as exc:
                # Record the provider's own machine-readable rejection details
                # (status/type/code/param) before raising Souly's generic error,
                # so AI_PROVIDER_ERROR is diagnosable. Prompts, headers and keys
                # are never logged; the message is single-lined and truncated.
                details = _provider_error_details(exc)
                logger.warning(
                    "AI provider request failed: model=%s endpoint=%s operation=%s details=%s",
                    self._model,
                    self._endpoint_host,
                    operation,
                    details,
                )
                tracing.update(generation, metadata={"provider_error": details})
                error = _classify_status_error(exc, strict_requested=strict_requested)
                tracing.mark_error(generation, error)
                raise error from exc
            except OpenAIAPIError as exc:
                logger.warning("AI provider request failed: %s", type(exc).__name__)
                error = AIProviderError()
                tracing.mark_error(generation, error)
                raise error from exc

            choice = completion.choices[0] if completion.choices else None
            content = choice.message.content if choice else None
            finish_reason = getattr(choice, "finish_reason", None) if choice else None

            # finish_reason is the provider's own statement about whether the reply is
            # complete. A response cut off at max_tokens is NOT a parse error to be
            # retried blindly: repeating the same oversized request burns the retry
            # budget and still truncates, so it is reported as its own outcome. The
            # SDK's bounded transport retries (429/5xx/timeouts) are unchanged.
            if finish_reason == "length":
                logger.warning("AI response was truncated (finish_reason=length)")
                error = AIResponseTruncatedError()
                tracing.mark_error(generation, error)
                raise error
            if finish_reason in {"content_filter", "safety"}:
                logger.warning("AI response was blocked by the provider (finish_reason=%s)", finish_reason)
                error = AIResponseError("The AI provider blocked this response.")
                tracing.mark_error(generation, error)
                raise error
            if not content:
                error = AIResponseError("The AI provider returned an empty response.")
                tracing.mark_error(generation, error)
                raise error
            if not isinstance(content, str):
                # Some gateways return a content-part list; that is not the JSON
                # contract this provider promised, so treat it as malformed rather
                # than guessing at a string representation.
                logger.warning("AI response content was not text: %s", type(content).__name__)
                error = AIResponseError()
                tracing.mark_error(generation, error)
                raise error

            try:
                parsed = response_model.model_validate_json(content)
            except (ValidationError, ValueError) as exc:
                # Covers invalid JSON, a JSON value of the wrong shape, and JSON that
                # is structurally incomplete (cut off by the gateway): all are
                # AIResponseError, never a raw vendor/parse exception.
                logger.warning("AI response failed schema validation: %s", type(exc).__name__)
                error = AIResponseError()
                tracing.mark_error(generation, error)
                raise error from exc

            usage = getattr(completion, "usage", None)
            tracing.update(
                generation,
                output=tracing.capture_text(content),
                usage_details=tracing.usage_details(
                    input_tokens=getattr(usage, "prompt_tokens", None),
                    output_tokens=getattr(usage, "completion_tokens", None),
                    total_tokens=getattr(usage, "total_tokens", None),
                ),
            )
            return parsed


def _build_ai_provider(settings) -> AIProvider:
    """Selects the configured provider. Kept as a small, testable factory so the
    choice is explicit and never falls back silently to a different vendor."""
    name = (settings.ai_provider or "openai_compatible").strip().lower().replace("-", "_")

    if name == "auto":
        name = "gemini" if getattr(settings, "gemini_api_key", "").strip() else "openai_compatible"

    if name == "gemini":
        from app.ai.gemini import GeminiProvider

        return GeminiProvider(settings=settings)

    if name in {"openai_compatible", "openai"}:
        return OpenAICompatibleProvider()

    raise AIConfigurationError(
        f"Unsupported AI_PROVIDER '{name}'. Use 'openai_compatible', 'gemini', or 'auto'."
    )


def get_ai_provider() -> AIProvider:
    """FastAPI dependency. Constructed fresh per call (not cached at import/startup
    time) so a missing AI credential surfaces as a clean 503 on the endpoints that
    need it, without preventing the rest of the app from starting or serving
    requests that don't touch AI at all."""
    return _build_ai_provider(get_settings())


def get_optional_ai_provider() -> AIProvider | None:
    """FastAPI dependency for the endpoints that DEGRADE without AI (the
    report executive summary falls back to deterministic verified evidence;
    spec §14). An unconfigured provider resolves to None instead of raising at
    dependency time, so the handler can choose the fallback. Tests override
    this (or get_ai_provider) exactly like any other dependency."""
    try:
        return get_ai_provider()
    except AIConfigurationError:
        return None
