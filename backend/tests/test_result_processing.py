"""Unit tests for ResultProcessingService / to_json_safe. No database needed --
this layer only transforms already-fetched Python values."""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from app.services.result_processing_service import ResultProcessingService, to_json_safe


# ------------------------------------------------------------------- to_json_safe


def test_decimal_serialized_as_exact_string_not_float():
    # A value like 0.1 + 0.2 style precision loss must never happen for money.
    value = Decimal("18450.2000000000000000001")
    safe = to_json_safe(value)
    assert isinstance(safe, str)
    assert safe == "18450.2000000000000000001"


def test_none_stays_none():
    assert to_json_safe(None) is None


def test_bool_stays_bool_not_int():
    assert to_json_safe(True) is True
    assert isinstance(to_json_safe(True), bool)


def test_date_becomes_iso_string():
    assert to_json_safe(date(2024, 6, 15)) == "2024-06-15"


def test_datetime_becomes_iso_string():
    dt = datetime(2024, 6, 15, 10, 30, tzinfo=timezone.utc)
    assert to_json_safe(dt) == "2024-06-15T10:30:00+00:00"


def test_uuid_becomes_string():
    u = uuid.uuid4()
    assert to_json_safe(u) == str(u)


def test_int_and_str_pass_through():
    assert to_json_safe(42) == 42
    assert to_json_safe("hello") == "hello"


# ------------------------------------------------------------ column type inference


def test_decimal_column_inferred_as_numeric_not_string():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["revenue"], [(Decimal("125000.50"),), (Decimal("98000"),)])
    assert result.columns[0].type == "numeric"


def test_integer_column_type():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["qty"], [(1,), (2,), (3,)])
    assert result.columns[0].type == "integer"


def test_boolean_column_not_confused_with_integer():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["active"], [(True,), (False,)])
    assert result.columns[0].type == "boolean"


def test_datetime_column_not_confused_with_date():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["ts"], [(datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),)])
    assert result.columns[0].type == "datetime"


def test_date_column_type():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["d"], [(date(2024, 1, 1),)])
    assert result.columns[0].type == "date"


def test_all_null_column_type_is_unknown():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["x"], [(None,), (None,)])
    assert result.columns[0].type == "unknown"


def test_type_inference_skips_leading_nulls():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["revenue"], [(None,), (Decimal("100"),)])
    assert result.columns[0].type == "numeric"


# ---------------------------------------------------------------------- null handling


def test_null_values_preserved_as_json_null_not_zero_or_empty_string():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["region", "revenue"], [("South", None)])
    assert result.rows[0] == {"region": "South", "revenue": None}
    assert result.rows[0]["revenue"] is None  # never 0, "null", or ""


# ------------------------------------------------------------------------ empty result


def test_empty_result_preserves_column_metadata():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["region", "revenue"], [])
    assert result.rows == []
    assert result.row_count == 0
    assert result.truncated is False
    assert [c.name for c in result.columns] == ["region", "revenue"]


# --------------------------------------------------------------------- truncation


def test_row_count_truncation():
    svc = ResultProcessingService(max_rows=3, max_bytes=5_000_000)
    rows = [(i, f"val_{i}") for i in range(10)]
    result = svc.process(["id", "label"], rows)
    assert result.row_count == 3
    assert result.truncated is True


def test_no_truncation_when_under_limits():
    svc = ResultProcessingService(max_rows=100, max_bytes=5_000_000)
    result = svc.process(["id"], [(1,), (2,)])
    assert result.truncated is False
    assert result.row_count == 2


def test_byte_size_truncation():
    svc = ResultProcessingService(max_rows=10000, max_bytes=200)
    rows = [(i, "x" * 100) for i in range(10)]
    result = svc.process(["id", "text"], rows)
    assert result.truncated is True
    assert result.row_count < 10
    assert result.row_count >= 1  # always keeps at least the first row


def test_single_aggregate_row_never_truncated():
    # SELECT SUM(revenue) FROM ... -> exactly one row, far under any limit.
    svc = ResultProcessingService(max_rows=10000, max_bytes=5_000_000)
    result = svc.process(["total_revenue"], [(Decimal("184502000"),)])
    assert result.row_count == 1
    assert result.truncated is False
