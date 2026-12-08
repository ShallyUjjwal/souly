"""AI report-quality regression tests (synthetic data, scripted AI providers).

Defect 1: an executive summary may not assert unsupported market-size,
period, trend, forecast or causal claims, even when it contains no number.
Defect 2: every grouping dimension a question asks for must reach the
generated SQL; an omission is refused (needs_clarification), never answered
with a silently narrower result.
"""

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import get_ai_provider
from app.analysis.conformance import check_plan_conformance
from app.analysis.planner import AnalysisPlanner
from app.analysis.schemas import AIAnalysisPlanSuggestion, AnalysisPlan, PlanConstraint
from app.analysis.types import AnalysisType
from app.dependencies import get_db
from app.insights.evidence import build_summary_evidence, unsupported_summary_claims
from app.main import app
from app.schemas.analysis import SQLGenerationResult
from app.schemas.analysis_result import AnalysisResult
from app.services.ingestion_service import DatasetIngestionService
from tests.test_analysis import FakeAIProvider
from tests.test_report_ai_assistant import (  # noqa: F401  (fixtures)
    _AI_HOLDER,
    ScriptedAssistantAI,
    api,
    dataset,
    report_with_analysis,
)

CSV = b"region,product,revenue\nNorth,A,100\nNorth,B,300\nSouth,A,200\nSouth,B,400\n"
Q = "What is the average revenue by product and region?"

pytestmark = pytest.mark.usefixtures("db_engine")


@pytest.fixture()
def ds(db_session):
    return DatasetIngestionService(db_session).ingest("sales.csv", CSV)


def _ask(db_session, ds, question, sql, plan=None):
    def _override():
        yield db_session

    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="aggregation", confidence=0.9, sql=sql
        ),
        plan_suggestion=plan,
    )
    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_ai_provider] = lambda: fake
    try:
        client = TestClient(app, raise_server_exceptions=False)
        return client.post("/analysis/query", json={"dataset_id": str(ds.id), "question": question}).json()
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_ai_provider, None)


def _plan(groups):
    return AIAnalysisPlanSuggestion(
        analysis_type="aggregation", confidence=0.9, metric_columns=["revenue"], group_by_columns=groups
    )


# ------------------------------------------------------- multi-dimension grouping


def test_sql_dropping_a_requested_dimension_is_refused(db_session, ds):
    t = ds.table_name
    r = _ask(db_session, ds, Q, f'SELECT region, AVG(revenue) AS a FROM "{t}" GROUP BY region', _plan(["product", "region"]))
    assert r["status"] == "needs_clarification"
    assert "product" in (r.get("clarification_question") or "")
    assert not (r.get("result") or {}).get("rows")


def test_planner_dropping_a_requested_dimension_is_repaired_then_enforced(db_session, ds):
    t = ds.table_name
    r = _ask(db_session, ds, Q, f'SELECT region, AVG(revenue) AS a FROM "{t}" GROUP BY region', _plan(["region"]))
    assert r["status"] == "needs_clarification"
    assert set(r["plan"]["group_by_columns"]) == {"product", "region"}


def test_all_requested_dimensions_in_sql_completes(db_session, ds):
    t = ds.table_name
    r = _ask(
        db_session, ds, Q,
        f'SELECT product, region, AVG(revenue) AS a FROM "{t}" GROUP BY product, region',
        _plan(["product", "region"]),
    )
    assert r["status"] == "completed"
    assert r["result"]["row_count"] == 4


def test_group_by_ordinals_and_aliases_satisfy_the_check(db_session, ds):
    t = ds.table_name
    for sql in (
        f'SELECT product, region, AVG(revenue) AS a FROM "{t}" GROUP BY 1, 2',
        f'SELECT product AS p, region AS r, AVG(revenue) AS a FROM "{t}" GROUP BY p, r',
    ):
        r = _ask(db_session, ds, Q, sql, _plan(["product", "region"]))
        assert r["status"] == "completed", sql


def test_ranking_question_naming_two_dimensions_requires_both(db_session, ds):
    t = ds.table_name
    r = _ask(
        db_session, ds, "Which product and region has the highest revenue?",
        f'SELECT region, SUM(revenue) AS total FROM "{t}" GROUP BY region ORDER BY total DESC LIMIT 1',
    )
    assert r["status"] == "needs_clarification"
    assert set(r["plan"]["group_by_columns"]) == {"product", "region"}


