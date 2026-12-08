"""Live Langfuse Cloud verification of report-summary spans (opt-in).

    SOULY_LIVE_AI=1 .venv/Scripts/python.exe -m pytest tests/test_live_langfuse_summaries.py -s -q

Real Groq + real Langfuse Cloud, disposable `souly_test` database, synthetic
data. Sends a handful of small synthetic traces to the configured project and
reads them back. Secret values are never printed.
"""

import json
import os
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.ai.provider import AIProvider, get_ai_provider, get_optional_ai_provider
from app.dependencies import get_db
from app.insights.schemas import AIInsightResponse  # noqa: F401  (documents the traced call types)
from app.main import app
from app.observability import tracing
from app.reports.ai_summary import AISummarySuggestion
from app.services.ingestion_service import DatasetIngestionService
from tests.test_live_langfuse_cloud import _FIELDS, _json, _require_live_langfuse, _type

pytestmark = pytest.mark.skipif(
    os.environ.get("SOULY_LIVE_AI") != "1",
    reason="live Langfuse Cloud verification; set SOULY_LIVE_AI=1",
)

CSV = (
    b"order_date,region,product,revenue\n"
    b"2024-01-05,North,Widget,100\n2024-01-20,South,Gadget,200\n2024-02-10,North,Gadget,150\n"
    b"2024-02-25,East,Widget,180\n2024-03-08,South,Widget,120\n"
)
BAD_TEXT = "North is a small part of a global market worth billions and growth is expected next year."


class ForcingProvider(AIProvider):
    """Calls the REAL provider, then (optionally) swaps the summary text for an
    unsupported one so a genuine rejection is traced."""

    def __init__(self, real, force_bad_summary=False):
        self.real = real
        self.force_bad_summary = force_bad_summary

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        out = await self.real.generate_structured_output(
            system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model
        )
        if self.force_bad_summary and response_model is AISummarySuggestion:
            return AISummarySuggestion(summary=BAD_TEXT, limitations=[])
        return out


def _wait_for(cloud, name, report_id, since):
    deadline = time.time() + 90
    while time.time() < deadline:
        response = cloud.api.observations.get_many(
            name=name,
            from_start_time=since,
            to_start_time=datetime.now(timezone.utc) + timedelta(minutes=5),
            limit=50,
            fields=_FIELDS,
        )
        for observation in response.data:
            if (observation.metadata or {}).get("report_id") == report_id:
                return observation
        time.sleep(3)
    pytest.fail(f"no '{name}' observation for report {report_id} in Langfuse Cloud")


@pytest.fixture()
def live_client(db_session):
    from fastapi.testclient import TestClient

    real = get_ai_provider()
    holder = {"provider": ForcingProvider(real)}

    def _db():
        yield db_session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_ai_provider] = lambda: holder["provider"]
    app.dependency_overrides[get_optional_ai_provider] = lambda: holder["provider"]
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, holder, real
    app.dependency_overrides.clear()


def _make_report(client, analysis_id, dataset_id):
    report = client.post("/reports", json={"name": "Live trace report", "dataset_id": dataset_id}).json()
    section = client.post(f"/reports/{report['id']}/sections", json={"title": "Revenue"}).json()
    block = client.post(
        f"/reports/{report['id']}/blocks",
        json={"block_type": "chart", "section_id": section["id"], "analysis_id": analysis_id, "title": "Revenue"},
    )
    assert block.status_code == 201, block.text
    return report["id"]


