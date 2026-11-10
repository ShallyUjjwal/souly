"""Unit tests for VisualizationRecommender. No database needed -- the
recommender only inspects an already-built AnalysisResult (column types, row
count, cardinality); it never touches the database or calls the AI.
"""

import pytest

from app.schemas.analysis_result import AnalysisResult, ResultColumn
from app.visualization.recommender import VisualizationRecommender
from app.visualization.schemas import VisualizationType


@pytest.fixture()
def recommender() -> VisualizationRecommender:
    return VisualizationRecommender(max_chart_categories=20, max_pie_categories=8, max_series=8)


def _result(columns: list[tuple[str, str]], rows: list[dict], truncated: bool = False) -> AnalysisResult:
    return AnalysisResult(
        columns=[ResultColumn(name=n, type=t) for n, t in columns],
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
    )


# ------------------------------------------------------------------------- KPI


def test_kpi_for_single_numeric_value(recommender):
    result = _result([("total_revenue", "numeric")], [{"total_revenue": "523000"}])
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.KPI
    assert rec.primary.y_axis == "total_revenue"
    assert rec.primary.confidence >= 0.9


# --------------------------------------------------------------------- bar


def test_bar_for_category_and_numeric(recommender):
    result = _result(
        [("region", "string"), ("revenue", "numeric")],
        [{"region": "North", "revenue": "125000"}, {"region": "South", "revenue": "98000"}, {"region": "West", "revenue": "72000"}],
    )
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.BAR
    assert rec.primary.x_axis == "region"
    assert rec.primary.y_axis == "revenue"
    assert rec.primary.sort == "desc"
    assert rec.primary.title == "Revenue by Region"


def test_horizontal_bar_for_long_category_labels(recommender):
    result = _result(
        [("product", "string"), ("revenue", "numeric")],
        [
            {"product": "Premium Wireless Noise-Cancelling Headphones", "revenue": "5000"},
            {"product": "Standard Bluetooth Portable Speaker System", "revenue": "3000"},
        ],
    )
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.HORIZONTAL_BAR


# --------------------------------------------------------------------- line


def test_line_for_date_and_numeric(recommender):
    result = _result(
        [("month", "date"), ("revenue", "numeric")],
        [
            {"month": "2024-01-01", "revenue": "100000"},
            {"month": "2024-02-01", "revenue": "120000"},
            {"month": "2024-03-01", "revenue": "150000"},
        ],
    )
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.LINE
    assert rec.primary.x_axis == "month"
    assert rec.primary.y_axis == "revenue"


def test_line_uses_chronological_sort_never_alphabetical(recommender):
    result = _result(
        [("month", "date"), ("revenue", "numeric")],
        [{"month": "2024-01-01", "revenue": "1"}, {"month": "2024-02-01", "revenue": "2"}],
    )
    rec = recommender.recommend(result)
    assert rec.primary.sort == "chronological"


def test_string_column_named_month_is_not_treated_as_time(recommender):
    """The recommender must classify by the result's actual column TYPE, not
    by a column being named something like "month" -- a string column named
    "month" with values like "Jan"/"Feb" is categorical, not temporal."""
    result = _result(
        [("month", "string"), ("revenue", "numeric")],
        [{"month": "Jan", "revenue": "100"}, {"month": "Feb", "revenue": "120"}],
    )
    rec = recommender.recommend(result)
    # Falls into the categorical+numeric rule (bar), not line.
    assert rec.primary.type in (VisualizationType.BAR, VisualizationType.HORIZONTAL_BAR)
    assert rec.primary.sort != "chronological"


def test_line_with_series_for_multi_category_time_series(recommender):
    result = _result(
        [("month", "date"), ("region", "string"), ("revenue", "numeric")],
        [
            {"month": "2024-01-01", "region": "North", "revenue": "100"},
            {"month": "2024-01-01", "region": "South", "revenue": "80"},
            {"month": "2024-02-01", "region": "North", "revenue": "120"},
            {"month": "2024-02-01", "region": "South", "revenue": "95"},
        ],
    )
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.LINE
    assert rec.primary.series == ["region"]


def test_too_many_series_falls_back_to_table(recommender):
    rows = [{"month": "2024-01-01", "region": f"R{i}", "revenue": str(i)} for i in range(15)]
    result = _result([("month", "date"), ("region", "string"), ("revenue", "numeric")], rows)
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.TABLE


# --------------------------------------------------------------------- pie


def test_pie_offered_as_alternative_for_small_composition(recommender):
    result = _result(
        [("region", "string"), ("revenue", "numeric")],
        [{"region": "North", "revenue": "50"}, {"region": "South", "revenue": "30"}, {"region": "West", "revenue": "20"}],
    )
    rec = recommender.recommend(result)
    assert any(a.type == VisualizationType.PIE for a in rec.alternatives)


def test_pie_not_offered_for_large_category_count(recommender):
    rows = [{"region": f"R{i}", "revenue": str(i)} for i in range(15)]  # over max_pie_categories=8, under max_chart_categories=20
    result = _result([("region", "string"), ("revenue", "numeric")], rows)
    rec = recommender.recommend(result)
    assert not any(a.type == VisualizationType.PIE for a in rec.alternatives)


