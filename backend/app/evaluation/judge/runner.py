"""Adapter between the programmatic runner's observations and the judge.

Eligibility is intentionally narrow: only a completed analysis with a real
result and at least one generated sentence can be judged. A clarification
question, a blocked SQL statement or an empty insight payload has no answer to
score, so it is recorded as skipped rather than judged into a misleading score.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from app.evaluation.cases import GoldenCase
from app.evaluation.checks import Observation
from app.evaluation.judge.schemas import JudgeResult
from app.evaluation.judge.service import JudgeService, answer_texts_from_insights
from app.evaluation.runner import CaseOutcome


@dataclass
class JudgeCaseOutcome:
    case_id: str
    suite: str | None = None
    pipeline_status: str | None = None
    skipped_reason: str | None = None
    result: JudgeResult | None = None
    programmatic_checks: int = 0
    programmatic_passed: bool | None = None
    analysis_id: str | None = None

    @property
    def judged(self) -> bool:
        return self.result is not None


@dataclass
class JudgeRun:
    outcomes: list[JudgeCaseOutcome] = field(default_factory=list)

    @property
    def judged(self) -> list[JudgeCaseOutcome]:
        return [outcome for outcome in self.outcomes if outcome.judged]

    @property
    def skipped(self) -> list[JudgeCaseOutcome]:
        return [outcome for outcome in self.outcomes if not outcome.judged]


class JudgeRunner:
    def __init__(self, service: JudgeService):
        self._service = service

    async def judge_case(self, case: GoldenCase, observation: Observation) -> JudgeCaseOutcome:
        base = JudgeCaseOutcome(
            case_id=case.case_id,
            suite=case.domain,
            pipeline_status=observation.status,
        )
        base.analysis_id = observation.analysis_id
        if observation.status != "completed":
            base.skipped_reason = f"pipeline_status:{observation.status}"
            return base
        if observation.result is None:
            base.skipped_reason = "no_result"
            return base
        if not answer_texts_from_insights(observation.insights):
            base.skipped_reason = "no_generated_answer"
            return base

        sql = observation.normalized_sql if observation.validated else observation.generated_sql
        base.result = await self._service.evaluate(
            case_id=case.case_id,
            question=case.question,
            result=observation.result,
            insights=observation.insights,
            sql=sql,
            analysis_type=observation.analysis_type,
            reference_answer=case.reference_answer,
        )
        if base.result is not None and base.analysis_id is not None:
            base.result.analysis_id = base.analysis_id
        return base

    async def judge(self, outcomes: Iterable[CaseOutcome]) -> JudgeRun:
        run = JudgeRun()
        for outcome in outcomes:
            judged = await self.judge_case(outcome.case, outcome.observation)
            judged.programmatic_checks = len(outcome.checks)
            judged.programmatic_passed = outcome.passed
            run.outcomes.append(judged)
        return run


__all__ = ["JudgeCaseOutcome", "JudgeRun", "JudgeRunner"]
