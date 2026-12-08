"""Live Langfuse Cloud verification (opt-in; real Groq + real Cloud reads/writes).

    SOULY_LIVE_AI=1 .venv/Scripts/python.exe -m pytest tests/test_live_langfuse_cloud.py -s -q

This uses the disposable `souly_test` database and the production analysis
workflow, then reads the flushed trace back from the configured Langfuse
project. Secret values are never printed or asserted in a message.
"""

import json
import os
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.ai.provider import get_ai_provider, OpenAICompatibleProvider
from app.config import get_settings
from app.main import app
from app.observability import tracing
from app.services.ingestion_service import DatasetIngestionService

pytestmark = pytest.mark.skipif(
    os.environ.get("SOULY_LIVE_AI") != "1",
    reason="live Langfuse Cloud verification; set SOULY_LIVE_AI=1",
)

CSV = b"order_date,region,revenue\n2024-01-05,North,100\n2024-02-10,South,200\n"

# The v2 observations endpoint returns only `core,basic` unless asked; IO,
# model, usage and latency live in other field groups.
_FIELDS = "core,basic,time,io,metadata,model,usage,metrics,trace_context"


def _type(value) -> str:
    return str(getattr(value, "value", value)).upper()


def _require_live_langfuse():
    settings = get_settings()
    if not settings.langfuse_public_key.strip() or not settings.langfuse_secret_key.strip():
        pytest.skip("LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are not configured")
    client = tracing.get_client()
    if client is None:
        pytest.fail("Langfuse is configured but its client did not initialize")
    return settings, client


def _json(value):
    """v2 observations return input/output as raw strings."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _find_root(cloud, analysis_id: str, since: datetime):
    deadline = time.time() + 60
    while time.time() < deadline:
        response = cloud.api.observations.get_many(
            name="souly.analysis",
            is_root_observation=True,
            from_start_time=since,
            to_start_time=datetime.now(timezone.utc) + timedelta(minutes=5),
            limit=20,
            fields=_FIELDS,
        )
        for observation in response.data:
            output = _json(observation.output)
            if isinstance(output, dict) and output.get("analysis_id") == analysis_id:
                return observation
        time.sleep(2)
    pytest.fail(f"no flushed 'souly.analysis' trace found in Langfuse Cloud for {analysis_id}")


@pytest.fixture()
def dataset(db_session):
    ingested = DatasetIngestionService(db_session).ingest("langfuse_live.csv", CSV)
    return str(ingested.id)


def test_live_analysis_trace_is_visible_in_langfuse_cloud(client, dataset):
    settings, cloud = _require_live_langfuse()
    provider = get_ai_provider()
    assert isinstance(provider, OpenAICompatibleProvider), "expected the configured Groq provider"
    assert settings.ai_provider == "openai_compatible"

    started = datetime.now(timezone.utc) - timedelta(minutes=2)
    response = client.post(
        "/analysis/query",
        json={"dataset_id": dataset, "question": "What is the total revenue?"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed", (body["status"], body.get("error"))
    assert body["sql"]["validated"] is True and body["evidence"]["executed"] is True
    analysis_id = body["analysis_id"]
    print(f"\n[live] analysis={analysis_id} status={body['status']}")

    # The app's shutdown hook also flushes; do it explicitly so the read below
    # is deterministic.
    tracing.flush()

    root = _find_root(cloud, analysis_id, started)
    assert root.trace_name == "souly.analysis"
    assert _type(root.type) == "SPAN"

    trace_response = cloud.api.observations.get_many(
        trace_id=root.trace_id, limit=100, fields=_FIELDS
    )
    observations = trace_response.data
    by_id = {observation.id: observation for observation in observations}
    names = [observation.name for observation in observations]
    prints = [
        (
            observation.name,
            _type(observation.type),
            observation.model,
            observation.usage_details,
            round(observation.latency or 0.0, 3),
        )
        for observation in observations
    ]
    print(f"[live] trace_id={root.trace_id} latency={root.latency}")
    for row in prints:
        print(f"[live] obs={row}")
    try:
        print(f"[live] url={cloud.get_trace_url(trace_id=root.trace_id)}")
    except Exception:
        print("[live] url=(not available)")

    # One root, named for the pipeline, with the expected children. The root
    # reports an internal SDK parent id that is not exported as an observation;
    # Langfuse marks it as the trace root.
    roots = [o for o in observations if o.is_root_observation]
    assert len(roots) == 1
    assert roots[0].name == "souly.analysis"
    for expected in ("plan", "souly.analysis.pipeline", "sql_generation", "validation", "execution", "insights"):
        assert expected in names, names

    pipeline = next(o for o in observations if o.name == "souly.analysis.pipeline")
    sql_generation = next(
        o for o in observations if o.name == "sql_generation" and _type(o.type) == "GENERATION"
    )
    sql_span = by_id[sql_generation.parent_observation_id]
    assert pipeline.parent_observation_id == root.id
    # The SDK records generation-like types as a span plus a GENERATION child.
    assert sql_span.name == "sql_generation" and _type(sql_span.type) == "SPAN"
    assert sql_span.parent_observation_id == pipeline.id
    assert next(o for o in observations if o.name == "validation").parent_observation_id == pipeline.id

    # Root result + child latencies.
    root_output = _json(root.output)
    assert root_output["status"] == "completed"
    assert root_output["analysis_type"] == "kpi"
    assert root.input and "total revenue" in str(root.input).lower()
    assert root.latency and root.latency > 0
    automation = [o for o in observations if _type(o.type) == "GENERATION"]
    assert automation, "expected at least one generation observation"
    for generation in automation:
        assert generation.latency and generation.latency > 0

    # Model/provider and real provider-reported usage.
    assert sql_generation.model == settings.ai_model
    assert (sql_generation.metadata or {}).get("provider") == "openai_compatible"
    usage = sql_generation.usage_details or {}
    print(f"[live] usage={usage} model={sql_generation.model}")
    assert set(usage) >= {"input", "output", "total"}, usage
    assert usage["input"] > 0 and usage["output"] > 0 and usage["total"] > 0

    # Content capture is on for this project; prompts/completions are present.
    assert sql_generation.input
    assert sql_generation.output

    # No secret material anywhere in what Cloud returned. The SDK itself adds
    # its project public key to OTEL scope metadata (not a secret; visible to
    # project members) -- see the report's limitations.
    blob = json.dumps([o.model_dump() for o in observations], default=str)
    assert settings.langfuse_secret_key not in blob
    assert settings.ai_api_key not in blob
    assert "authorization" not in blob.lower()


def test_unreachable_langfuse_does_not_break_live_analysis(client, db_session, monkeypatch):
    """Real SDK, real Groq analysis, exporter pointed at a dead host."""
    from langfuse import Langfuse

    settings = get_settings()
    if not settings.ai_api_key:
        pytest.skip("no AI key configured")

    dead = Langfuse(
        public_key="pk-lf-connection-failure-check",
        secret_key="sk-lf-connection-failure-check",
        base_url="http://127.0.0.1:9",
        environment="test",
    )
    monkeypatch.setattr(tracing, "_client", dead)
    monkeypatch.setattr(tracing, "_client_loaded", True)

    ingested = DatasetIngestionService(db_session).ingest("langfuse_dead.csv", CSV)
    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ingested.id), "question": "What is the total revenue?"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    print(f"\n[live] dead-langfuse status={body['status']}")
    assert body["status"] == "completed", (body["status"], body.get("error"))
    assert body["evidence"]["executed"] is True

    # Flushing a dead exporter must stay best-effort too.
    tracing.flush()
    dead.shutdown()
