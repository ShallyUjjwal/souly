"""Typed golden-evaluation cases and suite loading.

A case is the single source of truth for one evaluation question: which
dataset(s) it runs against, what the product is expected to do, how the result
must compare, which checks apply, and (for deterministic runs) what the
scripted provider should propose.

Expected values are *not* authored here by hand: ``app/evaluation/build.py``
computes them from the fixture bytes with an independent Python oracle and
writes the JSONL files. This module only validates and loads what was built.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

GoldenDir = Path(__file__).resolve().parent / "golden"

SUITES: dict[str, str] = {
    "core": "core.jsonl",
    "multi": "multi.jsonl",
    "adversarial": "adversarial.jsonl",
    # Hand-authored reliability regressions (Stages 2-4): conformance refusals,
    # provider/execution failures and insight-grounding behaviour that the
    # generated oracle suites do not cover. Not produced by build.py; these
    # cases assert pipeline outcomes, not fixture-derived values.
    "reliability": "reliability.jsonl",
}

ExpectedStatus = Literal[
    "completed",
    "needs_clarification",
    "validation_failed",
    "generation_failed",
    "execution_failed",
]

Difficulty = Literal["easy", "medium", "hard", "edge"]
DatasetKind = Literal["single", "multi"]


class DatasetReference(BaseModel):
    ref: str = Field(min_length=1)
    kind: DatasetKind = "single"


class ResultSpec(BaseModel):
    """How to compare the executed result with the oracle.

    ``shape`` selects the comparison strategy; ``tolerance`` is a *relative*
    tolerance (0 means exact Decimal comparison).
    """

    shape: Literal["scalar", "row", "rows", "empty"]
    value: str | None = None
    tolerance: float = 0.0
    key: str | None = None
    value_column: str | None = None
    rows: dict[str, str] | None = None
    ordered_values: list[str] | None = None
    row_count: int | None = None
    columns: list[str] = []

    @model_validator(mode="after")
    def _check_shape(self) -> "ResultSpec":
        if self.shape == "scalar" and self.value is None:
            raise ValueError("scalar results need 'value'")
        if self.shape == "row" and (self.row_count is None or not self.columns):
            raise ValueError("row results need 'row_count' and 'columns'")
        if self.shape == "rows":
            if not self.rows and not self.ordered_values:
                raise ValueError("rows results need 'rows' or 'ordered_values'")
            if self.rows and not (self.key and self.value_column):
                raise ValueError("keyed rows results need 'key' and 'value_column'")
        return self


class PlanScript(BaseModel):
    """What the scripted planner-AI returns when deterministic planning can't."""

    analysis_type: str = "exploratory"
    metric_columns: list[str] = []
    group_by_columns: list[str] = []
    needs_clarification: bool = False
    clarification_question: str | None = None
    confidence: float = 0.95


class InsightScript(BaseModel):
    """What the scripted insight-AI returns (used for grounding cases)."""

    summary: str = ""
    insights: list[dict[str, Any]] = []
    possible_drivers: list[dict[str, Any]] = []
    limitations: list[str] = []


class CaseScript(BaseModel):
    """Deterministic provider proposals for CI runs (no live model calls)."""

    sql: str | None = None
    clarification: str | None = None
    plan: PlanScript | None = None
    insight: InsightScript | None = None
    # Simulates a provider failure with the matching SoulyError, so failure
    # handling is exercised without a network call.
    raise_error: Literal[
        "timeout", "rate_limited", "invalid_response", "truncated_response", "provider_error"
    ] | None = None


class GoldenCase(BaseModel):
    case_id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    domain: Literal["sales", "customers", "orders", "products", "finance", "operations", "adversarial"]
    difficulty: Difficulty
    dataset_reference: DatasetReference
    question: str = Field(min_length=1, max_length=500)
    expected_status: ExpectedStatus
    expected_sql: str | None = None
    sql_acceptance: dict[str, Any] | None = None
    expected_result: ResultSpec | None = None
    reference_answer: str | None = None
    expected_visualization: str | None = None
    # Deterministic summary/insight assertions (substring, case-insensitive).
    expected_summary_contains: list[str] = []
    expected_insight_absent: list[str] = []
    # The specific stored error code (provider/execution/conformance failures).
    expected_error_code: str | None = None
    evaluation_criteria: list[str] = Field(min_length=1)
    failure_category: str | None = None
    tags: list[str] = []
    # A negative case is one the product is *expected* to get wrong (e.g. a
    # safe-but-wrong SQL statement): the case passes when the named checks
    # detect the failure, and it is excluded from result-accuracy scoring.
    negative: bool = False
    expect_detected_failure: list[str] = []
    script: CaseScript = CaseScript()

    @model_validator(mode="after")
    def _check_consistency(self) -> "GoldenCase":
        if self.expected_status == "completed" and self.expected_result is None:
            raise ValueError("completed cases need an expected_result oracle")
        if self.negative and not self.expect_detected_failure:
            raise ValueError("negative cases must name the checks that should detect failure")
        if not self.negative and self.expect_detected_failure:
            raise ValueError("only negative cases may declare expect_detected_failure")
        if self.expected_status == "validation_failed" and not self.sql_acceptance:
            raise ValueError("validation_failed cases must document expected error codes")
        return self


def load_jsonl(path: Path) -> list[GoldenCase]:
    cases: list[GoldenCase] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            cases.append(GoldenCase.model_validate(json.loads(stripped)))
        except Exception as exc:  # noqa: BLE001 - surfaced with file/line context
            raise ValueError(f"{path.name}:{line_number}: invalid case: {exc}") from exc
    return cases


def load_suite(name: str) -> list[GoldenCase]:
    if name not in SUITES:
        raise ValueError(f"Unknown suite '{name}'. Known suites: {', '.join(sorted(SUITES))}")
    return load_jsonl(GoldenDir / SUITES[name])


def load_suites(names: list[str] | None = None) -> list[GoldenCase]:
    selected = names or list(SUITES)
    cases: list[GoldenCase] = []
    for name in selected:
        cases.extend(load_suite(name))
    ids = [case.case_id for case in cases]
    duplicates = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
    if duplicates:
        raise ValueError(f"Duplicate case ids across suites: {duplicates}")
    return cases


def find_case(case_id: str, suites: list[str] | None = None) -> GoldenCase:
    for case in load_suites(suites):
        if case.case_id == case_id:
            return case
    raise KeyError(f"No golden case with id '{case_id}'")
