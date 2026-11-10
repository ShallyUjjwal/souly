"""The agent's explicit tool set (Step 14).

These are the ONLY capabilities the agent has. There is no tool for raw SQL,
direct database access, filesystem, network, or code execution -- by
construction, not by policy alone. create_analysis funnels through the
EXISTING analysis pipeline (plan -> generate -> validate -> execute ->
insights), so every SQL statement the agent's work produces is validated and
executed under exactly the same controls as /analysis/query.
"""

import logging
import uuid

from sqlalchemy.orm import Session

from app.ai.provider import AIProvider
from app.ai.analyst import AnalystService
from app.analysis.planner import AnalysisPlanner
from app.analysis.schemas import AnalysisPlan
from app.analysis.types import AnalysisType
from app.models import Analysis, Dataset
from app.schemas.analysis_result import AnalysisResult
from app.schemas.profile import DatasetProfileData
from app.services.analysis_calculations import difference, percentage_change, to_number

logger = logging.getLogger(__name__)


class AgentTools:
    def __init__(self, db: Session, provider: AIProvider, dataset: Dataset, profile: DatasetProfileData):
        self.db = db
        self._provider = provider
        self.dataset = dataset  # pinned server-side; no tool accepts a dataset
        self.profile = profile

    # ------------------------------------------------------------------ tools

    async def create_analysis(
        self,
        *,
        question: str,
        analysis_type: str | None = None,
        conversation_context: str | None = None,
    ) -> Analysis:
        """One analytical step, through the full existing pipeline. The agent
        only supplies the QUESTION (+ optional type hint); everything safety-
        relevant happens in AnalystService.run_plan."""
        planner = AnalysisPlanner(self._provider)
        plan: AnalysisPlan = await planner.plan(
            question, self.dataset, self.profile, conversation_context=conversation_context
        )
        if analysis_type:
            # A hint from the plan (not free text) may seed the classification;
            # the planner still reconciles every column against the schema and
            # the SQL generator still produces fresh, validated SQL. Coerce
            # through the enum explicitly -- model_copy does not validate.
            try:
                hinted = AnalysisType(analysis_type)
            except ValueError:
                hinted = None
            if hinted is not None:
                plan = plan.model_copy(update={"analysis_type": hinted})
        return await AnalystService(self.db, self._provider).run_plan(
            dataset=self.dataset,
            profile=self.profile,
            question=question,
            plan=plan,
            conversation_context=conversation_context,
        )

    def inspect_result(self, analysis: Analysis) -> dict:
        """A bounded view of one verified result: metadata, columns, a small
        sample of rows, verified insights summary, visualization. Never raw
        dataset access -- just the already-fetched result of one analysis."""
        metadata = analysis.result_metadata or {}
        result_raw = metadata.get("result")
        if not result_raw:
            return {
                "analysis_id": str(analysis.id),
                "status": analysis.execution_status,
                "error": metadata.get("error"),
                "clarification_question": metadata.get("clarification_question"),
            }
        result = AnalysisResult.model_validate(result_raw)
        return {
            "analysis_id": str(analysis.id),
            "status": analysis.execution_status,
            "question": analysis.user_question,
            "row_count": result.row_count,
            "truncated": result.truncated,
            "columns": [c.model_dump() for c in result.columns],
            "sample_rows": result.rows[:5],
            "insights_summary": (analysis.insights or {}).get("summary"),
        }

    def compare_results(self, analysis_a: Analysis, analysis_b: Analysis) -> dict:
        """Deterministic comparison of two verified single-value results (e.g.
        Q2 vs Q3 revenue). Uses analysis_calculations -- never the LLM -- for
        the arithmetic."""
        def single_value(analysis: Analysis) -> float | None:
            result_raw = (analysis.result_metadata or {}).get("result")
            if not result_raw:
                return None
            result = AnalysisResult.model_validate(result_raw)
            if result.row_count != 1 or not result.columns:
                return None
            first_column = result.columns[0]
            return to_number(result.rows[0].get(first_column.name))

        value_a, value_b = single_value(analysis_a), single_value(analysis_b)
        if value_a is None or value_b is None:
            return {
                "comparable": False,
                "reason": "One or both analyses do not have a single verified value to compare.",
            }
        return {
            "comparable": True,
            "analysis_a": {"id": str(analysis_a.id), "question": analysis_a.user_question, "value": value_a},
            "analysis_b": {"id": str(analysis_b.id), "question": analysis_b.user_question, "value": value_b},
            "difference": difference(value_b, value_a),
            "percentage_change": percentage_change(value_a, value_b),
        }

    # ---------------------------------------------------------------- helpers

    def finding_from(self, analysis: Analysis, step_id: str | None = None) -> dict:
        """The verified one-line finding of a completed analysis, for the
        agent's structured memory. Prefers the evidence-validated insight
        summary; falls back to the DETERMINISTIC result summary (built from the
        executed result itself) so a finding never depends on the AI having
        said something. Returns an empty dict when nothing stateable exists."""
        if analysis.execution_status != "completed":
            return {}
        insights = analysis.insights or {}
        summary = insights.get("summary")
        if not summary:
            from app.schemas.analysis_result import AnalysisResult
            from app.services.analysis_response_service import generate_deterministic_summary

            raw = (analysis.result_metadata or {}).get("result")
            if raw:
                summary = generate_deterministic_summary(AnalysisResult.model_validate(raw))
        if not summary:
            return {}
        return {"fact": summary, "analysis_id": str(analysis.id), "step_id": step_id}
