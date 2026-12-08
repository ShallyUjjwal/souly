"""Unit tests for AnalysisResponseService and analysis_calculations. No database
needed -- AnalysisResponseService only reads plain attributes off whatever
"Analysis-shaped" object it's given (duck typing), so a lightweight stand-in
works fine here and keeps these tests fast and DB-independent.
"""

import uuid
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.services.analysis_calculations import percentage_change, trend_direction
from app.services.analysis_response_service import AnalysisResponseService


@dataclass
class FakeAnalysis:
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    execution_status: str = "pending"
    user_question: str = "What is total revenue?"
    analysis_type: str | None = None
    generated_sql: str | None = None
    result_metadata: dict[str, Any] | None = None
    insights: dict[str, Any] | None = None


def _result_metadata(rows, columns, *, row_count=None, truncated=False, valid=True, confidence=0.9):
    return {
        "confidence": confidence,
        "clarification_question": None,
        "validation": {"valid": valid, "reason": None, "validation_errors": [] if valid else ["INVALID_TABLE"]},
        "result": {
            "columns": columns,
            "rows": rows,
            "row_count": row_count if row_count is not None else len(rows),
            "truncated": truncated,
        },
        "execution": {"execution_time_ms": 42},
    }


@pytest.fixture()
def dataset_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture()
def service() -> AnalysisResponseService:
    return AnalysisResponseService()


# ------------------------------------------------------------------------- KPI


def test_kpi_summary(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        analysis_type="kpi",
        generated_sql='SELECT SUM(revenue) AS total_revenue FROM "t"',
        result_metadata=_result_metadata(
            rows=[{"total_revenue": "523000"}],
            columns=[{"name": "total_revenue", "type": "numeric"}],
        ),
    )
    response = service.build(analysis, dataset_id)

    assert response.status == "completed"
    assert response.summary == "Total revenue is 523,000."
    assert response.result.row_count == 1


def test_evidence_carries_the_dataset_display_name(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        analysis_type="kpi",
        result_metadata=_result_metadata(
            rows=[{"total_revenue": "10"}],
            columns=[{"name": "total_revenue", "type": "numeric"}],
        ),
    )

    response = service.build(analysis, dataset_id, dataset_name="Sales")

    assert response.evidence.dataset_name == "Sales"
    assert service.build(analysis, dataset_id).evidence.dataset_name is None


# --------------------------------------------------------------------- ranking


def test_ranking_summary_calculated_from_actual_result(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        analysis_type="ranking",
        generated_sql='SELECT region, SUM(revenue) AS revenue FROM "t" GROUP BY region',
        result_metadata=_result_metadata(
            rows=[
                {"region": "North", "revenue": "125000"},
                {"region": "South", "revenue": "98000"},
                {"region": "West", "revenue": "72000"},
            ],
            columns=[{"name": "region", "type": "string"}, {"name": "revenue", "type": "numeric"}],
        ),
    )
    response = service.build(analysis, dataset_id)

    assert response.summary == "North has the highest reported revenue at 125,000."
    # every value in the summary must exist verbatim in the result (no fabrication)
    assert "North" in [row["region"] for row in response.result.rows]
    assert "125000" in [row["revenue"] for row in response.result.rows]


# ----------------------------------------------------------------------- trend


def test_trend_summary_first_vs_last(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        analysis_type="trend",
        generated_sql='SELECT month, revenue FROM "t" ORDER BY month',
        result_metadata=_result_metadata(
            rows=[
                {"month": "2024-01-01", "revenue": "100"},
                {"month": "2024-02-01", "revenue": "120"},
                {"month": "2024-03-01", "revenue": "150"},
            ],
            columns=[{"name": "month", "type": "date"}, {"name": "revenue", "type": "numeric"}],
        ),
    )
    response = service.build(analysis, dataset_id)

    assert "increased" in response.summary
    assert "100" in response.summary
    assert "150" in response.summary


def _trend_analysis(rows):
    return FakeAnalysis(
        execution_status="completed",
        analysis_type="trend",
        generated_sql='SELECT month, revenue FROM "t" ORDER BY month',
        result_metadata=_result_metadata(
            rows=rows,
            columns=[{"name": "month", "type": "date"}, {"name": "revenue", "type": "numeric"}],
        ),
    )


def test_trend_summary_ascending_rows_uses_earliest_to_latest(service, dataset_id):
    response = service.build(
        _trend_analysis(
            [
                {"month": "2024-01-01", "revenue": "100"},
                {"month": "2024-02-01", "revenue": "120"},
                {"month": "2024-03-01", "revenue": "150"},
            ]
        ),
        dataset_id,
    )
    assert response.summary == "Revenue increased from 100 (2024-01-01) to 150 (2024-03-01)."


