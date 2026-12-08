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
from app.analysis.conformance import check_plan_conformance
from app.analysis.context import build_dataset_context
from app.analysis.planner import AnalysisPlanner
from app.analysis.schemas import AnalysisPlan
from app.insights.insight_service import InsightService
from app.insights.schemas import BusinessInsightResponse
from app.models import Analysis, Dataset, DatasetProfile
from app.observability import tracing
from app.schemas.profile import DatasetProfileData
from app.services.analysis_response_service import generate_deterministic_summary
from app.services.dataset_service import DatasetService
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_validation_service import SQLValidationService
from app.utils.errors import SoulyError
from app.visualization.recommender import VisualizationRecommender

logger = logging.getLogger(__name__)

# AI-layer failures that should mark an Analysis generation_failed rather than
# bubbling up as a 500. Planning-stage failures are caught separately below so
# they are recorded as their own stage, with the provider's exact error code.
_GENERATION_FAILURE_TYPES = (AITimeoutError, AIProviderError, AIResponseError)


class AnalystService:
    def __init__(self, db: Session, provider: AIProvider):
        self.db = db
        self._provider = provider
        self._dataset_service = DatasetService(db)

    async def generate_analysis(self, dataset_id: uuid.UUID, question: str) -> Analysis:
        """One-shot analysis, wrapped in a single Langfuse trace.

        The trace is opened at the request entry point; planning, SQL
        generation, validation, execution and insight generation all nest
        beneath it. Tracing is best-effort and a no-op when unconfigured.
        """
        with tracing.observation(
            name="souly.analysis",
            input=tracing.capture_text(question),
            metadata={"dataset_id": str(dataset_id), "entrypoint": "analysis_query"},
        ) as trace_span:
            analysis = await self._generate_analysis_impl(dataset_id, question)
            tracing.update(
                trace_span,
                output={
                    "analysis_id": str(analysis.id),
                    "status": analysis.execution_status,
                    "analysis_type": analysis.analysis_type,
                },
            )
            return analysis

    async def _generate_analysis_impl(self, dataset_id: uuid.UUID, question: str) -> Analysis:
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
        try:
            with tracing.observation(
                name="plan",
                metadata={"dataset_id": str(dataset.id)},
            ) as plan_span:
                plan = await planner.plan(question, dataset, profile)
                tracing.update(
                    plan_span,
                    output={
                        "analysis_type": plan.analysis_type.value,
                        "supported": plan.supported,
                        "needs_clarification": plan.needs_clarification,
                        "confidence": plan.confidence,
                    },
                )
        except _GENERATION_FAILURE_TYPES as exc:
            # A provider outage during planning is not a clarification. Record
            # the analysis so the client gets the real classified error code
            # (and no SQL is generated or executed for it).
            return self._store_planning_failure(dataset, question, exc)

        return await self.run_plan(dataset=dataset, profile=profile, question=question, plan=plan)

    def _store_planning_failure(self, dataset: Dataset, question: str, exc: SoulyError) -> Analysis:
        analysis = Analysis(
            dataset_id=dataset.id,
            user_question=question,
            execution_status="generation_failed",
        )
        analysis.result_metadata = {
            "stage": "planning",
            "error": {"code": exc.code, "message": exc.message},
        }
        self.db.add(analysis)
        self.db.commit()
        self.db.refresh(analysis)
        logger.warning(
            "AI planning failed for dataset %s: %s", dataset.id, exc.code
        )
        return analysis

    async def run_plan(
        self,
        *,
        dataset: Dataset,
        profile: DatasetProfileData,
        question: str,
        plan: AnalysisPlan,
        conversation_context: str | None = None,
    ) -> Analysis:
        """Runs the verified pipeline inside one Langfuse trace.

        Conversation follow-ups call this directly, so there it is the trace
        root; /analysis/query nests it under the request trace. Each follow-up
        still creates a NEW Analysis and its own trace -- never a duplicate
        trace for the same request.
        """
        with tracing.observation(
            name="souly.analysis.pipeline",
            input=tracing.capture_text(question),
            metadata={"dataset_id": str(dataset.id), "entrypoint": "plan_run"},
        ) as pipeline_span:
            analysis = await self._run_plan_impl(
                dataset=dataset,
                profile=profile,
                question=question,
                plan=plan,
                conversation_context=conversation_context,
            )
            result_data = (analysis.result_metadata or {}).get("result") or {}
            tracing.update(
                pipeline_span,
                output={
                    "analysis_id": str(analysis.id),
                    "status": analysis.execution_status,
                    "row_count": result_data.get("row_count"),
                },
            )
            return analysis

    async def _run_plan_impl(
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
            with tracing.observation(
                name="sql_generation",
                metadata={
                    "analysis_id": str(analysis.id),
                    "analysis_type": plan.analysis_type.value,
                },
            ) as generation_span:
                result = await generator.generate(
                    question=question,
                    dataset_context=dataset_context,
                    verified_table_name=dataset.table_name,
                    plan=plan,
                    conversation_context=conversation_context,
                )
                tracing.update(
                    generation_span,
                    output={
                        "supported": result.supported,
                        "sql_generated": bool(result.sql),
                        "clarification_needed": result.clarification_needed,
                    },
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
            with tracing.observation(
                name="validation",
                metadata={"analysis_id": str(analysis.id)},
            ) as validation_span:
                validation = SQLValidationService(dataset.table_name).validate(result.sql)
                metadata["validation"] = validation.model_dump(mode="json")
                # Conformance is part of "was this query acceptable", so it is
                # checked (and recorded) in the same observation. It still only
                # runs when the SQL itself is valid, exactly as before.
                violations = (
                    check_plan_conformance(plan, validation.normalized_sql)
                    if validation.valid
                    else []
                )
                tracing.update(
                    validation_span,
                    output={
                        "valid": validation.valid,
                        "errors": validation.validation_errors,
                        "conformance_violations": violations,
                    },
                )
                if not validation.valid:
                    tracing.update(
                        validation_span, level="ERROR", status_message="SQL_VALIDATION_FAILED"
                    )
                elif violations:
                    tracing.update(
                        validation_span, level="ERROR", status_message="PLAN_CONFORMANCE_FAILED"
                    )

            if not validation.valid:
                analysis.execution_status = "validation_failed"
                logger.warning(
                    "SQL validation failed: analysis_id=%s dataset_id=%s errors=%s",
                    analysis.id, dataset.id, validation.validation_errors,
                )
            elif violations:
                # The SQL is safe but does not answer the question as planned --
                # e.g. the requested year filter or comparison was dropped.
                # Refuse to run it rather than return a confidently wrong answer.
                metadata["conformance"] = {"violations": violations}
                metadata["error"] = {
                    "code": "PLAN_CONFORMANCE_FAILED",
                    "message": (
                        "The generated query did not include everything this question requires, "
                        "so it was not run."
                    ),
                }
                metadata["clarification_question"] = (
                    "I couldn't confirm that the query applies what you asked for ("
                    + "; ".join(violations)
                    + "). Could you restate the time period, comparison, filter, or grouping you want?"
                )
                analysis.execution_status = "needs_clarification"
                logger.warning(
                    "SQL did not conform to the plan: analysis_id=%s violations=%s",
                    analysis.id, violations,
                )
            else:
                metadata["executed_sql"] = validation.normalized_sql
                # --- Execution: run the validated SQL ---
                try:
                    with tracing.observation(
                        name="execution",
                        metadata={"analysis_id": str(analysis.id)},
                    ) as execution_span:
                        execution_result, execution_meta = SQLExecutionService().execute(
                            dataset,
                            validation.normalized_sql,
                            guest_session_id=dataset.guest_session_id,
                        )
                        tracing.update(
                            execution_span,
                            output={
                                "row_count": execution_result.row_count,
                                "execution_time_ms": execution_meta.execution_time_ms,
                            },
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
                        with tracing.observation(
                            name="insights",
                            metadata={
                                "analysis_id": str(analysis.id),
                                "analysis_type": analysis.analysis_type,
                            },
                        ) as insight_span:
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
                            tracing.update(
                                insight_span,
                                output={
                                    "generated": insights.generated,
                                    "key_insights": len(insights.key_insights),
                                    "possible_drivers": len(insights.possible_drivers),
                                },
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
