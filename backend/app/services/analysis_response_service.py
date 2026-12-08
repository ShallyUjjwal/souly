"""Transforms an Analysis row (question + generation/validation/execution
metadata, all already stored by app/ai/analyst.py) into the final
AnalysisResponse contract. Pure transformation: no AI calls, no database
queries beyond what's already sitting in Analysis.result_metadata.

Summary generation is deliberately narrow and deterministic (see
generate_deterministic_summary): it only produces a sentence for a handful of confidently
recognizable result shapes (single KPI, one-category ranking, one-date trend),
and returns None for anything else rather than guessing. Every number/label in
a generated summary is read directly from `result` -- nothing is invented.
"""

import uuid

from app.analysis.schemas import AnalysisPlan, PlanSummary
from app.conversations.schemas import AnalysisBrief
from app.insights.schemas import BusinessInsightResponse
from app.models import Analysis
from app.schemas.analysis import AnalysisErrorDetail
from app.schemas.analysis_response import (
    AnalysisEvidence,
    AnalysisMetadata,
    AnalysisResponse,
    ResultQuality,
    SQLEvidence,
)
from app.schemas.analysis_result import AnalysisResult
from app.services.analysis_calculations import (
    format_number,
    order_rows_by_date,
    rank_rows_descending,
    to_number,
    trend_direction,
)
from app.visualization.recommender import VisualizationRecommender
from app.visualization.schemas import VisualizationResponse

_NUMERIC_TYPES = ("integer", "numeric")
_DATE_TYPES = ("date", "datetime")

_TREND_VERBS = {"increasing": "increased", "decreasing": "decreased", "flat": "stayed flat"}


def _humanize(column_name: str) -> str:
    return column_name.replace("_", " ")


def generate_deterministic_summary(result: AnalysisResult) -> str | None:
    if result.row_count == 0:
        return "No matching records were found."

    numeric_cols = [c for c in result.columns if c.type in _NUMERIC_TYPES]
    date_cols = [c for c in result.columns if c.type in _DATE_TYPES]
    other_cols = [c for c in result.columns if c.type not in _NUMERIC_TYPES and c.type not in _DATE_TYPES]

    # Single value -> KPI-style: "Total revenue is 523,000."
    if result.row_count == 1 and len(result.columns) == 1 and numeric_cols:
        value = to_number(result.rows[0].get(numeric_cols[0].name))
        if value is None:
            return None
        return f"{_humanize(numeric_cols[0].name).capitalize()} is {format_number(value)}."

    # One category + one numeric column, multiple rows, no date -> ranking-style.
    if len(numeric_cols) == 1 and len(other_cols) == 1 and not date_cols and result.row_count > 1:
        category_col, value_col = other_cols[0], numeric_cols[0]
        ranked = rank_rows_descending(result.rows, value_col.name)
        if not ranked:
            return None
        top_value = to_number(ranked[0].get(value_col.name))
        top_label = ranked[0].get(category_col.name)
        if top_value is None or top_label is None:
            return None
        return (
            f"{top_label} has the highest reported {_humanize(value_col.name)} "
            f"at {format_number(top_value)}."
        )

    # One date/datetime + one numeric column, multiple rows -> trend-style.
    if date_cols and len(numeric_cols) == 1 and result.row_count > 1:
        date_col, value_col = date_cols[0], numeric_cols[0]
        # Chronological order comes from the date column, never from row order
        # (SQL may sort descending or not at all -- reading rows[0] as "before"
        # would flip the direction and the endpoints). No establishable order ->
        # no trend sentence.
        ordered_rows = order_rows_by_date(result.rows, date_col.name)
        if ordered_rows is None:
            return None
        first_row, last_row = ordered_rows[0], ordered_rows[-1]
        first_value = to_number(first_row.get(value_col.name))
        last_value = to_number(last_row.get(value_col.name))
        if first_value is None or last_value is None:
            return None
        verb = _TREND_VERBS.get(trend_direction([first_value, last_value]), "changed")
        return (
            f"{_humanize(value_col.name).capitalize()} {verb} from {format_number(first_value)} "
            f"({first_row.get(date_col.name)}) to {format_number(last_value)} ({last_row.get(date_col.name)})."
        )

    # No confidently-recognizable shape -- never guess at a summary.
    return None


