"""The agentic investigation loop (Step 14).

A controlled orchestrator -- NOT an autonomous agent. Invariants:

- The loop is bounded by MAX_AGENT_STEPS (policy layer enforces per action).
- Every analytical step is the EXISTING pipeline via AgentTools.create_analysis
  (Planner -> SQL Generator -> SQL Validator -> SQL Executor -> Insights).
- The LLM decides WHAT to investigate next (structured AgentActionSuggestion);
  it can never decide anything about SQL safety, dataset access, or retries.
- Dynamic steps are grounded: when the agent proposes a follow-up like
  "investigate <X>", X must come from a verified result value resolved by the
  conversation-layer resolver -- the orchestrator records the verified top-row
  dimension value of each completed step and includes it in the next prompt as
  context; the planner still reconciles everything against the real schema.
- Loop prevention: a repeated identical question ends the investigation.
- Failures never fabricate findings: a failed step is recorded as failed; the
  investigation summarizes what IS verified.
"""

import logging
import time
import uuid

from sqlalchemy.orm import Session

from app.agent.policies import (
    PolicyViolation,
    check_action_allowed,
    check_not_repeated,
    check_retry_budget,
    check_step_budget,
    clamp_plan_steps,
)
from app.agent.schemas import (
    AgentActionSuggestion,
    AgentPlanSuggestion,
    AgentResponse,
    AgentState,
    InvestigationStep,
    VerifiedFinding,
)
from app.ai.prompts_shared import AGENT_SYSTEM_PROMPT, build_agent_step_prompt
from app.ai.provider import AIProvider
from app.config import get_settings
from app.models import Analysis, Dataset, Investigation
from app.schemas.profile import DatasetProfileData

logger = logging.getLogger(__name__)


