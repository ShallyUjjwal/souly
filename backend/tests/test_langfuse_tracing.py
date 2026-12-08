"""Langfuse tracing tests -- no network, no real credentials.

A fake Langfuse client stands in for the SDK so the tests can assert exactly
what would be sent: observation names/types, parent/child relationships,
model, token usage, output capture, error marking, and failure tolerance.
"""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from openai import AsyncOpenAI
from pydantic import BaseModel

from app.ai.analyst import AnalystService
from app.ai.provider import AIProvider, AIRateLimitError, OpenAICompatibleProvider
from app.analysis.types import AnalysisType
from app.insights.schemas import AIInsightResponse
from app.observability import tracing
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService


class FakeSpan:
    def __init__(self, name: str, as_type: str, parent, kwargs: dict):
        self.name = name
        self.as_type = as_type
        self.parent = parent
        self.kwargs = kwargs
        self.updates: list[dict] = []

    def update(self, **kwargs) -> None:
        self.updates.append(kwargs)


class _FakeObservation:
    def __init__(self, client: "FakeTracingClient", span: FakeSpan):
        self._client = client
        self._span = span
        self.exited = False

    def __enter__(self) -> FakeSpan:
        self._client._stack.append(self._span)
        return self._span

    def __exit__(self, *exc_info) -> bool:
        self._client._stack.pop()
        self.exited = True
        return False


class FakeTracingClient:
    """Tracks nesting the way Langfuse's OTel context does."""

    def __init__(self) -> None:
        self.spans: list[FakeSpan] = []
        self._stack: list[FakeSpan] = []
        self.flushes = 0
        self.shutdowns = 0

    def start_as_current_observation(self, **kwargs):
        parent = self._stack[-1] if self._stack else None
        span = FakeSpan(kwargs.get("name", ""), kwargs.get("as_type", "span"), parent, kwargs)
        self.spans.append(span)
        return _FakeObservation(self, span)

    def flush(self) -> None:
        self.flushes += 1

    def shutdown(self) -> None:
        self.shutdowns += 1


@pytest.fixture()
def fake_langfuse(monkeypatch):
    client = FakeTracingClient()
    monkeypatch.setattr(tracing, "_client", client)
    monkeypatch.setattr(tracing, "_client_loaded", True)
    return client


# --------------------------------------------------------------- provider HTTP


class _Harness:
    def __init__(self, responses):
        self._responses = list(responses)
        self.requests: list[httpx.Request] = []

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status, body = self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]
        return httpx.Response(status, json=body, headers={"retry-after-ms": "1"})

    def factory(self, **kwargs):
        return AsyncOpenAI(
            **kwargs,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(self._handle)),
        )

    def provider(self, **overrides) -> OpenAICompatibleProvider:
        settings = dict(
            ai_api_key="test-key",
            ai_base_url="https://llm.invalid/v1",
            ai_model="test-model",
            ai_timeout_seconds=5,
            ai_max_tokens=100,
            ai_max_retries=0,
        )
        settings.update(overrides)
        return OpenAICompatibleProvider(
            settings=SimpleNamespace(**settings), client_factory=self.factory
        )