def build_analysis_brief(
    analysis: Analysis,
    dataset_id: uuid.UUID,
    *,
    dataset_name: str | None = None,
) -> AnalysisBrief:
    """The compact, renderable slice of an analysis (result, visualization,
    insights) shared by conversation turns AND dashboard boards. Built from the
    persisted analysis row -- never re-executes anything."""
    response = AnalysisResponseService().build(analysis, dataset_id, dataset_name=dataset_name)
    return AnalysisBrief(
        analysis_id=response.analysis_id,
        status=response.status,
        question=response.question,
        analysis_type=response.analysis_type,
        dataset_name=response.evidence.dataset_name,
        sql=response.sql.model_dump(mode="json") if response.sql else None,
        result=response.result.model_dump(mode="json") if response.result else None,
        visualization=(
            response.visualization.model_dump(mode="json") if response.visualization else None
        ),
        insights=response.insights.model_dump(mode="json") if response.insights else None,
        summary=response.summary,
    )


def _derived_error(status: str | None, validation_data: dict | None) -> dict | None:
    """A user-facing explanation for failed analyses that stored no explicit
    error (validation failures always; generation failures before Phase 7B).
    Derived from what the backend recorded -- never from model text."""
    if status == "validation_failed":
        reason = (validation_data or {}).get("reason") or "The generated query failed validation."
        # The public code stays SQL_VALIDATION_FAILED (clients branch on it);
        # the specific rejection -- an unauthorized table is a different problem
        # and a different fix from an unsafe write or a self-join that would
        # duplicate rows -- is carried in sql.rejection_reasons.
        return {
            "code": "SQL_VALIDATION_FAILED",
            "message": f"{reason} The query was blocked before it reached your data, so nothing was run.",
        }
    if status == "generation_failed":
        return {
            "code": "AI_GENERATION_FAILED",
            "message": "The AI service could not produce a query for this question right now. "
            "No query was run. Please try again in a moment.",
        }
    return None


class AnalysisResponseService:
    def __init__(self, recommender: VisualizationRecommender | None = None):
        self._recommender = recommender or VisualizationRecommender()

    def build(
        self,
        analysis: Analysis,
        dataset_id: uuid.UUID,
        *,
        dataset_name: str | None = None,
    ) -> AnalysisResponse:
        metadata = analysis.result_metadata or {}

        result_data = metadata.get("result")
        result = AnalysisResult.model_validate(result_data) if result_data else None

        validation_data = metadata.get("validation")
        sql = None
        if analysis.generated_sql:
            valid = bool(validation_data and validation_data.get("valid"))
            sql = SQLEvidence(
                query=analysis.generated_sql,
                validated=valid,
                executed_query=(validation_data or {}).get("normalized_sql") if valid else None,
                rejection_reasons=list((validation_data or {}).get("validation_errors") or []) if not valid else [],
            )

        summary: str | None = None
        quality: ResultQuality | None = None
        warnings: list[str] = []
        if result is not None:
            quality = "empty" if result.row_count == 0 else ("truncated" if result.truncated else "complete")
            summary = generate_deterministic_summary(result)
            if result.truncated:
                warnings.append("The displayed result is limited to the configured maximum number of rows.")

        execution_data = metadata.get("execution")
        error_data = metadata.get("error") or _derived_error(analysis.execution_status, validation_data)
        plan_data = metadata.get("plan")
        plan_summary = PlanSummary.model_validate(plan_data) if plan_data else None
        full_plan = AnalysisPlan.model_validate(plan_data) if plan_data else None

        # Visualization is pure presentation metadata over `result` -- computed
        # fresh every time from the already-executed, already-verified result,
        # never stored, never allowed to touch result.rows/result.columns.
        # The recommender itself handles row_count == 0 (falls back to table).
        visualization: VisualizationResponse | None = None
        if result is not None:
            visualization = self._recommender.recommend(result, plan=full_plan)

        evidence = AnalysisEvidence(
            dataset_id=dataset_id,
            dataset_name=dataset_name,
            analysis_id=analysis.id,
            validated_sql=bool(sql and sql.validated),
            # "executed" means the query genuinely ran and returned a result --
            # never true just because an AI produced SQL that looked plausible.
            executed=analysis.execution_status == "completed",
        )

        response_metadata = AnalysisMetadata(
            row_count=result.row_count if result else None,
            column_count=len(result.columns) if result else None,
            execution_time_ms=execution_data.get("execution_time_ms") if execution_data else None,
            truncated=result.truncated if result else None,
            quality=quality,
            warnings=warnings,
        )

        insights = BusinessInsightResponse.model_validate(analysis.insights) if analysis.insights else None

        return AnalysisResponse(
            analysis_id=analysis.id,
            status=analysis.execution_status,
            question=analysis.user_question,
            analysis_type=analysis.analysis_type,
            confidence=metadata.get("confidence"),
            plan=plan_summary,
            sql=sql,
            result=result,
            visualization=visualization,
            summary=summary,
            insights=insights,
            evidence=evidence,
            metadata=response_metadata,
            clarification_question=metadata.get("clarification_question"),
            error=AnalysisErrorDetail.model_validate(error_data) if error_data else None,
        )
