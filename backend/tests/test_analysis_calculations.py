"""Unit tests for the deterministic, LLM-free calculation utilities. No database
needed -- these are plain functions over already-fetched result values."""

from app.services.analysis_calculations import (
    average,
    category_count,
    category_share,
    count,
    difference,
    format_number,
    maximum,
    minimum,
    rank_rows_descending,
    to_number,
    total,
)


def test_to_number_handles_decimal_strings_ints_floats():
    assert to_number("125000.50") == 125000.5
    assert to_number(42) == 42.0
    assert to_number(3.14) == 3.14


def test_to_number_none_and_bool_rejected():
    assert to_number(None) is None
    assert to_number(True) is None  # bool must never silently count as 1/0


def test_to_number_non_numeric_string_returns_none():
    assert to_number("North") is None


def test_total_skips_none_values():
    assert total([100.0, None, 50.0]) == 150.0


def test_total_all_none_returns_none():
    assert total([None, None]) is None


def test_minimum_and_maximum():
    assert minimum([30.0, 10.0, 20.0]) == 10.0
    assert maximum([30.0, 10.0, 20.0]) == 30.0


def test_average():
    assert average([10.0, 20.0, 30.0]) == 20.0


def test_average_empty_returns_none():
    assert average([]) is None


def test_count_counts_all_items_including_none():
    assert count([1, 2, None, 4]) == 4


def test_difference():
    assert difference(150.0, 100.0) == 50.0
    assert difference(None, 100.0) is None


def test_rank_rows_descending_orders_by_value():
    rows = [{"name": "C", "v": "10"}, {"name": "A", "v": "30"}, {"name": "B", "v": "20"}]
    ranked = rank_rows_descending(rows, "v")
    assert [r["name"] for r in ranked] == ["A", "B", "C"]


def test_rank_rows_descending_drops_non_numeric_rows():
    rows = [{"name": "A", "v": "10"}, {"name": "B", "v": None}, {"name": "C", "v": "not_a_number"}]
    ranked = rank_rows_descending(rows, "v")
    assert [r["name"] for r in ranked] == ["A"]


def test_category_count_ignores_none_and_dedupes():
    rows = [{"region": "North"}, {"region": "South"}, {"region": "North"}, {"region": None}]
    assert category_count(rows, "region") == 2


def test_format_number_whole_number_no_decimals():
    assert format_number(125000) == "125,000"
    assert format_number(0) == "0"


def test_format_number_rounds_to_two_decimals():
    assert format_number(125000.5678) == "125,000.57"


def test_format_number_negative():
    assert format_number(-4500) == "-4,500"


def test_category_share_sums_to_roughly_100():
    rows = [{"region": "North", "revenue": "50"}, {"region": "South", "revenue": "30"}, {"region": "West", "revenue": "20"}]
    shares = category_share(rows, "region", "revenue")
    assert shares == {"North": 50.0, "South": 30.0, "West": 20.0}
    assert abs(sum(shares.values()) - 100.0) < 1e-9


def test_category_share_empty_rows_returns_empty_dict():
    assert category_share([], "region", "revenue") == {}


def test_category_share_zero_total_returns_empty_dict():
    rows = [{"region": "North", "revenue": "0"}, {"region": "South", "revenue": "0"}]
    assert category_share(rows, "region", "revenue") == {}


def test_category_share_ignores_non_numeric_rows():
    rows = [{"region": "North", "revenue": "50"}, {"region": "South", "revenue": None}, {"region": None, "revenue": "30"}]
    shares = category_share(rows, "region", "revenue")
    assert shares == {"North": 100.0}
