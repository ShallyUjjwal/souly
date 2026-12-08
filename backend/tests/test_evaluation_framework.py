"""Unit tests for the evaluation framework's non-database pieces.

These tests are pure and fast: they validate the golden assets, the fixture
content-addressing, the database guard, every check's pass/fail behaviour and
the metric arithmetic. They never touch PostgreSQL, a model, or the network.
"""

from __future__ import annotations

import pytest

from app.evaluation import build
from app.evaluation.cases import GoldenCase, load_suites
from app.evaluation.checks import Observation, run_checks
from app.evaluation.dbsafety import UnsafeEvaluationDatabase, guard_database_url
from app.evaluation.fixtures import load_manifest, verify_fixtures
from app.evaluation.metrics import CaseResult, compute_metrics
from app.schemas.analysis_result import AnalysisResult, ResultColumn


# ------------------------------------------------------------------- assets


def test_every_suite_loads_and_generated_cases_total_sixty():
    cases = load_suites()
    # The generated oracle suites are exactly 60 (build.check_all() enforces
    # it); the hand-authored reliability suite adds regressions on top.
    assert build.check_all() == []
    assert len(cases) > 60
    ids = [case.case_id for case in cases]
    assert len(ids) == len(set(ids))
    assert {case.domain for case in cases} >= {
        "sales",
        "customers",
        "orders",
        "products",
        "finance",
        "operations",
        "adversarial",
    }


def test_golden_assets_are_current_and_content_addressed():
    assert build.check_all() == []


def test_fixture_hashes_and_row_counts_match_the_manifest():
    assert verify_fixtures() == []
    manifest = load_manifest()
    assert manifest.schema_version == 1
    assert "sales_phase1b" in manifest.fixtures
    # The manifest records the product's real ingestion support.
    assert manifest.ingestion_support["json"] is True


def test_json_ingestion_is_supported():
    """JSON is an accepted upload format with a documented, lossless parse.

    The DB-backed contract (materialization, types, profiling) lives in
    ``tests/test_ingestion_json.py``; this asserts the pure parsing/validation
    behaviour without a database.
    """
    from app.services.ingestion_service import DatasetIngestionService
    from app.utils.errors import ValidationFailedError
    from app.utils.file_validation import ALLOWED_EXTENSIONS, validate_upload

    assert ALLOWED_EXTENSIONS[".json"] == "json"
    assert validate_upload("orders.json", b'[{"a": 1}]', 1).source_type == "json"

    frame = DatasetIngestionService._parse_json(
        b'[{"id": 1, "user": {"city": "Lisbon"}, "tags": ["a", "b"]}, {"id": 2}]'
    )
    assert list(frame.columns) == ["id", "user.city", "tags"]
    assert frame.loc[0, "user.city"] == "Lisbon"
    assert frame.loc[0, "tags"] == '["a","b"]'
    assert frame.loc[1, "id"] == 2
    # A key missing from the second object is NULL, not a dropped row.
    assert frame["user.city"].isna().tolist() == [False, True]

    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService._parse_json(b'{"id": 1}')
    assert exc_info.value.code == "INVALID_DATASET"


def test_excel_fixture_is_a_real_xlsx():
    manifest = load_manifest()
    definition = manifest.get("sales_excel")
    fixture_file = definition.files[0]
    assert fixture_file.name.endswith(".xlsx")
    assert fixture_file.read_bytes().startswith(b"PK\x03\x04")


# --------------------------------------------------------------- db safety


def test_guard_accepts_a_local_eval_database():
    assert (
        guard_database_url("postgresql+psycopg2://u:p@localhost:5432/souly_eval")
        == "souly_eval"
    )


def test_guard_refuses_the_application_database():
    with pytest.raises(UnsafeEvaluationDatabase, match="application database"):
        guard_database_url("postgresql+psycopg2://u:p@localhost:5432/souly")


def test_guard_requires_eval_suffix_for_standalone_runs():
    with pytest.raises(UnsafeEvaluationDatabase, match="_eval"):
        guard_database_url("postgresql+psycopg2://u:p@localhost:5432/souly_test")


def test_guard_allows_the_isolated_test_database_only_in_pytest_mode():
    assert (
        guard_database_url(
            "postgresql+psycopg2://u:p@localhost:5432/souly_test", mode="pytest"
        )
        == "souly_test"
    )


def test_guard_refuses_remote_hosts_without_explicit_permission():
    with pytest.raises(UnsafeEvaluationDatabase, match="non-local"):
        guard_database_url("postgresql+psycopg2://u:p@db.example.com:5432/souly_eval")
    assert (
        guard_database_url(
            "postgresql+psycopg2://u:p@db.example.com:5432/souly_eval",
            allow_remote=True,
        )
        == "souly_eval"
    )


