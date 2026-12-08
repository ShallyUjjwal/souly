"""Deterministic scripted AI provider for evaluation runs.

The evaluation gate must exercise the *real* pipeline (planner -> SQL generator
-> AST validation -> read-only execution -> insights) without a network call or
a paid provider. This provider fills exactly the role the live model plays: it
returns typed, structured proposals from the case's script.

SQL scripts may reference physical tables by placeholder -- ``{table}`` for the
case's anchor dataset, or ``{table:retail_customers.csv}`` inside a multi-table
fixture -- because dataset physical names are generated at ingestion time and
must never be hard-coded in a golden case.

It is intentionally strict: any AI call a case did not script raises, because
an unexpected model call in a deterministic suite means the pipeline changed
shape and the result would no longer be reproducible.
"""

from __future__ import annotations

import re
from typing import TypeVar

from pydantic import BaseModel

from app.ai.provider import (
    AIProvider,
    AIProviderError,
    AIRateLimitError,
    AIResponseError,
    AIResponseTruncatedError,
    AITimeoutError,
)
from app.analysis.schemas import AIAnalysisPlanSuggestion
from app.analysis.types import AnalysisType
from app.evaluation.cases import CaseScript
from app.insights.schemas import AIInsightResponse
from app.schemas.analysis import SQLGenerationResult

T = TypeVar("T", bound=BaseModel)

_TABLE_TOKEN = re.compile(r"\{table(?::([^}]+))?\}")

# Scripted provider failures, exactly as the live providers would raise them.
_SCRIPTED_ERRORS = {
    "timeout": AITimeoutError,
    "rate_limited": AIRateLimitError,
    "invalid_response": AIResponseError,
    "truncated_response": AIResponseTruncatedError,
    "provider_error": AIProviderError,
}


class UnscriptedAICall(AssertionError):
    """A case reached an AI call its script does not define."""


class ScriptedProvider(AIProvider):
    def __init__(
        self,
        script: CaseScript | None = None,
        *,
        tables: dict[str, str] | None = None,
        anchor: str | None = None,
    ) -> None:
        self.script = script or CaseScript()
        # Maps a fixture file name ("retail_customers.csv") -> physical table.
        # The "" key is the case's anchor dataset.
        self._tables = tables or {}
        self._anchor = anchor or ""
        self.calls: list[str] = []

    async def generate_structured_output(
        self, *, system_prompt: str, user_prompt: str, response_model: type[T]
    ) -> T:
        name = response_model.__name__
        self.calls.append(name)

        if self.script.raise_error:
            raise _SCRIPTED_ERRORS[self.script.raise_error]()

        if name == "AIAnalysisPlanSuggestion":
            return self._plan(response_model)
        if name == "SQLGenerationResult":
            return self._sql(response_model)
        if name == "AIInsightResponse":
            return self._insight(response_model)

        raise UnscriptedAICall(
            f"Evaluation case triggered an unscripted AI call ({name}). "
            "Script the response or use a question the deterministic planner resolves."
        )

    # ------------------------------------------------------------------ pieces

    def render_sql(self, sql: str) -> str:
        """Replace table placeholders with quoted physical table names."""

        def _replace(match: re.Match[str]) -> str:
            key = match.group(1) or self._anchor
            try:
                physical = self._tables[key]
            except KeyError as exc:
                raise UnscriptedAICall(
                    f"No physical table registered for placeholder '{key}'. "
                    f"Known keys: {sorted(self._tables)}"
                ) from exc
            return f'"{physical}"'

        return _TABLE_TOKEN.sub(_replace, sql)

    def _plan(self, response_model: type[T]) -> T:
        plan = self.script.plan
        if plan is None:
            raise UnscriptedAICall(
                "The deterministic planner could not classify this question and the "
                "case has no scripted plan."
            )
        return response_model.model_validate(
            {
                "analysis_type": AnalysisType(plan.analysis_type),
                "confidence": plan.confidence,
                "metric_columns": plan.metric_columns,
                "group_by_columns": plan.group_by_columns,
                "needs_clarification": plan.needs_clarification,
                "clarification_question": plan.clarification_question,
            }
        )

    def _sql(self, response_model: type[T]) -> T:
        if self.script.clarification:
            return response_model.model_validate(
                {
                    "supported": True,
                    "analysis_type": self._sql_analysis_type(),
                    "confidence": 0.9,
                    "sql": None,
                    "clarification_needed": True,
                    "clarification_question": self.script.clarification,
                }
            )
        if not self.script.sql:
            raise UnscriptedAICall(
                "This case reached SQL generation without a scripted SQL statement."
            )
        return response_model.model_validate(
            {
                "supported": True,
                "analysis_type": self._sql_analysis_type(),
                "confidence": 0.9,
                "sql": self.render_sql(self.script.sql),
                "clarification_needed": False,
            }
        )

    def _sql_analysis_type(self) -> AnalysisType:
        if self.script.plan is not None:
            return AnalysisType(self.script.plan.analysis_type)
        return AnalysisType.EXPLORATORY

    def _insight(self, response_model: type[T]) -> T:
        insight = self.script.insight
        if insight is None:
            # Empty insight payload: the analysis still completes and keeps its
            # deterministic summary, exactly as a provider returning nothing useful.
            return response_model.model_validate(
                {"summary": "", "insights": [], "possible_drivers": [], "limitations": []}
            )
        return response_model.model_validate(
            {
                "summary": insight.summary,
                "insights": insight.insights,
                "possible_drivers": insight.possible_drivers,
                "limitations": insight.limitations,
            }
        )


__all__ = ["ScriptedProvider", "UnscriptedAICall", "SQLGenerationResult"]
