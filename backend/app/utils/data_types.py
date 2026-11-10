"""Column type detection and value normalization for ingested datasets.

Pandas already infers a lot of this when reading CSV/XLSX (numeric columns come in
as int64/float64, Excel datetime cells come in as datetime64). The heuristics below
handle the remaining "object" (string) columns: they only promote a string column
to boolean/date/datetime if the *majority* of its actual values look like one --
never on a hunch. A column like ["Product A", "Product B"] stays a string; it is
never blindly coerced just because to_datetime happens to accept a few rows.
"""

import re
from datetime import time

import numpy as np
import pandas as pd

DetectedType = str  # one of: integer, float, boolean, date, datetime, string

_DATE_LIKE_RE = re.compile(
    r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2})?)?$"
    r"|^\d{1,2}[-/]\d{1,2}[-/]\d{4}([ T]\d{1,2}:\d{2}(:\d{2})?)?$"
)

_BOOL_TRUE = {"true", "yes", "y", "t"}
_BOOL_FALSE = {"false", "no", "n", "f"}

# Minimum fraction of non-null values that must match a heuristic before we trust it.
_CONFIDENCE_THRESHOLD = 0.9


def _is_all_midnight(datetime_series: pd.Series) -> bool:
    non_null = datetime_series.dropna()
    if non_null.empty:
        return True
    return bool((non_null.dt.time == time(0, 0, 0)).all())


def _looks_boolean(non_null_str: pd.Series) -> bool:
    # Require both a true-like AND a false-like value to appear -- a column that is
    # 100% "yes" (no "no" ever seen) is more likely a free-text/status field than a
    # genuine boolean, so it's left as a string rather than guessed.
    lowered = non_null_str.str.strip().str.lower()
    has_true = lowered.isin(_BOOL_TRUE).any()
    has_false = lowered.isin(_BOOL_FALSE).any()
    if not (has_true and has_false):
        return False
    return bool(lowered.isin(_BOOL_TRUE | _BOOL_FALSE).mean() >= _CONFIDENCE_THRESHOLD)


def _looks_date_like(non_null_str: pd.Series) -> bool:
    sample = non_null_str.str.strip()
    return bool(sample.str.match(_DATE_LIKE_RE).mean() >= _CONFIDENCE_THRESHOLD)


def detect_and_coerce(series: pd.Series) -> tuple[DetectedType, pd.Series]:
    """Returns (detected_type, coerced_series). The coerced series may still contain
    NaN/NaT -- final NULL normalization happens once, at insert time."""
    non_null = series.dropna()

    if non_null.empty:
        return "string", series

    if pd.api.types.is_bool_dtype(series):
        return "boolean", series

    if pd.api.types.is_integer_dtype(series):
        return "integer", series

    if pd.api.types.is_float_dtype(series):
        # An all-whole-number float column (e.g. [1.0, 2.0, NaN]) is still "float" --
        # the presence of NaN is exactly why pandas couldn't keep it as int64.
        return "float", series

    if pd.api.types.is_datetime64_any_dtype(series):
        return ("date" if _is_all_midnight(series) else "datetime"), series

    # Remaining case: object/string dtype. Try, in order of specificity: numeric,
    # boolean, date/datetime, and only then fall back to plain string.
    non_null_str = non_null.astype(str)

    numeric = pd.to_numeric(non_null, errors="coerce")
    if numeric.notna().mean() >= _CONFIDENCE_THRESHOLD:
        coerced = pd.to_numeric(series, errors="coerce")
        is_integer = bool((coerced.dropna() % 1 == 0).all())
        if is_integer:
            # Use pandas' nullable integer dtype so values insert as real ints (not
            # 1.0-style floats) into the BIGINT column -- plain int64 can't hold NaN.
            return "integer", coerced.astype("Int64")
        return "float", coerced

    if _looks_boolean(non_null_str):
        lowered = series.astype(str).str.strip().str.lower()
        mapped = lowered.map(lambda v: True if v in _BOOL_TRUE else (False if v in _BOOL_FALSE else None))
        mapped = mapped.where(series.notna(), None)
        return "boolean", mapped

    if _looks_date_like(non_null_str):
        parsed = pd.to_datetime(series, errors="coerce")
        if parsed.notna().mean() >= _CONFIDENCE_THRESHOLD:
            return ("date" if _is_all_midnight(parsed) else "datetime"), parsed

    return "string", series.astype(object).where(series.notna(), None)


def to_json_safe(value: object) -> object:
    """Converts a single coerced cell value into something JSON/DB-parameter safe."""
    if value is None:
        return None
    if value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float) and np.isnan(value):
        return None
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return None if np.isnan(value) else float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    return value
