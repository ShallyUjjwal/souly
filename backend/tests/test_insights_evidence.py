"""Unit tests for app/insights/evidence.py. No database needed -- evidence
extraction and validation only operate on an already-built AnalysisResult and
plain calculated values.
"""

from app.insights.evidence import (
    evidence_columns_exist,
    extract_verified_facts,
    statement_numbers_are_supported,
    validate_insight_claim,
)
from app.schemas.analysis_result import AnalysisResult, ResultColumn


def _trend_result() -> AnalysisResult:
    return AnalysisResult(
        columns=[ResultColumn(name="quarter", type="date"), ResultColumn(name="revenue", type="numeric")],
        rows=[{"quarter": "2024-04-01", "revenue": "520000"}, {"quarter": "2024-07-01", "revenue": "424000"}],
        row_count=2,
        truncated=False,
    )


def _ranking_result() -> AnalysisResult:
    return AnalysisResult(
        columns=[ResultColumn(name="region", type="string"), ResultColumn(name="revenue", type="numeric")],
        rows=[
            {"region": "North", "revenue": "125000"},
            {"region": "South", "revenue": "98000"},
            {"region": "West", "revenue": "72000"},
        ],
        row_count=3,
        truncated=False,
    )


# --------------------------------------------------------------- extraction


def test_extract_facts_kpi_single_value():
    result = AnalysisResult(
        columns=[ResultColumn(name="total_revenue", type="numeric")],
        rows=[{"total_revenue": "523000"}],
        row_count=1,
        truncated=False,
    )
    facts = extract_verified_facts(result)
    assert facts.facts["total_revenue"] == 523000.0


def test_extract_facts_trend_computes_percentage_change():
    facts = extract_verified_facts(_trend_result())
    assert facts.facts["first_revenue"] == 520000.0
    assert facts.facts["last_revenue"] == 424000.0
    assert facts.facts["change"] == -96000.0
    assert round(facts.facts["percentage_change"], 2) == -18.46
    assert facts.facts["trend_direction"] == "decreasing"


def test_extract_facts_ranking_computes_top_bottom_and_share():
    facts = extract_verified_facts(_ranking_result())
    assert facts.facts["top_region"] == "North"
    assert facts.facts["top_revenue"] == 125000.0
    assert facts.facts["bottom_region"] == "West"
    assert facts.facts["bottom_revenue"] == 72000.0
    shares = facts.facts["category_share_pct"]
    assert abs(sum(shares.values()) - 100.0) < 0.1


def test_extract_facts_empty_result_returns_no_facts():
    result = AnalysisResult(columns=[ResultColumn(name="x", type="numeric")], rows=[], row_count=0, truncated=False)
    facts = extract_verified_facts(result)
    assert facts.facts == {}
    assert facts.numeric_values() == []


def test_extract_facts_null_values_handled():
    result = AnalysisResult(
        columns=[ResultColumn(name="region", type="string"), ResultColumn(name="revenue", type="numeric")],
        rows=[{"region": "North", "revenue": "100"}, {"region": "South", "revenue": None}],
        row_count=2,
        truncated=False,
    )
    facts = extract_verified_facts(result)  # must not raise on the None value
    assert facts.facts["top_region"] == "North"


def test_extract_facts_decimal_precision_preserved_in_values():
    result = AnalysisResult(
        columns=[ResultColumn(name="avg_revenue", type="numeric")],
        rows=[{"avg_revenue": "1234.5678901234567890"}],
        row_count=1,
        truncated=False,
    )
    facts = extract_verified_facts(result)
    assert facts.facts["avg_revenue"] == 1234.5678901234567890


def test_extract_facts_single_row_multi_column():
    """Phase 7B live regression: a LIMIT 1 ranking answer (one row, two
    columns) used to produce no facts at all."""
    result = AnalysisResult(
        columns=[ResultColumn(name="region", type="string"), ResultColumn(name="revenue", type="numeric")],
        rows=[{"region": "South", "revenue": "320"}],
        row_count=1,
        truncated=False,
    )
    facts = extract_verified_facts(result)
    assert facts.facts == {"region": "South", "revenue": 320.0}
    assert statement_numbers_are_supported("South leads with 320 in revenue.", facts.numeric_values())
    assert not statement_numbers_are_supported("South leads with 999 in revenue.", facts.numeric_values())


