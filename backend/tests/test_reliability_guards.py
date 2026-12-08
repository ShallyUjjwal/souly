"""Stage 2-4 reliability guards: relevance/conformance/filters/evidence.

Pure unit tests -- the deterministic planner, the plan->SQL conformance checker,
conversation filter resolution and the insight evidence gate. No database, no
provider call, no network.
"""

import asyncio
from types import SimpleNamespace

import pytest

from app.analysis.conformance import check_plan_conformance
from app.analysis.planner import AnalysisPlanner
from app.analysis.schemas import AnalysisPlan, PlanConstraint
from app.analysis.types import AnalysisType
from app.conversations.context import resolve_references
from app.conversations.schemas import ConversationReference, ResolvedConversationContext
from app.conversations.service import ConversationService
from app.insights.evidence import (
    causal_claims_are_qualified,
    count_claims_are_supported,
    extract_verified_facts,
    validate_insight_claim,
)
from app.schemas.analysis_result import AnalysisResult, ResultColumn
from app.schemas.profile import (
    ColumnProfile,
    DataQualityProfile,
    DatasetProfileData,
    DatasetProfileSummary,
    DateStatistics,
)


def _col(name: str, type_: str, role: str, unique: int = 50) -> ColumnProfile:
    return ColumnProfile(
        name=name,
        type=type_,
        role=role,
        row_count=100,
        non_null_count=100,
        null_count=0,
        null_percentage=0.0,
        unique_count=unique,
        unique_percentage=5.0,
        sample_values=[],
        date_statistics=(
            DateStatistics(
                min_date="2025-01-01",
                max_date="2025-12-31",
                distinct_dates=365,
                likely_granularity="monthly",
            )
            if role == "date"
            else None
        ),
    )


@pytest.fixture()
def profile() -> DatasetProfileData:
    columns = [
        _col("order_date", "date", "date"),
        _col("region", "string", "likely_dimension", unique=4),
        _col("product", "string", "likely_dimension", unique=8),
        _col("revenue", "float", "likely_measure"),
        _col("cost", "float", "likely_measure"),
    ]
    return DatasetProfileData(
        dataset=DatasetProfileSummary(
            rows=100,
            columns=len(columns),
            numeric_columns=2,
            categorical_columns=2,
            date_columns=1,
            boolean_columns=0,
            missing_value_count=0,
            duplicate_row_count=0,
            likely_measures=["revenue", "cost"],
            likely_dimensions=["region", "product"],
            likely_date_columns=["order_date"],
            likely_identifiers=[],
        ),
        quality=DataQualityProfile(missing_values=0, duplicate_rows=0, duplicate_percentage=0.0),
        column_profiles=columns,
        generated_at="2026-01-01T00:00:00+00:00",
    )


@pytest.fixture()
def planner() -> AnalysisPlanner:
    return AnalysisPlanner(provider=None)


# ------------------------------------------------- R3: relevance and synonyms


def test_off_topic_question_is_refused_not_answered_as_a_kpi(planner, profile):
    plan = planner.plan_deterministic("Tell me a joke.", profile)
    assert plan is not None
    assert plan.needs_clarification is True
    assert plan.supported is False
    assert plan.confidence <= 0.3


class _StubProvider:
    """Returns whatever plan suggestion the test hands it."""

    def __init__(self, suggestion):
        self._suggestion = suggestion

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        return self._suggestion


def _plan_for(question: str, profile, suggestion):
    dataset = SimpleNamespace(name="Sales", row_count=100, table_name="souly_dataset_x")
    planner = AnalysisPlanner(provider=_StubProvider(suggestion))
    return asyncio.run(planner.plan(question, dataset, profile))


def test_ai_cannot_upgrade_a_refused_question_into_an_answer(profile):
    """The relevance gate is authoritative: a confident AI plan for an
    unrelated question must not become SQL."""
    from app.analysis.schemas import AIAnalysisPlanSuggestion

    plan = _plan_for(
        "Tell me a joke.",
        profile,
        AIAnalysisPlanSuggestion(analysis_type=AnalysisType.KPI, confidence=0.95),
    )
    assert plan.needs_clarification is True
    assert plan.supported is False


def test_ai_clarification_for_a_refused_question_is_kept(profile):
    from app.analysis.schemas import AIAnalysisPlanSuggestion

    plan = _plan_for(
        "Tell me a joke.",
        profile,
        AIAnalysisPlanSuggestion(
            analysis_type=AnalysisType.EXPLORATORY,
            confidence=0.25,
            needs_clarification=True,
            clarification_question="Which metric should I look at?",
        ),
    )
    assert plan.needs_clarification is True
    assert plan.clarification_question == "Which metric should I look at?"