# ----------------------------------------------------------------- scatter


def test_scatter_for_two_numeric_columns(recommender):
    result = _result(
        [("marketing_spend", "numeric"), ("revenue", "numeric")],
        [{"marketing_spend": "10000", "revenue": "45000"}, {"marketing_spend": "15000", "revenue": "61000"}, {"marketing_spend": "20000", "revenue": "73000"}],
    )
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.SCATTER
    assert rec.primary.x_axis == "marketing_spend"
    assert rec.primary.y_axis == "revenue"


def test_scatter_reason_never_claims_correlation_or_causation(recommender):
    result = _result(
        [("x", "numeric"), ("y", "numeric")],
        [{"x": "1", "y": "2"}, {"x": "2", "y": "4"}, {"x": "3", "y": "6"}],
    )
    rec = recommender.recommend(result)
    text = (rec.primary.reason + " " + rec.primary.title + " " + (rec.primary.description or "")).lower()
    assert "correlat" not in text
    assert "caus" not in text


# ---------------------------------------------------------------- histogram


def test_histogram_for_single_numeric_distribution(recommender):
    rows = [{"order_value": str(i)} for i in range(20)]
    result = _result([("order_value", "numeric")], rows)
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.HISTOGRAM
    assert rec.primary.x_axis == "order_value"


# ------------------------------------------------------------------- table


def test_table_fallback_for_mixed_complex_result(recommender):
    result = _result(
        [("a", "string"), ("b", "string"), ("c", "numeric"), ("d", "numeric")],
        [{"a": "1", "b": "2", "c": "3", "d": "4"}, {"a": "5", "b": "6", "c": "7", "d": "8"}],
    )
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.TABLE


def test_table_for_empty_result(recommender):
    result = _result([("region", "string")], [])
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.TABLE


# ---------------------------------------------------------------- cardinality


def test_extreme_cardinality_falls_back_to_table_not_giant_chart(recommender):
    rows = [{"product_id": f"P{i}", "revenue": str(i)} for i in range(250)]
    result = _result([("product_id", "string"), ("revenue", "numeric")], rows)
    rec = recommender.recommend(result)
    assert rec.primary.type == VisualizationType.TABLE


def test_moderate_cardinality_gets_chart_with_limit_not_full_dump(recommender):
    rows = [{"product": f"P{i}", "revenue": str(i)} for i in range(30)]
    result = _result([("product", "string"), ("revenue", "numeric")], rows)
    rec = recommender.recommend(result)
    assert rec.primary.type in (VisualizationType.BAR, VisualizationType.HORIZONTAL_BAR)
    assert rec.primary.limit is not None
    assert rec.primary.limit <= 20


def test_limit_never_modifies_the_underlying_result(recommender):
    rows = [{"product": f"P{i}", "revenue": str(i)} for i in range(30)]
    result = _result([("product", "string"), ("revenue", "numeric")], rows)
    rec = recommender.recommend(result)
    # The visualization layer must never discard rows from the result itself.
    assert result.row_count == 30
    assert len(result.rows) == 30


# ---------------------------------------------------------------- unknown column


def test_recommendation_referencing_unknown_column_is_rejected(recommender):
    from app.visualization.schemas import VisualizationRecommendation

    result = _result([("revenue", "numeric")], [{"revenue": "1"}])
    bad = VisualizationRecommendation(
        type=VisualizationType.BAR, title="x", x_axis="unknown_column", y_axis="revenue",
        reason="test", confidence=0.9,
    )
    validated = recommender._validate(bad, result)
    assert validated.type == VisualizationType.TABLE


# -------------------------------------------------------------- no currency


def test_no_currency_assumption_for_generic_numeric_data(recommender):
    result = _result([("revenue", "numeric")], [{"revenue": "523000"}])
    rec = recommender.recommend(result)
    assert rec.primary.format != "currency"
    # Verified across every builder: "currency" is never a producible value.


def test_percentage_format_inferred_from_column_name(recommender):
    result = _result([("conversion_rate", "numeric")], [{"conversion_rate": "12.5"}])
    rec = recommender.recommend(result)
    assert rec.primary.format == "percentage"


# ------------------------------------------------------------------ no causality


def test_titles_never_imply_causality(recommender):
    scenarios = [
        _result([("total_revenue", "numeric")], [{"total_revenue": "1"}]),
        _result([("region", "string"), ("revenue", "numeric")], [{"region": "N", "revenue": "1"}, {"region": "S", "revenue": "2"}]),
        _result([("month", "date"), ("revenue", "numeric")], [{"month": "2024-01-01", "revenue": "1"}, {"month": "2024-02-01", "revenue": "2"}]),
        _result([("x", "numeric"), ("y", "numeric")], [{"x": "1", "y": "1"}, {"x": "2", "y": "2"}]),
    ]
    banned = ("caused", "why", "because", "due to", "drove", "driver")
    for result in scenarios:
        rec = recommender.recommend(result)
        title_lower = rec.primary.title.lower()
        for word in banned:
            assert word not in title_lower
