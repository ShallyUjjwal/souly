"""Orchestrates: verified result -> deterministic evidence extraction ->
deterministic calculations -> compact insight context -> LLM -> evidence
validation -> final BusinessInsightResponse.

The LLM is responsible for language, organization, explanation, and
prioritization. The backend remains responsible for numbers, data access,
calculations, evidence, and validation (see app/insights/evidence.py) -- an
insight is never included in the response just because the LLM produced it.

Security: this service never executes SQL, never touches the filesystem or
credentials, and never calls another dataset's data -- it only ever receives
an already-validated, already-executed AnalysisResult plus small pre-computed
context strings. There is no code path here that reaches the database, the
SQL executor, or any other dataset.
"""

import logging

from app.ai.provider import AIProvider, AIProviderError, AIResponseError, AITimeoutError
from app.analysis.schemas import AnalysisPlan
from app.analysis.types import AnalysisType
from app.config import get_settings
from app.insights.evidence import extract_verified_facts, validate_insight_claim
from app.insights.insight_generator import InsightGenerator
from app.insights.schemas import BusinessInsightResponse, Insight, InsightEvidence, SuggestedAnalysis
from app.models import Dataset
from app.schemas.analysis_result import AnalysisResult
from app.schemas.profile import DatasetProfileData
from app.services.analysis_response_service import generate_deterministic_summary
from app.visualization.schemas import VisualizationResponse

logger = logging.getLogger(__name__)

# AI-layer failures the insight pass can hit -- these never fail the analysis
# itself, only the (optional) insight generation. See analyst.py.
_INSIGHT_FAILURE_TYPES = (AITimeoutError, AIProviderError, AIResponseError)

_MAX_SUGGESTED_ANALYSES = 3


def _fallback_summary(result: AnalysisResult) -> str:
    return generate_deterministic_summary(result) or "The analysis completed, but no deterministic summary could be generated for this result shape."


def _confidence_cap(evidence_columns: list[str], result: AnalysisResult) -> float:
    """Confidence is capped by evidence completeness/result clarity, not just
    taken from the LLM (see the module docstring on Insight.confidence)."""
    cap = 1.0
    if not evidence_columns:
        cap = min(cap, 0.5)
    if result.truncated:
        cap = min(cap, 0.7)
    return cap


