"""Evaluation runner: executes golden cases through the production pipeline.

Nothing here re-implements analysis. A case is handed to ``AnalystService``
(single dataset) or ``MultiTableAnalysisService`` (cross-dataset data model),
which is the same code path the API uses: planner -> SQL generation -> AST
validation -> read-only execution -> visualization -> evidence-grounded
insights. The runner only observes the resulting ``Analysis`` row and applies
``checks.py`` to it.

The AI proposals come from ``ScriptedProvider``, so a run is deterministic and
free. That is a deliberate boundary: this runner measures the *pipeline and its
guarantees*, not a model's quality. Live-model measurement is a separate,
opt-in mode that reuses this runner with a real provider.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.ai.analyst import AnalystService
from app.analysis.schemas import AnalysisPlan
from app.data_models.multi_table import MultiTableAnalysisService
from app.evaluation.cases import GoldenCase
from app.evaluation.checks import CheckOutcome, Observation, run_checks
from app.evaluation.fixtures import FixtureRegistry
from app.evaluation.metrics import CaseResult
from app.evaluation.providers import ScriptedProvider
from app.schemas.analysis_result import AnalysisResult
from app.utils.errors import SoulyError
from app.visualization.recommender import VisualizationRecommender

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Callable

    from app.ai.provider import AIProvider


@dataclass
class CaseOutcome:
    case: GoldenCase
    observation: Observation
    checks: list[CheckOutcome] = field(default_factory=list)
    passed: bool = False
    error: str | None = None

    @property
    def failed_checks(self) -> list[CheckOutcome]:
        return [check for check in self.checks if not check.passed]

    def as_text(self) -> str:
        head = "PASS" if self.passed else "FAIL"
        line = f"{head} {self.case.case_id} [{self.case.difficulty}/{self.case.domain}]"
        if self.error:
            line += f"\n     pipeline error: {self.error}"
        for check in self.failed_checks:
            line += (
                f"\n     {check.name}: expected={check.expected!r} "
                f"actual={check.actual!r}"
            )
            if check.detail:
                line += f" ({check.detail})"
        return line


class EvaluationRunner:
    def __init__(
        self,
        db: Session,
        registry: FixtureRegistry | None = None,
        *,
        provider_factory: Callable[[GoldenCase], AIProvider] | None = None,
    ) -> None:
        self.db = db
        self.registry = registry or FixtureRegistry(db)
        # Optional, explicit live-provider hook (used by ``cli judge --provider
        # live``). ``None`` keeps the deterministic scripted provider, so the
        # programmatic gate behaves exactly as before.
        self._provider_factory = provider_factory

    # ------------------------------------------------------------------ public

    async def run_case(self, case: GoldenCase) -> CaseOutcome:
        started = time.perf_counter()
        provider, anchor = self._provider_for(case)
        status = "error"
        error: str | None = None
        analysis = None

        try:
            if case.dataset_reference.kind == "multi":
                model = self.registry.model(case.dataset_reference.ref)
                analysis = await MultiTableAnalysisService(self.db, provider).analyze_model_question(
                    model, case.question
                )
            else:
                dataset = self.registry.instance(case.dataset_reference.ref).dataset(anchor)
                analysis = await AnalystService(self.db, provider).generate_analysis(
                    dataset.id, case.question
                )
            status = analysis.execution_status
        except SoulyError as exc:
            error = f"{exc.code}: {exc.message}"
        except Exception as exc:  # noqa: BLE001 - recorded per case, never aborts the suite
            error = f"{type(exc).__name__}: {exc}"

        latency_ms = int((time.perf_counter() - started) * 1000)
        observation = self._observe(analysis, latency_ms, error)
        checks = run_checks(case, observation)
        passed = self._decide(case, checks)
        return CaseOutcome(
            case=case,
            observation=observation,
            checks=checks,
            passed=passed,
            error=error,
        )

    async def run(self, cases: list[GoldenCase]) -> list[CaseOutcome]:
        outcomes: list[CaseOutcome] = []
        for case in cases:
            outcomes.append(await self.run_case(case))
        return outcomes

    # ----------------------------------------------------------------- private

    def _provider_for(self, case: GoldenCase) -> tuple[AIProvider, str | None]:
        instance = self.registry.instance(case.dataset_reference.ref)
        tables = {name: dataset.table_name for name, dataset in instance.datasets.items()}
        anchor = instance.definition.anchor or next(iter(instance.datasets))
        tables[""] = tables[anchor]
        if self._provider_factory is not None:
            return self._provider_factory(case), anchor
        return ScriptedProvider(case.script, tables=tables, anchor=anchor), anchor

    def _observe(self, analysis: Any, latency_ms: int, error: str | None) -> Observation:
        if analysis is None:
            return Observation(status="error", error_code=error, latency_ms=latency_ms)

        metadata: dict[str, Any] = analysis.result_metadata or {}
        validation = metadata.get("validation") or {}
        result = None
        if metadata.get("result"):
            try:
                result = AnalysisResult.model_validate(metadata["result"])
            except Exception:  # noqa: BLE001 - a malformed result is an observation, not a crash
                result = None

        visualization_type = None
        if result is not None:
            plan = None
            if metadata.get("plan"):
                try:
                    plan = AnalysisPlan.model_validate(metadata["plan"])
                except Exception:  # noqa: BLE001
                    plan = None
            try:
                visualization_type = VisualizationRecommender().recommend(
                    result, plan=plan
                ).primary.type.value
            except Exception:  # noqa: BLE001 - recommendation is presentation, not correctness
                visualization_type = None

        error_code = None
        if metadata.get("error"):
            error_code = (metadata["error"] or {}).get("code")

        return Observation(
            status=analysis.execution_status,
            analysis_id=str(getattr(analysis, "id", None)) if getattr(analysis, "id", None) is not None else None,
            generated_sql=analysis.generated_sql,
            validated=bool(validation.get("valid")),
            normalized_sql=validation.get("normalized_sql"),
            validation_errors=tuple(validation.get("validation_errors") or ()),
            executed=bool(result is not None),
            result=result,
            visualization_type=visualization_type,
            insights=analysis.insights,
            analysis_type=analysis.analysis_type,
            error_code=error_code,
            latency_ms=latency_ms,
        )

    @staticmethod
    def _decide(case: GoldenCase, checks: list[CheckOutcome]) -> bool:
        by_name = {check.name: check for check in checks}
        if case.negative:
            return all(
                name in by_name and not by_name[name].passed
                for name in case.expect_detected_failure
            )
        return all(check.passed for check in checks)


def to_case_results(outcomes: list[CaseOutcome]) -> list[CaseResult]:
    return [
        CaseResult(
            case=outcome.case,
            checks=tuple(outcome.checks),
            passed=outcome.passed,
            latency_ms=outcome.observation.latency_ms,
            status=outcome.observation.status,
        )
        for outcome in outcomes
    ]
