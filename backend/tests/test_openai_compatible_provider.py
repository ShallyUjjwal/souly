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


def _completion(content: str) -> dict:
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}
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
    assert sent["response_format"] == {"type": "json_object"}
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


def test_default_constructor_reads_settings(monkeypatch):
    import app.ai.provider as provider_module

    monkeypatch.setattr(provider_module, "get_settings", lambda: _settings(ai_max_retries=5))
    provider = OpenAICompatibleProvider()
    assert provider._client_kwargs["max_retries"] == 5


def test_missing_configuration_is_rejected():
    from app.ai.provider import AIConfigurationError

    with pytest.raises(AIConfigurationError):
        OpenAICompatibleProvider(settings=_settings(ai_model=""))