def test_trend_summary_descending_rows_is_still_chronological(service, dataset_id):
    """ORDER BY month DESC must not turn a rise into a fall."""
    response = service.build(
        _trend_analysis(
            [
                {"month": "2024-03-01", "revenue": "150"},
                {"month": "2024-02-01", "revenue": "120"},
                {"month": "2024-01-01", "revenue": "100"},
            ]
        ),
        dataset_id,
    )
    assert response.summary == "Revenue increased from 100 (2024-01-01) to 150 (2024-03-01)."


def test_trend_summary_unordered_rows_are_sorted_by_date(service, dataset_id):
    response = service.build(
        _trend_analysis(
            [
                {"month": "2024-03-01", "revenue": "150"},
                {"month": "2024-01-01", "revenue": "100"},
                {"month": "2024-02-01", "revenue": "120"},
            ]
        ),
        dataset_id,
    )
    assert response.summary == "Revenue increased from 100 (2024-01-01) to 150 (2024-03-01)."


def test_trend_summary_declining_rows_unordered_still_decreases(service, dataset_id):
    response = service.build(
        _trend_analysis(
            [
                {"month": "2024-01-01", "revenue": "520000"},
                {"month": "2024-04-01", "revenue": "424000"},
                {"month": "2024-02-01", "revenue": "480000"},
            ]
        ),
        dataset_id,
    )
    assert response.summary == "Revenue decreased from 520,000 (2024-01-01) to 424,000 (2024-04-01)."


def test_trend_summary_datetime_with_offsets_orders_correctly(service, dataset_id):
    response = service.build(
        _trend_analysis(
            [
                {"month": "2024-02-01T00:00:00+00:00", "revenue": "150"},
                {"month": "2024-01-01T00:00:00Z", "revenue": "100"},
            ]
        ),
        dataset_id,
    )
    assert "increased" in response.summary
    assert response.summary.startswith("Revenue increased from 100")


def test_trend_summary_invalid_date_produces_no_trend(service, dataset_id):
    """An unorderable date must yield no summary, never a guessed trend."""
    response = service.build(
        _trend_analysis(
            [
                {"month": "not-a-date", "revenue": "100"},
                {"month": "2024-02-01", "revenue": "150"},
            ]
        ),
        dataset_id,
    )
    assert response.summary is None


def test_trend_summary_missing_date_produces_no_trend(service, dataset_id):
    response = service.build(
        _trend_analysis(
            [
                {"month": None, "revenue": "100"},
                {"month": "2024-02-01", "revenue": "150"},
            ]
        ),
        dataset_id,
    )
    assert response.summary is None


def test_trend_summary_duplicate_dates_produce_no_trend(service, dataset_id):
    """With two rows on the same timestamp there is no unambiguous endpoint."""
    response = service.build(
        _trend_analysis(
            [
                {"month": "2024-01-01", "revenue": "100"},
                {"month": "2024-01-01", "revenue": "150"},
            ]
        ),
        dataset_id,
    )
    assert response.summary is None


def test_trend_direction_helper_matches_first_last_comparison():
    assert trend_direction([100, 150]) == "increasing"
    assert trend_direction([150, 100]) == "decreasing"
    assert trend_direction([100, 100]) == "flat"


# --------------------------------------------------------------- percentage change


def test_percentage_change_standard_case():
    assert percentage_change(100, 125) == 25.0


def test_percentage_change_zero_baseline_does_not_divide_by_zero():
    assert percentage_change(0, 100) is None


def test_percentage_change_none_input_returns_none():
    assert percentage_change(None, 100) is None
    assert percentage_change(100, None) is None


# ------------------------------------------------------------------ empty result


def test_empty_result_completed_with_no_records_summary(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        analysis_type="exploratory",
        generated_sql='SELECT * FROM "t" WHERE 1=0',
        result_metadata=_result_metadata(rows=[], columns=[{"name": "region", "type": "string"}]),
    )
    response = service.build(analysis, dataset_id)

    assert response.status == "completed"
    assert response.summary == "No matching records were found."
    assert response.metadata.quality == "empty"
    assert response.result.row_count == 0


# -------------------------------------------------------------------- truncated


def test_truncated_result_includes_warning(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        analysis_type="exploratory",
        generated_sql='SELECT * FROM "t"',
        result_metadata=_result_metadata(
            rows=[{"id": str(i)} for i in range(5)],
            columns=[{"name": "id", "type": "string"}],
            truncated=True,
        ),
    )
    response = service.build(analysis, dataset_id)

    assert response.metadata.quality == "truncated"
    assert response.metadata.truncated is True
    assert len(response.metadata.warnings) == 1
    assert "limited" in response.metadata.warnings[0].lower()


# -------------------------------------------------------------------------- NULL


def test_null_values_preserved_in_result(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        generated_sql='SELECT region, revenue FROM "t"',
        result_metadata=_result_metadata(
            rows=[{"region": "South", "revenue": None}],
            columns=[{"name": "region", "type": "string"}, {"name": "revenue", "type": "numeric"}],
        ),
    )
    response = service.build(analysis, dataset_id)
    assert response.result.rows[0]["revenue"] is None


