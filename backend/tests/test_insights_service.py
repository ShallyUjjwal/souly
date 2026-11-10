"""Unit tests for InsightService. No database needed -- it only operates on an
already-built AnalysisResult, a plain Dataset-shaped object, and a mocked AI
provider. Never calls the real AI API.
"""

from dataclasses import dataclass

import pytest

from app.ai.provider import AIProvider, AIProviderError, AIResponseError, AITimeoutError
from app.analysis.schemas import AnalysisPlan
from app.analysis.types import AnalysisType
from app.insights.insight_service import InsightService
from app.insights.schemas import AIInsightResponse, AIInsightSuggestion, AIPossibleDriverSuggestion
from app.schemas.analysis_result import AnalysisResult, ResultColumn


@dataclass
class FakeDataset:
    name: str = "Sales Data"
    row_count: int = 1000


class FakeInsightProvider(AIProvider):
    def __init__(self, response: AIInsightResponse | None = None, exception: Exception | None = None):
        self._response = response
        self._exception = exception
        self.last_user_prompt: str | None = None
        self.call_count = 0

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        self.call_count += 1
        self.last_user_prompt = user_prompt
        if self._exception is not None:
            raise self._exception
        assert response_model is AIInsightResponse
        return self._response


def _trend_result() -> AnalysisResult:
    return AnalysisResult(
        columns=[ResultColumn(name="quarter", type="date"), ResultColumn(name="revenue", type="numeric")],
        rows=[{"quarter": "2024-04-01", "revenue": "520000"}, {"quarter": "2024-07-01", "revenue": "424000"}],
        row_count=2,
        truncated=False,
    )


@pytest.mark.asyncio
async def test_valid_structured_output_produces_key_insight():
    response = AIInsightResponse(
        summary="Revenue decreased by 18.5% from Q2 to Q3.",
        insights=[
            AIInsightSuggestion(
                type="change", title="Revenue declined",
                statement="Revenue decreased by 18.5% from Q2 to Q3.",
                evidence_columns=["revenue", "quarter"], confidence=0.95,
            )
        ],
        possible_drivers=[], limitations=[],
    )
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question="Why did revenue fall?", analysis_type="trend", confidence=0.9, plan=None,
        dataset=FakeDataset(), sql="SELECT quarter, revenue FROM t", result=_trend_result(), visualization=None,
    )
    assert result.generated is True
    assert len(result.key_insights) == 1
    assert result.key_insights[0].type == "change"
    assert result.summary == "Revenue decreased by 18.5% from Q2 to Q3."


@pytest.mark.asyncio
async def test_invented_column_is_rejected_not_returned():
    response = AIInsightResponse(
        summary="Revenue decreased by 18.5% from Q2 to Q3.",
        insights=[
            AIInsightSuggestion(
                type="observation", title="x", statement="Customer satisfaction dropped.",
                evidence_columns=["customer_satisfaction"], confidence=0.9,
            )
        ],
        possible_drivers=[], limitations=[],
    )
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question="Why?", analysis_type="trend", confidence=0.9, plan=None,
        dataset=FakeDataset(), sql="SELECT ...", result=_trend_result(), visualization=None,
    )
    assert result.key_insights == []


@pytest.mark.asyncio
async def test_invented_number_is_rejected_not_returned():
    response = AIInsightResponse(
        summary="Revenue decreased by 45% from Q2 to Q3.",  # fabricated -- real change is -18.46%
        insights=[
            AIInsightSuggestion(
                type="change", title="x", statement="Revenue dropped by 45%.",
                evidence_columns=["revenue"], confidence=0.9,
            )
        ],
        possible_drivers=[], limitations=[],
    )
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question="Why?", analysis_type="trend", confidence=0.9, plan=None,
        dataset=FakeDataset(), sql="SELECT ...", result=_trend_result(), visualization=None,
    )
    assert result.key_insights == []
    # The fabricated summary must not be passed through either -- falls back
    # to a deterministic, result-derived summary instead.
    assert "45" not in result.summary


@pytest.mark.asyncio
async def test_unsupported_causal_claim_kept_as_possible_driver_with_limitation():
    """A causal-sounding statement is allowed through possible_drivers (that's
    what the category is for), but must always carry a limitation making clear
    it is an association, not a proven cause, and its confidence is capped."""
    response = AIInsightResponse(
        summary="Revenue decreased by 18.5% from Q2 to Q3.",
        insights=[],
        possible_drivers=[
            AIPossibleDriverSuggestion(
                title="Regional concentration",
                statement="The decline is concentrated in the West region.",
                evidence_columns=["revenue"], confidence=0.99,
            )
        ],
        limitations=[],
    )
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question="Why did revenue fall?", analysis_type="driver_analysis", confidence=0.9, plan=None,
        dataset=FakeDataset(), sql="SELECT ...", result=_trend_result(), visualization=None,
    )
    assert len(result.possible_drivers) == 1
    driver = result.possible_drivers[0]
    assert driver.confidence <= 0.75  # never "certain", regardless of what the LLM reported
    assert any("association" in lim.lower() for lim in driver.limitations)
    assert any("association" in lim.lower() for lim in result.limitations)


