"""Unit tests for AnalysisPlanner. No database needed for the deterministic
path -- plan_deterministic() and the backend consistency checks only read
plain attributes off a Dataset/DatasetProfileData, so lightweight stand-ins
work fine (same approach as test_analysis_response.py's FakeAnalysis).

The AI-assisted fallback path is tested with a FakeAIProvider double, same
pattern as test_analysis.py.
"""

from dataclasses import dataclass, field

import pytest

from app.analysis.planner import AnalysisPlanner
from app.analysis.schemas import AIAnalysisPlanSuggestion
from app.analysis.types import AnalysisType, TimeGranularity
from app.schemas.profile import (
    ColumnProfile,
    DataQualityProfile,
    DatasetProfileData,
    DatasetProfileSummary,
    DateStatistics,
)


@dataclass
class FakeDataset:
    name: str = "Sales Data"
    row_count: int = 1000
    table_name: str = "souly_dataset_test"


def _col(name: str, type_: str, role: str, **kwargs) -> ColumnProfile:
    defaults = dict(
        row_count=1000, non_null_count=1000, null_count=0, null_percentage=0.0,
        unique_count=50, unique_percentage=5.0, sample_values=[],
    )
    defaults.update(kwargs)
    return ColumnProfile(name=name, type=type_, role=role, **defaults)


def _profile(columns: list[ColumnProfile], date_granularity: str | None = "monthly") -> DatasetProfileData:
    measures = [c.name for c in columns if c.role == "likely_measure"]
    dimensions = [c.name for c in columns if c.role == "likely_dimension"]
    dates = [c.name for c in columns if c.role == "date"]

    # attach date_statistics to date-role columns if not already set
    patched = []
    for c in columns:
        if c.role == "date" and c.date_statistics is None:
            c = c.model_copy(update={"date_statistics": DateStatistics(
                min_date="2024-01-01", max_date="2024-12-31", distinct_dates=365,
                likely_granularity=date_granularity,
            )})
        patched.append(c)

    return DatasetProfileData(
        dataset=DatasetProfileSummary(
            rows=1000, columns=len(patched),
            numeric_columns=len(measures), categorical_columns=len(dimensions),
            date_columns=len(dates), boolean_columns=0,
            missing_value_count=0, duplicate_row_count=0,
            likely_measures=measures, likely_dimensions=dimensions,
            likely_date_columns=dates, likely_identifiers=[],
        ),
        quality=DataQualityProfile(missing_values=0, duplicate_rows=0, duplicate_percentage=0.0),
        column_profiles=patched,
        generated_at="2026-01-01T00:00:00+00:00",
    )


@pytest.fixture()
def sales_profile() -> DatasetProfileData:
    return _profile([
        _col("order_date", "date", "date"),
        _col("region", "string", "likely_dimension"),
        _col("product", "string", "likely_dimension"),
        _col("revenue", "float", "likely_measure"),
        _col("cost", "float", "likely_measure"),
    ])


@pytest.fixture()
def planner() -> AnalysisPlanner:
    return AnalysisPlanner(provider=None)


# ------------------------------------------------------------------------- KPI


def test_kpi_classification(planner, sales_profile):
    plan = planner.plan_deterministic("What is total revenue?", sales_profile)
    assert plan is not None
    assert plan.analysis_type == AnalysisType.KPI
    assert plan.metric_columns == ["revenue"]
    assert 0.0 <= plan.confidence <= 1.0


# --------------------------------------------------------------------- ranking


def test_ranking_classification(planner, sales_profile):
    plan = planner.plan_deterministic("Which product sold the most?", sales_profile)
    assert plan is not None
    assert plan.analysis_type == AnalysisType.RANKING
    assert plan.group_by_columns == ["product"]
    assert plan.sort_direction == "desc"
    assert plan.limit == 1


def test_ranking_ascending_for_lowest(planner, sales_profile):
    plan = planner.plan_deterministic("Which region had the lowest revenue?", sales_profile)
    assert plan.analysis_type == AnalysisType.RANKING
    assert plan.sort_direction == "asc"