def test_small_result_cells_are_verified_values():
    # The middle row (South, 98000) is neither top nor bottom; it is still a
    # number Postgres computed and the model was shown.
    facts = extract_verified_facts(_ranking_result())
    assert statement_numbers_are_supported("South generated 98,000 in revenue.", facts.numeric_values())
    # Cells are not duplicated into the prompt's verified-fact lines.
    assert not any("98000" in line for line in facts.as_context_lines())


def test_large_result_cells_are_not_blanket_verified():
    rows = [{"day": f"d{i}", "revenue": str(1000 * (i + 1))} for i in range(50)]
    result = AnalysisResult(
        columns=[ResultColumn(name="day", type="string"), ResultColumn(name="revenue", type="numeric")],
        rows=rows,
        row_count=50,
        truncated=False,
    )
    facts = extract_verified_facts(result)
    assert facts.cell_values == []
    # 25,000 is a cell but not an aggregate fact (top 50,000, bottom 1,000,
    # difference 49,000); for large results it must not pass merely because
    # it coincides with some row.
    assert not statement_numbers_are_supported("Revenue was 25,000 on one day.", facts.numeric_values())
    assert statement_numbers_are_supported("The best day reached 50,000.", facts.numeric_values())


# --------------------------------------------------------- column validation


def test_evidence_columns_exist_valid():
    assert evidence_columns_exist(["region", "revenue"], _ranking_result()) is True


def test_evidence_columns_exist_invalid_column_rejected():
    assert evidence_columns_exist(["customer_age"], _ranking_result()) is False


def test_evidence_columns_exist_empty_list_is_valid():
    assert evidence_columns_exist([], _ranking_result()) is True


# --------------------------------------------------------- numeric claim checks


def test_statement_with_no_numbers_trivially_supported():
    assert statement_numbers_are_supported("Revenue declined this quarter.", [100.0]) is True


def test_statement_matching_verified_percentage_supported():
    facts = extract_verified_facts(_trend_result())
    assert statement_numbers_are_supported(
        "Revenue decreased by 18.5% from Q2 to Q3.", facts.numeric_values()
    ) is True


def test_statement_matching_exact_verified_difference_supported():
    facts = extract_verified_facts(_trend_result())
    assert statement_numbers_are_supported("The decline was 96000.", facts.numeric_values()) is True


def test_statement_with_fabricated_percentage_rejected():
    facts = extract_verified_facts(_trend_result())
    assert statement_numbers_are_supported("Revenue decreased by 45%.", facts.numeric_values()) is False


def test_statement_with_fabricated_large_number_rejected():
    facts = extract_verified_facts(_trend_result())
    assert statement_numbers_are_supported("Revenue decreased by 999999.", facts.numeric_values()) is False


def test_quarter_labels_do_not_trigger_false_rejection():
    """"Q2"/"Q3" contain digits but are labels, not computed values -- a
    statement using them must not be rejected just because 2/3 aren't
    verified facts."""
    facts = extract_verified_facts(_trend_result())
    assert statement_numbers_are_supported(
        "Revenue decreased by 18.5% from Q2 to Q3.", facts.numeric_values()
    ) is True


def test_year_labels_do_not_trigger_false_rejection():
    facts = extract_verified_facts(_trend_result())
    assert statement_numbers_are_supported("In 2024, revenue declined by 18.5%.", facts.numeric_values()) is True


def test_no_verified_values_rejects_any_numeric_claim():
    assert statement_numbers_are_supported("Revenue was 500.", []) is False


# ------------------------------------------------------------- combined claim


def test_validate_insight_claim_accepts_valid_claim():
    facts = extract_verified_facts(_trend_result())
    assert validate_insight_claim(
        evidence_columns=["revenue", "quarter"],
        statement="Revenue decreased by 18.5% from Q2 to Q3.",
        result=_trend_result(),
        verified_values=facts.numeric_values(),
    ) is True


def test_validate_insight_claim_rejects_invented_column():
    facts = extract_verified_facts(_trend_result())
    assert validate_insight_claim(
        evidence_columns=["customer_satisfaction"],
        statement="Customer satisfaction dropped.",
        result=_trend_result(),
        verified_values=facts.numeric_values(),
    ) is False


def test_validate_insight_claim_rejects_fabricated_number_even_with_valid_columns():
    facts = extract_verified_facts(_trend_result())
    assert validate_insight_claim(
        evidence_columns=["revenue"],
        statement="Revenue decreased by 45%.",
        result=_trend_result(),
        verified_values=facts.numeric_values(),
    ) is False