def _compact_result_representation(result: AnalysisResult, max_rows: int) -> str:
    columns = [c.name for c in result.columns]
    if result.row_count <= max_rows:
        shown = result.rows
        note = ""
    else:
        half = max(1, max_rows // 2)
        shown = result.rows[:half] + result.rows[-half:]
        note = f" ({result.row_count - len(shown)} rows omitted between the shown top/bottom rows)"
    lines = [f"columns: {columns}", f"row_count: {result.row_count}{note}", f"truncated: {result.truncated}", "rows:"]
    lines.extend(f"  {row}" for row in shown)
    return "\n".join(lines)


def _label(column: str) -> str:
    return column.replace("_", " ")


def _derive_follow_ups(plan: AnalysisPlan, profile: DatasetProfileData | None) -> list[SuggestedAnalysis]:
    """Follow-up questions for every non-driver analysis (Phase 7B).

    Deterministic, never from the LLM, and only ever naming columns that exist
    in the dataset (profile-classified, or the planner's candidates, which the
    planner already filters to real column names). Never executed
    automatically: the user decides whether to ask them.
    """
    if profile is not None:
        real = {c.name for c in profile.column_profiles}
        dimensions = [d for d in profile.dataset.likely_dimensions if d in real]
        date_columns = [d for d in profile.dataset.likely_date_columns if d in real]
        measures = [m for m in profile.dataset.likely_measures if m in real]
    else:
        real = set(plan.candidate_dimensions) | set(plan.candidate_metrics)
        dimensions, date_columns, measures = list(plan.candidate_dimensions), [], list(plan.candidate_metrics)

    metric = next((m for m in plan.metric_columns if m in real), None) or (measures[0] if measures else None)
    if metric is None:
        return []
    metric_label = _label(metric)
    analyzed = set(plan.group_by_columns)
    suggestions: list[SuggestedAnalysis] = []

    if plan.time_column is None and date_columns:
        suggestions.append(
            SuggestedAnalysis(
                question=f"How has {metric_label} changed over time by {_label(date_columns[0])}?",
                reason=f"This analysis did not look at {metric_label} over time.",
                analysis_type=AnalysisType.TREND,
            )
        )
    for dimension in dimensions:
        if dimension in analyzed:
            continue
        suggestions.append(
            SuggestedAnalysis(
                question=f"What is {metric_label} by {_label(dimension)}?",
                reason=f"{_label(dimension).title()} was not included in the current analysis.",
                analysis_type=AnalysisType.AGGREGATION,
            )
        )
    if analyzed and plan.analysis_type != AnalysisType.RANKING:
        group = _label(plan.group_by_columns[0])
        suggestions.append(
            SuggestedAnalysis(
                question=f"Which {group} has the highest {metric_label}?",
                reason=f"Ranks the {group} values from this analysis.",
                analysis_type=AnalysisType.RANKING,
            )
        )
    return suggestions[:_MAX_SUGGESTED_ANALYSES]


def _derive_suggested_analyses(
    plan: AnalysisPlan | None, profile: DatasetProfileData | None = None
) -> list[SuggestedAnalysis]:
    """Deterministic, never from the LLM: dimensions the dataset's own profile
    identified as candidates (Step 10) that were NOT actually part of this
    analysis become suggested follow-ups -- never claimed as drivers."""
    if plan is None:
        return []
    if plan.analysis_type != AnalysisType.DRIVER_ANALYSIS:
        return _derive_follow_ups(plan, profile)
    analyzed = set(plan.group_by_columns) | set(plan.metric_columns)
    suggestions = []
    for dimension in plan.candidate_dimensions:
        if dimension in analyzed:
            continue
        label = dimension.replace("_", " ")
        suggestions.append(
            SuggestedAnalysis(
                question=f"How does {label} break down for this analysis?",
                reason=f"{label.title()} was not included in the current analysis.",
                analysis_type=AnalysisType.DRIVER_ANALYSIS,
            )
        )
    return suggestions[:_MAX_SUGGESTED_ANALYSES]


class InsightService:
    def __init__(self, provider: AIProvider):
        self._provider = provider
        self._settings = get_settings()

    async def generate_insights(
        self,
        *,
        question: str,
        analysis_type: str | None,
        confidence: float | None,
        plan: AnalysisPlan | None,
        dataset: Dataset,
        sql: str | None,
        result: AnalysisResult,
        visualization: VisualizationResponse | None,
        profile: DatasetProfileData | None = None,
    ) -> BusinessInsightResponse:
        if result.row_count == 0:
            # The query succeeded; it just matched nothing. Never ask the LLM
            # to invent insights for an empty result.
            return BusinessInsightResponse(
                summary="No matching records were found.",
                generated=True,
            )

        if confidence is not None and confidence < self._settings.insight_min_confidence:
            return BusinessInsightResponse(
                summary=_fallback_summary(result),
                limitations=[
                    "The underlying analysis confidence was below the threshold required "
                    "for business insight generation; only the verified result is shown."
                ],
                generated=False,
            )

        facts = extract_verified_facts(result)
        verified_values = facts.numeric_values()

        try:
            ai_response = await InsightGenerator(self._provider).generate(
                question=question,
                analysis_type=analysis_type,
                dataset_context=f"Dataset: {dataset.name}\nRow count: {dataset.row_count}",
                sql=sql,
                result_summary=_compact_result_representation(result, self._settings.insight_max_context_rows),
                verified_facts_lines=facts.as_context_lines(),
                visualization_summary=(
                    f"{visualization.primary.type.value} (x={visualization.primary.x_axis}, y={visualization.primary.y_axis})"
                    if visualization
                    else None
                ),
                candidate_dimensions=list(plan.candidate_dimensions) if plan else [],
            )
        except _INSIGHT_FAILURE_TYPES as exc:
            logger.warning("Insight generation failed: %s", type(exc).__name__)
            return BusinessInsightResponse(
                summary=_fallback_summary(result),
                limitations=["Insight generation is temporarily unavailable; only the verified result is shown."],
                generated=False,
            )

        key_insights: list[Insight] = []
        for suggestion in ai_response.insights:
            if suggestion.type == "possible_driver":
                continue  # possible drivers only ever come from ai_response.possible_drivers
            if not validate_insight_claim(
                evidence_columns=suggestion.evidence_columns,
                statement=suggestion.statement,
                result=result,
                verified_values=verified_values,
            ):
                logger.warning("Rejected unsupported insight claim for analysis_type=%s", analysis_type)
                continue
            key_insights.append(
                Insight(
                    type=suggestion.type,
                    title=suggestion.title,
                    statement=suggestion.statement,
                    evidence=InsightEvidence(columns=suggestion.evidence_columns),
                    confidence=min(suggestion.confidence, _confidence_cap(suggestion.evidence_columns, result)),
                )
            )

        possible_drivers: list[Insight] = []
        for driver in ai_response.possible_drivers:
            if not validate_insight_claim(
                evidence_columns=driver.evidence_columns,
                statement=driver.statement,
                result=result,
                verified_values=verified_values,
            ):
                logger.warning("Rejected unsupported possible-driver claim for analysis_type=%s", analysis_type)
                continue
            possible_drivers.append(
                Insight(
                    type="possible_driver",
                    title=driver.title,
                    statement=driver.statement,
                    evidence=InsightEvidence(columns=driver.evidence_columns),
                    # Possible drivers are capped well below "certain" regardless
                    # of what the LLM reported -- they are associations, not
                    # proven causes, by construction.
                    confidence=min(driver.confidence, 0.75, _confidence_cap(driver.evidence_columns, result)),
                    limitations=["This is an observed association, not a proven cause."],
                )
            )

        summary = ai_response.summary
        # The summary goes through the same evidence gate as every insight:
        # numbers, direction, stated counts and causal wording are all checked
        # against the executed result, so a fluent but unsupported summary is
        # replaced by the deterministic one.
        if not validate_insight_claim(
            evidence_columns=[],
            statement=summary,
            result=result,
            verified_values=verified_values,
        ):
            logger.warning("Rejected unsupported summary claim for analysis_type=%s", analysis_type)
            summary = _fallback_summary(result)

        limitations = list(ai_response.limitations)
        if result.truncated:
            limitations.append("The result was truncated, so insights based on the full result set may be incomplete.")
        if possible_drivers:
            limitations.append("Possible drivers describe an observed association, not a proven cause.")

        return BusinessInsightResponse(
            summary=summary,
            key_insights=key_insights,
            possible_drivers=possible_drivers,
            suggested_analyses=_derive_suggested_analyses(plan, profile),
            limitations=limitations,
            generated=True,
        )
