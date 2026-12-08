"""OpenAICompatibleProvider (Groq / OpenAI / gateways) -- Phase 7A.2 hardening.

MOCKED tests: the real `openai` SDK runs (including its own retry loop), but
HTTP is served by an in-memory httpx.MockTransport -- no network, no key.
The live counterpart is tests/test_live_ai_smoke.py (SOULY_LIVE_AI=1).
"""

import json
import logging
from types import SimpleNamespace

import httpx
import pytest
from openai import AsyncOpenAI
from pydantic import BaseModel

from app.ai.provider import (
    AIProviderError,
    AIRateLimitError,
    AIResponseError,
    AIResponseTruncatedError,
    AITimeoutError,
    OpenAICompatibleProvider,
)
from app.utils.errors import SoulyError

SECRET = "gsk_test_secret_value_never_logged_000000"


class Answer(BaseModel):
    value: int
    note: str | None = None


def _settings(**overrides):
    base = dict(
        ai_api_key=SECRET,
        ai_base_url="https://llm.invalid/v1",
        ai_model="test-model",
        ai_timeout_seconds=5,
        ai_max_tokens=100,
        ai_max_retries=2,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _completion(content: str, finish_reason: str = "stop") -> dict:
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content},
            }
        ],
    }


class Harness:
    """Scripted HTTP responses + a record of every request and client built."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.requests: list[httpx.Request] = []
        self.http_clients: list[httpx.AsyncClient] = []
        self.client_kwargs: list[dict] = []

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]
        if isinstance(item, Exception):
            raise item
        status, body = item
        # retry-after-ms keeps the SDK's real backoff path but makes it instant.
        headers = {"retry-after-ms": "1"} if status in (408, 429, 500, 502, 503) else {}
        return httpx.Response(status, json=body, headers=headers)

    def factory(self, **kwargs):
        self.client_kwargs.append(kwargs)
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(self._handle))
        self.http_clients.append(http_client)
        return AsyncOpenAI(**kwargs, http_client=http_client)

    def provider(self, **overrides) -> OpenAICompatibleProvider:
        return OpenAICompatibleProvider(settings=_settings(**overrides), client_factory=self.factory)


async def _ask(provider):
    return await provider.generate_structured_output(
        system_prompt="sys", user_prompt="user", response_model=Answer
    )


_ERR = {"error": {"message": "x", "type": "x"}}


@pytest.mark.asyncio
async def test_success_validates_schema_and_closes_client():
    h = Harness([(200, _completion(json.dumps({"value": 7})))])
    result = await _ask(h.provider())
    assert result == Answer(value=7)
    assert len(h.requests) == 1
    assert h.http_clients[0].is_closed, "client must be closed after the call"
    sent = json.loads(h.requests[0].content)
    response_format = sent["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"] is True
    schema = response_format["json_schema"]["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"value", "note"}
    assert sent["temperature"] == 0


@pytest.mark.asyncio
async def test_ai_max_retries_is_passed_to_sdk():
    h = Harness([(200, _completion('{"value": 1}'))])
    await _ask(h.provider(ai_max_retries=4))
    assert h.client_kwargs[0]["max_retries"] == 4
    assert h.client_kwargs[0]["timeout"] == 5


@pytest.mark.asyncio
async def test_persistent_429_maps_to_rate_limited_after_bounded_retries():
    h = Harness([(429, _ERR)])
    with pytest.raises(AIRateLimitError) as info:
        await _ask(h.provider(ai_max_retries=2))
    assert info.value.code == "AI_RATE_LIMITED"
    assert info.value.status_code == 429
    assert len(h.requests) == 3  # 1 attempt + 2 retries, never more
    assert h.http_clients[0].is_closed


@pytest.mark.asyncio
async def test_rate_limit_is_still_a_provider_error_for_existing_call_sites():
    h = Harness([(429, _ERR)])
    with pytest.raises(AIProviderError):
        await _ask(h.provider(ai_max_retries=0))


@pytest.mark.asyncio
async def test_transient_429_recovers_on_retry():
    h = Harness([(429, _ERR), (200, _completion('{"value": 3}'))])
    assert await _ask(h.provider()) == Answer(value=3)
    assert len(h.requests) == 2


@pytest.mark.asyncio
async def test_server_error_retries_then_provider_error():
    h = Harness([(503, _ERR)])
    with pytest.raises(AIProviderError) as info:
        await _ask(h.provider(ai_max_retries=1))
    assert not isinstance(info.value, AIRateLimitError)
    assert info.value.code == "AI_PROVIDER_ERROR"
    assert len(h.requests) == 2


@pytest.mark.asyncio
async def test_zero_retries_means_single_attempt():
    h = Harness([(503, _ERR)])
    with pytest.raises(AIProviderError):
        await _ask(h.provider(ai_max_retries=0))
    assert len(h.requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 401, 403, 404])
async def test_client_errors_are_not_retried(status):
    h = Harness([(status, _ERR)])
    with pytest.raises(AIProviderError) as info:
        await _ask(h.provider(ai_max_retries=3))
    assert info.value.code == "AI_PROVIDER_ERROR"
    assert len(h.requests) == 1


@pytest.mark.asyncio
async def test_timeout_retries_then_maps_to_ai_timeout():
    h = Harness([httpx.ReadTimeout("slow")])
    with pytest.raises(AITimeoutError) as info:
        await _ask(h.provider(ai_max_retries=1))
    assert info.value.code == "AI_TIMEOUT"
    assert len(h.requests) == 2
    assert h.http_clients[0].is_closed


@pytest.mark.asyncio
async def test_connection_error_maps_to_provider_error():
    h = Harness([httpx.ConnectError("down")])
    with pytest.raises(AIProviderError):
        await _ask(h.provider(ai_max_retries=0))


@pytest.mark.asyncio
async def test_malformed_json_is_invalid_response():
    h = Harness([(200, _completion("not json"))])
    with pytest.raises(AIResponseError):
        await _ask(h.provider())


@pytest.mark.asyncio
async def test_secret_never_in_errors_or_logs(caplog):
    caplog.set_level(logging.DEBUG)
    for responses in ([(401, _ERR)], [(429, _ERR)], [httpx.ReadTimeout("t")]):
        h = Harness(responses)
        with pytest.raises(SoulyError) as info:
            await _ask(h.provider(ai_max_retries=0))
        assert SECRET not in str(info.value)
        assert SECRET not in info.value.message
    assert SECRET not in caplog.text


@pytest.mark.asyncio
async def test_length_finish_reason_is_truncated_and_not_retried():
    """A reply cut off at max_tokens is reported as such; repeating the same
    oversized request would burn the retry budget and truncate again."""
    h = Harness([(200, _completion('{"value": 1}', finish_reason="length"))])
    with pytest.raises(AIResponseTruncatedError) as info:
        await _ask(h.provider(ai_max_retries=2))
    assert info.value.code == "AI_RESPONSE_TRUNCATED"
    assert isinstance(info.value, AIResponseError)
    assert len(h.requests) == 1
    assert h.http_clients[0].is_closed


@pytest.mark.asyncio
async def test_blocked_response_is_an_invalid_response():
    h = Harness([(200, _completion("", finish_reason="content_filter"))])
    with pytest.raises(AIResponseError) as info:
        await _ask(h.provider())
    assert info.value.code == "AI_INVALID_RESPONSE"
    assert len(h.requests) == 1


@pytest.mark.asyncio
async def test_non_text_content_is_rejected_rather_than_stringified():
    payload = _completion("")
    payload["choices"][0]["message"]["content"] = [{"type": "text", "text": "{}"}]
    h = Harness([(200, payload)])
    with pytest.raises(AIResponseError) as info:
        await _ask(h.provider())
    assert info.value.code == "AI_INVALID_RESPONSE"


@pytest.mark.asyncio
async def test_empty_response_is_an_invalid_response():
    h = Harness([(200, _completion(""))])
    with pytest.raises(AIResponseError) as info:
        await _ask(h.provider())
    assert info.value.code == "AI_INVALID_RESPONSE"


def test_default_constructor_reads_settings(monkeypatch):
    import app.ai.provider as provider_module

    monkeypatch.setattr(provider_module, "get_settings", lambda: _settings(ai_max_retries=5))
    provider = OpenAICompatibleProvider()
    assert provider._client_kwargs["max_retries"] == 5


def test_missing_configuration_is_rejected():
    from app.ai.provider import AIConfigurationError

    with pytest.raises(AIConfigurationError):
        OpenAICompatibleProvider(settings=_settings(ai_model=""))


# ------------------------------------- strict JSON Schema + Groq 400 precision


class FreeForm(BaseModel):
    """A dict field cannot be expressed in strict mode (no fixed keys)."""

    data: dict[str, int]
    note: str | None = None


def _groq_json_validate_failed(**extra) -> dict:
    return {
        "error": {
            "message": (
                "Failed to validate JSON. Please adjust your prompt. "
                "See 'failed_generation' for more details."
            ),
            "type": "invalid_request_error",
            "code": "json_validate_failed",
            "failed_generation": "",
            **extra,
        }
    }


def test_nested_schema_is_strictly_complete():
    from app.insights.schemas import AIInsightResponse
    from app.ai.provider import _response_format_for

    response_format, strict, schema = _response_format_for(AIInsightResponse)
    assert strict is True
    assert response_format["json_schema"]["strict"] is True
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["additionalProperties"] is False
    for definition in schema["$defs"].values():
        if "properties" in definition:
            assert definition["additionalProperties"] is False
            assert set(definition["required"]) == set(definition["properties"])


def test_free_form_schema_falls_back_to_json_object():
    from app.ai.provider import _response_format_for

    response_format, strict, schema = _response_format_for(FreeForm)
    assert response_format == {"type": "json_object"}
    assert strict is False
    # The fallback schema is the untouched Pydantic one, not a weakened variant.
    assert schema == FreeForm.model_json_schema()


def test_planner_optional_enum_schema_falls_back_to_json_object():
    """Regression: Pydantic emits `TimeGranularity | None` as anyOf[$ref, null].
    Groq rejects that strict schema because the $ref branch has no branch-level
    type, so the planner must use the JSON-object fallback instead."""
    from app.ai.provider import _response_format_for
    from app.analysis.schemas import AIAnalysisPlanSuggestion

    response_format, strict, schema = _response_format_for(AIAnalysisPlanSuggestion)
    assert response_format == {"type": "json_object"}
    assert strict is False
    assert schema == AIAnalysisPlanSuggestion.model_json_schema()
    time_granularity = schema["properties"]["time_granularity"]
    assert time_granularity["anyOf"][0] == {"$ref": "#/$defs/TimeGranularity"}


def test_ambiguous_object_union_falls_back_to_json_object():
    from app.ai.provider import _response_format_for

    class Cat(BaseModel):
        meows: bool

    class Dog(BaseModel):
        barks: bool

    class Pet(BaseModel):
        animal: Cat | Dog

    response_format, strict, _ = _response_format_for(Pet)
    assert response_format == {"type": "json_object"}
    assert strict is False


@pytest.mark.asyncio
async def test_planner_fallback_sends_json_object_and_still_validates_response():
    from app.ai.provider import _response_format_for
    from app.analysis.schemas import AIAnalysisPlanSuggestion

    h = Harness([
        (
            200,
            _completion(
                json.dumps(
                    {
                        "analysis_type": "trend",
                        "confidence": 0.9,
                        "metric_columns": ["revenue"],
                        "time_column": "order_date",
                        "time_granularity": "month",
                    }
                )
            ),
        )
    ])
    result = await h.provider().generate_structured_output(
        system_prompt="plan",
        user_prompt="question",
        response_model=AIAnalysisPlanSuggestion,
    )
    sent = json.loads(h.requests[0].content)
    assert sent["response_format"] == {"type": "json_object"}
    assert result.time_granularity.value == "month"
    assert len(h.requests) == 1
    # The prompt still carries the full schema, so JSON-object mode is guided.
    prompt = sent["messages"][1]["content"]
    assert "time_granularity" in prompt and "TimeGranularity" in prompt


@pytest.mark.asyncio
async def test_planner_fallback_rejects_invalid_enum_response():
    """JSON-object mode changes only the transport constraint: the original
    Pydantic model still validates the planner's returned values."""
    from app.analysis.schemas import AIAnalysisPlanSuggestion

    h = Harness([
        (
            200,
            _completion(
                json.dumps(
                    {
                        "analysis_type": "trend",
                        "confidence": 0.9,
                        "metric_columns": ["revenue"],
                        "time_column": "order_date",
                        "time_granularity": "fortnight",
                    }
                )
            ),
        )
    ])
    with pytest.raises(AIResponseError) as info:
        await h.provider().generate_structured_output(
            system_prompt="plan",
            user_prompt="question",
            response_model=AIAnalysisPlanSuggestion,
        )
    assert info.value.code == "AI_INVALID_RESPONSE"
    sent = json.loads(h.requests[0].content)
    assert sent["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_groq_output_validation_failure_is_truncation_for_strict_requests():
    """Strict constrained decoding cannot emit invalid JSON for a completed
    generation, so a json_validate_failed output is a cut-off generation."""
    h = Harness([(400, _groq_json_validate_failed())])
    with pytest.raises(AIResponseTruncatedError) as info:
        await _ask(h.provider(ai_max_retries=3))
    assert info.value.code == "AI_RESPONSE_TRUNCATED"
    assert isinstance(info.value, AIResponseError)
    assert len(h.requests) == 1  # permanent 400: never retried


@pytest.mark.asyncio
async def test_groq_output_validation_failure_without_strict_is_invalid_response():
    h = Harness([(400, _groq_json_validate_failed())])
    provider = h.provider(ai_max_retries=3)
    with pytest.raises(AIResponseError) as info:
        await provider.generate_structured_output(
            system_prompt="sys", user_prompt="user", response_model=FreeForm
        )
    assert info.value.code == "AI_INVALID_RESPONSE"
    assert not isinstance(info.value, AIResponseTruncatedError)
    assert len(h.requests) == 1
    assert json.loads(h.requests[0].content)["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_schema_rejection_is_provider_error_not_truncation():
    body = {
        "error": {
            "message": "invalid JSON schema for response_format: `additionalProperties:false` must be set",
            "type": "invalid_request_error",
            "param": "response_format",
            "schema_kind": "additional_properties",
        }
    }
    h = Harness([(400, body)])
    with pytest.raises(AIProviderError) as info:
        await _ask(h.provider())
    assert info.value.code == "AI_PROVIDER_ERROR"
    assert not isinstance(info.value, AIResponseError)
    assert len(h.requests) == 1


@pytest.mark.asyncio
async def test_provider_error_records_safe_diagnostics(caplog):
    body = {
        "error": {
            "message": "invalid json schema for response_format\n  additional detail",
            "type": "invalid_request_error",
            "code": "invalid_json_schema",
            "param": "response_format",
        }
    }
    h = Harness([(400, body)])
    with caplog.at_level(logging.WARNING, logger="app.ai.provider"):
        with pytest.raises(AIProviderError):
            await _ask(h.provider())

    text = " ".join(record.getMessage() for record in caplog.records)
    assert "status_code" in text and "400" in text
    assert "invalid_json_schema" in text and "response_format" in text
    assert "invalid_request_error" in text
    assert "test-model" in text  # model is safe; prompt/key are not
    assert "sys" not in text and "test-key" not in text
    assert "\n" not in text


@pytest.mark.asyncio
async def test_json_validate_failed_without_failed_generation_is_not_truncation():
    body = {
        "error": {
            "message": "Failed to validate JSON.",
            "type": "invalid_request_error",
            "code": "json_validate_failed",
        }
    }
    h = Harness([(400, body)])
    with pytest.raises(AIProviderError) as info:
        await _ask(h.provider())
    assert not isinstance(info.value, AIResponseError)
    assert info.value.code == "AI_PROVIDER_ERROR"
