"""Deterministic anomaly detection over one numeric metric by time period.

The detection path is plain statistics over an aggregate query:

    period -> SUM(metric), ordered by period
    -> robust modified z-score (median/MAD) or IQR bounds
    -> measured deviations only

No AI is involved. SQL is built only from names verified against DataColumn and
is executed through the existing read-only, timed, size-limited executor.

An anomalous value is described as a statistical deviation, never as a proven
business problem or a cause.
"""

from __future__ import annotations

import statistics
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.models import DataColumn, Dataset
from app.schemas.anomaly import (
    AnomalyDetectionResponse,
    AnomalyPoint,
    Granularity,
    Method,
)
from app.services.sql_execution_service import SQLExecutionService
from app.utils.errors import SoulyError
from app.utils.sql_identifiers import quote_identifier

_NUMERIC_TYPES = {"integer", "float", "numeric"}
_DATE_TYPES = {"date", "datetime"}
_TRUNC = {"day": "day", "week": "week", "month": "month"}
_MIN_POINTS = 4
_ROBUST_Z_THRESHOLD = 3.5
_MAX_POINTS = 5000


def _number(value: object) -> float | None:
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


class AnomalyService:
    def __init__(self, db: Session):
        self.db = db

    def detect(
        self,
        dataset: Dataset,
        *,
        metric: str,
        time_column: str,
        granularity: Granularity,
        method: Method,
    ) -> AnomalyDetectionResponse:
        columns = {
            c.column_name: c
            for c in self.db.query(DataColumn).filter_by(dataset_id=dataset.id).all()
        }
        metric_col = columns.get(metric)
        time_col = columns.get(time_column)
        if metric_col is None or metric_col.effective_type not in _NUMERIC_TYPES:
            raise SoulyError(
                code="INVALID_ANOMALY_METRIC",
                message="Choose a numeric column for anomaly detection.",
                status_code=422,
            )
        if time_col is None or time_col.effective_type not in _DATE_TYPES:
            raise SoulyError(
                code="INVALID_ANOMALY_TIME_COLUMN",
                message="Choose a date or datetime column for the time axis.",
                status_code=422,
            )

        sql = (
            f"SELECT DATE_TRUNC('{_TRUNC[granularity]}', {quote_identifier(time_col.column_name)})::date "
            f"AS period, SUM({quote_identifier(metric_col.column_name)})::float8 AS value "
            f"FROM {quote_identifier(dataset.table_name)} "
            "GROUP BY period ORDER BY period "
            f"LIMIT {_MAX_POINTS}"
        )
        result, _ = SQLExecutionService().execute(dataset, sql)
        points: list[tuple[str, float]] = []
        for row in result.rows:
            period = row.get("period")
            value = _number(row.get("value"))
            if period is not None and value is not None:
                points.append((str(period), value))

        if len(points) < _MIN_POINTS:
            raise SoulyError(
                code="INSUFFICIENT_ANOMALY_HISTORY",
                message=(
                    f"Anomaly detection needs at least {_MIN_POINTS} time periods; "
                    f"this dataset produced {len(points)}."
                ),
                status_code=422,
            )

        values = [value for _, value in points]
        median = statistics.median(values)

        if method == "robust_zscore":
            deviations = [abs(value - median) for value in values]
            mad = statistics.median(deviations)
            # If more than half the points equal the median, MAD is zero and a
            # modified z-score would divide by zero. Fall back to the sample
            # standard deviation rather than declaring everything anomalous.
            if mad == 0:
                spread = statistics.pstdev(values)
                use_mad = False
            else:
                spread = mad
                use_mad = True
        else:
            q1 = _percentile(values, 0.25)
            q3 = _percentile(values, 0.75)
            spread = q3 - q1

        anomalies: list[AnomalyPoint] = []
        for period, value in points:
            if method == "robust_zscore":
                if spread == 0:
                    score = 0.0
                    is_anomaly = False
                elif use_mad:
                    score = 0.6745 * abs(value - median) / spread
                    is_anomaly = score >= _ROBUST_Z_THRESHOLD
                else:
                    score = abs(value - statistics.mean(values)) / spread
                    is_anomaly = score >= 3.0
                threshold = _ROBUST_Z_THRESHOLD if use_mad else 3.0
            else:
                lower = q1 - 1.5 * spread
                upper = q3 + 1.5 * spread
                is_anomaly = value < lower or value > upper
                score = (
                    abs(value - median) / spread if spread else 0.0
                )
                threshold = 1.5

            if not is_anomaly:
                continue

            deviation = value - median
            percentage = round((deviation / median * 100), 2) if median else None
            direction = "above" if deviation > 0 else "below"
            comparison = (
                f"{abs(percentage):.1f}% {direction} the median"
                if percentage is not None
                else f"{abs(deviation):.2f} {direction} the median"
            )
            anomalies.append(
                AnomalyPoint(
                    period=period,
                    observed_value=round(value, 2),
                    baseline_value=round(median, 2),
                    deviation=round(deviation, 2),
                    deviation_percentage=percentage,
                    direction=direction,
                    score=round(score, 2),
                    explanation=(
                        f"{period}: {metric} was {value:.2f}, versus a median of "
                        f"{median:.2f} ({comparison}). This is a statistical "
                        "deviation, not a confirmed business problem."
                    ),
                )
            )

        limitations = [
            "Statistical anomalies describe deviation from this metric's own "
            "history; they do not establish a cause or a business problem.",
            "Results depend on the selected time granularity and on complete "
            "periods in the source data.",
        ]
        if len(points) >= _MAX_POINTS:
            limitations.append(
                f"Only the first {_MAX_POINTS} time periods were analyzed."
            )

        return AnomalyDetectionResponse(
            dataset_id=str(dataset.id),
            metric=metric,
            time_column=time_column,
            granularity=granularity,
            method=method,
            points_analyzed=len(points),
            baseline_value=round(median, 2),
            threshold=threshold,
            anomalies=anomalies,
            limitations=limitations,
        )