def test_analytical_synonym_maps_to_the_real_measure(planner, profile):
    plan = planner.plan_deterministic("How much turnover did we make?", profile)
    assert plan is not None
    assert plan.analysis_type == AnalysisType.KPI
    assert plan.metric_columns == ["revenue"]
    assert plan.needs_clarification is False


# ------------------------------------------- R4: explicit plan requirements


def _constraints(plan: AnalysisPlan, kind: str) -> list[PlanConstraint]:
    return [c for c in plan.constraints if c.kind == kind]


def test_explicit_year_becomes_a_time_period_constraint(planner, profile):
    plan = planner.plan_deterministic("What is the total revenue in 2025?", profile)
    assert plan is not None
    time_periods = _constraints(plan, "time_period")
    assert time_periods, "an explicit year must be a mandatory plan constraint"
    assert time_periods[0].column == "order_date"
    assert "2025" in time_periods[0].values


def test_between_years_becomes_a_comparison_constraint(planner, profile):
    plan = planner.plan_deterministic("Compare revenue between 2024 and 2025.", profile)
    assert plan is not None
    comparisons = _constraints(plan, "comparison")
    assert comparisons, "a requested comparison must be a mandatory constraint"
    assert {"2024", "2025"} <= set(comparisons[0].values)


def test_named_dimension_becomes_a_grouping_constraint(planner, profile):
    plan = planner.plan_deterministic("Which region had the lowest revenue?", profile)
    assert plan is not None
    groupings = _constraints(plan, "grouping")
    assert groupings, "an explicitly named dimension must be a mandatory grouping"
    assert groupings[0].column == "region"


# ------------------------------------------- R4: SQL conformance enforcement


def _plan(**kwargs) -> AnalysisPlan:
    return AnalysisPlan(analysis_type=AnalysisType.KPI, question="q", confidence=0.8, **kwargs)


def test_sql_without_the_requested_year_filter_is_rejected():
    plan = _plan(
        constraints=[
            PlanConstraint(
                kind="time_period",
                description="only 2025",
                column="order_date",
                values=["2025"],
            )
        ]
    )
    assert check_plan_conformance(plan, "SELECT SUM(revenue) AS total FROM t")
    assert check_plan_conformance(plan, "SELECT SUM(revenue) FROM t WHERE region = 'North'")
    assert check_plan_conformance(
        plan, "SELECT SUM(revenue) FROM t WHERE order_date >= DATE '2025-01-01'"
    ) == []


def test_comparison_must_apply_at_least_one_requested_period():
    """A comparison is often one range ('>= 2023-01-01 AND < 2025-01-01'), so
    both years need not appear as literal tokens -- but a query with neither
    requested period dropped the comparison entirely and must be refused."""
    plan = _plan(
        constraints=[
            PlanConstraint(
                kind="comparison",
                description="compare 2024 with 2025",
                column="order_date",
                values=["2024", "2025"],
            )
        ]
    )
    no_comparison = "SELECT SUM(revenue) FROM t"
    assert check_plan_conformance(plan, no_comparison)
    range_expression = (
        "SELECT SUM(revenue) FROM t WHERE order_date >= DATE '2023-01-01' "
        "AND order_date < DATE '2025-01-01'"
    )
    assert check_plan_conformance(plan, range_expression) == []
    explicit = (
        "SELECT EXTRACT(YEAR FROM order_date) AS year, SUM(revenue) FROM t "
        "WHERE EXTRACT(YEAR FROM order_date) IN (2024, 2025) GROUP BY year"
    )
    assert check_plan_conformance(plan, explicit) == []


def test_resolved_filter_must_appear_as_a_string_literal():
    plan = _plan(
        constraints=[
            PlanConstraint(
                kind="filter",
                description="only region='North'",
                column="region",
                values=["North"],
            )
        ]
    )
    assert check_plan_conformance(plan, "SELECT SUM(revenue) FROM t WHERE region = 'South'")
    assert check_plan_conformance(
        plan, "SELECT SUM(revenue) FROM t WHERE region = 'North'"
    ) == []


def test_requested_grouping_column_must_be_referenced():
    plan = _plan(
        constraints=[PlanConstraint(kind="grouping", description="by product", column="product")]
    )
    assert check_plan_conformance(plan, "SELECT SUM(revenue) FROM t")
    assert check_plan_conformance(
        plan, "SELECT product, SUM(revenue) FROM t GROUP BY product"
    ) == []


def test_missing_sql_is_a_violation():
    assert check_plan_conformance(_plan(), None) == ["no SQL was generated for the plan"]


# --------------------------------------- R6: structured follow-up references


def _result(rows: list[dict]) -> AnalysisResult:
    return AnalysisResult(
        columns=[ResultColumn(name="region", type="string"), ResultColumn(name="revenue", type="numeric")],
        rows=rows,
        row_count=len(rows),
        truncated=False,
    )