def _completion(content: str, usage: dict | None = None, finish_reason: str = "stop") -> dict:
    body = {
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
    if usage is not None:
        body["usage"] = usage
    return body


async def _ask(provider, response_model=SQLGenerationResult):
    return await provider.generate_structured_output(
        system_prompt="sys", user_prompt="user", response_model=response_model
    )


# ------------------------------------------------------------------ generation


@pytest.mark.asyncio
async def test_generation_records_model_usage_and_output(fake_langfuse):
    payload = {"supported": True, "analysis_type": "kpi", "confidence": 0.9, "sql": None}
    harness = _Harness(
        [
            (
                200,
                _completion(
                    json.dumps(payload),
                    usage={"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
                ),
            )
        ]
    )
    await _ask(harness.provider())

    span = fake_langfuse.spans[-1]
    assert span.name == "sql_generation"
    assert span.as_type == "generation"
    assert span.kwargs["model"] == "test-model"
    assert span.kwargs["metadata"]["provider"] == "openai_compatible"
    assert span.parent is None

    final = span.updates[-1]
    assert final["usage_details"] == {"input": 11, "output": 7, "total": 18}
    assert json.loads(final["output"])["analysis_type"] == "kpi"


@pytest.mark.asyncio
async def test_provider_error_is_recorded_with_sanitized_code(fake_langfuse):
    error_body = {"error": {"message": "rate limited", "type": "rate_limit"}}
    harness = _Harness([(429, error_body)])
    with pytest.raises(AIRateLimitError):
        await _ask(harness.provider())

    span = fake_langfuse.spans[-1]
    assert span.kwargs["as_type"] == "generation"
    final = span.updates[-1]
    assert final["level"] == "ERROR"
    assert final["status_message"].startswith("AI_RATE_LIMITED")
    assert "usage_details" not in final


# -------------------------------------------------------------------- nesting


@pytest.mark.asyncio
async def test_nested_observations_share_one_trace(fake_langfuse):
    with tracing.observation(name="root"):
        await asyncio.sleep(0)
        with tracing.observation(name="child", as_type="generation", model="m") as child:
            await asyncio.sleep(0)
            tracing.update(child, output="ok")

    assert [s.name for s in fake_langfuse.spans] == ["root", "child"]
    root, child = fake_langfuse.spans
    assert root.parent is None
    assert child.parent is root
    assert child.updates == [{"output": "ok"}]


# ------------------------------------------------------------------- tolerance


class _ExplodingClient:
    def start_as_current_observation(self, **kwargs):
        raise RuntimeError("langfuse is down")


@pytest.mark.asyncio
async def test_unavailable_langfuse_never_breaks_the_ai_call(monkeypatch):
    monkeypatch.setattr(tracing, "_client", _ExplodingClient())
    monkeypatch.setattr(tracing, "_client_loaded", True)

    harness = _Harness([(200, _completion('{"supported": true, "analysis_type": "kpi", "confidence": 0.9, "sql": null}'))])
    result = await _ask(harness.provider())
    assert result.supported is True


@pytest.mark.asyncio
async def test_failing_observation_update_is_swallowed(monkeypatch):
    class BadSpan:
        def update(self, **kwargs):
            raise RuntimeError("serialization failed")

    class OneSpanClient:
        def start_as_current_observation(self, **kwargs):
            class CM:
                def __enter__(self_inner):
                    return BadSpan()

                def __exit__(self_inner, *exc):
                    return False

            return CM()

    monkeypatch.setattr(tracing, "_client", OneSpanClient())
    monkeypatch.setattr(tracing, "_client_loaded", True)

    with tracing.observation(name="x") as span:
        tracing.update(span, output="ignored")
    tracing.flush()
    tracing.shutdown()


def test_unconfigured_langfuse_is_a_noop(monkeypatch):
    monkeypatch.setattr(tracing, "_client", None)
    monkeypatch.setattr(tracing, "_client_loaded", True)
    assert tracing.get_client() is None
    with tracing.observation(name="x") as span:
        assert span is None
    tracing.flush()
    tracing.shutdown()


def test_client_is_not_built_without_both_keys():
    settings = SimpleNamespace(
        langfuse_public_key="", langfuse_secret_key="sk", langfuse_base_url="https://example"
    )
    assert tracing._build_client(settings) is None


def test_client_uses_configured_base_url_and_environment(monkeypatch):
    import langfuse

    monkeypatch.setattr(langfuse, "Langfuse", lambda **kwargs: ("client", kwargs))
    built = tracing._build_client(
        SimpleNamespace(
            langfuse_public_key="pk-lf-test",
            langfuse_secret_key="sk-lf-test",
            langfuse_base_url="https://us.cloud.langfuse.com",
            environment="test",
        )
    )
    assert built[0] == "client"
    assert built[1]["public_key"] == "pk-lf-test"
    assert built[1]["secret_key"] == "sk-lf-test"
    assert built[1]["base_url"] == "https://us.cloud.langfuse.com"
    assert built[1]["environment"] == "test"


# ------------------------------------------------------------------ data limits


def test_mask_hook_accepts_langfuse_keyword_argument():
    # Langfuse 5.x calls mask(data=...); a positional-only signature silently
    # failed and Cloud substituted its redaction placeholder instead.
    assert tracing._mask(data="contact a@b.com") == "contact [redacted email]"


def test_mask_handles_nested_structured_input():
    masked = tracing._mask(
        data={
            "user": {"email": "a@b.com", "ssn": "123-45-6789"},
            "values": ["c@d.com", {"card": "4111 1111 1111 1111"}],
        }
    )
    serialized = json.dumps(masked)
    for secret in ("a@b.com", "c@d.com", "123-45-6789", "4111 1111 1111 1111"):
        assert secret not in serialized
    assert "[redacted email]" in serialized
    assert "[redacted ssn]" in serialized


def test_mask_failure_suppresses_content_instead_of_returning_it(monkeypatch):
    def _boom(value, depth=0):
        raise RuntimeError("mask broke")

    monkeypatch.setattr(tracing, "_redact_value", _boom)
    assert tracing._mask(data="secret a@b.com") is None


def test_capture_text_failure_suppresses_content(monkeypatch):
    def _boom(text):
        raise RuntimeError("regex broke")

    monkeypatch.setattr(tracing, "_redact_text", _boom)
    assert tracing.capture_text("secret a@b.com") is None
    assert tracing.capture_text({"email": "a@b.com"}) is None


@pytest.mark.asyncio
async def test_ai_call_survives_masking_failure_without_sending_content(monkeypatch, fake_langfuse):
    def _boom(text):
        raise RuntimeError("regex broke")

    monkeypatch.setattr(tracing, "_redact_text", _boom)
    harness = _Harness(
        [(200, _completion('{"supported": true, "analysis_type": "kpi", "confidence": 0.9, "sql": null}'))]
    )
    result = await _ask(harness.provider())
    assert result.supported is True
    # capture_text failed closed, so the observation carries no prompt at all.
    assert fake_langfuse.spans[-1].kwargs.get("input") is None


def test_content_capture_masks_pii_and_truncates(monkeypatch):
    monkeypatch.setattr(
        tracing,
        "get_settings",
        lambda: SimpleNamespace(langfuse_capture_content=True, langfuse_max_content_chars=60),
    )
    text = tracing.capture_text("contact a@b.com SSN 123-45-6789 " + "x" * 500)
    assert "[redacted email]" in text
    assert "[redacted ssn]" in text
    assert text.endswith("…[truncated]")
    assert len(text) <= 60 + len("…[truncated]")


def test_content_capture_can_be_disabled(monkeypatch):
    monkeypatch.setattr(
        tracing,
        "get_settings",
        lambda: SimpleNamespace(langfuse_capture_content=False, langfuse_max_content_chars=10),
    )
    assert tracing.capture_text("anything") is None


def test_usage_details_never_fabricates_counts():
    assert tracing.usage_details() is None
    assert tracing.usage_details(input_tokens=None, output_tokens=3) == {"output": 3}
    assert tracing.usage_details(input_tokens=0, output_tokens=0, total_tokens=0) == {
        "input": 0,
        "output": 0,
        "total": 0,
    }


# ------------------------------------------------------- real pipeline grouping


class _CountingProvider(AIProvider):
    """Scripted provider that still exercises the real AnalystService pipeline."""

    def __init__(self, table: str):
        self._table = table

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        if response_model is SQLGenerationResult:
            return SQLGenerationResult(
                supported=True,
                analysis_type=AnalysisType.KPI,
                confidence=0.9,
                sql=f"SELECT SUM(revenue) AS total_revenue FROM {self._table}",
            )
        if response_model is AIInsightResponse:
            return AIInsightResponse(
                summary="", insights=[], possible_drivers=[], limitations=[]
            )
        raise AssertionError(f"unexpected response_model {response_model}")


@pytest.mark.asyncio
async def test_analysis_pipeline_groups_plan_generation_validation_and_insights(
    db_session, fake_langfuse
):
    dataset = DatasetIngestionService(db_session).ingest(
        "trace.csv",
        b"order_date,region,revenue\n2024-01-01,North,100\n2024-02-01,South,200\n",
    )
    analysis = await AnalystService(
        db_session, _CountingProvider(dataset.table_name)
    ).generate_analysis(dataset.id, "What is the total revenue?")

    assert analysis.execution_status == "completed"

    roots = [span for span in fake_langfuse.spans if span.parent is None]
    assert len(roots) == 1, [span.name for span in fake_langfuse.spans]
    assert roots[0].name == "souly.analysis"

    names = [span.name for span in fake_langfuse.spans]
    for expected in (
        "plan",
        "souly.analysis.pipeline",
        "sql_generation",
        "validation",
        "execution",
        "insights",
    ):
        assert expected in names, names

    # Every nested step belongs to the same root trace.
    by_name = {span.name: span for span in fake_langfuse.spans}
    assert by_name["sql_generation"].parent is by_name["souly.analysis.pipeline"]
    assert by_name["validation"].parent is by_name["souly.analysis.pipeline"]
    assert by_name["execution"].parent is by_name["souly.analysis.pipeline"]
    assert by_name["insights"].parent is by_name["souly.analysis.pipeline"]

    root_output = roots[0].updates[-1]["output"]
    assert root_output["analysis_id"] == str(analysis.id)
    assert root_output["status"] == "completed"
    assert root_output["analysis_type"] == "kpi"
