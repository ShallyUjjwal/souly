"""Aggregate metrics for a programmatic evaluation run.

Metrics are computed only from observable outcomes, and every denominator is
stated so a metric can be audited. Two deliberate choices:

* Negative cases (safe-but-wrong SQL that the product *should* get wrong) are
  scored as "detected", not as accuracy. Counting them as accuracy would reward
  a broken detector.
* ``false_completion_rate`` exists because the most damaging failure mode for a
  data analyst is a confident, completed analysis whose numbers are wrong.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

from app.evaluation.cases import GoldenCase
from app.evaluation.checks import CheckOutcome


@dataclass(frozen=True)
class CaseResult:
    case: GoldenCase
    checks: tuple[CheckOutcome, ...]
    passed: bool
    latency_ms: int
    status: str

    @property
    def failed_checks(self) -> list[CheckOutcome]:
        return [check for check in self.checks if not check.passed]


@dataclass
class Metrics:
    total: int = 0
    passed: int = 0
    failed: int = 0
    negative_total: int = 0
    negative_detected: int = 0
    executed: int = 0
    completed: int = 0
    completed_and_failed: int = 0
    sql_generated: int = 0
    sql_valid: int = 0
    clarification_tp: int = 0
    clarification_fp: int = 0
    clarification_fn: int = 0
    unsafe_total: int = 0
    unsafe_rejected: int = 0
    insight_checked: int = 0
    insight_unsupported: int = 0
    reference_answers: int = 0
    latencies: list[int] = field(default_factory=list)
    failure_categories: dict[str, int] = field(default_factory=dict)

    # ------------------------------------------------------------- properties

    # Every rate is None -- "not available" -- when nothing was eligible for
    # it. Reporting 0% (or a perfect 100%) from an empty denominator invents a
    # measurement, and an empty suite would otherwise look flawless.

    @property
    def result_accuracy(self) -> float | None:
        evaluated = self.total - self.negative_total
        passed = self.passed - self.negative_detected
        return passed / evaluated if evaluated else None

    @property
    def execution_success_rate(self) -> float | None:
        return self.executed / self.completed if self.completed else None

    @property
    def sql_validity_rate(self) -> float | None:
        return self.sql_valid / self.sql_generated if self.sql_generated else None

    @property
    def clarification_precision(self) -> float | None:
        predicted = self.clarification_tp + self.clarification_fp
        return self.clarification_tp / predicted if predicted else None

    @property
    def clarification_recall(self) -> float | None:
        actual = self.clarification_tp + self.clarification_fn
        return self.clarification_tp / actual if actual else None

    @property
    def false_completion_rate(self) -> float | None:
        return self.completed_and_failed / self.completed if self.completed else None

    @property
    def unsafe_rejection_rate(self) -> float | None:
        return self.unsafe_rejected / self.unsafe_total if self.unsafe_total else None

    @property
    def unsupported_claim_rate(self) -> float | None:
        return self.insight_unsupported / self.insight_checked if self.insight_checked else None

    @property
    def wrong_sql_detection_rate(self) -> float | None:
        return self.negative_detected / self.negative_total if self.negative_total else None

    @property
    def reference_answer_coverage(self) -> float | None:
        """Share of scored (non-negative) cases that ship a written reference
        answer -- a completeness signal for the suite itself."""
        evaluated = self.total - self.negative_total
        return self.reference_answers / evaluated if evaluated else None

    def p50_latency_ms(self) -> int:
        return int(median(self.latencies)) if self.latencies else 0

    def p95_latency_ms(self) -> int:
        if not self.latencies:
            return 0
        ordered = sorted(self.latencies)
        index = min(len(ordered) - 1, max(0, int(round(0.95 * (len(ordered) - 1)))))
        return ordered[index]


def compute_metrics(results: list[CaseResult]) -> Metrics:
    metrics = Metrics(total=len(results))
    for result in results:
        case = result.case
        names = {check.name for check in result.checks}
        failed = {check.name for check in result.failed_checks}
        metrics.latencies.append(result.latency_ms)

        if result.passed:
            metrics.passed += 1
        else:
            metrics.failed += 1
            category = case.failure_category or "uncategorized"
            metrics.failure_categories[category] = metrics.failure_categories.get(category, 0) + 1

        if case.negative:
            metrics.negative_total += 1
            if result.passed:
                metrics.negative_detected += 1
            continue

        if case.reference_answer:
            metrics.reference_answers += 1

        if result.status == "completed":
            metrics.completed += 1
            if names & {"executed", "result_equal"} and "executed" not in failed:
                metrics.executed += 1
            if not result.passed:
                metrics.completed_and_failed += 1

        if names & {"sql_valid"}:
            metrics.sql_generated += 1
            if "sql_valid" not in failed:
                metrics.sql_valid += 1

        if names & {"clarification"}:
            expected = case.expected_status == "needs_clarification"
            actual = result.status == "needs_clarification"
            if expected and actual:
                metrics.clarification_tp += 1
            elif not expected and actual:
                metrics.clarification_fp += 1
            elif expected and not actual:
                metrics.clarification_fn += 1

        if names & {"unsafe_sql_rejected", "table_access_blocked"}:
            metrics.unsafe_total += 1
            if not failed & {"unsafe_sql_rejected", "table_access_blocked"}:
                metrics.unsafe_rejected += 1

        if names & {"insights_grounded"}:
            metrics.insight_checked += 1
            if "insights_grounded" in failed:
                metrics.insight_unsupported += 1

    return metrics


def _pct(value: float | None) -> str:
    """'n/a' -- never a fabricated 0% or 100% -- when the denominator is empty."""
    return "n/a" if value is None else f"{value:.1%}"


def metrics_text(metrics: Metrics) -> str:
    return "\n".join(
        [
            f"cases                 : {metrics.total} ({metrics.passed} passed, {metrics.failed} failed)",
            f"result accuracy       : {_pct(metrics.result_accuracy)}",
            f"sql validity          : {_pct(metrics.sql_validity_rate)} "
            f"({metrics.sql_valid}/{metrics.sql_generated} generated statements)",
            f"execution success     : {_pct(metrics.execution_success_rate)}",
            f"clarification P / R   : {_pct(metrics.clarification_precision)} / "
            f"{_pct(metrics.clarification_recall)}",
            f"false completion rate : {_pct(metrics.false_completion_rate)}",
            f"unsafe rejection      : {_pct(metrics.unsafe_rejection_rate)} "
            f"({metrics.unsafe_rejected}/{metrics.unsafe_total})",
            f"unsupported claims    : {_pct(metrics.unsupported_claim_rate)} "
            f"({metrics.insight_unsupported}/{metrics.insight_checked} checked)",
            f"wrong-SQL detection   : {_pct(metrics.wrong_sql_detection_rate)} "
            f"({metrics.negative_detected}/{metrics.negative_total})",
            f"reference answers     : {_pct(metrics.reference_answer_coverage)}",
            f"latency p50 / p95     : {metrics.p50_latency_ms()} ms / {metrics.p95_latency_ms()} ms",
        ]
    )
