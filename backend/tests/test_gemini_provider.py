"""Unit tests for the Gemini adapter and provider selection.

All provider I/O is mocked: these tests never call Google and never use real
customer data. The fake client mirrors the shape of
`client.aio.models.generate_content` used by the official SDK.
"""

import logging
from types import SimpleNamespace

import httpx2
import pytest
from google.genai import errors
from pydantic import ValidationError

from app.ai.gemini import GeminiProvider
from app.ai.provider import (
    AIConfigurationError,
    AIProviderError,
    AIRateLimitError,
    AIResponseError,
    AITimeoutError,
    _build_ai_provider,
)
from app.schemas.analysis import SQLGenerationResult

TEST_KEY = "test-gemini-key-not-real"


# --------------------------------------------------------------------- doubles


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeClient:
    def __init__(self, outcomes):
        self.models = FakeModels(outcomes)
        self.aio = SimpleNamespace(models=self.models)


class Sleeper:
    def __init__(self):
        self.delays = []

    async def __call__(self, seconds):
        self.delays.append(seconds)


def make_settings(**overrides):
    values = {
        "gemini_api_key": TEST_KEY,
        "gemini_model": "gemini-test-model",
        "ai_timeout_seconds": 12,
        "ai_max_tokens": 1234,
        "ai_max_retries": 2,
        "ai_retry_base_delay_seconds": 0.01,
        "ai_retry_max_delay_seconds": 0.02,
        "ai_provider": "gemini",
        "ai_api_key": "",
        "ai_base_url": "",
        "ai_model": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def valid_payload():
    return {
        "supported": True,
        "analysis_type": "kpi",
        "confidence": 0.91,
        "sql": "SELECT SUM(revenue) AS revenue FROM souly_dataset_test",
        "clarification_needed": False,
        "clarification_question": None,
    }


def make_provider(outcomes, **overrides):
    client = FakeClient(outcomes)
    sleeper = Sleeper()
    provider = GeminiProvider(
        settings=make_settings(**overrides),
        client=client,
        sleep=sleeper,
    )
    return provider, client, sleeper


# --------------------------------------------------------------------- success


@pytest.mark.asyncio
async def test_success_returns_validated_model_and_uses_json_schema():
    import json

    provider, client, sleeper = make_provider([FakeResponse(json.dumps(valid_payload()))])

    result = await provider.generate_structured_output(
        system_prompt="system rules",
        user_prompt="What is revenue?",
        response_model=SQLGenerationResult,
    )

    assert isinstance(result, SQLGenerationResult)
    assert result.sql.startswith("SELECT")
    assert sleeper.delays == []
    assert len(client.models.calls) == 1

    call = client.models.calls[0]
    assert call["model"] == "gemini-test-model"
    assert "What is revenue?" in call["contents"]
    assert "ONLY a single JSON object" in call["contents"]

    config = call["config"]
    assert config.system_instruction == "system rules"
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == SQLGenerationResult.model_json_schema()
    assert config.temperature == 0
    assert config.max_output_tokens == 1234


@pytest.mark.asyncio
async def test_optional_blank_fields_are_accepted():
    import json

    payload = valid_payload()
    payload["sql"] = None
    payload["clarification_needed"] = True
    payload["clarification_question"] = "Which period?"
    provider, _, _ = make_provider([FakeResponse(json.dumps(payload))])

    result = await provider.generate_structured_output(
        system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
    )
    assert result.sql is None
    assert result.clarification_needed is True


# -------------------------------------------------------------------- malformed


@pytest.mark.asyncio
async def test_malformed_json_raises_invalid_response():
    provider, _, _ = make_provider([FakeResponse("this is not json")])

    with pytest.raises(AIResponseError) as excinfo:
        await provider.generate_structured_output(
            system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
        )
    assert excinfo.value.code == "AI_INVALID_RESPONSE"


@pytest.mark.asyncio
async def test_schema_violation_raises_invalid_response():
    import json

    payload = valid_payload()
    payload["confidence"] = 7  # outside 0..1
    provider, _, _ = make_provider([FakeResponse(json.dumps(payload))])

    with pytest.raises(AIResponseError) as excinfo:
        await provider.generate_structured_output(
            system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
        )
    assert excinfo.value.code == "AI_INVALID_RESPONSE"


@pytest.mark.asyncio
async def test_empty_response_raises_invalid_response():
    provider, _, _ = make_provider([FakeResponse("")])

    with pytest.raises(AIResponseError) as excinfo:
        await provider.generate_structured_output(
            system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
        )
    assert excinfo.value.code == "AI_INVALID_RESPONSE"


# ------------------------------------------------------------------ config/key


def test_missing_key_is_configuration_error():
    with pytest.raises(AIConfigurationError) as excinfo:
        GeminiProvider(settings=make_settings(gemini_api_key=""))
    assert excinfo.value.code == "AI_NOT_CONFIGURED"


def test_missing_model_is_configuration_error():
    with pytest.raises(AIConfigurationError):
        GeminiProvider(settings=make_settings(gemini_model=""))


def test_factory_requires_key_for_gemini():
    with pytest.raises(AIConfigurationError) as excinfo:
        _build_ai_provider(make_settings(gemini_api_key=""))
    assert excinfo.value.code == "AI_NOT_CONFIGURED"


def test_optional_dependency_returns_none_without_gemini_key(monkeypatch):
    import app.ai.provider as provider_module

    monkeypatch.setattr(provider_module, "get_settings", lambda: make_settings(gemini_api_key=""))
    assert provider_module.get_optional_ai_provider() is None


def test_factory_rejects_unknown_provider():
    with pytest.raises(AIConfigurationError) as excinfo:
        _build_ai_provider(make_settings(ai_provider="mystery-vendor"))
    assert "Unsupported AI_PROVIDER" in excinfo.value.message


def test_factory_selects_gemini(monkeypatch):
    import app.ai.gemini as gemini_module

    sentinel = object()
    captured = {}

    def fake_provider(*, settings):
        captured["settings"] = settings
        return sentinel

    monkeypatch.setattr(gemini_module, "GeminiProvider", fake_provider)
    settings = make_settings()
    assert _build_ai_provider(settings) is sentinel
    assert captured["settings"] is settings


def test_factory_auto_prefers_gemini(monkeypatch):
    import app.ai.gemini as gemini_module

    sentinel = object()
    monkeypatch.setattr(gemini_module, "GeminiProvider", lambda *, settings: sentinel)
    assert _build_ai_provider(make_settings(ai_provider="auto")) is sentinel


def test_factory_auto_without_gemini_key_uses_openai(monkeypatch):
    import app.ai.provider as provider_module

    sentinel = object()
    monkeypatch.setattr(provider_module, "OpenAICompatibleProvider", lambda: sentinel)
    assert _build_ai_provider(make_settings(ai_provider="auto", gemini_api_key="")) is sentinel


def test_factory_default_is_openai_compatible(monkeypatch):
    import app.ai.provider as provider_module

    sentinel = object()
    monkeypatch.setattr(provider_module, "OpenAICompatibleProvider", lambda: sentinel)
    assert _build_ai_provider(make_settings(ai_provider="")) is sentinel


# ----------------------------------------------------------------- timeouts


@pytest.mark.asyncio
async def test_timeout_retries_then_raises_timeout():
    provider, client, sleeper = make_provider(
        [httpx2.ReadTimeout("t1"), httpx2.ReadTimeout("t2"), httpx2.ReadTimeout("t3")]
    )

    with pytest.raises(AITimeoutError) as excinfo:
        await provider.generate_structured_output(
            system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
        )

    assert excinfo.value.code == "AI_TIMEOUT"
    assert len(client.models.calls) == 3
    assert len(sleeper.delays) == 2
    assert sleeper.delays[0] < sleeper.delays[1]


@pytest.mark.asyncio
async def test_timeout_recovers_on_retry():
    import json

    provider, client, sleeper = make_provider(
        [httpx2.ReadTimeout("once"), FakeResponse(json.dumps(valid_payload()))]
    )

    result = await provider.generate_structured_output(
        system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
    )
    assert result.supported is True
    assert len(client.models.calls) == 2
    assert len(sleeper.delays) == 1


# ---------------------------------------------------------------- rate limits


@pytest.mark.asyncio
async def test_rate_limit_retries_then_raises_dedicated_error():
    provider, client, sleeper = make_provider(
        [errors.ClientError(429, {"error": {"message": "quota"}}, None) for _ in range(3)]
    )

    with pytest.raises(AIRateLimitError) as excinfo:
        await provider.generate_structured_output(
            system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
        )

    assert excinfo.value.code == "AI_RATE_LIMITED"
    assert excinfo.value.status_code == 429
    assert isinstance(excinfo.value, AIProviderError)
    assert len(client.models.calls) == 3
    assert len(sleeper.delays) == 2


# -------------------------------------------------------------- provider error


@pytest.mark.asyncio
async def test_server_error_retries_then_raises_provider_error():
    provider, client, _ = make_provider(
        [errors.ServerError(503, {"error": {"message": "unavailable"}}, None) for _ in range(3)]
    )

    with pytest.raises(AIProviderError) as excinfo:
        await provider.generate_structured_output(
            system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
        )
    assert excinfo.value.code == "AI_PROVIDER_ERROR"
    assert len(client.models.calls) == 3


@pytest.mark.asyncio
async def test_bad_request_is_not_retried():
    provider, client, sleeper = make_provider(
        [errors.ClientError(400, {"error": {"message": "bad schema"}}, None)]
    )

    with pytest.raises(AIProviderError) as excinfo:
        await provider.generate_structured_output(
            system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
        )
    assert excinfo.value.code == "AI_PROVIDER_ERROR"
    assert len(client.models.calls) == 1
    assert sleeper.delays == []


@pytest.mark.asyncio
async def test_api_key_never_appears_in_errors_or_logs(caplog):
    provider, _, _ = make_provider(
        [errors.ClientError(401, {"error": {"message": TEST_KEY}}, None)]
    )

    with caplog.at_level(logging.WARNING):
        with pytest.raises(AIProviderError) as excinfo:
            await provider.generate_structured_output(
                system_prompt="s", user_prompt="q", response_model=SQLGenerationResult
            )

    assert TEST_KEY not in str(excinfo.value)
    assert TEST_KEY not in caplog.text
    assert TEST_KEY not in repr(excinfo.value)


# -------------------------------------------------------------------- schema


def test_sql_generation_schema_rejects_unknown_enum():
    with pytest.raises(ValidationError):
        SQLGenerationResult.model_validate(
            {"supported": True, "analysis_type": "not_real", "confidence": 0.5}
        )
