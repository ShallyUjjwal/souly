"""Langfuse spans for report summary generation (no network: fake client).

Rejected claims must be OBSERVABLE (outcome, reasons, WARNING level) without
ever putting the summary text or dataset values into the trace.
"""

import json

import pytest

from app.ai.provider import AIResponseError
from tests.test_langfuse_tracing import fake_langfuse  # noqa: F401  (fixture)
from tests.test_report_ai_assistant import (  # noqa: F401  (fixtures)
    _AI_HOLDER,
    ScriptedAssistantAI,
    api,
    dataset,
    report_with_analysis,
)

GOOD = "North generated 700 in revenue, more than South and East (150 each)."
BAD = "North is a small part of a global market worth billions and growth is expected next year."


def _span(client, name):
    found = [s for s in client.spans if s.name == name]
    assert found, [s.name for s in client.spans]
    return found[-1]


def _everything_sent(span) -> str:
    return json.dumps([span.kwargs, span.updates], default=str)


def test_summary_accepted_is_traced_without_text(api, report_with_analysis, fake_langfuse):
    _AI_HOLDER["ai"] = ScriptedAssistantAI(result={"summary": GOOD, "limitations": []})
    api.post(f"/reports/{report_with_analysis['id']}/generate-summary", json={})
    span = _span(fake_langfuse, "report_summary_generation")
    output = next(u["output"] for u in span.updates if "output" in u)
    assert output["outcome"] == "ai_accepted" and output["summary_chars"] == len(GOOD)
    assert "North generated" not in _everything_sent(span)


def test_rejected_summary_is_observable_with_reasons_and_warning(api, report_with_analysis, fake_langfuse):
    _AI_HOLDER["ai"] = ScriptedAssistantAI(result={"summary": BAD, "limitations": []})
    api.post(f"/reports/{report_with_analysis['id']}/generate-summary", json={})
    span = _span(fake_langfuse, "report_summary_generation")
    output = next(u["output"] for u in span.updates if "output" in u)
    assert output["outcome"] == "fallback_rejected"
    assert output["rejected_sentences"] >= 1 and output["rejected_reasons"]
    assert any(u.get("level") == "WARNING" and u.get("status_message") == "SUMMARY_CLAIMS_REJECTED" for u in span.updates)
    assert "global market" not in _everything_sent(span)


def test_ai_failure_fallback_is_traced(api, report_with_analysis, fake_langfuse):
    _AI_HOLDER["ai"] = ScriptedAssistantAI(exception=AIResponseError())
    api.post(f"/reports/{report_with_analysis['id']}/generate-summary", json={})
    span = _span(fake_langfuse, "report_summary_generation")
    output = next(u["output"] for u in span.updates if "output" in u)
    assert output["outcome"] == "fallback_ai_unavailable" and output["error_code"] == "AI_INVALID_RESPONSE"


def test_assistant_unsupported_claims_are_traced_as_counts(api, report_with_analysis, fake_langfuse):
    _AI_HOLDER["ai"] = ScriptedAssistantAI(result={"text": GOOD + " " + BAD, "source_analysis_ids": []})
    api.post(f"/reports/{report_with_analysis['id']}/ai/executive-summary", json={})
    span = _span(fake_langfuse, "report_assistant_action")
    assert span.kwargs["metadata"]["action_type"] == "executive_summary"
    output = next(u["output"] for u in span.updates if "output" in u)
    assert output["supported"] is False and output["claim_status_counts"].get("unsupported", 0) >= 1
    assert any(u.get("status_message") == "REPORT_CLAIMS_UNSUPPORTED" for u in span.updates)
    assert "global market" not in _everything_sent(span) and "North generated" not in _everything_sent(span)


def test_untraced_when_langfuse_is_off(api, report_with_analysis):
    _AI_HOLDER["ai"] = ScriptedAssistantAI(result={"summary": GOOD, "limitations": []})
    res = api.post(f"/reports/{report_with_analysis['id']}/generate-summary", json={})
    assert res.status_code == 200 and res.json()["summary"] == GOOD