def test_ranking_uses_named_categorical_column_not_first_dimension(planner):
    """Live QA regression: in a small dataset `product` profiled as
    "categorical" (not likely_dimension) and the planner silently grouped
    by `month`, answering a different question."""
    profile = _profile([
        _col("month", "string", "likely_dimension", unique_count=2),
        _col("product", "string", "categorical", unique_count=3),
        _col("region", "string", "categorical", unique_count=3),
        _col("revenue", "integer", "likely_measure"),
        _col("orders", "integer", "likely_measure"),
    ])
    plan = planner.plan_deterministic("Which product has the highest revenue?", profile)
    assert plan is not None
    assert plan.group_by_columns == ["product"]
    assert plan.metric_columns == ["revenue"]


def test_ranking_never_substitutes_when_named_column_is_not_groupable(planner):
    profile = _profile([
        _col("month", "string", "likely_dimension", unique_count=2),
        _col("customer_note", "string", "text", unique_count=900),
        _col("revenue", "integer", "likely_measure"),
    ])
    # Names a real column the deterministic path can't group by: defer to the
    # AI planner (None) instead of quietly answering "by month".
    assert planner.plan_deterministic("Which customer note has the highest revenue?", profile) is None


def test_ranking_top_n_extracted(planner, sales_profile):
    plan = planner.plan_deterministic("Which are the top 5 products by revenue?", sales_profile)
    assert plan.analysis_type == AnalysisType.RANKING
    assert plan.limit == 5


# ----------------------------------------------------------------------- trend


def test_trend_classification(planner, sales_profile):
    plan = planner.plan_deterministic("Show monthly revenue.", sales_profile)
    assert plan is not None
    assert plan.analysis_type == AnalysisType.TREND
    assert plan.time_column == "order_date"
    assert plan.time_granularity == TimeGranularity.MONTH


def test_trend_yearly_granularity_explicit(planner, sales_profile):
    plan = planner.plan_deterministic("Show yearly revenue.", sales_profile)
    assert plan.time_granularity == TimeGranularity.YEAR


def test_trend_granularity_inferred_from_profile_when_unspecified(planner, sales_profile):
    plan = planner.plan_deterministic("Show revenue over time.", sales_profile)
    assert plan.analysis_type == AnalysisType.TREND
    # not stated in the question -> inferred from the profile's own computed
    # granularity ("monthly" in the fixture), not guessed blindly
    assert plan.time_granularity == TimeGranularity.MONTH


# ------------------------------------------------------------------- comparison


def test_comparison_classification_with_years(planner, sales_profile):
    plan = planner.plan_deterministic("Compare revenue between 2024 and 2025.", sales_profile)
    assert plan is not None
    assert plan.analysis_type == AnalysisType.COMPARISON
    assert plan.comparison_period == "year"
    assert plan.supported is True


def test_ambiguous_comparison_needs_clarification(planner, sales_profile):
    plan = planner.plan_deterministic("Compare performance.", sales_profile)
    assert plan is not None
    assert plan.needs_clarification is True
    assert plan.clarification_question


# ----------------------------------------------------------------- distribution


def test_distribution_classification(planner, sales_profile):
    plan = planner.plan_deterministic("What is the distribution of revenue?", sales_profile)
    assert plan is not None
    assert plan.analysis_type == AnalysisType.DISTRIBUTION
    assert plan.metric_columns == ["revenue"]


# ------------------------------------------------------------------------- driver


def test_driver_analysis_never_claims_a_cause(planner, sales_profile):
    plan = planner.plan_deterministic("Why did revenue decline?", sales_profile)
    assert plan is not None
    assert plan.analysis_type == AnalysisType.DRIVER_ANALYSIS
    assert plan.candidate_dimensions  # candidates only, never a stated cause
    assert "caused" not in (plan.clarification_question or "").lower()
    # the plan object itself must never contain a causal claim
    assert plan.supported is True


# -------------------------------------------------------------- missing column


def test_reconcile_recognizes_derivable_metric(planner, sales_profile):
    from app.analysis.schemas import AnalysisPlan

    raw_plan = AnalysisPlan(
        analysis_type=AnalysisType.KPI, confidence=0.7, question="What is total profit?",
        metric_columns=["profit"],
    )
    reconciled = planner._reconcile_with_dataset(raw_plan, sales_profile)
    assert reconciled.supported is True
    profit_req = next(r for r in reconciled.required_columns if r.name == "profit")
    assert profit_req.exists is False
    assert profit_req.derived is True
    assert profit_req.derivation == "revenue - cost"