def test_live_pipeline_and_summary_spans_in_langfuse_cloud(live_client, db_session):
    client, holder, real = live_client
    settings, cloud = _require_live_langfuse()
    started = datetime.now(timezone.utc) - timedelta(minutes=2)
    ids: dict[str, str] = {}

    ds = DatasetIngestionService(db_session).ingest("trace_live.csv", CSV)
    res = client.post("/analysis/query", json={"dataset_id": str(ds.id), "question": "Revenue by product and region."})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "completed", (body["status"], body.get("error"))
    analysis_id = body["analysis_id"]
    tracing.flush()

    # ---- 1) analysis pipeline spans (existing instrumentation) ------------
    deadline = time.time() + 90
    root = None
    while time.time() < deadline and root is None:
        for o in cloud.api.observations.get_many(
            name="souly.analysis", is_root_observation=True, from_start_time=started,
            to_start_time=datetime.now(timezone.utc) + timedelta(minutes=5), limit=20, fields=_FIELDS,
        ).data:
            out = _json(o.output)
            if isinstance(out, dict) and out.get("analysis_id") == analysis_id:
                root = o
        if root is None:
            time.sleep(3)
    assert root is not None, "analysis trace not found"
    ids["analysis_trace"] = root.trace_id
    observations = cloud.api.observations.get_many(trace_id=root.trace_id, limit=100, fields=_FIELDS).data
    names = {o.name for o in observations}
    print(f"\n[live] analysis trace={root.trace_id} spans={sorted(names)}")
    for expected in ("plan", "sql_generation", "validation", "execution", "insights"):
        assert expected in names, names
    validation = next(o for o in observations if o.name == "validation")
    vout = _json(validation.output)
    assert isinstance(vout, dict) and vout.get("valid") is True and vout.get("conformance_violations") == []

    # ---- 2) real summary through the real model (accepted or genuinely rejected)
    report_id = _make_report(client, analysis_id, str(ds.id))
    res = client.post(f"/reports/{report_id}/generate-summary", json={})
    assert res.status_code == 200, res.text
    tracing.flush()
    span = _wait_for(cloud, "report_summary_generation", report_id, started)
    out = _json(span.output)
    print(f"[live] real-summary trace={span.trace_id} outcome={out.get('outcome')} reasons={out.get('rejected_reasons')}")
    ids["summary_real"] = span.trace_id
    assert out["outcome"] in {"ai_accepted", "fallback_rejected"}, out
    assert out["analyses"] == 1 and out["summary_chars"] > 0
    summary_text = res.json()["summary"]
    assert summary_text[:40] not in json.dumps([span.model_dump()], default=str)
    children = cloud.api.observations.get_many(trace_id=span.trace_id, limit=50, fields=_FIELDS).data
    assert any(o.name == "report_summary" for o in children), [o.name for o in children]

    # ---- 3) forced rejection is observable ---------------------------------
    holder["provider"] = ForcingProvider(real, force_bad_summary=True)
    report_id2 = _make_report(client, analysis_id, str(ds.id))
    res = client.post(f"/reports/{report_id2}/generate-summary", json={})
    assert res.status_code == 200 and res.json()["summary"] != BAD_TEXT
    tracing.flush()
    rejected = _wait_for(cloud, "report_summary_generation", report_id2, started)
    rout = _json(rejected.output)
    print(f"[live] rejected trace={rejected.trace_id} level={rejected.level} out={rout}")
    ids["summary_rejected"] = rejected.trace_id
    assert rout["outcome"] == "fallback_rejected" and rout["rejected_sentences"] >= 1 and rout["rejected_reasons"]
    assert str(rejected.level).upper().endswith("WARNING") and rejected.status_message == "SUMMARY_CLAIMS_REJECTED"
    assert "global market" not in json.dumps([rejected.model_dump()], default=str)

    # ---- 4) assistant executive summary ------------------------------------
    holder["provider"] = ForcingProvider(real, force_bad_summary=False)
    report_id3 = _make_report(client, analysis_id, str(ds.id))
    res = client.post(f"/reports/{report_id3}/ai/executive-summary", json={})
    assert res.status_code == 200, res.text
    tracing.flush()
    action = _wait_for(cloud, "report_assistant_action", report_id3, started)
    aout = _json(action.output)
    print(f"[live] assistant trace={action.trace_id} out={aout}")
    ids["assistant"] = action.trace_id
    assert action.metadata.get("action_type") == "executive_summary"
    assert aout["claims"] >= 1 and set(aout["claim_status_counts"]) <= {"verified", "narrative", "unsupported"}

    # ---- no secrets anywhere in what Cloud returned -------------------------
    blob = json.dumps([span.model_dump(), rejected.model_dump(), action.model_dump()], default=str)
    assert settings.langfuse_secret_key not in blob and settings.ai_api_key not in blob
    assert "authorization" not in blob.lower()
    print(f"[live] TRACE_IDS={json.dumps(ids)}")