class InvestigationAgent:
    def __init__(self, db: Session, provider: AIProvider, dataset: Dataset, profile: DatasetProfileData):
        from app.agent.tools import AgentTools

        self.db = db
        self._provider = provider
        self._tools = AgentTools(db, provider, dataset, profile)
        self._settings = get_settings()

    # ------------------------------------------------------- the controlled loop

    async def run(self, investigation: Investigation, state: AgentState) -> AgentResponse:
        """Execute the bounded investigation loop for a persisted Investigation."""
        settings = self._settings
        started = time.monotonic()
        investigation.status = "running"
        investigation.state = state.model_dump(mode="json")
        self.db.commit()

        stop_reason: str | None = None
        clarification: str | None = None
        last_action: AgentActionSuggestion | None = None

        while True:
            steps_used = sum(1 for s in state.steps if s.status in ("completed", "failed"))
            if steps_used >= settings.max_agent_steps:
                stop_reason = "Maximum investigation steps reached; summarizing available evidence."
                break

            action = await self._decide_next_action(state)
            last_action = action
            try:
                check_action_allowed(action.action)
            except PolicyViolation as exc:
                stop_reason = f"Agent proposed a disallowed action; stopping. ({exc.code})"
                break

            if action.action == "finish":
                stop_reason = None
                break

            if action.action == "request_clarification":
                clarification = action.answer or "Could you clarify what you'd like to investigate?"
                break

            if action.action == "create_analysis":
                question = (action.question or "").strip()
                if not question:
                    stop_reason = "Agent proposed an empty analysis question; stopping."
                    break
                if check_not_repeated(state, question):
                    stop_reason = (
                        "Investigation stopped because no new analytical progress was detected."
                    )
                    break
                try:
                    check_step_budget(state)
                except PolicyViolation as exc:
                    stop_reason = exc.message
                    break

                step = InvestigationStep(
                    step_id=f"step_{len(state.steps) + 1}",
                    question=question,
                    purpose=action.reason or "Investigate the original question.",
                    analysis_type=action.analysis_type or state.steps[-1].analysis_type
                    if state.steps
                    else action.analysis_type or "exploratory",
                    status="running",
                )
                state.steps.append(step)

                analysis = await self._tools.create_analysis(
                    question=question,
                    analysis_type=action.analysis_type.value if action.analysis_type else None,
                    conversation_context=self._step_context(state),
                )
                step.analysis_id = analysis.id

                if analysis.execution_status == "completed":
                    step.status = "completed"
                    step.result_summary = (analysis.insights or {}).get("summary")
                    finding = self._tools.finding_from(analysis, step.step_id)
                    if finding:
                        state.findings.append(VerifiedFinding(**finding))
                elif analysis.execution_status == "needs_clarification":
                    step.status = "skipped"
                    clarification = (analysis.result_metadata or {}).get("clarification_question") or (
                        "Could you clarify what you'd like to investigate?"
                    )
                    break
                else:
                    step.status = "failed"
                    step.error = analysis.execution_status
                    # One bounded retry for recoverable failures -- through the
                    # same pipeline (and therefore the validator) again.
                    if analysis.execution_status in ("generation_failed", "validation_failed") and check_retry_budget(state):
                        retry_step = InvestigationStep(
                            step_id=f"step_{len(state.steps) + 1}",
                            question=question,
                            purpose=f"Retry after {analysis.execution_status}.",
                            analysis_type=step.analysis_type,
                            status="running",
                        )
                        state.steps.append(retry_step)
                        retry_analysis = await self._tools.create_analysis(
                            question=question,
                            conversation_context=self._step_context(state),
                        )
                        retry_step.analysis_id = retry_analysis.id
                        if retry_analysis.execution_status == "completed":
                            retry_step.status = "completed"
                            retry_step.result_summary = (retry_analysis.insights or {}).get("summary")
                            finding = self._tools.finding_from(retry_analysis, retry_step.step_id)
                            if finding:
                                state.findings.append(VerifiedFinding(**finding))
                        else:
                            retry_step.status = "failed"
                            retry_step.error = retry_analysis.execution_status
                            stop_reason = "A required analysis failed even after a retry; summarizing verified evidence."
                            break

                self._persist(investigation, state)
                continue

            # inspect_result / compare_results are deterministic tool reads; the
            # orchestrator performs them for the agent's context automatically
            # (their output is in the next step prompt), so an explicit action
            # here simply continues the loop without consuming a step.
            continue

        return await self._finalize(
            investigation=investigation,
            state=state,
            stop_reason=stop_reason,
            clarification=clarification,
            explicit_answer=last_action.answer if last_action else None,
            explicit_limitations=last_action.limitations if last_action else [],
            explicit_next=last_action.suggested_next_questions if last_action else [],
            duration_s=time.monotonic() - started,
        )

    # ------------------------------------------------------------ internals

    async def _decide_next_action(self, state: AgentState) -> AgentActionSuggestion:
        prompt = build_agent_step_prompt(
            original_question=state.original_question,
            investigation_goal=state.investigation_goal,
            completed_steps=[
                f"- {s.step_id}: {s.question} -> {s.status}"
                + (f"; finding: {s.result_summary}" if s.result_summary else "")
                for s in state.steps
            ],
            verified_findings=[f.fact for f in state.findings],
            steps_remaining=self._settings.max_agent_steps
            - sum(1 for s in state.steps if s.status in ("completed", "failed")),
        )
        return await self._provider.generate_structured_output(
            system_prompt=AGENT_SYSTEM_PROMPT,
            user_prompt=prompt,
            response_model=AgentActionSuggestion,
        )

    def _step_context(self, state: AgentState) -> str:
        """Bounded per-step context: original question, goal, completed step
        summaries, and verified findings. Never the whole dataset, never
        unrelated conversation history."""
        lines = [
            f"Original question: {state.original_question}",
            f"Investigation goal: {state.investigation_goal}",
        ]
        if state.findings:
            lines.append("Verified findings so far (from completed analyses):")
            lines.extend(f"- {f.fact}" for f in state.findings)
        return "\n".join(lines)

    def _persist(self, investigation: Investigation, state: AgentState) -> None:
        investigation.state = state.model_dump(mode="json")
        self.db.commit()

    async def _finalize(
        self,
        *,
        investigation: Investigation,
        state: AgentState,
        stop_reason: str | None,
        clarification: str | None,
        explicit_answer: str | None,
        explicit_limitations: list[str],
        explicit_next: list[str],
        duration_s: float,
    ) -> AgentResponse:
        analyses = self._analyses_for(state)

        if clarification is not None:
            investigation.status = "waiting_for_clarification"
            state.status = "waiting_for_clarification"
            state.pending_question = clarification
            answer = clarification
        elif stop_reason:
            investigation.status = "completed"
            state.status = "completed"
            answer = self._synthesized_answer(state)
            explicit_limitations = list(explicit_limitations) + [stop_reason]
        else:
            investigation.status = "completed"
            state.status = "completed"
            answer = explicit_answer or self._synthesized_answer(state)

        limitations = list(explicit_limitations)
        if state.findings:
            limitations.append(
                "Findings describe observed results of verified analyses; they do not establish causation."
            )
        if not state.findings and investigation.status == "completed":
            limitations.append("No verified findings were established during this investigation.")
            answer = answer or "This investigation could not establish verified findings for the question."

        response = AgentResponse(
            investigation_id=investigation.id,
            status=investigation.status,
            question=state.original_question,
            answer=answer,
            key_findings=state.findings,
            analyses=[self._tools.inspect_result(a) for a in analyses],
            limitations=limitations,
            suggested_next_questions=explicit_next,
            steps_used=sum(1 for s in state.steps if s.status in ("completed", "failed")),
            max_steps=self._settings.max_agent_steps,
            created_at=None,
        )

        state.final_response = response.model_dump(mode="json")
        investigation.completed_at = self._now()
        self._persist(investigation, state)

        logger.info(
            "Investigation %s finished: status=%s steps=%s findings=%s duration_ms=%s",
            investigation.id,
            investigation.status,
            response.steps_used,
            len(state.findings),
            int(duration_s * 1000),
        )
        return response

    def _analyses_for(self, state: AgentState) -> list[Analysis]:
        ids = [s.analysis_id for s in state.steps if s.analysis_id is not None]
        if not ids:
            return []
        rows = self.db.query(Analysis).filter(Analysis.id.in_(ids)).all()
        rows.sort(key=lambda a: ids.index(a.id))
        return rows

    def _synthesized_answer(self, state: AgentState) -> str:
        """Deterministic answer synthesis from VERIFIED findings only. When the
        agent's own final answer is absent (e.g. budget stop), this is what the
        user reads -- every sentence traces to an analysis."""
        if not state.findings:
            return ""
        return " ".join(f.fact for f in state.findings)

    @staticmethod
    def _now():
        from datetime import datetime, timezone

        return datetime.now(timezone.utc)
