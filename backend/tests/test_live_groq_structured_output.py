"""Live Groq structured-output tests (real API, disposable souly_test DB).

SKIPPED by default -- these spend API quota:

    SOULY_LIVE_AI=1 .venv/Scripts/python.exe -m pytest tests/test_live_groq_structured_output.py -s -q

What is live here:
- A: a real strict JSON Schema generation through the production provider.
- B: a real /analysis/query where the generated SQL is validated and executed.
- C/E/H: a real token-capped generation: Groq answers 400 ``json_validate_failed``,
  the provider maps it to AI_RESPONSE_TRUNCATED, and the request is not retried.
- G: the production path refuses to execute anything for that truncated reply.
- D: a plain-text provider probe proving Groq exposes ``finish_reason="length"``
  when it is not pre-validating JSON (adapter-level evidence, not production path).

Adapter tests for empty/malformed 200 responses remain mocked in
tests/test_openai_compatible_provider.py; they are not claimed as live here.
"""

import asyncio
import json
import os
from types import SimpleNamespace

import httpx
import pytest
from openai import AsyncOpenAI

from app.ai.provider import (
    AIResponseTruncatedError,
    OpenAICompatibleProvider,
    get_ai_provider,
)
from app.config import get_settings
from app.main import app
from app.models import Analysis
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService

pytestmark = pytest.mark.skipif(
    os.environ.get("SOULY_LIVE_AI") != "1",
    reason="live Groq structured-output test; set SOULY_LIVE_AI=1 to call the real provider",
)

CSV = b"order_date,region,revenue\n2024-01-05,North,100\n2024-02-10,South,200\n"

_SYSTEM = (
    "You generate read-only SQL for one PostgreSQL table named sales "
    "(columns: order_date date, region text, revenue numeric)."
)
_USER = (
    "Question: total revenue.\n"
    "Return analysis_type='kpi', supported=true, confidence=0.9, and "
    "sql='SELECT SUM(revenue) AS total FROM sales'."
)


