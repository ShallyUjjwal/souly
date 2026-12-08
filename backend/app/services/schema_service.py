"""Deterministic schema profiling, validation and user-approved schema changes.

This module is deliberately independent of AI. The detector looks at values (and
value shapes), never at a column name, when deciding a type. Names are used only
as one signal for a semantic *role* after the type is known.

Key safety property: the initial typed table is built only from a 100%-valid
conversion. If 1% of a column is not numeric/date-like, the detected type is text
and the invalid values are reported; they are never silently turned into NULL.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone
from typing import Any, Iterable

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    MetaData,
    Numeric,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Session

from app.ai.provider import AIProvider
from app.analysis.context import sanitize_sample_value
from app.config import get_settings
from app.models import DataColumn, Dataset
from app.schemas.schema import (
    DatasetSchemaResponse,
    SchemaAIResponse,
    SchemaColumnInput,
    SchemaColumnState,
    SchemaSaveRequest,
    SchemaValidationColumn,
    SchemaValidationRequest,
    SchemaValidationResponse,
    TypeCandidate,
)
from app.services.profiling_service import ProfilingService
from app.utils.data_types import to_json_safe
from app.utils.errors import SoulyError, ValidationFailedError
from app.utils.sql_identifiers import quote_identifier

MAX_IDENTIFIER_LEN = 63
ROW_ID_COLUMN = "_row_id"

# New, storage-specific types plus the existing analytical vocabulary.
SCHEMA_TYPE_SET = {
    "string",
    "text",
    "integer",
    "bigint",
    "float",
    "decimal",
    "boolean",
    "date",
    "timestamp",
    "datetime",
}
_EFFECTIVE_TYPE = {
    "bigint": "integer",
    "decimal": "float",
    "timestamp": "datetime",
    "text": "string",
}
_TYPE_ALIASES = {
    "str": "string",
    "varchar": "string",
    "character varying": "string",
    "int": "integer",
    "int32": "integer",
    "int64": "integer",
    "long": "bigint",
    "double": "float",
    "real": "float",
    "numeric": "decimal",
    "bool": "boolean",
    "datetime": "timestamp",
}
_BOOL_TRUE = {"true", "yes", "y", "t", "1"}
_BOOL_FALSE = {"false", "no", "n", "f", "0"}
_LEADING_ZERO_RE = re.compile(r"^0\d+$")
_ID_NAME_RE = re.compile(r"(^|_)(id|uuid|guid|key|code|sku|number|no|num)($|_)")
_MEASURE_NAME_RE = re.compile(
    r"(revenue|sales|amount|cost|price|qty|quantity|profit|margin|total|count|score|rate|value|spend|balance|salary|income)"
)

_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d.%m.%Y",
    "%m.%d.%Y",
    "%Y.%m.%d",
    "%Y%m%d",
    "%d-%m-%Y",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%d %b %Y",
    "%b %d, %Y",
    "%d-%b-%Y",
    "%d/%m/%y",
    "%m/%d/%y",
)


def normalize_schema_type(value: str | None, fallback: str = "string") -> str:
    if not value:
        return fallback
    normalized = _TYPE_ALIASES.get(value.strip().lower(), value.strip().lower())
    return normalized if normalized in SCHEMA_TYPE_SET else fallback


def effective_schema_type(value: str | None, fallback: str = "string") -> str:
    selected = normalize_schema_type(value, fallback)
    return _EFFECTIVE_TYPE.get(selected, selected)


def sqlalchemy_type_for(schema_type: str):
    selected = normalize_schema_type(schema_type)
    return {
        "string": Text(),
        "text": Text(),
        "integer": BigInteger(),
        "bigint": BigInteger(),
        # NUMERIC is deliberate: binary floats silently lose financial exactness.
        "float": Numeric(38, 10),
        "decimal": Numeric(38, 10),
        "boolean": Boolean(),
        "date": Date(),
        "timestamp": TIMESTAMP(timezone=True),
        "datetime": TIMESTAMP(timezone=True),
    }[selected]


@dataclass
class DetectedColumn:
    original_name: str
    name: str
    detected_type: str
    confidence: float
    nullable: bool
    null_count: int
    unique_count: int
    sample_values: list[Any] = field(default_factory=list)
    min_value: Any | None = None
    max_value: Any | None = None
    date_patterns: list[str] = field(default_factory=list)
    candidates: list[TypeCandidate] = field(default_factory=list)
    invalid_count: int = 0
    invalid_samples: list[Any] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    role: str = "text"
    primary_key_candidate: bool = False


@dataclass
class CoercedColumn:
    series: pd.Series
    invalid_count: int
    invalid_samples: list[Any]
    issues: list[str] = field(default_factory=list)
    time_values_truncated: int = 0


@dataclass
class ValidationOutcome:
    response: SchemaValidationResponse
    final_df: pd.DataFrame | None
    ordered_columns: list[DataColumn]
    selected: list[SchemaColumnInput]


def _json_value(value: Any) -> Any:
    safe = to_json_safe(value)
    if isinstance(safe, (datetime, date)):
        return safe.isoformat()
    return safe


def _samples(values: Iterable[Any], limit: int = 5) -> list[Any]:
    result: list[Any] = []
    seen: set[str] = set()
    for value in values:
        safe = _json_value(value)
        if safe is None:
            continue
        key = str(safe)
        if key in seen:
            continue
        seen.add(key)
        result.append(safe)
        if len(result) >= limit:
            break
    return result


def _looks_like_identifier_name(name: str) -> bool:
    return bool(_ID_NAME_RE.search(name.lower()))


def _looks_like_measure_name(name: str) -> bool:
    return bool(_MEASURE_NAME_RE.search(name.lower()))


def _role_for(
    name: str,
    detected_type: str,
    unique_pct: float,
    null_count: int,
    row_count: int,
) -> str:
    if detected_type in {"date", "timestamp", "datetime"}:
        return "date"
    if detected_type == "boolean":
        return "boolean"

    name_like_id = _looks_like_identifier_name(name)
    measure_like = _looks_like_measure_name(name)

    if effective_schema_type(detected_type) in {"integer", "float"}:
        # A numeric column is not a measure just because it is numeric. Integer
        # identifiers are common; require a measure-like name or non-identity
        # cardinality before calling it a measure.
        if name_like_id and not measure_like:
            return "likely_identifier"
        if (
            effective_schema_type(detected_type) == "integer"
            and not measure_like
            and unique_pct >= 99.5
            and re.search(r"(^|_)(code|number|no|num|sku)($|_)", name.lower())
        ):
            return "likely_identifier"
        return "likely_measure"

    if detected_type == "text":
        return "text"
    if name_like_id:
        return "likely_identifier"
    if unique_pct <= 50:
        return "likely_dimension"
    if unique_pct <= 90:
        return "categorical"
    return "text"


def _parse_dates(values: pd.Series) -> tuple[pd.Series, list[str], list[str]]:
    """Parses a string/object series with explicit formats.

    Returns (parsed, matched_formats, ambiguous_notes). Unmatched values are NaT;
    callers decide whether that means the column is not a date or is invalid for
    a user-selected date conversion.
    """
    parsed = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")  
    strings = values.astype(str).str.strip()
    non_null = strings[values.notna()]
    if non_null.empty:
        return parsed, [], []

    # Trying all ~18 formats against every row is the dominant CPU cost for
    # text columns (most of which are not dates at all). Sample evenly across
    # the column, keep only formats that could parse a real value, then run
    # those few formats over the full column.
    step = max(1, len(non_null) // 200)
    sample = non_null.iloc[::step].head(200)
    candidate_formats: list[str] = []
    for fmt in _DATE_FORMATS:
        for raw in sample:
            try:
                datetime.strptime(raw, fmt)
            except (TypeError, ValueError):
                continue
            candidate_formats.append(fmt)
            break
    if not candidate_formats:
        return parsed, [], []

    matched: list[str] = []
    successful: dict[str, pd.Series] = {}
    for fmt in candidate_formats:
        attempt = pd.to_datetime(strings.where(values.notna()), format=fmt, errors="coerce")
        mask = attempt.notna()
        if mask.any():
            matched.append(fmt)
            successful[fmt] = attempt
            # First matching format wins for ambiguous day/month values; the
            # ambiguity itself is surfaced to the user below.
            parsed.loc[mask & parsed.isna()] = attempt.loc[mask & parsed.isna()]

    notes: list[str] = []
    day_first = successful.get("%d/%m/%Y")
    month_first = successful.get("%m/%d/%Y")
    if day_first is not None and month_first is not None:
        both = day_first.notna() & month_first.notna()
        if both.any() and (day_first.loc[both] != month_first.loc[both]).any():
            notes.append(
                "Ambiguous day/month order: values such as 03/04/2024 can be read "
                "two ways. The detected date type is reliable, but the intended "
                "day/month convention should be confirmed."
            )
    return parsed, matched, notes


def _date_label(fmt: str) -> str:
    return fmt.replace("%Y", "YYYY").replace("%m", "MM").replace("%d", "DD").replace("%H", "HH").replace("%M", "mm").replace("%S", "ss")


def _candidate(
    type_name: str,
    valid: int,
    total: int,
    reason: str | None = None,
) -> TypeCandidate:
    confidence = round(valid / total, 4) if total else 0.0
    return TypeCandidate(
        type=type_name,
        confidence=confidence,
        valid_count=valid,
        invalid_count=max(0, total - valid),
        reason=reason,
    )


def detect_column(series: pd.Series, original_name: str, name: str) -> DetectedColumn:
    row_count = len(series)
    null_count = int(series.isna().sum())
    non_null = series.dropna()
    non_null_count = len(non_null)
    unique_count = int(series.nunique(dropna=True))
    unique_pct = round((unique_count / row_count * 100), 2) if row_count else 0.0
    samples = _samples(non_null.tolist(), get_settings().max_sample_values)

    if non_null_count == 0:
        return DetectedColumn(
            original_name=original_name,
            name=name,
            detected_type="text",
            confidence=0.0,
            nullable=True,
            null_count=null_count,
            unique_count=0,
            sample_values=[],
            issues=["This column is empty. Choose a type before using it in analysis."],
            role="text",
        )

    candidates: list[TypeCandidate] = []
    issues: list[str] = []
    date_patterns: list[str] = []
    min_value = max_value = None
    detected_type = "string"
    confidence = 0.5
    invalid_count = 0
    invalid_samples: list[Any] = []

    if pd.api.types.is_bool_dtype(series):
        detected_type, confidence = "boolean", 1.0
        candidates.append(_candidate("boolean", non_null_count, non_null_count))
    elif pd.api.types.is_integer_dtype(series):
        detected_type = "bigint" if non_null.abs().max() > 2_147_483_647 else "integer"
        confidence = 1.0
        candidates.append(_candidate(detected_type, non_null_count, non_null_count))
        min_value, max_value = int(non_null.min()), int(non_null.max())
        # Eight-digit integers can be compact calendar dates (YYYYMMDD). Keep
        # the numeric type (values are unambiguous integers) but expose the
        # alternative so the review UI can offer a deliberate DATE choice.
        compact = non_null.astype(str)
        if bool(compact.str.fullmatch(r"\d{8}").all()):
            parsed = pd.to_datetime(compact, format="%Y%m%d", errors="coerce")
            if parsed.notna().all():
                candidates.append(_candidate("date", non_null_count, non_null_count))
                issues.append(
                    "Every value has eight digits. They are valid integers but could also "
                    "be YYYYMMDD dates; choose DATE if that is the intended meaning."
                )
    elif pd.api.types.is_float_dtype(series):
        detected_type, confidence = "float", 1.0
        candidates.append(_candidate("float", non_null_count, non_null_count))
        min_value, max_value = float(non_null.min()), float(non_null.max())
    elif pd.api.types.is_datetime64_any_dtype(series):
        is_date_only = bool((non_null.dt.time == time(0, 0, 0)).all())
        detected_type = "date" if is_date_only else "timestamp"
        confidence = 1.0
        candidates.append(_candidate(detected_type, non_null_count, non_null_count))
        min_value, max_value = _json_value(non_null.min()), _json_value(non_null.max())
    else:
        strings = non_null.astype(str).str.strip()
        numeric = pd.to_numeric(strings, errors="coerce")
        numeric_valid = int(numeric.notna().sum())
        has_leading_zero = bool(strings.str.match(_LEADING_ZERO_RE).any())
        if numeric_valid:
            candidates.append(
                _candidate(
                    "integer" if numeric_valid == non_null_count and bool((numeric.dropna() % 1 == 0).all()) else "float",
                    numeric_valid,
                    non_null_count,
                    "Leading zeros would be lost" if has_leading_zero else None,
                )
            )

        lowered = strings.str.lower()
        bool_valid = int(lowered.isin(_BOOL_TRUE | _BOOL_FALSE).sum())
        has_true = bool(lowered.isin(_BOOL_TRUE).any())
        has_false = bool(lowered.isin(_BOOL_FALSE).any())
        if bool_valid:
            candidates.append(
                _candidate(
                    "boolean",
                    bool_valid if has_true and has_false else 0,
                    non_null_count,
                    "Only one boolean value appears" if not (has_true and has_false) else None,
                )
            )

        parsed, matched, date_notes = _parse_dates(strings)
        date_valid = int(parsed.notna().sum())
        if date_valid:
            includes_time = any("%H" in fmt for fmt in matched) or bool(
                (parsed.dropna().dt.time != time(0, 0, 0)).any()
            )
            candidates.append(
                _candidate("timestamp" if includes_time else "date", date_valid, non_null_count)
            )
            date_patterns = list(dict.fromkeys(_date_label(fmt) for fmt in matched))
            issues.extend(date_notes)

        if has_leading_zero and numeric_valid == non_null_count:
            detected_type = "text"
            confidence = 0.85
            issues.append(
                "Numeric-looking values with leading zeros are kept as TEXT so identifiers "
                "such as 00123 are not changed."
            )
        elif numeric_valid == non_null_count:
            if bool((numeric.dropna() % 1 == 0).all()):
                max_abs = float(numeric.abs().max())
                detected_type = "bigint" if max_abs > 2_147_483_647 else "integer"
            else:
                detected_type = "float"
            confidence = 1.0
            min_value, max_value = float(numeric.min()), float(numeric.max())
            if detected_type in {"integer", "bigint"}:
                min_value, max_value = int(numeric.min()), int(numeric.max())
        elif bool_valid == non_null_count and has_true and has_false:
            detected_type, confidence = "boolean", 1.0
        elif date_valid == non_null_count:
            detected_type = "timestamp" if any("%H" in fmt for fmt in matched) else "date"
            confidence = 0.8 if date_notes else 1.0
            min_value, max_value = _json_value(parsed.min()), _json_value(parsed.max())
        else:
            # A partial match is reported, not coerced. This is the critical
            # difference from the previous detector, which converted the
            # unmatched remainder to NULL once 90% matched.
            detected_type = "text"
            confidence = 0.55
            best = max(candidates, key=lambda c: c.valid_count, default=None)
            if best and best.valid_count:
                invalid_count = non_null_count - best.valid_count
                invalid_samples = _samples(
                    strings[~strings.index.isin(numeric.dropna().index if best.type in {"integer", "float"} else parsed.dropna().index)].tolist(),
                    5,
                )
                issues.append(
                    f"{best.valid_count} of {non_null_count} non-null values look like "
                    f"{best.type}; the column is kept as TEXT to avoid silently converting "
                    f"the other {invalid_count} values."
                )
            elif len(set(strings.tolist())) == non_null_count and len(strings) > 0:
                confidence = 0.6

    if detected_type in {"string", "text"}:
        max_len = int(non_null.astype(str).str.len().max()) if non_null_count else 0
        avg_len = float(non_null.astype(str).str.len().mean()) if non_null_count else 0.0
        detected_type = "text" if max_len > 500 or avg_len > 120 else "string"

    role = _role_for(name, detected_type, unique_pct, null_count, row_count)
    primary_key_candidate = bool(
        row_count > 0
        and null_count == 0
        and unique_count == row_count
        and detected_type in {"integer", "bigint", "string"}
        and (detected_type != "string" or _looks_like_identifier_name(name))
        and confidence >= 0.9
    )

    return DetectedColumn(
        original_name=original_name,
        name=name,
        detected_type=detected_type,
        confidence=confidence,
        nullable=null_count > 0,
        null_count=null_count,
        unique_count=unique_count,
        sample_values=samples,
        min_value=min_value,
        max_value=max_value,
        date_patterns=date_patterns,
        candidates=candidates,
        invalid_count=invalid_count,
        invalid_samples=invalid_samples,
        issues=issues,
        role=role,
        primary_key_candidate=primary_key_candidate,
    )


def detect_dataframe(df: pd.DataFrame, column_meta: list[dict[str, str]]) -> list[DetectedColumn]:
    return [
        detect_column(df[meta["normalized_name"]], meta["original_name"], meta["normalized_name"])
        for meta in column_meta
    ]


def coerce_series(series: pd.Series, target_type: str, strategy: str = "reject") -> CoercedColumn:
    target = normalize_schema_type(target_type)
    effective = effective_schema_type(target)
    non_null = series.dropna()
    issues: list[str] = []
    invalid = pd.Series(False, index=series.index)
    time_values_truncated = 0

    if effective == "string":
        coerced = series.map(lambda value: None if pd.isna(value) else str(value)).astype(object)
    elif effective == "integer":
        numeric = pd.to_numeric(series.astype(str).str.strip(), errors="coerce")
        invalid = series.notna() & numeric.isna()
        non_integral = numeric.notna() & (numeric % 1 != 0)
        invalid = invalid | non_integral
        out_of_range = numeric.notna() & (numeric.abs() > 9_223_372_036_854_775_807)
        invalid = invalid | out_of_range
        coerced = numeric.astype("Int64")
    elif effective == "float":
        coerced = pd.to_numeric(series.astype(str).str.strip(), errors="coerce")
        invalid = series.notna() & coerced.isna()
    elif effective == "boolean":
        lowered = series.astype(str).str.strip().str.lower()
        mapped = lowered.map(
            lambda value: True if value in _BOOL_TRUE else (False if value in _BOOL_FALSE else None)
        )
        mapped = mapped.where(series.notna(), None)
        invalid = series.notna() & mapped.isna()
        coerced = mapped.astype("boolean")
    elif effective in {"date", "datetime"}:
        strings = series.astype(str).str.strip()
        parsed, _, notes = _parse_dates(strings)
        invalid = series.notna() & parsed.isna()
        if effective == "date":
            time_values_truncated = int(((parsed.dt.time != time(0, 0, 0)) & parsed.notna()).sum())
            if time_values_truncated:
                issues.append(
                    f"{time_values_truncated} values contain a time component that DATE will truncate."
                )
        coerced = parsed
        issues.extend(notes)
    else:
        raise ValueError(f"Unsupported schema type: {target_type}")

    invalid_count = int(invalid.sum())
    invalid_samples = _samples(series[invalid].tolist(), 5)
    if invalid_count and strategy == "null":
        coerced = coerced.mask(invalid, None)
        issues.append(
            f"{invalid_count} invalid values will be stored as NULL because the 'null' "
            "conversion strategy was explicitly selected."
        )
    return CoercedColumn(
        series=coerced,
        invalid_count=invalid_count,
        invalid_samples=invalid_samples,
        issues=issues,
        time_values_truncated=time_values_truncated,
    )


def schema_column_state(column: DataColumn, dataset: Dataset) -> SchemaColumnState:
    details = column.inference_details or {}
    row_count = dataset.row_count or 0
    null_count = int(column.null_count or 0)
    unique_count = int(column.unique_count or 0)
    return SchemaColumnState(
        id=str(column.id),
        name=column.column_name,
        original_name=column.original_name or details.get("original_name") or column.column_name,
        detected_type=column.detected_type,
        ai_type=column.ai_suggested_type,
        final_type=normalize_schema_type(column.final_type, column.detected_type),
        nullable=bool(column.nullable),
        is_primary_key=bool(column.is_primary_key),
        is_unique=bool(column.is_unique),
        excluded=bool(column.is_excluded),
        confidence=column.type_confidence,
        role=details.get("role"),
        null_count=null_count,
        null_percentage=round(null_count / row_count * 100, 2) if row_count else 0.0,
        distinct_count=unique_count,
        unique_percentage=round(unique_count / row_count * 100, 2) if row_count else 0.0,
        sample_values=column.sample_values or [],
        min_value=details.get("min_value"),
        max_value=details.get("max_value"),
        date_patterns=details.get("date_patterns") or [],
        primary_key_candidate=bool(details.get("primary_key_candidate")),
        invalid_count=int(details.get("detected_invalid_count") or 0),
        invalid_samples=details.get("detected_invalid_samples") or [],
        candidates=[TypeCandidate.model_validate(c) for c in (details.get("candidates") or [])],
        issues=details.get("issues") or [],
    )


def snapshot_columns(columns: list[DataColumn], dataset: Dataset, status: str) -> dict[str, Any]:
    generated = datetime.now(timezone.utc).isoformat()
    return {
        "version": dataset.schema_version,
        "status": status,
        "generated_at": generated,
        "columns": [schema_column_state(c, dataset).model_dump(mode="json") for c in columns],
    }


class SchemaService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()

    # ------------------------------------------------------------------ read

    def ordered_columns(self, dataset_id: uuid.UUID) -> list[DataColumn]:
        return (
            self.db.query(DataColumn)
            .filter_by(dataset_id=dataset_id)
            .order_by(DataColumn.ordinal.asc().nullslast(), DataColumn.column_name)
            .all()
        )

    def get_schema(self, dataset: Dataset) -> DatasetSchemaResponse:
        columns = self.ordered_columns(dataset.id)
        return DatasetSchemaResponse(
            dataset_id=str(dataset.id),
            name=dataset.name,
            status=dataset.status,
            schema_status=dataset.schema_status,
            schema_version=dataset.schema_version,
            processing_stage=dataset.processing_stage,
            processing_progress=dataset.processing_progress,
            processing_error=dataset.processing_error,
            raw_available=bool(dataset.raw_table_name),
            columns=[schema_column_state(c, dataset) for c in columns],
            detected_at=(dataset.detected_schema or {}).get("generated_at"),
            ai_generated_at=(dataset.ai_schema or {}).get("generated_at"),
        )

    # -------------------------------------------------------------- validate

    def _raw_frame(self, dataset: Dataset, columns: list[DataColumn]) -> tuple[pd.DataFrame | None, bool]:
        """Returns (frame, raw_available). The raw snapshot is all text and keeps
        values that the initial detector refused to coerce."""
        if dataset.raw_table_name:
            sql = text(
                f"SELECT * FROM {quote_identifier(dataset.raw_table_name)} ORDER BY {quote_identifier(ROW_ID_COLUMN)}"
            )
            frame = pd.read_sql_query(sql, self.db.connection())
            frame = frame.drop(columns=[ROW_ID_COLUMN], errors="ignore")
            return frame, True

        # Legacy fallback: the current typed table is all we have. It cannot
        # recover values that an older ingestion converted to NULL.
        if not dataset.table_name:
            return None, False
        sql = text(f"SELECT * FROM {quote_identifier(dataset.table_name)} ORDER BY {quote_identifier(ROW_ID_COLUMN)}")
        frame = pd.read_sql_query(sql, self.db.connection())
        frame = frame.drop(columns=[ROW_ID_COLUMN], errors="ignore")
        return frame, False

    def _map_selected_columns(
        self, dataset: Dataset, selected: list[SchemaColumnInput]
    ) -> tuple[list[DataColumn], dict[str, SchemaColumnInput]]:
        current = self.ordered_columns(dataset.id)
        by_id = {str(c.id): c for c in current}
        if len(selected) != len(current):
            raise ValidationFailedError(
                code="SCHEMA_COLUMN_SET_MISMATCH",
                message="The schema must include every uploaded column (excluded columns are kept in the list).",
            )
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        ordered: list[DataColumn] = []
        by_column_id: dict[str, SchemaColumnInput] = {}
        for item in selected:
            if item.id in seen_ids or item.id not in by_id:
                raise ValidationFailedError(
                    code="SCHEMA_COLUMN_MISMATCH",
                    message="The schema contains a column that does not belong to this dataset.",
                )
            if item.name in seen_names:
                raise ValidationFailedError(
                    code="DUPLICATE_COLUMN_NAME",
                    message=f"Column name '{item.name}' is used more than once.",
                )
            seen_ids.add(item.id)
            seen_names.add(item.name)
            ordered.append(by_id[item.id])
            by_column_id[item.id] = item
        if not any(not item.excluded for item in selected):
            raise ValidationFailedError(
                code="EMPTY_FINAL_SCHEMA",
                message="At least one column must remain in the final schema.",
            )
        return ordered, by_column_id

    def validate(
        self,
        dataset: Dataset,
        request: SchemaValidationRequest,
    ) -> ValidationOutcome:
        columns, selected_by_id = self._map_selected_columns(dataset, request.columns)
        frame, raw_available = self._raw_frame(dataset, columns)
        warnings: list[str] = []
        errors: list[str] = []
        if frame is None:
            errors.append("The dataset values are unavailable, so the schema cannot be validated.")
            return ValidationOutcome(
                response=SchemaValidationResponse(
                    valid=False,
                    can_save=False,
                    strategy=request.invalid_value_strategy,
                    columns=[],
                    errors=errors,
                ),
                final_df=None,
                ordered_columns=columns,
                selected=request.columns,
            )
        if not raw_available:
            warnings.append(
                "Raw upload values are unavailable for this legacy dataset. Validation uses "
                "the current typed table, so values previously converted to NULL cannot be recovered."
            )

        validation_columns: list[SchemaValidationColumn] = []
        final_series: dict[str, pd.Series] = {}
        for column in columns:
            selected = selected_by_id[str(column.id)]
            details = column.inference_details or {}
            raw_name = details.get("raw_name") or column.column_name
            if raw_name not in frame.columns:
                errors.append(f"Source values for '{column.column_name}' are no longer available.")
                continue
            if selected.excluded:
                continue

            coerced = coerce_series(frame[raw_name], selected.final_type, request.invalid_value_strategy)
            null_after = int(coerced.series.isna().sum())
            nullable_conflict = null_after if not selected.nullable else 0
            issues = list(coerced.issues)
            if coerced.invalid_count and request.invalid_value_strategy == "reject":
                issues.append(
                    f"{coerced.invalid_count} values cannot be converted to {selected.final_type}."
                )
            if nullable_conflict:
                issues.append(
                    f"{nullable_conflict} NULL values conflict with the non-nullable setting."
                )
                errors.append(
                    f"Column '{selected.name}' is marked non-nullable but has {nullable_conflict} NULL values."
                )
            validation_columns.append(
                SchemaValidationColumn(
                    name=selected.name,
                    final_type=selected.final_type,
                    invalid_count=coerced.invalid_count,
                    invalid_samples=coerced.invalid_samples,
                    null_count=null_after,
                    nullable_conflict_count=nullable_conflict,
                    issues=issues,
                )
            )
            final_series[selected.name] = coerced.series

        final_df = pd.DataFrame(final_series) if final_series else None
        if final_df is not None:
            # Composite primary key uniqueness (individual uniqueness is not enough).
            pk_names = [item.name for item in request.columns if item.is_primary_key and not item.excluded]
            if pk_names and all(name in final_df.columns for name in pk_names):
                pk_null = int(final_df[pk_names].isna().any(axis=1).sum())
                if pk_null:
                    errors.append(f"The primary key has {pk_null} rows with a NULL component.")
                pk_dupes = int(final_df.duplicated(subset=pk_names, keep=False).sum())
                if pk_dupes:
                    errors.append(f"The primary key is not unique ({pk_dupes} rows participate in duplicates).")
                for item in validation_columns:
                    if item.name in pk_names:
                        item.duplicate_count = pk_dupes
                        if pk_dupes:
                            item.issues.append("Primary-key values are not unique.")

            for item in request.columns:
                if not item.is_unique or item.excluded or item.name not in final_df.columns:
                    continue
                dupes = int(final_df[item.name].duplicated(keep=False).sum())
                if dupes:
                    errors.append(f"Unique column '{item.name}' has {dupes} duplicate values.")
                for target in validation_columns:
                    if target.name == item.name:
                        target.duplicate_count = max(target.duplicate_count, dupes)
                        if dupes:
                            target.issues.append("Unique constraint would be violated.")

        invalid_total = sum(item.invalid_count for item in validation_columns)
        if invalid_total and request.invalid_value_strategy == "reject":
            errors.append(
                f"{invalid_total} values cannot be converted. Correct the types or explicitly "
                "choose the NULL conversion strategy."
            )
        if invalid_total and request.invalid_value_strategy == "null":
            warnings.append(
                f"{invalid_total} invalid values will become NULL. This is an explicit conversion "
                "choice and does not affect the raw snapshot."
            )
        response = SchemaValidationResponse(
            valid=not errors,
            can_save=not errors,
            strategy=request.invalid_value_strategy,
            columns=validation_columns,
            errors=list(dict.fromkeys(errors)),
            warnings=warnings,
        )
        return ValidationOutcome(
            response=response,
            final_df=final_df,
            ordered_columns=columns,
            selected=request.columns,
        )

    # ------------------------------------------------------------------ save

    def save(self, dataset: Dataset, request: SchemaSaveRequest) -> DatasetSchemaResponse:
        if request.expected_version != dataset.schema_version:
            raise SoulyError(
                code="SCHEMA_VERSION_CONFLICT",
                message="This dataset's schema changed in another session. Reload it before saving.",
                status_code=409,
                details={"expected_version": request.expected_version, "current_version": dataset.schema_version},
            )
        if dataset.guest_session_id is not None:
            # Rebuild drops the previous relation, so it takes the exclusive
            # fence in the same transaction as the new table creation.
            from app.guest.fence import acquire as acquire_guest_fence

            acquire_guest_fence(self.db, dataset.guest_session_id, exclusive=True)
        outcome = self.validate(dataset, request)
        if not outcome.response.can_save or outcome.final_df is None:
            raise ValidationFailedError(
                code="SCHEMA_VALIDATION_FAILED",
                message="Fix the schema errors before saving.",
                details=outcome.response.model_dump(),
            )

        old_table = dataset.table_name
        new_table = f"{self.settings.dataset_table_prefix}{uuid.uuid4().hex[:20]}"
        included = [item for item in request.columns if not item.excluded]
        metadata = MetaData()
        columns_sql = [Column(ROW_ID_COLUMN, BigInteger, primary_key=True, autoincrement=True)]
        columns_sql.extend(
            Column(
                item.name,
                sqlalchemy_type_for(item.final_type),
                nullable=item.nullable,
            )
            for item in included
        )
        unique_sets: list[tuple[str, ...]] = []
        pk_names = tuple(item.name for item in included if item.is_primary_key)
        if pk_names:
            unique_sets.append(pk_names)
        for item in included:
            if item.is_unique and (item.name,) not in unique_sets:
                unique_sets.append((item.name,))
        for index, names in enumerate(unique_sets):
            columns_sql.append(UniqueConstraint(*names, name=f"uq_{new_table}_{index}"))
        table = Table(new_table, metadata, *columns_sql)

        records = outcome.final_df.to_dict(orient="records")
        safe_records = [
            {key: to_json_safe(value) for key, value in record.items()}
            for record in records
        ]
        connection = self.db.connection()
        try:
            table.create(bind=connection)
            if safe_records:
                connection.execute(table.insert(), safe_records)

            for ordinal, item in enumerate(request.columns):
                column = next(c for c in outcome.ordered_columns if str(c.id) == item.id)
                column.column_name = item.name
                column.final_type = normalize_schema_type(item.final_type, column.detected_type)
                column.nullable = item.nullable
                column.is_primary_key = item.is_primary_key
                column.is_unique = item.is_unique
                column.is_excluded = item.excluded
                column.ordinal = ordinal
                # The raw table's counts no longer describe this typed column
                # once invalid values are rejected or converted. Recompute from
                # the exact series that was inserted.
                if not item.excluded and outcome.final_df is not None and item.name in outcome.final_df:
                    series = outcome.final_df[item.name]
                    column.null_count = int(series.isna().sum())
                    column.unique_count = int(series.nunique(dropna=True))
                    column.sample_values = _samples(series.dropna().tolist(), self.settings.max_sample_values)

            dataset.table_name = new_table
            dataset.row_count = len(outcome.final_df)
            dataset.column_count = len(included)
            dataset.schema_version = (dataset.schema_version or 1) + 1
            dataset.schema_status = "reviewed"
            dataset.final_schema = snapshot_columns(outcome.ordered_columns, dataset, "reviewed")
            dataset.processing_stage = "ready"
            dataset.processing_progress = 100
            dataset.processing_error = None
            dataset.processing_completed_at = datetime.now(timezone.utc)

            # Make the renamed DataColumn rows visible to the profiler.
            self.db.flush()
            # Types/names may have changed: re-detect semantics from the exact
            # frame that was inserted (user overrides are kept; incompatible
            # ones are ignored by profiling and flagged in the review UI).
            from app.services.semantic_service import SemanticService

            SemanticService(self.db).detect_from_frame(
                dataset, [c for c in outcome.ordered_columns if not c.is_excluded], outcome.final_df
            )
            ProfilingService(self.db).profile_and_store(dataset)
            self.db.flush()

            if old_table and old_table != new_table:
                self.db.execute(text(f"DROP TABLE IF EXISTS {quote_identifier(old_table)}"))
            self.db.commit()
            self.db.refresh(dataset)
        except Exception as exc:
            self.db.rollback()
            # The new table is in the same transaction; DDL rolls back with it.
            raise SoulyError(
                code="SCHEMA_SAVE_FAILED",
                message="The schema could not be applied. The existing dataset was left unchanged.",
                status_code=500,
            ) from exc
        return self.get_schema(dataset)

    # --------------------------------------------------------------------- AI

    async def suggest_with_ai(self, dataset: Dataset, provider: AIProvider) -> SchemaAIResponse:
        columns = self.ordered_columns(dataset.id)
        prompt_columns = []
        for column in columns:
            state = schema_column_state(column, dataset)
            prompt_columns.append(
                {
                    "id": state.id,
                    "name": state.name,
                    "detected_type": state.detected_type,
                    "null_percentage": state.null_percentage,
                    "distinct_count": state.distinct_count,
                    "sample_values": [
                        sanitize_sample_value(value, self.settings.llm_sample_max_chars)
                        for value in state.sample_values[:3]
                    ],
                    "date_patterns": state.date_patterns,
                    "issues": state.issues,
                }
            )

        class AIColumn(BaseModel):
            id: str
            suggested_type: str
            reason: str | None = None
            confidence: float = Field(default=0.5, ge=0, le=1)

        class AIResponse(BaseModel):
            columns: list[AIColumn]

        system = (
            "You are reviewing a tabular dataset schema. The deterministic detector's "
            "types and counts are facts. Suggest a practical type only when the values "
            "support it; never infer a type from the column name alone. Never suggest "
            "discarding values. Allowed types: string, text, integer, bigint, float, "
            "decimal, boolean, date, timestamp."
        )
        user = (
            "Review these columns and return one suggestion per id. The user remains "
            "the authority; this is only an advisory suggestion.\n"
            f"{prompt_columns}"
        )
        result = await provider.generate_structured_output(
            system_prompt=system,
            user_prompt=user,
            response_model=AIResponse,
        )
        by_id = {str(c.id): c for c in columns}
        valid_columns = []
        for suggestion in result.columns:
            column = by_id.get(suggestion.id)
            if column is None:
                continue
            suggested = normalize_schema_type(suggestion.suggested_type, "")
            if suggested not in SCHEMA_TYPE_SET:
                continue
            valid_columns.append(
                {
                    "id": suggestion.id,
                    "suggested_type": suggested,
                    "confidence": suggestion.confidence,
                    "reason": (suggestion.reason or "")[:500],
                }
            )
            column.ai_suggested_type = suggested
        generated = datetime.now(timezone.utc).isoformat()
        dataset.ai_schema = {
            "generated_at": generated,
            "columns": valid_columns,
            "authority": "advisory_only",
        }
        self.db.commit()
        return SchemaAIResponse(
            dataset_id=str(dataset.id),
            columns=[schema_column_state(c, dataset) for c in columns],
            ai_generated_at=generated,
            notice="AI suggestions are advisory. Final types are unchanged until you save them.",
        )


def raw_table_for(dataset: Dataset) -> str:
    if not dataset.raw_table_name:
        raise ValidationFailedError(
            code="RAW_SNAPSHOT_UNAVAILABLE",
            message="This dataset has no retained raw snapshot, so its schema cannot be rebuilt.",
        )
    return dataset.raw_table_name
