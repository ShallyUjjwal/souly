"""Computes a structured profile for a Dataset and stores it as the current
DatasetProfile. Prefers SQL aggregation against the dataset's own PostgreSQL table
over pulling rows into Pandas -- the point is to describe the data, not reload it.

Per-column null/unique counts and sample values are NOT recomputed here; they were
already calculated once during ingestion (see ingestion_service.py) and are reused
from DataColumn to avoid doing the same work twice.
"""

import re
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import DataColumn, Dataset, DatasetProfile
from app.schemas.profile import (
    BooleanStatistics,
    CategoricalStatistics,
    CategoricalTopValue,
    ColumnProfile,
    ColumnRole,
    DataQualityProfile,
    DatasetProfileData,
    DatasetProfileSummary,
    DateStatistics,
    NumericStatistics,
)
from app.utils.sql_identifiers import quote_identifier as _qi

_NUMERIC_TYPES = ("integer", "float")
_DATE_TYPES = ("date", "datetime")
_ID_NAME_RE = re.compile(r"^(id|.*_id|.*_key|.*_uuid|.*_guid|uuid|guid)$")

# Thresholds below are documented, deterministic heuristics -- not ML, not AI.
_ID_UNIQUE_PCT_THRESHOLD = 95.0
_MIN_ROWS_FOR_CARDINALITY_HEURISTICS = 20
_DIMENSION_MAX_UNIQUE_PCT = 50.0
_CATEGORICAL_MAX_UNIQUE_PCT = 90.0
_HIGH_NULL_PCT_THRESHOLD = 50.0
_MIXED_TYPE_NULL_PCT_RANGE = (1.0, 50.0)


def _looks_like_identifier_name(column_name: str) -> bool:
    return bool(_ID_NAME_RE.match(column_name))


def _detect_role(column: DataColumn, row_count: int) -> ColumnRole:
    # Identifier detection is name-based only. Cardinality alone can't distinguish an
    # ID column from a naturally high-cardinality measure (e.g. "revenue" is often
    # ~95%+ unique) or a free-text field ("notes" can be ~100% unique too) -- so a
    # unique-count threshold would misclassify both as identifiers.
    unique_pct = (column.unique_count / row_count * 100) if row_count else 0.0
    name_like_id = _looks_like_identifier_name(column.column_name)

    if column.detected_type in _DATE_TYPES:
        return "date"
    if column.detected_type == "boolean":
        return "boolean"

    if column.detected_type in _NUMERIC_TYPES:
        return "likely_identifier" if name_like_id else "likely_measure"

    # string
    if name_like_id:
        return "likely_identifier"
    if unique_pct <= _DIMENSION_MAX_UNIQUE_PCT:
        return "likely_dimension"
    if unique_pct <= _CATEGORICAL_MAX_UNIQUE_PCT:
        return "categorical"
    return "text"


def _detect_granularity(min_value, max_value, distinct_count: int) -> str | None:
    if distinct_count <= 1 or min_value is None or max_value is None:
        return None
    span_days = (max_value - min_value).days
    if span_days <= 0:
        return None
    avg_gap_days = span_days / max(distinct_count - 1, 1)
    if avg_gap_days <= 1.5:
        return "daily"
    if avg_gap_days <= 8:
        return "weekly"
    if avg_gap_days <= 35:
        return "monthly"
    if avg_gap_days <= 100:
        return "quarterly"
    return "yearly"


