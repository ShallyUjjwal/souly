"""Orchestrates: question -> load dataset+profile -> ANALYSIS PLANNING -> SQL
generation -> validation -> execution -> store Analysis record.

Planning happens before SQL generation on purpose (see app/analysis/planner.py):
SQL generation is not the first reasoning step. A question that the planner
can't map onto the real dataset (or that's genuinely ambiguous) is turned back
as needs_clarification WITHOUT ever calling the SQL generator.

Database access lives here, not in provider.py (which only knows how to talk to
an AI vendor) and not in sql_generator.py (which only knows prompts -> typed
result). This keeps each piece independently testable.
"""

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.ai.provider import AIProvider, AIProviderError, AIResponseError, AITimeoutError
from app.ai.sql_generator import SQLGenerator
from app.analysis.context import build_dataset_context
from app.analysis.planner import AnalysisPlanner
from app.analysis.schemas import AnalysisPlan
from app.insights.insight_service import InsightService
from app.insights.schemas import BusinessInsightResponse
from app.models import Analysis, Dataset, DatasetProfile
from app.schemas.profile import DatasetProfileData
from app.services.analysis_response_service import generate_deterministic_summary
from app.services.dataset_service import DatasetService
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_validation_service import SQLValidationService
from app.utils.errors import SoulyError
from app.visualization.recommender import VisualizationRecommender

logger = logging.getLogger(__name__)

# AI-layer failures that can occur mid-generation (after the Analysis row already
# exists) and should mark it generation_failed rather than bubbling up as a 500.
# (Planning-stage AI failures are handled inside AnalysisPlanner itself, which
# turns them into a needs_clarification plan rather than raising here.)
_GENERATION_FAILURE_TYPES = (AITimeoutError, AIProviderError, AIResponseError)