def test_reconcile_rejects_column_that_cannot_be_derived(planner, sales_profile):
    from app.analysis.schemas import AnalysisPlan

    raw_plan = AnalysisPlan(
        analysis_type=AnalysisType.KPI, confidence=0.7, question="What is customer satisfaction?",
        metric_columns=["customer_satisfaction"],
    )
    reconciled = planner._reconcile_with_dataset(raw_plan, sales_profile)
    assert reconciled.supported is False
    assert reconciled.needs_clarification is True
    assert "customer_satisfaction" in reconciled.clarification_question


# --------------------------------------------------------------- invalid plan


def test_backend_rejects_plan_with_unknown_column(planner, sales_profile):
    from app.analysis.schemas import AnalysisPlan

    plan_with_fake_column = AnalysisPlan(
        analysis_type=AnalysisType.RANKING, confidence=0.9, question="...",
        metric_columns=["revenue"], group_by_columns=["unknown_column"],
    )
    reconciled = planner._reconcile_with_dataset(plan_with_fake_column, sales_profile)
    assert reconciled.supported is False
    assert reconciled.needs_clarification is True


# ---------------------------------------------------------------- no fabrication


def test_plan_never_invents_columns_not_in_profile(planner, sales_profile):
    plan = planner.plan_deterministic("What is total revenue?", sales_profile)
    profile_columns = {c.name for c in sales_profile.column_profiles}
    for col in plan.metric_columns + plan.group_by_columns:
        assert col in profile_columns


# -------------------------------------------------------------------- AI-assisted


class _FakePlannerProvider:
    def __init__(self, suggestion: AIAnalysisPlanSuggestion | None = None, exception: Exception | None = None):
        self._suggestion = suggestion
        self._exception = exception
        self.last_user_prompt: str | None = None

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        self.last_user_prompt = user_prompt
        if self._exception:
            raise self._exception
        return self._suggestion


@pytest.mark.asyncio
async def test_ai_assisted_fallback_for_unclassifiable_question(sales_profile):
    fake_provider = _FakePlannerProvider(
        suggestion=AIAnalysisPlanSuggestion(
            analysis_type=AnalysisType.SEGMENTATION, confidence=0.7,
            group_by_columns=["region"], metric_columns=["revenue"],
        )
    )
    planner = AnalysisPlanner(provider=fake_provider)
    dataset = FakeDataset()

    # A question with no deterministic keyword match at all.
    plan = await planner.plan("Break down performance across groups", dataset, sales_profile)
    assert plan.analysis_type == AnalysisType.SEGMENTATION
    assert plan.supported is True


@pytest.mark.asyncio
async def test_ai_provider_failure_during_planning_preserves_error_classification(sales_profile):
    from app.ai.provider import AITimeoutError

    fake_provider = _FakePlannerProvider(exception=AITimeoutError())
    planner = AnalysisPlanner(provider=fake_provider)
    dataset = FakeDataset()

    # A provider outage must not be disguised as a user clarification: the
    # classified AI error propagates so the caller can record it precisely.
    with pytest.raises(AITimeoutError) as info:
        await planner.plan("Some totally unclassifiable free-form question here", dataset, sales_profile)
    assert info.value.code == "AI_TIMEOUT"


@pytest.mark.asyncio
async def test_no_provider_and_unclassifiable_question_yields_clarification():
    planner = AnalysisPlanner(provider=None)
    dataset = FakeDataset()
    profile = _profile([_col("x", "string", "text")])

    plan = await planner.plan("Some totally unclassifiable free-form question here", dataset, profile)
    assert plan.needs_clarification is True


# -------------------------------------------------------------- dataset isolation


def test_planning_only_uses_the_given_profile(planner):
    profile_a = _profile([_col("secret_a", "float", "likely_measure")])
    profile_b = _profile([_col("secret_b", "float", "likely_measure")])

    plan_a = planner.plan_deterministic("What is total secret_a?", profile_a)
    plan_b = planner.plan_deterministic("What is total secret_b?", profile_b)

    assert plan_a.metric_columns == ["secret_a"]
    assert plan_b.metric_columns == ["secret_b"]
    # planning against profile_a must never reference profile_b's column, and vice versa
    assert "secret_b" not in plan_a.metric_columns
    assert "secret_a" not in plan_b.metric_columns