# ----------------------------------------------------------------------- decimal


def test_decimal_precision_preserved_as_string(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        analysis_type="kpi",
        generated_sql='SELECT AVG(revenue) AS avg_revenue FROM "t"',
        result_metadata=_result_metadata(
            rows=[{"avg_revenue": "1234.5678901234567890"}],
            columns=[{"name": "avg_revenue", "type": "numeric"}],
        ),
    )
    response = service.build(analysis, dataset_id)
    assert response.result.rows[0]["avg_revenue"] == "1234.5678901234567890"


# ---------------------------------------------------------------- date/datetime


def test_date_serialization_preserved(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        generated_sql='SELECT order_date FROM "t" LIMIT 1',
        result_metadata=_result_metadata(
            rows=[{"order_date": "2024-06-15"}],
            columns=[{"name": "order_date", "type": "date"}],
        ),
    )
    response = service.build(analysis, dataset_id)
    assert response.result.rows[0]["order_date"] == "2024-06-15"


# ----------------------------------------------------------------- no fabrication


def test_summary_never_invents_values_not_in_result(service, dataset_id):
    rows = [
        {"region": "North", "revenue": "125000"},
        {"region": "South", "revenue": "98000"},
    ]
    analysis = FakeAnalysis(
        execution_status="completed",
        generated_sql='SELECT region, revenue FROM "t"',
        result_metadata=_result_metadata(
            rows=rows, columns=[{"name": "region", "type": "string"}, {"name": "revenue", "type": "numeric"}]
        ),
    )
    response = service.build(analysis, dataset_id)

    assert response.summary is not None
    # This is a ranking shape -> the summary must name the actual top region
    # (North, 125000) and no region/value that isn't genuinely in the result.
    result_regions = {row["region"] for row in rows}
    assert "North" in response.summary
    for other_region in result_regions - {"North"}:
        assert other_region not in response.summary


def test_ambiguous_shape_produces_no_summary_rather_than_guessing(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        generated_sql='SELECT a, b, c FROM "t"',
        result_metadata=_result_metadata(
            rows=[{"a": "1", "b": "2", "c": "3"}, {"a": "4", "b": "5", "c": "6"}],
            columns=[
                {"name": "a", "type": "string"},
                {"name": "b", "type": "string"},
                {"name": "c", "type": "string"},
            ],
        ),
    )
    response = service.build(analysis, dataset_id)
    assert response.summary is None


# ------------------------------------------------------------------- SQL evidence


def test_evidence_true_only_after_validation_and_execution(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="completed",
        generated_sql='SELECT 1 FROM "t"',
        result_metadata=_result_metadata(rows=[{"x": 1}], columns=[{"name": "x", "type": "integer"}], valid=True),
    )
    response = service.build(analysis, dataset_id)
    assert response.sql.validated is True
    assert response.evidence.validated_sql is True
    assert response.evidence.executed is True
    assert response.evidence.dataset_id == dataset_id
    assert response.evidence.analysis_id == analysis.id


def test_evidence_not_executed_when_validation_failed(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="validation_failed",
        generated_sql='DELETE FROM "t"',
        result_metadata={
            "confidence": 0.5,
            "clarification_question": None,
            "validation": {"valid": False, "reason": "no", "validation_errors": ["NON_READ_ONLY"]},
        },
    )
    response = service.build(analysis, dataset_id)
    assert response.sql.validated is False
    assert response.evidence.validated_sql is False
    assert response.evidence.executed is False
    assert response.result is None


# ------------------------------------------------------------------- failed execution


def test_failed_execution_produces_no_summary_or_result(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="execution_failed",
        generated_sql='SELECT pg_sleep(30) FROM "t"',
        result_metadata={
            "confidence": 0.9,
            "clarification_question": None,
            "validation": {"valid": True, "reason": None, "validation_errors": []},
            "error": {"code": "QUERY_TIMEOUT", "message": "The analysis took too long to complete."},
        },
    )
    response = service.build(analysis, dataset_id)

    assert response.status == "execution_failed"
    assert response.result is None
    assert response.summary is None
    assert response.error.code == "QUERY_TIMEOUT"
    # SQL was validated but the response must not claim it was executed
    assert response.sql.validated is True
    assert response.evidence.executed is False


# ----------------------------------------------------------------- validation failure


def test_validation_failure_produces_no_result(service, dataset_id):
    analysis = FakeAnalysis(
        execution_status="validation_failed",
        generated_sql='SELECT * FROM users',
        result_metadata={
            "confidence": 0.6,
            "clarification_question": None,
            "validation": {"valid": False, "reason": "wrong table", "validation_errors": ["INVALID_TABLE"]},
        },
    )
    response = service.build(analysis, dataset_id)
    assert response.result is None
    assert response.summary is None