def test_unresolvable_dimension_explains_the_limitation(db_session, ds):
    t = ds.table_name
    fake_sql = f'SELECT region, AVG(revenue) AS a FROM "{t}" GROUP BY region'
    r = _ask(db_session, ds, "What is the average revenue by region and country?", fake_sql, _plan(["region"]))
    assert r["status"] == "needs_clarification"
    assert "country" in (r.get("clarification_question") or "").lower()


def test_filter_column_after_for_is_not_treated_as_grouping(db_session, ds):
    t = ds.table_name
    r = _ask(
        db_session, ds, "What is the average revenue by region for product A?",
        f"SELECT region, AVG(revenue) AS a FROM \"{t}\" WHERE product = 'A' GROUP BY region",
        _plan(["region"]),
    )
    assert r["status"] == "completed"


def test_conformance_unit_grouping_cases():
    plan = AnalysisPlan(
        analysis_type=AnalysisType.AGGREGATION,
        confidence=0.9,
        question=Q,
        constraints=[
            PlanConstraint(kind="grouping", description="results grouped by product", column="product"),
            PlanConstraint(kind="grouping", description="results grouped by region", column="region"),
        ],
    )
    assert check_plan_conformance(plan, 'SELECT product, region, AVG(r) FROM t GROUP BY product, region') == []
    missing = check_plan_conformance(plan, "SELECT region, AVG(r) FROM t GROUP BY region")
    assert len(missing) == 1 and "product" in missing[0]
    # selected but not grouped is not a grouping
    assert check_plan_conformance(plan, "SELECT product, region, AVG(r) FROM t GROUP BY region")


def test_planner_deterministic_grouping_extraction_is_ordered_and_scoped(db_session, ds):
    from app.analysis.planner import requested_grouping
    from app.schemas.profile import DatasetProfileData
    from app.models import DatasetProfile

    record = db_session.query(DatasetProfile).filter_by(dataset_id=ds.id).one()
    profile = DatasetProfileData.model_validate(record.profile_data)
    cols, unresolved, _ambiguous = requested_grouping("average revenue by region and product", profile)
    assert [c.name for c in cols] == ["region", "product"] and unresolved == []
    cols, _, _ = requested_grouping("average revenue by region for product A", profile)
    assert [c.name for c in cols] == ["region"]
    assert AnalysisPlanner  # imported for planner-path coverage above


# ------------------------------------------------------------ summary claim gate

_RESULT = AnalysisResult.model_validate({
    "columns": [{"name": "region", "type": "string"}, {"name": "revenue", "type": "numeric"}],
    "rows": [{"region": "North", "revenue": 700}, {"region": "South", "revenue": 150}],
    "row_count": 2,
    "truncated": False,
})
_EVIDENCE = build_summary_evidence([(_RESULT, "What is revenue by region?")])

UNSUPPORTED = [
    "North is a small part of a global market worth billions.",
    "Revenue grew in 2024 compared with 2023.",
    "Revenue was 700 in the last quarter.",
    "North generated 700 in the fiscal year ending December.",
    "Revenue shows a strong upward trend.",
    "Growth is expected to continue next year.",
    "North leads because of seasonal demand.",
    "Revenue reached 12.4M.",
]
SUPPORTED = [
    "North generated 700 in revenue, ahead of South at 150.",
    "North leads on revenue.",
    "North accounts for most of the revenue across 2 regions.",
    "The evidence is limited to two regions, so no wider conclusion is drawn.",
]


@pytest.mark.parametrize("text", UNSUPPORTED)
def test_gate_rejects_unsupported_claims(text):
    assert unsupported_summary_claims(text, _EVIDENCE), text


@pytest.mark.parametrize("text", SUPPORTED)
def test_gate_keeps_supported_claims_and_values(text):
    assert unsupported_summary_claims(text, _EVIDENCE) == [], text


def test_gate_allows_year_present_in_verified_data():
    result = AnalysisResult.model_validate({
        "columns": [{"name": "order_date", "type": "date"}, {"name": "revenue", "type": "numeric"}],
        "rows": [{"order_date": "2024-01-01", "revenue": 100}, {"order_date": "2024-02-01", "revenue": 150}],
        "row_count": 2,
        "truncated": False,
    })
    evidence = build_summary_evidence([(result, "Revenue trend")])
    assert evidence.has_trend_evidence
    assert unsupported_summary_claims("Revenue rose from 100 to 150 in 2024.", evidence) == []
    assert unsupported_summary_claims("Revenue was 100 in 2019.", evidence)