class StubProvider(AIProvider):
    """No network: returns canned structured output so only LANGFUSE is live."""

    def __init__(self, summary, text):
        self.summary, self.text = summary, text

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        if response_model is AISummarySuggestion:
            return AISummarySuggestion(summary=self.summary, limitations=[])
        return response_model.model_validate({"text": self.text, "source_analysis_ids": []})


def test_live_langfuse_rejection_and_assistant_spans_with_stub_ai(db_session):
    """Real Langfuse Cloud, NO Groq call: proves rejected claims and assistant
    claim counts reach the Cloud project (used when Groq is rate-limiting)."""
    from fastapi.testclient import TestClient

    from app.models import Analysis

    settings, cloud = _require_live_langfuse()
    started = datetime.now(timezone.utc) - timedelta(minutes=2)
    provider = StubProvider(BAD_TEXT, "North generated 700 in revenue. " + BAD_TEXT)

    def _db():
        yield db_session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_optional_ai_provider] = lambda: provider
    try:
        client = TestClient(app, raise_server_exceptions=False)
        ds = DatasetIngestionService(db_session).ingest("trace_stub.csv", CSV)
        analysis = Analysis(
            dataset_id=ds.id, user_question="What is revenue by region?", analysis_type="aggregation",
            execution_status="completed",
            result_metadata={"result": {
                "columns": [{"name": "region", "type": "string"}, {"name": "revenue", "type": "numeric"}],
                "rows": [{"region": "North", "revenue": 700}, {"region": "South", "revenue": 100}],
                "row_count": 2, "truncated": False}},
        )
        db_session.add(analysis)
        db_session.commit()
        db_session.refresh(analysis)
        report_id = _make_report(client, str(analysis.id), str(ds.id))
        res = client.post(f"/reports/{report_id}/generate-summary", json={})
        assert res.status_code == 200 and res.json()["summary"] != BAD_TEXT
        res = client.post(f"/reports/{report_id}/ai/executive-summary", json={})
        assert res.status_code == 200, res.text
        tracing.flush()

        rejected = _wait_for(cloud, "report_summary_generation", report_id, started)
        rout = _json(rejected.output)
        print(f"\n[live] stub rejected trace={rejected.trace_id} level={rejected.level} out={rout}")
        assert rout["outcome"] == "fallback_rejected" and rout["rejected_sentences"] >= 1 and rout["rejected_reasons"]
        assert str(rejected.level).upper().endswith("WARNING") and rejected.status_message == "SUMMARY_CLAIMS_REJECTED"
        assert "global market" not in json.dumps(rejected.model_dump(), default=str)

        action = _wait_for(cloud, "report_assistant_action", report_id, started)
        aout = _json(action.output)
        print(f"[live] stub assistant trace={action.trace_id} level={action.level} out={aout}")
        assert action.metadata.get("action_type") == "executive_summary"
        assert aout["supported"] is False and aout["claim_status_counts"].get("unsupported", 0) >= 1
        assert action.status_message == "REPORT_CLAIMS_UNSUPPORTED"
        blob = json.dumps([rejected.model_dump(), action.model_dump()], default=str)
        assert "global market" not in blob and settings.langfuse_secret_key not in blob
    finally:
        app.dependency_overrides.clear()
