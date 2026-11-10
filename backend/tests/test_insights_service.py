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


@pytest.mark.asyncio
async def test_no_suggested_analyses_for_non_driver_analysis():
    plan = AnalysisPlan(
        analysis_type=AnalysisType.KPI, confidence=0.9, question="What is total revenue?",
        candidate_dimensions=["region"],
    )
    response = AIInsightResponse(summary="Revenue decreased by 18.5% from Q2 to Q3.", insights=[], possible_drivers=[], limitations=[])
    service = InsightService(FakeInsightProvider(response=response))
    result = await service.generate_insights(
        question="What is total revenue?", analysis_type="kpi", confidence=0.9, plan=plan,
        dataset=FakeDataset(), sql="SELECT ...", result=_trend_result(), visualization=None,
    )
    assert result.suggested_analyses == []