@pytest.mark.asyncio
async def test_low_confidence_skips_llm_call_entirely():
    provider = FakeInsightProvider(response=AIInsightResponse(summary="x"))
    service = InsightService(provider)
    result = await service.generate_insights(
        question="x", analysis_type="trend", confidence=0.1, plan=None,
        dataset=FakeDataset(), sql="SELECT ...", result=_trend_result(), visualization=None,
    )
    assert result.generated is False
    assert provider.call_count == 0


@pytest.mark.asyncio
async def test_empty_result_skips_llm_call_and_never_invents_insights():
    empty = AnalysisResult(columns=[ResultColumn(name="revenue", type="numeric")], rows=[], row_count=0, truncated=False)
    provider = FakeInsightProvider(response=AIInsightResponse(summary="x"))
    service = InsightService(provider)
    result = await service.generate_insights(
        question="x", analysis_type="kpi", confidence=0.9, plan=None,
        dataset=FakeDataset(), sql="SELECT ...", result=empty, visualization=None,
    )
    assert result.generated is True
    assert result.summary == "No matching records were found."
    assert result.key_insights == []
    assert result.possible_drivers == []
    assert provider.call_count == 0


@pytest.mark.asyncio
async def test_truncated_result_adds_limitation():
    truncated_result = AnalysisResult(
        columns=[ResultColumn(name="quarter", type="date"), ResultColumn(name="revenue", type="numeric")],
        rows=[{"quarter": "2024-04-01", "revenue": "520000"}, {"quarter": "2024-07-01", "revenue": "424000"}],
        row_count=2, truncated=True,
    )
    response = AIInsightResponse(summary="Revenue decreased by 18.5% from Q2 to Q3.", insights=[], possible_drivers=[], limitations=[])
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question="x", analysis_type="trend", confidence=0.9, plan=None,
        dataset=FakeDataset(), sql="SELECT ...", result=truncated_result, visualization=None,
    )
    assert any("truncated" in lim.lower() for lim in result.limitations)


@pytest.mark.parametrize("exception", [AITimeoutError(), AIProviderError(), AIResponseError()])
@pytest.mark.asyncio
async def test_provider_failures_produce_graceful_fallback(exception):
    service = InsightService(FakeInsightProvider(exception=exception))
    result = await service.generate_insights(
        question="x", analysis_type="trend", confidence=0.9, plan=None,
        dataset=FakeDataset(), sql="SELECT ...", result=_trend_result(), visualization=None,
    )
    assert result.generated is False
    assert result.key_insights == []
    assert result.possible_drivers == []
    # The underlying (deterministic) analysis is still usable/summarized.
    assert result.summary is not None


@pytest.mark.asyncio
async def test_suggested_analyses_derived_from_unanalyzed_candidate_dimensions():
    plan = AnalysisPlan(
        analysis_type=AnalysisType.DRIVER_ANALYSIS, confidence=0.5, question="Why did revenue decline?",
        candidate_dimensions=["region", "product_category"], candidate_metrics=["revenue"],
        group_by_columns=[],  # neither candidate dimension was actually analyzed
    )
    response = AIInsightResponse(summary="Revenue decreased by 18.5% from Q2 to Q3.", insights=[], possible_drivers=[], limitations=[])
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question="Why did revenue decline?", analysis_type="driver_analysis", confidence=0.9, plan=plan,
        dataset=FakeDataset(), sql="SELECT ...", result=_trend_result(), visualization=None,
    )
    assert len(result.suggested_analyses) == 2
    suggested_dims = {s.reason for s in result.suggested_analyses}
    assert any("Region" in r for r in suggested_dims)
    assert any("Product Category" in r for r in suggested_dims)
    # Never executed automatically -- just a question + reason + type.
    for s in result.suggested_analyses:
        assert s.analysis_type == AnalysisType.DRIVER_ANALYSIS


def _profile(dimensions=("region", "channel"), dates=("order_date",), measures=("revenue",), extra=()):
    """Duck-typed DatasetProfileData: only the attributes follow-up derivation reads."""
    from types import SimpleNamespace

    names = [*dimensions, *dates, *measures, *extra]
    return SimpleNamespace(
        column_profiles=[SimpleNamespace(name=n) for n in names],
        dataset=SimpleNamespace(
            likely_dimensions=list(dimensions), likely_date_columns=list(dates), likely_measures=list(measures)
        ),
    )