class AnalystService:
    def __init__(self, db: Session, provider: AIProvider):
        self.db = db
        self._provider = provider
        self._dataset_service = DatasetService(db)

    async def generate_analysis(self, dataset_id: uuid.UUID, question: str) -> Analysis:
        """One-shot analysis: load dataset/profile -> plan -> run the pipeline.
        Conversations reuse run_plan() below with an already-resolved plan plus
        bounded conversation context -- there is exactly ONE pipeline."""
        dataset = self._dataset_service.get_dataset(dataset_id)
        self._dataset_service.require_ready(dataset, action="analyzed")

        profile_record = self.db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
        if profile_record is None:
            raise SoulyError(
                code="PROFILE_NOT_FOUND",
                message="This dataset has no profile yet, so it cannot be analyzed.",
                status_code=409,
            )
        profile = DatasetProfileData.model_validate(profile_record.profile_data)

        # --- Planning: decide WHAT analysis is needed, before any SQL exists ---
        planner = AnalysisPlanner(self._provider)
        plan = await planner.plan(question, dataset, profile)

        return await self.run_plan(dataset=dataset, profile=profile, question=question, plan=plan)

    async def run_plan(
        self,
        *,
        dataset: Dataset,
        profile: DatasetProfileData,
        question: str,
        plan: AnalysisPlan,
        conversation_context: str | None = None,
    ) -> Analysis:
        """Runs everything AFTER planning for an already-decided plan: SQL
        generation (HOW) -> validation (WHETHER SAFE) -> execution (RUN) ->
        insights. Shared by /analysis/query and conversation follow-ups, so a
        follow-up is literally the same verified pipeline -- conversation
        context only shapes the prompts, never bypasses validation."""
        analysis = Analysis(dataset_id=dataset.id, user_question=question, execution_status="pending")
        self.db.add(analysis)
        self.db.flush()

        analysis.analysis_type = plan.analysis_type.value
        metadata: dict = {
            "confidence": plan.confidence,
            "clarification_question": plan.clarification_question,
            "plan": plan.model_dump(mode="json"),
        }

        if plan.needs_clarification or not plan.supported:
            analysis.execution_status = "needs_clarification"
            analysis.result_metadata = metadata
            self.db.commit()
            self.db.refresh(analysis)
            return analysis

        # --- SQL generation: HOW to express the plan in SQL ---
        dataset_context = build_dataset_context(dataset, profile)
        generator = SQLGenerator(self._provider)

        try:
            result = await generator.generate(
                question=question,
                dataset_context=dataset_context,
                verified_table_name=dataset.table_name,
                plan=plan,
                conversation_context=conversation_context,
            )
        except _GENERATION_FAILURE_TYPES as exc:
            # A flaky provider or a malformed response is treated as a recoverable,
            # user-facing outcome (the client can retry) rather than a hard API
            # error: the Analysis is marked generation_failed and returned
            # normally, the same way needs_clarification is -- not re-raised.
            analysis.execution_status = "generation_failed"
            # Sanitized SoulyError code/message only (never provider text).
            # AI_RATE_LIMITED tells the user to wait rather than rephrase.
            metadata["error"] = {"code": exc.code, "message": exc.message}
            analysis.result_metadata = metadata
            self.db.commit()
            self.db.refresh(analysis)
            logger.warning("AI generation failed for analysis %s: %s", analysis.id, exc.code)
            return analysis

        analysis.generated_sql = result.sql
        metadata["confidence"] = result.confidence
        metadata["clarification_question"] = result.clarification_question

        if result.clarification_needed or not result.supported or not result.sql:
            analysis.execution_status = "needs_clarification"
        else:
            # --- Validation: WHETHER the generated SQL is safe to run ---
            # The AI prompt (and the plan) are only generation aids -- every
            # piece of generated SQL is independently re-validated here before
            # the Analysis is ever considered usable. See SQLValidationService.
            validation = SQLValidationService(dataset.table_name).validate(result.sql)
            metadata["validation"] = validation.model_dump(mode="json")

            if not validation.valid:
                analysis.execution_status = "validation_failed"
                logger.warning(
                    "SQL validation failed: analysis_id=%s dataset_id=%s errors=%s",
                    analysis.id, dataset.id, validation.validation_errors,
                )
            else:
                # --- Execution: run the validated SQL ---
                try:
                    execution_result, execution_meta = SQLExecutionService().execute(
                        dataset, validation.normalized_sql
                    )
                except SoulyError as exc:
                    analysis.execution_status = "execution_failed"
                    metadata["error"] = {"code": exc.code, "message": exc.message}
                    logger.warning(
                        "Query execution failed: analysis_id=%s dataset_id=%s code=%s",
                        analysis.id, dataset.id, exc.code,
                    )
                else:
                    metadata["result"] = execution_result.model_dump(mode="json")
                    metadata["execution"] = execution_meta.model_dump(mode="json")
                    analysis.execution_status = "completed"
                    analysis.completed_at = datetime.now(timezone.utc)

                    # --- Insight generation: optional, evidence-grounded, and
                    # deliberately never allowed to turn a completed analysis
                    # into a failed one -- InsightService already absorbs AI
                    # failures internally, and this catches literally anything
                    # else unexpected as a final backstop.
                    try:
                        visualization = VisualizationRecommender().recommend(execution_result, plan=plan)
                        insights = await InsightService(self._provider).generate_insights(
                            question=question,
                            analysis_type=analysis.analysis_type,
                            confidence=result.confidence,
                            plan=plan,
                            dataset=dataset,
                            sql=validation.normalized_sql,
                            result=execution_result,
                            visualization=visualization,
                            profile=profile,
                        )
                        analysis.insights = insights.model_dump(mode="json")
                    except Exception:
                        logger.exception(
                            "Insight generation crashed unexpectedly for analysis %s; "
                            "leaving the analysis completed without insights", analysis.id,
                        )
                        analysis.insights = BusinessInsightResponse(
                            summary=generate_deterministic_summary(execution_result)
                            or "Insights are unavailable for this result.",
                            generated=False,
                            limitations=["Insight generation failed unexpectedly."],
                        ).model_dump(mode="json")

        analysis.result_metadata = metadata
        self.db.commit()
        self.db.refresh(analysis)
        return analysis
