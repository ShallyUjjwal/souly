"""Google Gemini implementation of `AIProvider`.

Only the backend talks to Gemini. The API key is passed to the official
`google-genai` client here and is never logged, returned, or placed in a prompt.
The model can only produce a structured proposal; it has no database handle and
no way to execute SQL. Generated SQL still goes through SQLValidationService and
the read-only executor exactly as with any other provider.

Failure handling is deliberately narrow:
- 429 is retried with bounded exponential backoff + jitter, then surfaced as
  AI_RATE_LIMITED (429).
- Timeouts, transport failures, 408 and 5xx are retried, then surfaced as
  AI_TIMEOUT (504) or AI_PROVIDER_ERROR (502).
- 400/401/403/404 and any other non-retryable client error fail immediately.
- A 200 response that is not the requested JSON object becomes
  AI_INVALID_RESPONSE (502); it is never partially accepted.
"""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx2
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.ai.provider import (
    AIConfigurationError,
    AIProvider,
    AIProviderError,
    AIRateLimitError,
    AIResponseError,
    AITimeoutError,
)
from app.config import get_settings
from app.observability import tracing

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Transient statuses worth retrying. 408 is mapped to a timeout below; 429 to
# the rate-limit error. Everything else in this set becomes a provider error.
_RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})

_JSON_ONLY_INSTRUCTION = (
    "Respond with ONLY a single JSON object matching the required response schema. "
    "No prose, no markdown code fences, no extra keys."
)


class GeminiProvider(AIProvider):
    """Uses the official Google Gen AI SDK, async path, JSON-schema-constrained."""

    def __init__(
        self,
        *,
        settings=None,
        client: object | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        settings = settings or get_settings()
        api_key = (getattr(settings, "gemini_api_key", "") or "").strip()
        model = (getattr(settings, "gemini_model", "") or "").strip()
        if not api_key or not model:
            raise AIConfigurationError(
                "The Gemini provider is not configured (GEMINI_API_KEY/GEMINI_MODEL)."
            )

        self._model = model
        self._max_tokens = max(1, int(getattr(settings, "ai_max_tokens", 4000)))
        self._max_retries = max(0, int(getattr(settings, "ai_max_retries", 2)))
        self._base_delay = max(0.0, float(getattr(settings, "ai_retry_base_delay_seconds", 0.5)))
        self._max_delay = max(
            self._base_delay, float(getattr(settings, "ai_retry_max_delay_seconds", 8.0))
        )
        self._sleep = sleep or asyncio.sleep

        timeout_seconds = max(1, int(getattr(settings, "ai_timeout_seconds", 60)))
        self._client = client or genai.Client(
            api_key=api_key,
            # google-genai expects milliseconds.
            http_options=types.HttpOptions(timeout=timeout_seconds * 1000),
        )

    async def generate_structured_output(
        self, *, system_prompt: str, user_prompt: str, response_model: type[T]
    ) -> T:
        operation = tracing.operation_name(response_model)
        full_user_prompt = f"{user_prompt}\n\n{_JSON_ONLY_INSTRUCTION}"
        with tracing.observation(
            name=operation,
            as_type="generation",
            model=self._model,
            input=tracing.capture_text(f"{system_prompt}\n\n{full_user_prompt}"),
            metadata={
                "provider": "gemini",
                "operation": operation,
                "response_schema": response_model.__name__,
            },
            model_parameters={"temperature": 0, "max_output_tokens": self._max_tokens},
        ) as generation:
            try:
                response = await self._generate_with_retries(
                    system_prompt=system_prompt,
                    user_prompt=full_user_prompt,
                    response_model=response_model,
                )
                parsed = self._parse(response, response_model)
            except Exception as exc:
                tracing.mark_error(generation, exc)
                raise

            usage = getattr(response, "usage_metadata", None)
            try:
                output = response.text
            except (AttributeError, ValueError):
                output = None
            tracing.update(
                generation,
                output=tracing.capture_text(output),
                usage_details=tracing.usage_details(
                    input_tokens=getattr(usage, "prompt_token_count", None),
                    output_tokens=getattr(usage, "candidates_token_count", None),
                    total_tokens=getattr(usage, "total_token_count", None),
                ),
            )
            return parsed

    # ---------------------------------------------------------------- request

    async def _generate_with_retries(
        self, *, system_prompt: str, user_prompt: str, response_model: type[T]
    ):
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_json_schema=response_model.model_json_schema(),
            temperature=0,
            max_output_tokens=self._max_tokens,
        )
        attempts = self._max_retries + 1

        for attempt in range(attempts):
            is_last = attempt == attempts - 1
            try:
                return await self._client.aio.models.generate_content(
                    model=self._model,
                    contents=user_prompt,
                    config=config,
                )
            except errors.ClientError as exc:
                status = getattr(exc, "code", None)
                if status == 429:
                    if is_last:
                        logger.warning("Gemini request was rate-limited after %s attempts", attempts)
                        raise AIRateLimitError() from exc
                    await self._backoff(attempt)
                    continue
                if status in _RETRYABLE_STATUS:
                    if is_last:
                        logger.warning(
                            "Gemini request failed with status %s after %s attempts",
                            status,
                            attempts,
                        )
                        if status == 408:
                            raise AITimeoutError() from exc
                        raise AIProviderError() from exc
                    await self._backoff(attempt)
                    continue
                # Non-retryable: bad key, bad request, forbidden, unknown model.
                logger.warning("Gemini request rejected with status %s", status)
                raise AIProviderError() from exc
            except errors.ServerError as exc:
                if is_last:
                    logger.warning(
                        "Gemini request failed with status %s after %s attempts",
                        getattr(exc, "code", None),
                        attempts,
                    )
                    raise AIProviderError() from exc
                await self._backoff(attempt)
                continue
            except (TimeoutError, asyncio.TimeoutError, httpx2.TimeoutException) as exc:
                if is_last:
                    logger.warning("Gemini request timed out after %s attempts", attempts)
                    raise AITimeoutError() from exc
                await self._backoff(attempt)
                continue
            except httpx2.TransportError as exc:
                if is_last:
                    logger.warning("Gemini transport failed after %s attempts", attempts)
                    raise AIProviderError() from exc
                await self._backoff(attempt)
                continue
            except errors.APIError as exc:
                logger.warning("Gemini request failed with status %s", getattr(exc, "code", None))
                raise AIProviderError() from exc

        # Unreachable: the loop either returns or raises on its last attempt.
        raise AIProviderError()

    async def _backoff(self, attempt: int) -> None:
        delay = min(self._max_delay, self._base_delay * (2**attempt))
        if self._base_delay > 0:
            delay += random.uniform(0, self._base_delay * 0.25)
        await self._sleep(delay)

    # ----------------------------------------------------------------- parsing

    @staticmethod
    def _parse(response: object, response_model: type[T]) -> T:
        try:
            text = response.text
        except (AttributeError, ValueError) as exc:
            logger.warning("Gemini returned a response with no usable text")
            raise AIResponseError("The AI provider returned an empty response.") from exc

        if not text or not str(text).strip():
            logger.warning("Gemini returned an empty response")
            raise AIResponseError("The AI provider returned an empty response.")

        try:
            return response_model.model_validate_json(text)
        except (ValidationError, ValueError) as exc:
            # Deliberately do not log or return the model's raw output.
            logger.warning("Gemini response failed schema validation: %s", type(exc).__name__)
            raise AIResponseError() from exc