async def _suggestions_for(plan, profile=None):
    response = AIInsightResponse(summary="ok", insights=[], possible_drivers=[], limitations=[])
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question=plan.question, analysis_type=plan.analysis_type.value, confidence=0.9, plan=plan,
        dataset=FakeDataset(), sql="SELECT ...", result=_trend_result(), visualization=None, profile=profile,
    )
    return result.suggested_analyses


@pytest.mark.asyncio
async def test_kpi_gets_profile_grounded_follow_ups():
    plan = AnalysisPlan(
        analysis_type=AnalysisType.KPI, confidence=0.9, question="What is total revenue?",
        metric_columns=["revenue"],
    )
    suggestions = await _suggestions_for(plan, _profile())
    questions = [s.question for s in suggestions]
    assert questions[0] == "How has revenue changed over time by order date?"
    assert suggestions[0].analysis_type == AnalysisType.TREND
    assert "What is revenue by region?" in questions
    assert "What is revenue by channel?" in questions
    assert len(suggestions) <= 3


@pytest.mark.asyncio
async def test_follow_ups_skip_already_analyzed_dimensions_and_time():
    plan = AnalysisPlan(
        analysis_type=AnalysisType.TREND, confidence=0.9, question="Monthly revenue by region",
        metric_columns=["revenue"], group_by_columns=["region"], time_column="order_date",
    )
    questions = [s.question for s in await _suggestions_for(plan, _profile())]
    assert not any("over time" in q for q in questions)
    assert "What is revenue by region?" not in questions
    assert "What is revenue by channel?" in questions
    assert "Which region has the highest revenue?" in questions


@pytest.mark.asyncio
async def test_follow_ups_never_name_columns_outside_the_dataset():
    # The plan names a metric the dataset doesn't have (e.g. an AI slip); the
    # profile's own measure is used instead, and no invented column appears.
    plan = AnalysisPlan(
        analysis_type=AnalysisType.AGGREGATION, confidence=0.9, question="q",
        metric_columns=["profit_margin"], group_by_columns=["region"],
    )
    suggestions = await _suggestions_for(plan, _profile(dimensions=("region",), dates=()))
    text = " ".join(s.question for s in suggestions)
    assert "profit" not in text
    assert "Which region has the highest revenue?" in [s.question for s in suggestions]


@pytest.mark.asyncio
async def test_no_follow_ups_without_any_known_metric():
    plan = AnalysisPlan(analysis_type=AnalysisType.EXPLORATORY, confidence=0.9, question="q")
    assert await _suggestions_for(plan, _profile(measures=())) == []


@pytest.mark.asyncio
async def test_follow_ups_fall_back_to_plan_candidates_without_profile():
    plan = AnalysisPlan(
        analysis_type=AnalysisType.KPI, confidence=0.9, question="What is total revenue?",
        candidate_dimensions=["region"], candidate_metrics=["revenue"],
    )
    questions = [s.question for s in await _suggestions_for(plan)]
    assert questions == ["What is revenue by region?"]


@pytest.mark.asyncio
async def test_single_row_ranking_answer_keeps_supported_insight():
    """Live regression (Phase 7B): "Which region has the highest revenue?"
    answered with ORDER BY ... LIMIT 1 returns ONE row with TWO columns. That
    shape used to yield zero verified facts, so every correct insight was
    rejected."""
    response = AIInsightResponse(
        summary="South has the highest revenue at 320.",
        insights=[
            AIInsightSuggestion(
                type="ranking", title="Top region", statement="South has the highest revenue of 320.",
                evidence_columns=["region", "revenue"], confidence=0.9,
            ),
            AIInsightSuggestion(
                type="ranking", title="Fake", statement="South has revenue of 999.",
                evidence_columns=["region", "revenue"], confidence=0.9,
            ),
        ],
        possible_drivers=[], limitations=[],
    )
    one_row = AnalysisResult(
        columns=[ResultColumn(name="region", type="text"), ResultColumn(name="revenue", type="numeric")],
        rows=[{"region": "South", "revenue": "320"}], row_count=1, truncated=False,
    )
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question="Which region has the highest revenue?", analysis_type="ranking", confidence=0.9, plan=None,
        dataset=FakeDataset(), sql="SELECT ...", result=one_row, visualization=None,
    )
    statements = [i.statement for i in result.key_insights]
    assert statements == ["South has the highest revenue of 320."]
    assert result.summary == "South has the highest revenue at 320."