@pytest.mark.parametrize("text", UNSUPPORTED[:7])
def test_assistant_summary_flags_unsupported_claims(api, report_with_analysis, text):
    _AI_HOLDER["ai"] = ScriptedAssistantAI(result={"text": text, "source_analysis_ids": []})
    res = api.post(f"/reports/{report_with_analysis['id']}/ai/executive-summary", json={}).json()
    assert res["result"]["supported"] is False


def test_assistant_summary_keeps_correct_text(api, report_with_analysis):
    text = "North generated 700 in revenue, more than South and East (150 each)."
    _AI_HOLDER["ai"] = ScriptedAssistantAI(result={"text": text, "source_analysis_ids": []})
    res = api.post(f"/reports/{report_with_analysis['id']}/ai/executive-summary", json={}).json()
    assert res["result"]["supported"] is True


@pytest.mark.parametrize("text", UNSUPPORTED[:7])
def test_generate_summary_never_ships_unsupported_text(api, report_with_analysis, text):
    _AI_HOLDER["ai"] = ScriptedAssistantAI(result={"summary": text, "limitations": []})
    res = api.post(f"/reports/{report_with_analysis['id']}/generate-summary", json={}).json()
    assert res["summary"] != text


def test_generate_summary_keeps_correct_text(api, report_with_analysis):
    text = "North generated 700 in revenue, more than South and East (150 each)."
    _AI_HOLDER["ai"] = ScriptedAssistantAI(result={"summary": text, "limitations": []})
    res = api.post(f"/reports/{report_with_analysis['id']}/generate-summary", json={}).json()
    assert res["summary"] == text
    assert "Date:" not in (_AI_HOLDER["ai"].last_user_prompt or "")


def test_conformance_accepts_qualified_multi_table_grouping_column():
    """Multi-table plans qualify columns ("Customers.region"); SQL aliases the
    table ("c.region"). Grouping by the bare column satisfies the constraint."""
    plan = AnalysisPlan(
        analysis_type=AnalysisType.AGGREGATION,
        confidence=0.9,
        question="revenue by customer region",
        constraints=[PlanConstraint(kind="grouping", description="results grouped by Customers.region", column="Customers.region")],
    )
    joined = "SELECT c.region, SUM(o.revenue) FROM orders o JOIN customers c ON o.cid = c.cid GROUP BY c.region"
    assert check_plan_conformance(plan, joined) == []
    assert check_plan_conformance(plan, "SELECT SUM(o.revenue) FROM orders o JOIN customers c ON o.cid = c.cid GROUP BY o.cid")


def test_requested_grouping_matches_bare_name_of_qualified_column():
    from app.analysis.planner import _column_is_named
    from app.schemas.profile import ColumnProfile

    col = ColumnProfile.model_construct(name="Customers.region", role="likely_dimension")
    assert _column_is_named("revenue by customer region", col) is not None
    assert _column_is_named("revenue by product", col) is None


# ------------------------------------------------ live-verification false positives

HONEST = [
    "The analysis is limited to a single snapshot of regional revenue and does not include temporal trends.",
    "No trend can be drawn because the data has no time dimension.",
    "North accounted for 700 of the revenue, and East accounted for 150.",
    "The East region accounted for roughly 150 in revenue.",
]
STILL_UNSUPPORTED = [
    "Revenue shows an upward trend across the regions.",
    "North leads, but the trend is rising and growth is accelerating.",
    "Delivery delays accounted for the decline in North.",
    "The weak result was caused by seasonal demand.",
]


@pytest.mark.parametrize("text", HONEST)
def test_gate_keeps_honest_limitation_and_share_statements(text):
    assert unsupported_summary_claims(text, _EVIDENCE) == [], text


@pytest.mark.parametrize("text", STILL_UNSUPPORTED)
def test_gate_still_rejects_real_trend_and_causal_claims(text):
    assert unsupported_summary_claims(text, _EVIDENCE), text


def test_causal_check_treats_accounted_for_share_as_non_causal_only_with_a_number():
    from app.insights.evidence import causal_claims_are_qualified

    assert causal_claims_are_qualified("North accounted for 73.68% of total revenue.")
    assert not causal_claims_are_qualified("The decline was accounted for by delivery delays.")