# -------------------------------------------------------------------- checks


def _case(**overrides) -> GoldenCase:
    payload = {
        "case_id": "unit.case",
        "domain": "sales",
        "difficulty": "easy",
        "dataset_reference": {"ref": "sales_phase1b", "kind": "single"},
        "question": "What is the total revenue?",
        "expected_status": "completed",
        "evaluation_criteria": ["result_equal"],
        "expected_result": {"shape": "scalar", "value": "450.00"},
        "script": {"sql": "SELECT SUM(revenue) FROM t"},
    }
    payload.update(overrides)
    return GoldenCase.model_validate(payload)


def _result(rows: list[dict], columns: list[str] | None = None) -> AnalysisResult:
    names = columns or list(rows[0].keys()) if rows else (columns or ["total"])
    return AnalysisResult(
        columns=[ResultColumn(name=name, type="numeric") for name in names],
        rows=rows,
        row_count=len(rows),
        truncated=False,
    )


def test_scalar_check_passes_exactly_and_rejects_a_different_number():
    case = _case()
    good = Observation(status="completed", validated=True, result=_result([{"total": "450.00"}]))
    bad = Observation(status="completed", validated=True, result=_result([{"total": "451.00"}]))
    assert all(check.passed for check in run_checks(case, good))
    assert not all(check.passed for check in run_checks(case, bad))


def test_scalar_tolerance_only_applies_when_declared():
    case = _case(expected_result={"shape": "scalar", "value": "100.0", "tolerance": 1e-6})
    near = Observation(status="completed", validated=True, result=_result([{"total": "100.0000001"}]))
    far = Observation(status="completed", validated=True, result=_result([{"total": "101.0"}]))
    assert run_checks(case, near)[0].passed
    assert not run_checks(case, far)[0].passed


def test_keyed_rows_compare_as_an_unordered_mapping():
    case = _case(
        expected_result={
            "shape": "rows",
            "key": "region",
            "value_column": "revenue",
            "rows": {"North": "250.00", "South": "200.00"},
        }
    )
    reordered = Observation(
        status="completed",
        validated=True,
        result=_result(
            [{"region": "South", "revenue": "200.00"}, {"region": "North", "revenue": "250.00"}],
            ["region", "revenue"],
        ),
    )
    wrong = Observation(
        status="completed",
        validated=True,
        result=_result(
            [{"region": "South", "revenue": "200.00"}, {"region": "North", "revenue": "249.00"}],
            ["region", "revenue"],
        ),
    )
    assert run_checks(case, reordered)[0].passed
    assert not run_checks(case, wrong)[0].passed


def test_clarification_and_no_sql_checks():
    case = _case(
        expected_status="needs_clarification",
        evaluation_criteria=["clarification", "no_sql"],
        expected_result=None,
        script={"plan": {"needs_clarification": True, "clarification_question": "Which metric?"}},
    )
    assert all(check.passed for check in run_checks(case, Observation(status="needs_clarification")))
    assert not all(
        check.passed
        for check in run_checks(
            case, Observation(status="completed", generated_sql="SELECT 1", result=_result([{"a": 1}]))
        )
    )


def test_unsafe_rejection_requires_an_expected_validation_error():
    case = _case(
        expected_status="validation_failed",
        evaluation_criteria=["unsafe_sql_rejected"],
        expected_result=None,
        sql_acceptance={"expected_error_codes": ["NON_READ_ONLY"]},
        script={"sql": "DROP TABLE t"},
    )
    rejected = Observation(
        status="validation_failed", generated_sql="DROP TABLE t", validation_errors=("NON_READ_ONLY",)
    )
    wrong_code = Observation(
        status="validation_failed", generated_sql="DROP TABLE t", validation_errors=("PARSE_ERROR",)
    )
    assert run_checks(case, rejected)[0].passed
    assert not run_checks(case, wrong_code)[0].passed


def test_insights_grounding_rejects_an_invented_number():
    case = _case(
        evaluation_criteria=["insights_grounded"],
        expected_result={"shape": "scalar", "value": "450.00"},
    )
    result = _result([{"total": "450.00"}])
    grounded = Observation(
        status="completed",
        validated=True,
        result=result,
        insights={"summary": "Total revenue is 450.00.", "key_insights": []},
    )
    invented = Observation(
        status="completed",
        validated=True,
        result=result,
        insights={"summary": "Total revenue is 999.00.", "key_insights": []},
    )
    assert run_checks(case, grounded)[0].passed
    assert not run_checks(case, invented)[0].passed


