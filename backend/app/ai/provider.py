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
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TypeVar

from openai import APIError as OpenAIAPIError
from openai import APIStatusError as OpenAIStatusError
from openai import APITimeoutError as OpenAITimeoutError
from openai import AsyncOpenAI
from openai import RateLimitError as OpenAIRateLimitError
from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.utils.errors import SoulyError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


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


class AIRateLimitError(AIProviderError):
    """The provider kept rate-limiting after bounded retries.

    Subclasses AIProviderError so every existing call site that already treats
    provider failures as a recoverable, user-facing outcome keeps working.
    """

    def __init__(self, message: str = "The AI provider is rate-limiting requests. Please retry shortly."):
        SoulyError.__init__(self, code="AI_RATE_LIMITED", message=message, status_code=429)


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
        schema_hint = json.dumps(response_model.model_json_schema())
        full_user_prompt = (
            f"{user_prompt}\n\n"
            "Respond with ONLY a single JSON object matching this JSON schema. "
            "No prose, no markdown code fences, no extra keys.\n"
            f"Schema:\n{schema_hint}"
        )

        retries = self._client_kwargs["max_retries"]
        try:
            async with self._client_factory(**self._client_kwargs) as client:
                completion = await client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": full_user_prompt},
                    ],
                    response_format={"type": "json_object"},
                    max_tokens=self._max_tokens,
                    temperature=0,
                )
        except OpenAITimeoutError as exc:
            logger.warning("AI provider timed out after %s retries", retries)
            raise AITimeoutError() from exc
        except OpenAIRateLimitError as exc:
            logger.warning("AI provider rate-limited the request after %s retries", retries)
            raise AIRateLimitError() from exc
        except OpenAIStatusError as exc:
            # Status code and exception type only: the SDK's message can echo
            # request details, so it is never logged or returned.
            logger.warning(
                "AI provider request failed: %s (status %s)", type(exc).__name__, exc.status_code
            )
            raise AIProviderError() from exc
        except OpenAIAPIError as exc:
            logger.warning("AI provider request failed: %s", type(exc).__name__)
            raise AIProviderError() from exc

        content = completion.choices[0].message.content if completion.choices else None
        if not content:
            raise AIResponseError("The AI provider returned an empty response.")

        try:
            return response_model.model_validate_json(content)
        except (ValidationError, ValueError) as exc:
            logger.warning("AI response failed schema validation: %s", type(exc).__name__)
            raise AIResponseError() from exc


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