class ProfilingService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ public

    def profile_and_store(self, dataset: Dataset) -> DatasetProfile:
        profile_data = self.generate_profile(dataset)
        return self._save_profile(dataset, profile_data)

    def generate_profile(self, dataset: Dataset) -> DatasetProfileData:
        columns = (
            self.db.query(DataColumn)
            .filter_by(dataset_id=dataset.id)
            .order_by(DataColumn.column_name)
            .all()
        )
        row_count = dataset.row_count

        roles: dict[str, ColumnRole] = {}
        column_profiles: list[ColumnProfile] = []

        for column in columns:
            role = _detect_role(column, row_count)
            roles[column.column_name] = role
            column_profiles.append(self._profile_column(dataset.table_name, column, row_count, role))

        duplicate_rows = self._duplicate_row_count(
            dataset.table_name, [c.column_name for c in columns], row_count
        )
        quality = self._quality(columns, row_count, duplicate_rows)
        summary = self._summary(dataset, columns, roles, quality)

        return DatasetProfileData(
            dataset=summary,
            quality=quality,
            column_profiles=column_profiles,
            generated_at=datetime.now(timezone.utc),
        )

    # --------------------------------------------------------- per-column profile

    def _profile_column(
        self, table_name: str, column: DataColumn, row_count: int, role: ColumnRole
    ) -> ColumnProfile:
        non_null_count = row_count - column.null_count
        null_pct = round((column.null_count / row_count * 100), 2) if row_count else 0.0
        unique_pct = round((column.unique_count / row_count * 100), 2) if row_count else 0.0

        numeric_stats = categorical_stats = date_stats = boolean_stats = None
        if column.detected_type in _NUMERIC_TYPES:
            numeric_stats = self._numeric_statistics(table_name, column.column_name)
        elif column.detected_type == "string":
            categorical_stats = self._categorical_statistics(table_name, column.column_name, non_null_count)
        elif column.detected_type in _DATE_TYPES:
            date_stats = self._date_statistics(table_name, column.column_name)
        elif column.detected_type == "boolean":
            boolean_stats = self._boolean_statistics(table_name, column.column_name)

        return ColumnProfile(
            name=column.column_name,
            type=column.detected_type,
            role=role,
            row_count=row_count,
            non_null_count=non_null_count,
            null_count=column.null_count,
            null_percentage=null_pct,
            unique_count=column.unique_count,
            unique_percentage=unique_pct,
            sample_values=column.sample_values or [],
            numeric_statistics=numeric_stats,
            categorical_statistics=categorical_stats,
            date_statistics=date_stats,
            boolean_statistics=boolean_stats,
        )

    # --------------------------------------------------------------- SQL queries

    def _numeric_statistics(self, table_name: str, column_name: str) -> NumericStatistics:
        col = _qi(column_name)
        sql = text(
            f"""
            SELECT
                MIN({col})::float8 AS min_v,
                MAX({col})::float8 AS max_v,
                AVG({col})::float8 AS mean_v,
                SUM({col})::float8 AS sum_v,
                STDDEV_POP({col})::float8 AS stddev_v,
                PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY {col}) AS p25,
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY {col}) AS p50,
                PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY {col}) AS p75,
                COUNT(*) FILTER (WHERE {col} = 0) AS zero_count,
                COUNT(*) FILTER (WHERE {col} < 0) AS negative_count
            FROM {_qi(table_name)}
            """
        )
        row = self.db.execute(sql).mappings().first()

        outlier_count = 0
        if row and row["p25"] is not None and row["p75"] is not None:
            iqr = row["p75"] - row["p25"]
            lower, upper = row["p25"] - 1.5 * iqr, row["p75"] + 1.5 * iqr
            outlier_sql = text(f"SELECT COUNT(*) FROM {_qi(table_name)} WHERE {col} < :lower OR {col} > :upper")
            outlier_count = self.db.execute(outlier_sql, {"lower": lower, "upper": upper}).scalar() or 0

        return NumericStatistics(
            min=row["min_v"] if row else None,
            max=row["max_v"] if row else None,
            mean=row["mean_v"] if row else None,
            median=row["p50"] if row else None,
            stddev=row["stddev_v"] if row else None,
            sum=row["sum_v"] if row else None,
            p25=row["p25"] if row else None,
            p50=row["p50"] if row else None,
            p75=row["p75"] if row else None,
            zero_count=(row["zero_count"] or 0) if row else 0,
            negative_count=(row["negative_count"] or 0) if row else 0,
            outlier_count=int(outlier_count),
        )

    def _categorical_statistics(self, table_name: str, column_name: str, non_null_count: int) -> CategoricalStatistics:
        col = _qi(column_name)
        sql = text(
            f"""
            SELECT {col}::text AS value, COUNT(*) AS cnt
            FROM {_qi(table_name)}
            WHERE {col} IS NOT NULL
            GROUP BY {col}
            ORDER BY cnt DESC
            LIMIT 10
            """
        )
        rows = self.db.execute(sql).mappings().all()
        top_values = [
            CategoricalTopValue(
                value=r["value"],
                count=r["cnt"],
                percentage=round((r["cnt"] / non_null_count * 100), 2) if non_null_count else 0.0,
            )
            for r in rows
        ]
        return CategoricalStatistics(top_values=top_values)

    def _date_statistics(self, table_name: str, column_name: str) -> DateStatistics:
        col = _qi(column_name)
        sql = text(
            f"""
            SELECT MIN({col}) AS min_v, MAX({col}) AS max_v, COUNT(DISTINCT {col}) AS distinct_v
            FROM {_qi(table_name)}
            """
        )
        row = self.db.execute(sql).mappings().first()
        min_v = row["min_v"] if row else None
        max_v = row["max_v"] if row else None
        distinct_v = (row["distinct_v"] or 0) if row else 0

        return DateStatistics(
            min_date=min_v.isoformat() if min_v else None,
            max_date=max_v.isoformat() if max_v else None,
            distinct_dates=distinct_v,
            likely_granularity=_detect_granularity(min_v, max_v, distinct_v),
        )

    def _boolean_statistics(self, table_name: str, column_name: str) -> BooleanStatistics:
        col = _qi(column_name)
        sql = text(
            f"""
            SELECT
                COUNT(*) FILTER (WHERE {col} = TRUE) AS true_count,
                COUNT(*) FILTER (WHERE {col} = FALSE) AS false_count,
                COUNT(*) FILTER (WHERE {col} IS NULL) AS null_count
            FROM {_qi(table_name)}
            """
        )
        row = self.db.execute(sql).mappings().first()
        return BooleanStatistics(
            true_count=(row["true_count"] or 0) if row else 0,
            false_count=(row["false_count"] or 0) if row else 0,
            null_count=(row["null_count"] or 0) if row else 0,
        )

    def _duplicate_row_count(self, table_name: str, column_names: list[str], row_count: int) -> int:
        if not column_names or row_count == 0:
            return 0
        cols_sql = ", ".join(_qi(c) for c in column_names)
        sql = text(
            f"""
            SELECT COALESCE(SUM(cnt - 1), 0) AS dup
            FROM (SELECT COUNT(*) AS cnt FROM {_qi(table_name)} GROUP BY {cols_sql}) grouped
            WHERE cnt > 1
            """
        )
        return int(self.db.execute(sql).scalar() or 0)

    # ------------------------------------------------------------- quality/summary

    def _quality(self, columns: list[DataColumn], row_count: int, duplicate_rows: int) -> DataQualityProfile:
        missing_values = sum(c.null_count for c in columns)
        duplicate_pct = round((duplicate_rows / row_count * 100), 2) if row_count else 0.0

        constant_columns = [c.column_name for c in columns if c.unique_count <= 1]
        high_null_columns = [
            c.column_name
            for c in columns
            if row_count and (c.null_count / row_count * 100) >= _HIGH_NULL_PCT_THRESHOLD
        ]
        high_cardinality_columns = [
            c.column_name
            for c in columns
            if c.detected_type == "string"
            and row_count >= _MIN_ROWS_FOR_CARDINALITY_HEURISTICS
            and not _looks_like_identifier_name(c.column_name)
            and _DIMENSION_MAX_UNIQUE_PCT < (c.unique_count / row_count * 100) < _ID_UNIQUE_PCT_THRESHOLD
        ]
        # Heuristic proxy only: a typed (non-string) column with a partial null rate can
        # indicate values that failed to coerce to that type during ingestion, rather
        # than genuinely missing data. We don't retain the original raw values to be
        # certain, so this is reported as a suspicion, not a fact.
        lo, hi = _MIXED_TYPE_NULL_PCT_RANGE
        suspected_mixed_type_columns = [
            c.column_name
            for c in columns
            if c.detected_type in (*_NUMERIC_TYPES, "boolean", *_DATE_TYPES)
            and row_count
            and lo <= (c.null_count / row_count * 100) < hi
        ]

        return DataQualityProfile(
            missing_values=missing_values,
            duplicate_rows=duplicate_rows,
            duplicate_percentage=duplicate_pct,
            constant_columns=constant_columns,
            high_null_columns=high_null_columns,
            high_cardinality_columns=high_cardinality_columns,
            suspected_mixed_type_columns=suspected_mixed_type_columns,
        )

    def _summary(
        self,
        dataset: Dataset,
        columns: list[DataColumn],
        roles: dict[str, ColumnRole],
        quality: DataQualityProfile,
    ) -> DatasetProfileSummary:
        return DatasetProfileSummary(
            rows=dataset.row_count,
            columns=dataset.column_count,
            numeric_columns=sum(1 for c in columns if c.detected_type in _NUMERIC_TYPES),
            categorical_columns=sum(1 for c in columns if c.detected_type == "string"),
            date_columns=sum(1 for c in columns if c.detected_type in _DATE_TYPES),
            boolean_columns=sum(1 for c in columns if c.detected_type == "boolean"),
            missing_value_count=quality.missing_values,
            duplicate_row_count=quality.duplicate_rows,
            likely_measures=[c.column_name for c in columns if roles[c.column_name] == "likely_measure"],
            likely_dimensions=[c.column_name for c in columns if roles[c.column_name] == "likely_dimension"],
            likely_date_columns=[c.column_name for c in columns if roles[c.column_name] == "date"],
            likely_identifiers=[c.column_name for c in columns if roles[c.column_name] == "likely_identifier"],
        )

    # ------------------------------------------------------------------- storage

    def _save_profile(self, dataset: Dataset, profile_data: DatasetProfileData) -> DatasetProfile:
        payload = profile_data.model_dump(mode="json")
        existing = self.db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
        if existing:
            existing.profile_data = payload
            return existing

        record = DatasetProfile(dataset_id=dataset.id, profile_data=payload)
        self.db.add(record)
        return record