def _settings(**overrides):
    settings = get_settings()
    base = dict(
        ai_api_key=settings.ai_api_key,
        ai_base_url=settings.ai_base_url,
        ai_model=settings.ai_model,
        ai_timeout_seconds=settings.ai_timeout_seconds,
        ai_max_tokens=settings.ai_max_tokens,
        ai_max_retries=settings.ai_max_retries,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


class RequestCounter:
    """Keeps the real network path while counting HTTP attempts."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def factory(self, **kwargs) -> AsyncOpenAI:
        async def _record(request: httpx.Request) -> None:
            self.requests.append(request)

        return AsyncOpenAI(
            **kwargs,
            http_client=httpx.AsyncClient(event_hooks={"request": [_record]}),
        )


def _provider(**overrides) -> tuple[OpenAICompatibleProvider, RequestCounter]:
    counter = RequestCounter()
    return (
        OpenAICompatibleProvider(
            settings=_settings(**overrides), client_factory=counter.factory
        ),
        counter,
    )


@pytest.fixture()
def dataset(db_session):
    ingested = DatasetIngestionService(db_session).ingest("live_groq_structured.csv", CSV)
    return str(ingested.id), ingested.table_name


def _require_openai_compatible():
    provider = get_ai_provider()
    if not isinstance(provider, OpenAICompatibleProvider):
        pytest.skip("the live Groq suite requires AI_PROVIDER=openai_compatible")
    return provider


# ---------------------------------------------------------- A: normal strict call


@pytest.mark.asyncio
async def test_live_strict_structured_generation():
    provider = _require_openai_compatible()
    result = await provider.generate_structured_output(
        system_prompt=_SYSTEM, user_prompt=_USER, response_model=SQLGenerationResult
    )
    assert result.supported is True
    assert result.analysis_type.value == "kpi"
    assert result.sql
    print(f"\n[live] strict sql={result.sql}")


# --------------------------------------------------- C/E/H: token-capped truncation


@pytest.mark.asyncio
async def test_live_token_capped_generation_is_truncated_and_not_retried():
    provider, counter = _provider(ai_max_tokens=16, ai_max_retries=3)

    with pytest.raises(AIResponseTruncatedError) as info:
        await provider.generate_structured_output(
            system_prompt=_SYSTEM, user_prompt=_USER, response_model=SQLGenerationResult
        )

    assert info.value.code == "AI_RESPONSE_TRUNCATED"
    assert len(counter.requests) == 1, "a permanent 400 must never be retried"

    sent = json.loads(counter.requests[0].content)
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["response_format"]["json_schema"]["strict"] is True

    # Evidence for the classification, straight from Groq's response.
    cause = info.value.__cause__
    error = cause.response.json()["error"]
    print(f"\n[live] groq 400 error={ {k: v for k, v in error.items() if k != 'failed_generation'} }")
    assert error["code"] == "json_validate_failed"
    assert "failed_generation" in error
    assert error.get("param") != "response_format"


# ------------------------------------------------- D: provider-level finish_reason


@pytest.mark.asyncio
async def test_live_plain_text_truncation_exposes_finish_reason_length():
    settings = get_settings()
    async with AsyncOpenAI(
        api_key=settings.ai_api_key,
        base_url=settings.ai_base_url,
        timeout=60,
        max_retries=2,
    ) as client:
        completion = await client.chat.completions.create(
            model=settings.ai_model,
            messages=[{"role": "user", "content": "Write a 500-word essay about rivers."}],
            max_tokens=16,
            temperature=0,
        )
    choice = completion.choices[0]
    print(f"\n[live] plain-text finish_reason={choice.finish_reason}")
    assert choice.finish_reason == "length"


# ------------------------------------- G: production path refuses to execute SQL


@pytest.mark.asyncio
async def test_live_truncated_generation_never_reaches_execution(client, dataset, db_session):
    dataset_id, _ = dataset
    provider, counter = _provider(ai_max_tokens=16, ai_max_retries=3)
    app.dependency_overrides[get_ai_provider] = lambda: provider
    try:
        response = client.post(
            "/analysis/query",
            json={"dataset_id": dataset_id, "question": "What is the total revenue?"},
        )
    finally:
        app.dependency_overrides.pop(get_ai_provider, None)

    assert response.status_code == 201, response.text
    body = response.json()
    print(f"\n[live] status={body['status']} error={(body.get('error') or {}).get('code')}")
    assert body["status"] == "generation_failed"
    assert (body.get("error") or {}).get("code") == "AI_RESPONSE_TRUNCATED"
    assert body["sql"] is None
    assert body["result"] is None
    assert body["evidence"]["executed"] is False
    assert len(counter.requests) == 1

    db_session.expire_all()
    stored = db_session.query(Analysis).filter_by(id=body["analysis_id"]).one()
    assert stored.generated_sql is None
    assert stored.execution_status == "generation_failed"
    assert (stored.result_metadata or {}).get("result") is None


# ------------------------- B2: AI planner schema + SQL + execution, live


@pytest.mark.asyncio
async def test_live_ai_planned_analysis_generates_valid_sql_and_executes(client, dataset, db_session):
    """End-to-end regression for the planner's optional-enum schema.

    This question bypasses the deterministic planner (the grouping hint makes
    the KPI path decline), so it reaches Groq with AIAnalysisPlanSuggestion and
    its `time_granularity: TimeGranularity | None` field. Before the fix Groq
    rejected that schema with HTTP 400; now it must be sent as json_object and
    still produce a validated, executed analysis.
    """
    dataset_id, _ = dataset
    provider, counter = _provider()
    app.dependency_overrides[get_ai_provider] = lambda: provider
    try:
        response = client.post(
            "/analysis/query",
            json={"dataset_id": dataset_id, "question": "Break down revenue across region."},
        )
    finally:
        app.dependency_overrides.pop(get_ai_provider, None)

    assert response.status_code == 201, response.text
    body = response.json()
    executed = (body.get("sql") or {}).get("executed_query")
    print(f"\n[live] planner status={body['status']} sql={executed}")
    assert body["status"] == "completed", (body["status"], body.get("error"))
    assert body["sql"]["validated"] is True
    assert body["evidence"]["executed"] is True
    assert executed
    assert body["result"]["rows"]

    # The first provider call is planning; it must use the JSON-object fallback.
    planner_request = json.loads(counter.requests[0].content)
    assert planner_request["response_format"] == {"type": "json_object"}


# ------------------------------------------- B: normal SQL generation + execution


@pytest.mark.asyncio
async def test_live_analysis_generates_valid_sql_and_executes(client, dataset, db_session):
    dataset_id, _ = dataset
    provider = _require_openai_compatible()
    app.dependency_overrides[get_ai_provider] = lambda: provider
    try:
        response = client.post(
            "/analysis/query",
            json={"dataset_id": dataset_id, "question": "What is the total revenue?"},
        )
    finally:
        app.dependency_overrides.pop(get_ai_provider, None)

    assert response.status_code == 201, response.text
    body = response.json()
    executed = (body.get("sql") or {}).get("executed_query")
    print(f"\n[live] status={body['status']} sql={executed}")
    assert body["status"] == "completed", (body["status"], body.get("error"))
    assert body["sql"]["validated"] is True
    assert body["evidence"]["executed"] is True
    assert executed

    total = sum(
        float(value)
        for row in body["result"]["rows"]
        for value in row.values()
        if isinstance(value, (int, float, str)) and str(value).replace(".", "", 1).isdigit()
    )
    assert total == pytest.approx(300.0)
