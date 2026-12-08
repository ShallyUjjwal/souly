"""The judge service: one structured provider call, then code-side verification.

This reuses the existing ``AIProvider`` abstraction (the same one the planner,
SQL generator and insight service use) and never instantiates a vendor client
of its own. A provider failure is a first-class outcome (``unscored``), not a
guessed score.
"""

from __future__ import annotations

import datetime
import time
from typing import Any, Sequence

from app.ai.provider import (
    AIConfigurationError,
    AIProvider,
    AIProviderError,
    AIRateLimitError,
    AIResponseError,
    AITimeoutError,
)
from app.evaluation.judge.prompts import SYSTEM_PROMPT, build_judge_prompt
from app.evaluation.judge.rubric import RUBRIC_VERSION
from app.evaluation.judge.safeguards import audit_judge_response
from app.evaluation.judge.schemas import AIJudgeResponse, JudgeResult, JudgeScores
from app.insights.evidence import extract_verified_facts
from app.schemas.analysis_result import AnalysisResult


def answer_texts_from_insights(insights: dict[str, Any] | None) -> list[str]:
    """The LLM-authored text a user actually reads, in reading order.

    The deterministic ``summary`` built by ``AnalysisResponseService`` is not
    included: it is computed from the result, not generated, so judging it
    would attribute pipeline arithmetic to the model.
    """
    if not insights:
        return []
    texts: list[str] = []
    summary = insights.get("summary")
    if isinstance(summary, str) and summary.strip():
        texts.append(summary.strip())
    for key in ("key_insights", "possible_drivers"):
        for item in insights.get(key) or []:
            if isinstance(item, dict):
                statement = item.get("statement")
                if isinstance(statement, str) and statement.strip():
                    texts.append(statement.strip())
    for limitation in insights.get("limitations") or []:
        if isinstance(limitation, str) and limitation.strip():
            texts.append(limitation.strip())
    return texts


def _error_code(exc: Exception) -> str:
    if isinstance(exc, AIConfigurationError):
        return "AI_NOT_CONFIGURED"
    if isinstance(exc, AITimeoutError):
        return "AI_TIMEOUT"
    if isinstance(exc, AIRateLimitError):
        return "AI_RATE_LIMITED"
    if isinstance(exc, AIResponseError):
        return "AI_INVALID_RESPONSE"
    if isinstance(exc, AIProviderError):
        return "AI_PROVIDER_ERROR"
    return "JUDGE_ERROR"


class JudgeService:
    """Scores generated answers. Advisory: nothing here can fail a CI gate."""

    def __init__(
        self,
        provider: AIProvider,
        *,
        provider_name: str | None = None,
        model: str | None = None,
    ):
        self._provider = provider
        self.provider_name = provider_name or type(provider).__name__
        self.model = model

    async def evaluate(
        self,
        *,
        case_id: str,
        question: str,
        result: AnalysisResult,
        insights: dict[str, Any] | None = None,
        sql: str | None = None,
        analysis_type: str | None = None,
        reference_answer: str | None = None,
        answer_texts: Sequence[str] | None = None,
    ) -> JudgeResult:
        """Judge one answer. Never raises: failures become ``unscored``."""
        started = time.perf_counter()
        texts = list(answer_texts) if answer_texts is not None else answer_texts_from_insights(insights)
        reference_available = bool(reference_answer and reference_answer.strip())
        judged_at = datetime.datetime.now(datetime.timezone.utc)

        prompt = build_judge_prompt(
            case_id=case_id,
            question=question,
            answer_texts=texts,
            result=result,
            verified_facts=extract_verified_facts(result).as_context_lines(),
            sql=sql,
            analysis_type=analysis_type,
            reference_answer=reference_answer,
        )

        try:
            response = await self._provider.generate_structured_output(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=prompt,
                response_model=AIJudgeResponse,
            )
        except Exception as exc:  # noqa: BLE001 - every failure is an outcome here
            return self._unscored(
                case_id=case_id,
                exc=exc,
                started=started,
                judged_at=judged_at,
                reference_available=reference_available,
            )

        audit = audit_judge_response(
            response,
            answer_texts=texts,
            result=result,
            reference_available=reference_available,
        )
        return JudgeResult(
            case_id=case_id,
            rubric_version=RUBRIC_VERSION,
            verdict=audit.verdict,
            scores=audit.scores,
            weighted_score=audit.weighted_score,
            rationale=response.rationale,
            claims=audit.claims,
            unsupported_claims=audit.unsupported_claims,
            deterministic_unsupported_claims=audit.deterministic_unsupported_claims,
            # Kept separate so a lenient judge is visible in the artifact.
            judge_reported_unsupported=response.unsupported_claims,
            caps_applied=audit.caps_applied,
            insufficient_evidence=audit.insufficient_evidence,
            judge_verdict=response.verdict,
            judge_rubric_version=response.rubric_version,
            confidence=response.confidence,
            latency_ms=int((time.perf_counter() - started) * 1000),
            judged_at=judged_at,
            provider=self.provider_name,
            model=self.model,
        )

    def _unscored(
        self,
        *,
        case_id: str,
        exc: Exception,
        started: float,
        judged_at: datetime.datetime,
        reference_available: bool,
    ) -> JudgeResult:
        code = _error_code(exc)
        return JudgeResult(
            case_id=case_id,
            rubric_version=RUBRIC_VERSION,
            verdict="unscored",
            scores=JudgeScores(),
            caps_applied=[],
            insufficient_evidence=[] if reference_available else ["no_reference_answer"],
            error_code=code,
            error_message=str(exc)[:500],
            latency_ms=int((time.perf_counter() - started) * 1000),
            judged_at=judged_at,
            provider=self.provider_name,
            model=self.model,
        )


__all__ = ["JudgeService", "answer_texts_from_insights"]