def _previous(result: AnalysisResult | None) -> SimpleNamespace:
    return SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        user_question="revenue by region",
        execution_status="completed",
        result_metadata={"result": result.model_dump(mode="json")} if result else {},
    )


def test_verified_dimension_value_resolves_to_a_structured_filter():
    context = resolve_references(
        "What about revenue there?",
        [_previous(_result([{"region": "North", "revenue": "250"}, {"region": "South", "revenue": "100"}]))],
    )
    assert context.resolved_filters == {"region": "North"}
    assert context.references[0].needs_clarification is False


def test_unresolvable_reference_is_clarified_instead_of_widened():
    context = resolve_references("What about revenue there?", [_previous(None)])
    assert context.references
    assert all(ref.needs_clarification for ref in context.references)
    assert context.resolved_filters == {}


def test_apply_resolved_context_carries_the_filter_as_a_constraint():
    service = ConversationService.__new__(ConversationService)
    plan = _plan()
    resolved = ResolvedConversationContext(resolved_filters={"region": "North"})
    updated = service._apply_resolved_context(plan, resolved, "What about revenue there?")
    assert updated.filters == ["region = 'North'"]
    assert [c.kind for c in updated.constraints] == ["filter"]
    assert updated.constraints[0].column == "region"


def test_ambiguous_reference_forces_clarification():
    service = ConversationService.__new__(ConversationService)
    resolved = ResolvedConversationContext(
        references=[ConversationReference(reference_type="ambiguous", confidence=0.5, needs_clarification=True)]
    )
    updated = service._apply_resolved_context(_plan(), resolved, "What about it?")
    assert updated.needs_clarification is True
    assert updated.supported is False


# ------------------------------------------------- R7/R8/R9: evidence quality


def _scalar(value: str) -> AnalysisResult:
    return AnalysisResult(
        columns=[ResultColumn(name="total_revenue", type="numeric")],
        rows=[{"total_revenue": value}],
        row_count=1,
        truncated=False,
    )


def _numbers(result: AnalysisResult) -> list[float]:
    return extract_verified_facts(result).numeric_values()


@pytest.mark.parametrize(
    ("claim", "actual"),
    [
        ("Total revenue was 20.9k.", "20900"),
        ("Total revenue was 1.2 million.", "1200000"),
        ("Total revenue was 3.5M.", "3500000"),
        ("Total revenue was 450K.", "450000"),
    ],
)
def test_abbreviated_numbers_are_parsed_and_verified(claim, actual):
    result = _scalar(actual)
    assert validate_insight_claim(
        evidence_columns=[], statement=claim, result=result, verified_values=_numbers(result)
    )


def test_abbreviated_number_that_does_not_match_the_result_is_rejected():
    result = _scalar("50000")
    assert not validate_insight_claim(
        evidence_columns=[],
        statement="Total revenue was 20.9k.",
        result=result,
        verified_values=_numbers(result),
    )


def test_category_counts_must_match_the_actual_result():
    result = _result(
        [
            {"region": "North", "revenue": "250"},
            {"region": "South", "revenue": "200"},
            {"region": "West", "revenue": "150"},
        ]
    )
    values = _numbers(result)
    assert count_claims_are_supported("Revenue is spread across 3 regions.", result, values)
    assert not count_claims_are_supported("Revenue is spread across 5 regions.", result, values)


def test_row_counts_must_match_the_actual_result():
    result = _result([{"region": "North", "revenue": "250"}, {"region": "South", "revenue": "200"}])
    values = _numbers(result)
    assert count_claims_are_supported("The result has 2 rows.", result, values)
    assert not count_claims_are_supported("The result has 7 rows.", result, values)


def test_unhedged_causal_language_is_rejected_and_hedged_language_kept():
    assert causal_claims_are_qualified("Delivery delays caused revenue to decline.") is False
    assert causal_claims_are_qualified(
        "Delivery delays may have contributed to the decline in revenue."
    )
    assert causal_claims_are_qualified("Revenue declined 18% in the third quarter.")


def test_causal_claim_is_rejected_by_the_full_insight_gate():
    result = _scalar("80650")
    assert not validate_insight_claim(
        evidence_columns=["total_revenue"],
        statement="Delivery delays caused revenue to decline.",
        result=result,
        verified_values=_numbers(result),
    )


def test_direction_is_still_enforced_after_the_new_gates():
    result = AnalysisResult(
        columns=[ResultColumn(name="month", type="date"), ResultColumn(name="revenue", type="numeric")],
        rows=[{"month": "2025-01-01", "revenue": "100"}, {"month": "2025-02-01", "revenue": "40"}],
        row_count=2,
        truncated=False,
    )
    assert not validate_insight_claim(
        evidence_columns=["revenue"],
        statement="Revenue increased this year.",
        result=result,
        verified_values=_numbers(result),
    )
