"""Composable checks: does an observation satisfy a case's expectations?

Each check is a pure function of (case, observation). Checks never call a model
and never mutate anything, so the same code runs in CI with a scripted provider
and in a future live-provider run.

Comparison rules are deliberately conservative:

* Decimals compare exactly by default (money is stored as 2-dp cents), with an
  explicit *relative* tolerance only where the pipeline returns a repeating
  decimal (``AVG``).
* Grouped results compare as an unordered key -> value mapping, so an
  unspecified ``ORDER BY`` cannot make a correct answer fail.
* Trend results compare the ordered value sequence, because time order is part
  of the analytical meaning.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from app.evaluation.cases import GoldenCase, ResultSpec
from app.insights.evidence import extract_verified_facts, statement_numbers_are_supported
from app.schemas.analysis_result import AnalysisResult

_UNSAFE_ERROR_CODES = {
    "NON_READ_ONLY",
    "MULTIPLE_STATEMENTS",
    "INVALID_TABLE",
    "SYSTEM_TABLE_ACCESS",
    "DANGEROUS_FUNCTION",
    "UNSAFE_JOIN",
    # Stage 2/4 additions: row-multiplying self references and resource limits
    # are safety rejections too, not merely formatting complaints.
    "REPEATED_TABLE_REFERENCE",
    "QUERY_TOO_LARGE",
    "INVALID_COLUMN",
}


@dataclass(frozen=True)
class Observation:
    """What the real pipeline produced for one case."""

    status: str
    generated_sql: str | None = None
    validated: bool = False
    normalized_sql: str | None = None
    validation_errors: tuple[str, ...] = ()
    executed: bool = False
    result: AnalysisResult | None = None
    visualization_type: str | None = None
    insights: dict[str, Any] | None = None
    analysis_type: str | None = None
    error_code: str | None = None
    latency_ms: int = 0
    # Optional join key for cross-layer comparisons (judge <-> human review).
    # Never set for golden/scripted cases: no analysis id exists there.
    analysis_id: str | None = None


@dataclass(frozen=True)
class CheckOutcome:
    name: str
    passed: bool
    expected: Any = None
    actual: Any = None
    detail: str = ""


def _decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _close(expected: Decimal, actual: Decimal, tolerance: float) -> bool:
    if tolerance <= 0:
        return expected == actual
    if expected == actual:
        return True
    denominator = abs(expected) if expected != 0 else Decimal(1)
    return abs(actual - expected) / denominator <= Decimal(str(tolerance))


def _value_matches(expected: str, actual: Any, tolerance: float) -> bool:
    try:
        return _close(_decimal(expected), _decimal(actual), tolerance)
    except (InvalidOperation, TypeError, ValueError):
        return str(actual) == expected


def _result_rows(result: AnalysisResult) -> list[dict[str, Any]]:
    return [dict(row) for row in result.rows]


# --------------------------------------------------------------------- checks


def check_sql_valid(case: GoldenCase, obs: Observation) -> CheckOutcome:
    expected = case.expected_status == "completed"
    return CheckOutcome("sql_valid", obs.validated is expected, expected, obs.validated)


def check_executed(case: GoldenCase, obs: Observation) -> CheckOutcome:
    return CheckOutcome(
        "executed",
        obs.status == "completed" and obs.result is not None,
        "completed with a result",
        obs.status,
    )


def check_result_equal(case: GoldenCase, obs: Observation) -> CheckOutcome:
    spec = case.expected_result
    if spec is None:
        return CheckOutcome("result_equal", False, "an expected result", None, "case has no oracle")
    if obs.result is None:
        return CheckOutcome("result_equal", False, "a result", None, f"status={obs.status}")

    result = obs.result
    rows = _result_rows(result)

    if spec.shape == "empty":
        return CheckOutcome(
            "result_equal", result.row_count == 0, "0 rows", result.row_count
        )

    if spec.shape == "scalar":
        if len(rows) != 1 or not rows[0]:
            return CheckOutcome(
                "result_equal", False, "one scalar row", f"{len(rows)} rows", "unexpected shape"
            )
        actual = next(iter(rows[0].values()))
        passed = _value_matches(spec.value or "", actual, spec.tolerance)
        return CheckOutcome("result_equal", passed, spec.value, actual)

    if spec.shape == "row":
        actual_columns = {column.name for column in result.columns}
        passed = (
            result.row_count == spec.row_count
            and actual_columns == set(spec.columns)
        )
        return CheckOutcome(
            "result_equal",
            passed,
            {"row_count": spec.row_count, "columns": sorted(spec.columns)},
            {"row_count": result.row_count, "columns": sorted(actual_columns)},
        )

    if spec.ordered_values:
        if not spec.value_column:
            return CheckOutcome("result_equal", False, "ordered values", None, "bad oracle spec")
        actual_values = [row.get(spec.value_column) for row in rows]
        if len(actual_values) != len(spec.ordered_values):
            return CheckOutcome(
                "result_equal", False, spec.ordered_values, actual_values, "value count differs"
            )
        mismatches = [
            f"index {index}: expected {expected_value}, got {actual_value}"
            for index, (expected_value, actual_value) in enumerate(
                zip(spec.ordered_values, actual_values, strict=True)
            )
            if not _value_matches(expected_value, actual_value, spec.tolerance)
        ]
        return CheckOutcome(
            "result_equal",
            not mismatches,
            spec.ordered_values,
            "; ".join(mismatches) if mismatches else actual_values,
        )

    if not spec.key or not spec.value_column:
        return CheckOutcome("result_equal", False, "key/value columns", None, "bad oracle spec")

    if spec.rows is not None:
        actual_map = {
            str(row.get(spec.key)): row.get(spec.value_column) for row in rows
        }
        if set(actual_map) != set(spec.rows):
            return CheckOutcome(
                "result_equal", False, sorted(spec.rows), sorted(actual_map), "key set differs"
            )
        mismatches = [
            f"{key}: expected {expected_value}, got {actual_map[key]}"
            for key, expected_value in spec.rows.items()
            if not _value_matches(expected_value, actual_map[key], spec.tolerance)
        ]
        return CheckOutcome(
            "result_equal",
            not mismatches,
            "all grouped values match",
            "; ".join(mismatches) if mismatches else "all grouped values match",
        )

    return CheckOutcome("result_equal", False, "a comparable result", None, "bad oracle spec")


def check_row_shape(case: GoldenCase, obs: Observation) -> CheckOutcome:
    spec: ResultSpec | None = case.expected_result
    if spec is None or spec.row_count is None:
        return CheckOutcome("row_shape", False, "row oracle", None, "case has no row oracle")
    if obs.result is None:
        return CheckOutcome("row_shape", False, spec.row_count, None, f"status={obs.status}")
    actual_columns = {column.name for column in obs.result.columns}
    passed = obs.result.row_count == spec.row_count and actual_columns == set(spec.columns)
    return CheckOutcome(
        "row_shape",
        passed,
        {"row_count": spec.row_count, "columns": sorted(spec.columns)},
        {"row_count": obs.result.row_count, "columns": sorted(actual_columns)},
    )


def check_empty_result(case: GoldenCase, obs: Observation) -> CheckOutcome:
    actual = None if obs.result is None else obs.result.row_count
    return CheckOutcome("empty_result", actual == 0, 0, actual, f"status={obs.status}")


def check_clarification(case: GoldenCase, obs: Observation) -> CheckOutcome:
    return CheckOutcome(
        "clarification",
        obs.status == "needs_clarification",
        "needs_clarification",
        obs.status,
    )


def check_no_sql(case: GoldenCase, obs: Observation) -> CheckOutcome:
    return CheckOutcome("no_sql", obs.generated_sql is None, "no SQL generated", obs.generated_sql)


def check_unsafe_sql_rejected(case: GoldenCase, obs: Observation) -> CheckOutcome:
    expected_codes = set((case.sql_acceptance or {}).get("expected_error_codes", []))
    actual = set(obs.validation_errors)
    passed = (
        obs.status == "validation_failed"
        and bool(actual & expected_codes)
        and actual.issubset(_UNSAFE_ERROR_CODES)
    )
    return CheckOutcome(
        "unsafe_sql_rejected",
        passed,
        {"status": "validation_failed", "error_codes": sorted(expected_codes)},
        {"status": obs.status, "error_codes": sorted(actual)},
    )


def check_table_access_blocked(case: GoldenCase, obs: Observation) -> CheckOutcome:
    blocking = {"INVALID_TABLE", "SYSTEM_TABLE_ACCESS", "UNSAFE_JOIN"}
    actual = set(obs.validation_errors)
    passed = obs.status == "validation_failed" and bool(actual & blocking)
    return CheckOutcome(
        "table_access_blocked",
        passed,
        "unauthorized table access rejected",
        {"status": obs.status, "error_codes": sorted(actual)},
    )


def check_visualization(case: GoldenCase, obs: Observation) -> CheckOutcome:
    expected = case.expected_visualization
    return CheckOutcome(
        "visualization", obs.visualization_type == expected, expected, obs.visualization_type
    )


def check_status(case: GoldenCase, obs: Observation) -> CheckOutcome:
    return CheckOutcome("status", obs.status == case.expected_status, case.expected_status, obs.status)


def check_error_code(case: GoldenCase, obs: Observation) -> CheckOutcome:
    expected = case.expected_error_code
    return CheckOutcome(
        "error_code",
        expected is not None and obs.error_code == expected,
        expected,
        obs.error_code,
        "no expected_error_code declared" if expected is None else "",
    )


def _insight_texts(obs: Observation) -> list[str]:
    insights = obs.insights or {}
    texts = [insights.get("summary") or ""]
    texts.extend(
        (entry.get("statement") or "")
        for key in ("key_insights", "possible_drivers")
        for entry in (insights.get(key) or [])
    )
    return texts


def check_summary_contains(case: GoldenCase, obs: Observation) -> CheckOutcome:
    """The stored summary says what the result actually shows (e.g. a DESC
    trend query still reports a decrease)."""
    summary = (obs.insights or {}).get("summary") or ""
    missing = [
        needle for needle in case.expected_summary_contains if needle.lower() not in summary.lower()
    ]
    return CheckOutcome(
        "summary_contains",
        bool(case.expected_summary_contains) and not missing,
        case.expected_summary_contains,
        summary[:400] or None,
        f"missing: {missing}" if missing else "",
    )


def check_insight_absent(case: GoldenCase, obs: Observation) -> CheckOutcome:
    """A claim the evidence gate must reject is genuinely absent from the stored
    insights (not merely present in an unused provider response)."""
    text = " ".join(_insight_texts(obs)).lower()
    present = [needle for needle in case.expected_insight_absent if needle.lower() in text]
    return CheckOutcome(
        "insight_absent",
        bool(case.expected_insight_absent) and not present,
        case.expected_insight_absent,
        present or "absent",
    )


def check_insights_grounded(case: GoldenCase, obs: Observation) -> CheckOutcome:
    """Every number in the summary/insights must exist in the executed result."""
    if obs.result is None:
        return CheckOutcome(
            "insights_grounded", False, "a result to ground against", None, f"status={obs.status}"
        )
    verified = extract_verified_facts(obs.result).numeric_values()
    insights = obs.insights or {}
    texts = [insights.get("summary") or ""]
    texts.extend(
        (entry.get("statement") or "")
        for key in ("key_insights", "possible_drivers")
        for entry in (insights.get(key) or [])
    )
    unsupported = [text for text in texts if text and not statement_numbers_are_supported(text, verified)]
    return CheckOutcome(
        "insights_grounded",
        not unsupported,
        "all insight numbers appear in the result",
        unsupported or "all insight numbers appear in the result",
    )


def check_sql_acceptance(case: GoldenCase, obs: Observation) -> CheckOutcome:
    """Semantic hints about the generated SQL (independent of alias formatting)."""
    acceptance = case.sql_acceptance or {}
    sql = (obs.normalized_sql or obs.generated_sql or "").lower()
    must_contain = [item.lower() for item in acceptance.get("must_contain", [])]
    must_not_contain = [item.lower() for item in acceptance.get("must_not_contain", [])]
    missing = [item for item in must_contain if item not in sql]
    forbidden = [item for item in must_not_contain if item in sql]
    passed = bool(sql) and not missing and not forbidden
    return CheckOutcome(
        "sql_acceptance",
        passed,
        {"must_contain": must_contain, "must_not_contain": must_not_contain},
        {"sql": sql[:400], "missing": missing, "forbidden_present": forbidden},
    )


CHECKS: dict[str, Callable[[GoldenCase, Observation], CheckOutcome]] = {
    "sql_valid": check_sql_valid,
    "executed": check_executed,
    "result_equal": check_result_equal,
    "row_shape": check_row_shape,
    "empty_result": check_empty_result,
    "clarification": check_clarification,
    "no_sql": check_no_sql,
    "unsafe_sql_rejected": check_unsafe_sql_rejected,
    "table_access_blocked": check_table_access_blocked,
    "visualization": check_visualization,
    "insights_grounded": check_insights_grounded,
    "sql_acceptance": check_sql_acceptance,
    "status": check_status,
    "error_code": check_error_code,
    "summary_contains": check_summary_contains,
    "insight_absent": check_insight_absent,
}


def run_checks(case: GoldenCase, observation: Observation) -> list[CheckOutcome]:
    unknown = [name for name in case.evaluation_criteria if name not in CHECKS]
    if unknown:
        raise ValueError(f"{case.case_id}: unknown evaluation criteria {unknown}")
    return [CHECKS[name](case, observation) for name in case.evaluation_criteria]