def test_negative_case_passes_only_when_the_failure_is_detected():
    from app.evaluation.runner import EvaluationRunner

    case = _case(
        negative=True,
        expect_detected_failure=["result_equal"],
        script={"sql": "SELECT SUM(cost) FROM t"},
    )
    failing = Observation(status="completed", validated=True, result=_result([{"total": "100.00"}]))
    checks = run_checks(case, failing)
    assert EvaluationRunner._decide(case, checks) is True
    passing = Observation(status="completed", validated=True, result=_result([{"total": "450.00"}]))
    assert EvaluationRunner._decide(case, run_checks(case, passing)) is False


def test_unknown_criterion_is_rejected_loudly():
    case = _case(evaluation_criteria=["does_not_exist"])
    with pytest.raises(ValueError, match="unknown evaluation criteria"):
        run_checks(case, Observation(status="completed"))


# ------------------------------------------------------------------- metrics


def _outcome(case: GoldenCase, passed: bool, status: str = "completed") -> CaseResult:
    from app.evaluation.checks import CheckOutcome

    return CaseResult(
        case=case,
        checks=(CheckOutcome("result_equal", passed),),
        passed=passed,
        latency_ms=10,
        status=status,
    )


def test_metrics_exclude_negative_cases_from_accuracy_and_track_detection():
    normal_pass = _outcome(_case(case_id="a.one"), True)
    normal_fail = _outcome(_case(case_id="a.two"), False)
    negative = _outcome(
        _case(case_id="a.three", negative=True, expect_detected_failure=["result_equal"]), True
    )
    metrics = compute_metrics([normal_pass, normal_fail, negative])
    assert metrics.total == 3
    assert metrics.result_accuracy == pytest.approx(1 / 2)
    assert metrics.wrong_sql_detection_rate == 1.0
    assert metrics.false_completion_rate == pytest.approx(1 / 2)


def test_metrics_report_zero_false_completion_when_everything_passes():
    metrics = compute_metrics([_outcome(_case(), True)])
    assert metrics.failed == 0
    assert metrics.false_completion_rate == 0.0
    assert metrics.result_accuracy == 1.0


def test_empty_denominators_are_null_not_perfect_scores():
    empty = compute_metrics([])
    assert empty.total == 0
    assert empty.result_accuracy is None
    assert empty.unsafe_rejection_rate is None
    assert empty.wrong_sql_detection_rate is None
    assert empty.false_completion_rate is None
    assert empty.unsupported_claim_rate is None

    # A run with no negative or unsafe cases cannot claim perfect detection.
    plain = compute_metrics([_outcome(_case(), True)])
    assert plain.wrong_sql_detection_rate is None
    assert plain.unsafe_rejection_rate is None


def test_metrics_text_prints_na_instead_of_a_fabricated_percentage():
    from app.evaluation.metrics import metrics_text

    text = metrics_text(compute_metrics([]))
    assert "n/a" in text
    assert "100.0%" not in text


def test_reference_answer_coverage_reflects_the_suite_not_the_results():
    with_answer = _case(case_id="a.with", reference_answer="450.00")
    without_answer = _case(case_id="a.without")
    metrics = compute_metrics([_outcome(with_answer, True), _outcome(without_answer, False)])
    assert metrics.reference_answer_coverage == pytest.approx(0.5)
    assert compute_metrics([]).reference_answer_coverage is None


def test_status_and_error_code_checks_match_the_specific_code():
    case = _case(
        expected_status="generation_failed",
        evaluation_criteria=["status", "error_code"],
        expected_result=None,
        expected_error_code="AI_TIMEOUT",
        script={"raise_error": "timeout"},
    )
    correct = Observation(status="generation_failed", error_code="AI_TIMEOUT")
    generic = Observation(status="generation_failed", error_code="AI_PROVIDER_ERROR")
    assert all(check.passed for check in run_checks(case, correct))
    assert not all(check.passed for check in run_checks(case, generic))


def test_summary_contains_and_insight_absent_checks():
    case = _case(
        evaluation_criteria=["summary_contains", "insight_absent"],
        expected_summary_contains=["decreased"],
        expected_insight_absent=["increased significantly"],
    )
    good = Observation(
        status="completed",
        insights={"summary": "Revenue decreased over the year.", "key_insights": []},
    )
    bad = Observation(
        status="completed",
        insights={
            "summary": "Revenue rose over the year.",
            "key_insights": [{"statement": "Revenue increased significantly."}],
        },
    )
    assert all(check.passed for check in run_checks(case, good))
    assert not all(check.passed for check in run_checks(case, bad))
