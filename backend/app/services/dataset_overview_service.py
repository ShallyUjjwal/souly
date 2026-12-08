"""Schema-adaptive dataset dashboard: KPIs, quality, slicers, chart
recommendations and evidence-backed insights.

Trust model (what makes this an *AI analytics* view rather than a chatbot
beside charts):

* Which charts to show is decided from semantic roles (rules + optional AI +
  the user's overrides) and profile statistics -- never hard-coded per dataset.
* Every chart is an ordinary dashboard widget spec, executed by the existing
  validated preview path; nothing here can widen what SQL may run.
* Every insight is computed from read-only query results that passed
  SQLValidationService (via the dashboard query builder or one `corr()`
  aggregate). Statements quote their numbers, period, filters, source columns
  and calculation. No language model produces any number shown here.

Performance: at most a handful of aggregate queries per request, bounded by
the executor's timeout/row caps, plus a short in-process TTL cache keyed by
dataset, schema version, profile timestamp and filters.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.dashboards.query_builder import _filter_sql, _columns, build_widget_query, validate_filters
from app.dashboards.schemas import DashboardFilter, DashboardWidgetChartConfiguration, DashboardWidgetSpec
from app.models import DataColumn, Dataset, DatasetProfile
from app.schemas.overview import (
    ChartRecommendation,
    DatasetOverviewResponse,
    EvidenceInsight,
    InsightEvidence,
    MetricKPI,
    OverviewKPIs,
    OverviewQuality,
    QualityColumn,
    Slicer,
)
from app.schemas.profile import ColumnProfile, DatasetProfileData
from app.schemas.semantics import SemanticColumnState
from app.services.semantic_detection import humanize, name_tokens
from app.services.semantic_service import SemanticService
from app.services.sql_execution_service import SQLExecutionService
from app.utils.errors import NotFoundError, SoulyError
from app.utils.sql_identifiers import quote_identifier

_MAX_CHARTS = 6
_MAX_SLICERS = 4
_IDEAL_DIM_MIN, _IDEAL_DIM_MAX = 2, 50
_CACHE_TTL_SECONDS = 120
_CACHE_MAX = 256
_BIRTH = {"dob", "birth", "birthday", "birthdate"}
_SEMANTIC_PRIORITY = {"currency": 0, "numeric_measure": 1, "percentage": 2}

_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_cache_lock = threading.Lock()


def _cache_get(key: str) -> dict[str, Any] | None:
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < _CACHE_TTL_SECONDS:
            return hit[1]
        _cache.pop(key, None)
        return None


def _cache_put(key: str, value: dict[str, Any]) -> None:
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            oldest = min(_cache, key=lambda k: _cache[k][0])
            _cache.pop(oldest, None)
        _cache[key] = (time.monotonic(), value)


def clear_overview_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _fmt(value: float | None, *, pct: bool = False) -> str:
    if value is None:
        return "n/a"
    if pct:
        return f"{value:.1f}%"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _period_label(value: Any) -> str:
    text = str(value)
    return text[:10] if len(text) >= 10 else text


class DatasetOverviewService:
    def __init__(self, db: Session):
        self.db = db

    # --------------------------------------------------------------- inputs

    def _profile(self, dataset: Dataset) -> tuple[DatasetProfileData, str]:
        record = self.db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
        if record is None:
            raise NotFoundError(code="PROFILE_NOT_FOUND", message="This dataset has no profile yet.")
        profile = DatasetProfileData.model_validate(record.profile_data)
        return profile, profile.generated_at.isoformat()

    # ------------------------------------------------------------ building

    def build(self, dataset: Dataset, filters: list[DashboardFilter]) -> DatasetOverviewResponse:
        profile, generated = self._profile(dataset)
        validate_filters(profile, filters)
        filter_json = json.dumps([f.model_dump(mode="json") for f in filters], sort_keys=True)
        key = hashlib.sha256(
            f"{dataset.id}|{dataset.schema_version}|{dataset.table_name}|{generated}|{filter_json}".encode()
        ).hexdigest()
        cached = _cache_get(key)
        if cached is not None:
            return DatasetOverviewResponse.model_validate({**cached, "cached": True})

        semantics = SemanticService(self.db).get(dataset)
        by_name = {c.name: c for c in semantics.columns}
        profiles = {c.name: c for c in profile.column_profiles}

        measures = self._measures(semantics.columns, profiles)
        dimensions = self._dimensions(semantics.columns, profiles)
        time_col = self._time_column(semantics.columns, profiles)

        response = DatasetOverviewResponse(
            dataset_id=str(dataset.id),
            dataset_name=dataset.name,
            kpis=self._kpis(dataset, profile, semantics),
            metric_kpis=self._metric_kpis(dataset, profile, measures, by_name, filters),
            quality=self._quality(dataset, profile, by_name),
            slicers=self._slicers(dimensions, time_col, measures, profiles),
            recommendations=self._recommendations(dataset, measures, dimensions, time_col, profiles, by_name),
            insights=self._insights(dataset, profile, measures, dimensions, time_col, profiles, filters),
            filters=filters,
            notes=self._notes(measures, dimensions, time_col),
        )
        _cache_put(key, response.model_dump(mode="json"))
        return response

    # ------------------------------------------------------- column choice

    @staticmethod
    def _measures(columns: list[SemanticColumnState], profiles: dict[str, ColumnProfile]) -> list[SemanticColumnState]:
        chosen = [
            c for c in columns
            if c.effective_role == "measure" and c.storage_type in ("integer", "float") and c.name in profiles
        ]
        return sorted(chosen, key=lambda c: (_SEMANTIC_PRIORITY.get(c.effective_semantic_type, 3), columns.index(c)))

    @staticmethod
    def _dimensions(columns: list[SemanticColumnState], profiles: dict[str, ColumnProfile]) -> list[SemanticColumnState]:
        def suitability(c: SemanticColumnState) -> tuple:
            p = profiles[c.name]
            distinct = p.unique_count
            ideal = 0 if 3 <= distinct <= 12 else 1
            return (ideal, p.null_percentage, distinct)

        chosen = []
        for c in columns:
            p = profiles.get(c.name)
            if p is None or c.sensitive or c.effective_role != "dimension":
                continue
            if not (_IDEAL_DIM_MIN <= p.unique_count <= _IDEAL_DIM_MAX):
                continue  # a "dimension" with 1 or hundreds of values makes a meaningless chart
            chosen.append(c)
        return sorted(chosen, key=suitability)

    @staticmethod
    def _time_column(columns: list[SemanticColumnState], profiles: dict[str, ColumnProfile]) -> SemanticColumnState | None:
        for c in columns:
            p = profiles.get(c.name)
            if p is None or c.storage_type not in ("date", "datetime") or c.effective_role != "time":
                continue
            if name_tokens(c.name) & _BIRTH:
                continue  # a date of birth is personal data, not a reporting axis
            if p.date_statistics and p.date_statistics.distinct_dates >= 2:
                return c
        return None

    @staticmethod
    def _aggregation(measure: SemanticColumnState) -> str:
        # Percentages and rates are averaged; summing them is meaningless.
        return "avg" if measure.effective_semantic_type == "percentage" else "sum"

    @staticmethod
    def _granularity(profile: ColumnProfile) -> str:
        stats = profile.date_statistics
        try:
            start = date.fromisoformat(str(stats.min_date)[:10])
            end = date.fromisoformat(str(stats.max_date)[:10])
            span = (end - start).days
        except (TypeError, ValueError, AttributeError):
            return "month"
        if span <= 62:
            return "day"
        if span <= 180:
            return "week"
        if span <= 1100:
            return "month"
        return "quarter"

    # ----------------------------------------------------------------- KPIs

    @staticmethod
    def _kpis(dataset: Dataset, profile: DatasetProfileData, semantics) -> OverviewKPIs:
        rows = profile.dataset.rows
        cols = profile.dataset.columns
        cells = rows * cols
        summary = semantics.summary
        return OverviewKPIs(
            rows=rows,
            columns=cols,
            quality_score=profile.quality.quality_score,
            quality_band=profile.quality.quality_band,
            missing_pct=round(profile.dataset.missing_value_count / cells * 100, 2) if cells else 0.0,
            duplicate_pct=round(profile.quality.duplicate_percentage, 2),
            detection_confidence=summary.average_confidence,
            dimensions=len(summary.dimensions),
            measures=len(summary.measures),
            time_columns=len(summary.time_columns),
            sensitive_columns=len(summary.sensitive_columns),
            needs_review=summary.low_confidence_count,
        )

    def _run(self, dataset: Dataset, sql: str):
        result, _meta = SQLExecutionService().execute(dataset, sql, guest_session_id=dataset.guest_session_id)
        return result

    def _metric_kpis(self, dataset, profile, measures, by_name, filters) -> list[MetricKPI]:
        kpis: list[MetricKPI] = []
        specs: list[tuple[str, str, str]] = [("*", "count", "Records")]
        specs += [(m.name, self._aggregation(m), humanize(m.name)) for m in measures[:3]]
        for column, aggregation, label in specs:
            spec = DashboardWidgetSpec(widget_type="kpi", metric=column, aggregation=aggregation, filters=[])
            try:
                built = build_widget_query(dataset, profile, spec, dashboard_filters=filters)
                result = self._run(dataset, built.sql)
                value = _num(result.rows[0].get(built.metric_alias)) if result.rows else None
            except SoulyError:
                value = None
            kpis.append(
                MetricKPI(
                    column=column,
                    label=label if column != "*" else "Records" + (" (filtered)" if filters else ""),
                    aggregation=aggregation,
                    value=value,
                    semantic_type=by_name[column].effective_semantic_type if column in by_name else None,
                )
            )
        return kpis

    # -------------------------------------------------------------- quality

    def _quality(self, dataset: Dataset, profile: DatasetProfileData, by_name) -> OverviewQuality:
        stored = {
            c.column_name: c
            for c in self.db.query(DataColumn).filter_by(dataset_id=dataset.id, is_excluded=False)
        }
        families = {"numeric": 0, "text": 0, "date": 0, "boolean": 0}
        columns: list[QualityColumn] = []
        for p in profile.column_profiles:
            family = (
                "numeric" if p.type in ("integer", "float") else
                "date" if p.type in ("date", "datetime") else
                "boolean" if p.type == "boolean" else "text"
            )
            families[family] += 1
            details = (stored.get(p.name).inference_details or {}) if stored.get(p.name) else {}
            semantic = by_name.get(p.name)
            columns.append(
                QualityColumn(
                    name=p.name,
                    storage_type=p.type,
                    semantic_label=semantic.detection.label if semantic and not semantic.override_semantic_type else (
                        semantic.override_semantic_type if semantic else None
                    ),
                    completeness_pct=round(100 - p.null_percentage, 2),
                    null_count=p.null_count,
                    invalid_count=int(details.get("detected_invalid_count") or 0),
                    unique_pct=p.unique_percentage,
                    outlier_count=p.numeric_statistics.outlier_count if p.numeric_statistics else None,
                )
            )
        columns.sort(key=lambda c: c.completeness_pct)
        q = profile.quality
        return OverviewQuality(
            columns=columns,
            type_distribution=families,
            duplicate_rows=q.duplicate_rows,
            duplicate_pct=round(q.duplicate_percentage, 2),
            flags={
                "constant_columns": q.constant_columns,
                "high_null_columns": q.high_null_columns,
                "high_cardinality_columns": q.high_cardinality_columns,
                "suspected_mixed_type_columns": q.suspected_mixed_type_columns,
            },
            score_formula=(
                "100 minus capped penalties: missing cells (up to 30), duplicate rows (up to 50), "
                "constant columns, mostly-empty columns and mixed-type columns (up to 15 each). "
                "A heuristic summary of measured flags, not a guarantee of correctness."
            ),
        )

    # -------------------------------------------------------------- slicers

    @staticmethod
    def _slicers(dimensions, time_col, measures, profiles) -> list[Slicer]:
        slicers: list[Slicer] = []
        if time_col is not None:
            stats = profiles[time_col.name].date_statistics
            slicers.append(Slicer(column=time_col.name, label=humanize(time_col.name), kind="date_range",
                                  min=stats.min_date, max=stats.max_date))
        for dim in dimensions[:2]:
            p = profiles[dim.name]
            top = p.categorical_statistics.top_values if p.categorical_statistics else []
            if not top:
                continue
            slicers.append(Slicer(
                column=dim.name, label=humanize(dim.name), kind="category",
                options=[{"value": t.value, "count": t.count} for t in top],
                options_truncated=p.unique_count > len(top),
            ))
        if measures:
            stats = profiles[measures[0].name].numeric_statistics
            if stats and stats.min is not None and stats.max is not None and stats.min < stats.max:
                slicers.append(Slicer(column=measures[0].name, label=humanize(measures[0].name),
                                      kind="numeric_range", min=stats.min, max=stats.max))
        return slicers[:_MAX_SLICERS]

    # -------------------------------------------------------- recommendations

    def _recommendations(self, dataset, measures, dimensions, time_col, profiles, by_name) -> list[ChartRecommendation]:
        recs: list[ChartRecommendation] = []
        primary = measures[0] if measures else None
        metric = primary.name if primary else "*"
        agg = self._aggregation(primary) if primary else "count"
        metric_label = humanize(primary.name) if primary else "Records"
        verb = "Average" if agg == "avg" else ("Total" if agg == "sum" else "Count of")

        def spec(widget_type, *, dimension=None, time_column=None, granularity="month", m=metric, a=agg, limit=None, title=""):
            return DashboardWidgetSpec(
                widget_type=widget_type, title=title, metric=m, aggregation=a,
                dimension=dimension, time_column=time_column, time_granularity=granularity,
                dataset_id=dataset.id,
                chart_configuration=DashboardWidgetChartConfiguration(limit=limit, sort="desc"),
            )

        if time_col is not None:
            gran = self._granularity(profiles[time_col.name])
            title = f"{metric_label} over time"
            recs.append(ChartRecommendation(
                id="trend", title=title, kind="trend",
                rationale=f"{humanize(time_col.name)} is a date and {metric_label.lower()} is a "
                          f"{'measure' if primary else 'row count'}: a {gran}ly line shows the trend.",
                widget=spec("line", time_column=time_col.name, granularity=gran, title=title),
                drill_column=time_col.name,
            ))

        for index, dim in enumerate(dimensions[:2]):
            distinct = profiles[dim.name].unique_count
            label = humanize(dim.name)
            is_geo = by_name[dim.name].effective_semantic_type == "geographic"
            if index == 0 or distinct > 6:
                title = f"{metric_label} by {label.lower()}"
                note = " Map rendering is not available, so regions are compared as bars." if is_geo else ""
                recs.append(ChartRecommendation(
                    id=f"breakdown-{dim.name}", title=title, kind="geographic" if is_geo else "breakdown",
                    rationale=f"{label} has {distinct} values: bars compare {metric_label.lower()} across them, "
                              f"largest first.{note} Click a bar to filter the other charts.",
                    widget=spec("bar", dimension=dim.name, limit=12, title=title),
                    cross_filter_column=dim.name,
                ))
            else:
                title = f"Share of {metric_label.lower()} by {label.lower()}"
                recs.append(ChartRecommendation(
                    id=f"share-{dim.name}", title=title, kind="share",
                    rationale=f"{label} has only {distinct} values, so a donut shows each one's share clearly.",
                    widget=spec("donut", dimension=dim.name, limit=distinct, title=title),
                    cross_filter_column=dim.name,
                ))

        if len(measures) > 1 and dimensions:
            second = measures[1]
            dim = dimensions[0]
            title = f"{humanize(second.name)} by {humanize(dim.name).lower()}"
            recs.append(ChartRecommendation(
                id=f"comparison-{second.name}", title=title, kind="comparison",
                rationale=f"A second measure across the same {humanize(dim.name).lower()} values, for comparison.",
                widget=spec("bar", dimension=dim.name, m=second.name, a=self._aggregation(second), limit=12, title=title),
                cross_filter_column=dim.name,
            ))

        if primary is not None and dimensions:
            dim = dimensions[0]
            title = f"Records by {humanize(dim.name).lower()}"
            recs.append(ChartRecommendation(
                id=f"distribution-{dim.name}", title=title, kind="distribution",
                rationale="How many rows fall into each value: shows coverage and sample size behind the totals.",
                widget=spec("bar", dimension=dim.name, m="*", a="count", limit=12, title=title),
                cross_filter_column=dim.name,
            ))
        return recs[:_MAX_CHARTS]

    # ------------------------------------------------------------- insights

    def _insights(self, dataset, profile, measures, dimensions, time_col, profiles, filters) -> list[EvidenceInsight]:
        insights: list[EvidenceInsight] = []
        context = [self._describe_filter(f) for f in filters]
        primary = measures[0] if measures else None

        if primary is not None and time_col is not None:
            trend = self._trend_insight(dataset, profile, primary, time_col, profiles, filters, context)
            if trend:
                insights.append(trend[0])
                # Try the top grouping columns; report the first where ONE
                # value explains most of the change (else claim no driver).
                for dim in dimensions[:2] if trend[1] is not None else []:
                    driver = self._driver_insight(dataset, profile, primary, time_col, dim, trend[1], filters, context)
                    if driver:
                        insights.append(driver)
                        break

        if primary is not None and dimensions:
            share = self._concentration_insight(dataset, profile, primary, dimensions[0], filters, context)
            if share:
                insights.append(share)

        if len(measures) >= 2:
            corr = self._correlation_insight(dataset, profile, measures[0], measures[1], filters, context)
            if corr:
                insights.append(corr)

        quality = self._quality_insight(profile)
        if quality:
            insights.append(quality)
        return insights

    @staticmethod
    def _describe_filter(f: DashboardFilter) -> str:
        if f.operator in ("is_null", "not_null"):
            return f"{f.column} {'is empty' if f.operator == 'is_null' else 'is not empty'}"
        symbol = {"eq": "=", "neq": "≠", "gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "in": "in", "between": "between"}
        value = ", ".join(str(v) for v in f.value) if isinstance(f.value, (list, tuple)) else f.value
        if f.operator == "between" and isinstance(f.value, (list, tuple)) and len(f.value) == 2:
            value = f"{f.value[0]} and {f.value[1]}"
        return f"{f.column} {symbol.get(f.operator, f.operator)} {value}"

    def _series(self, dataset, profile, spec, filters):
        built = build_widget_query(dataset, profile, spec, dashboard_filters=filters)
        result = self._run(dataset, built.sql)
        points = [(row.get(built.group_alias), _num(row.get(built.metric_alias))) for row in result.rows]
        return [(k, v) for k, v in points if k is not None and v is not None], built

    def _trend_insight(self, dataset, profile, measure, time_col, profiles, filters, context):
        gran = self._granularity(profiles[time_col.name])
        agg = self._aggregation(measure)
        spec = DashboardWidgetSpec(widget_type="line", metric=measure.name, aggregation=agg,
                                   time_column=time_col.name, time_granularity=gran)
        try:
            points, built = self._series(dataset, profile, spec, filters)
        except SoulyError:
            return None
        if len(points) < 2:
            return None
        (first_p, first_v), (last_p, last_v) = points[0], points[-1]
        peak_p, peak_v = max(points, key=lambda p: p[1])
        label = humanize(measure.name)
        caveats = ["The first and last periods may be partial if the data does not cover them fully."]
        if len(points) < 4:
            caveats.append("Few periods: treat the direction as indicative, not a trend.")
        if first_v == 0:
            statement = (f"{label} went from 0 in {_period_label(first_p)} to {_fmt(last_v)} in "
                         f"{_period_label(last_p)}; a percentage change is undefined from zero.")
            change_pct = None
        else:
            change_pct = (last_v - first_v) / abs(first_v) * 100
            direction = "rose" if change_pct > 0 else "fell" if change_pct < 0 else "was unchanged"
            amount = "" if change_pct == 0 else f" {abs(change_pct):.1f}%"
            statement = (f"{('Average ' if agg == 'avg' else 'Total ')}{label.lower()} {direction}{amount} from "
                         f"{_period_label(first_p)} to {_period_label(last_p)} ({_fmt(first_v)} → {_fmt(last_v)}); "
                         f"the peak was {_fmt(peak_v)} in {_period_label(peak_p)}.")
        confidence = 0.9 if len(points) >= 6 else 0.75 if len(points) >= 3 else 0.6
        insight = EvidenceInsight(
            id="trend", kind="trend", statement=statement, confidence=confidence, caveats=caveats,
            evidence=InsightEvidence(
                metric=measure.name, aggregation=agg,
                period=f"{_period_label(first_p)} – {_period_label(last_p)} ({gran}ly, {len(points)} periods)",
                filter_context=context, source_columns=[measure.name, time_col.name],
                calculation="(last period − first period) ÷ |first period| × 100",
                values={"first": first_v, "last": last_v, "change_pct": round(change_pct, 2) if change_pct is not None else None,
                        "peak": peak_v, "peak_period": _period_label(peak_p)},
                sql=built.sql,
            ),
        )
        return insight, (first_p, last_p, gran) if change_pct not in (None, 0) else None

    def _period_bounds(self, start: Any, gran: str) -> tuple[str, str] | None:
        try:
            begin = datetime.fromisoformat(str(start).replace("Z", "+00:00")).date()
        except ValueError:
            return None
        if gran == "day":
            end = begin + timedelta(days=1)
        elif gran == "week":
            end = begin + timedelta(days=7)
        elif gran == "month":
            end = (begin.replace(day=28) + timedelta(days=4)).replace(day=1)
        elif gran == "quarter":
            month = begin.month + 3
            end = date(begin.year + (month - 1) // 12, (month - 1) % 12 + 1, 1)
        else:
            end = date(begin.year + 1, 1, 1)
        return begin.isoformat(), end.isoformat()

    def _driver_insight(self, dataset, profile, measure, time_col, dim, periods, filters, context):
        first_p, last_p, gran = periods
        agg = self._aggregation(measure)
        if agg != "sum":
            return None  # contributions only add up for summed measures
        totals: dict[str, dict[Any, float]] = {}
        for key, period in (("first", first_p), ("last", last_p)):
            bounds = self._period_bounds(period, gran)
            if bounds is None:
                return None
            window = [
                DashboardFilter(column=time_col.name, operator="gte", value=bounds[0]),
                DashboardFilter(column=time_col.name, operator="lt", value=bounds[1]),
            ]
            spec = DashboardWidgetSpec(widget_type="bar", metric=measure.name, aggregation="sum", dimension=dim.name,
                                       chart_configuration=DashboardWidgetChartConfiguration(limit=200))
            try:
                points, built = self._series(dataset, profile, spec, [*filters, *window])
            except SoulyError:
                return None
            totals[key] = {str(k): v for k, v in points}
        categories = set(totals["first"]) | set(totals["last"])
        deltas = {c: totals["last"].get(c, 0.0) - totals["first"].get(c, 0.0) for c in categories}
        total_delta = sum(deltas.values())
        if not deltas or total_delta == 0:
            return None
        same_sign = {c: d for c, d in deltas.items() if (d > 0) == (total_delta > 0)}
        if not same_sign:
            return None
        top, top_delta = max(same_sign.items(), key=lambda kv: abs(kv[1]))
        share = top_delta / total_delta * 100
        if share < 40:
            return None  # no single category explains the change; don't overclaim a driver
        label = humanize(measure.name).lower()
        statement = (f"{top} accounts for {share:.0f}% of the {'increase' if total_delta > 0 else 'decrease'} in "
                     f"{label} between {_period_label(first_p)} and {_period_label(last_p)} "
                     f"({'+' if top_delta >= 0 else ''}{_fmt(top_delta)} of {'+' if total_delta >= 0 else ''}{_fmt(total_delta)}).")
        return EvidenceInsight(
            id="driver", kind="driver", statement=statement,
            confidence=0.8 if len(categories) <= 20 else 0.7,
            caveats=["This is an arithmetic contribution to the change, not a proven cause."],
            evidence=InsightEvidence(
                metric=measure.name, aggregation="sum",
                period=f"{_period_label(first_p)} vs {_period_label(last_p)}",
                filter_context=context, source_columns=[measure.name, dim.name, time_col.name],
                calculation=f"per {dim.name}: last − first period sum; share = that category's change ÷ total change",
                values={"category": top, "category_change": top_delta, "total_change": total_delta,
                        "categories_compared": len(categories)},
                sql=built.sql,
            ),
        )

    def _concentration_insight(self, dataset, profile, measure, dim, filters, context):
        agg = self._aggregation(measure)
        if agg != "sum":
            return None
        spec = DashboardWidgetSpec(widget_type="bar", metric=measure.name, aggregation="sum", dimension=dim.name,
                                   chart_configuration=DashboardWidgetChartConfiguration(limit=200))
        try:
            points, built = self._series(dataset, profile, spec, filters)
        except SoulyError:
            return None
        values = [v for _, v in points]
        total = sum(values)
        if len(points) < 2 or total <= 0 or any(v < 0 for v in values):
            return None
        top_k, top_v = max(points, key=lambda p: p[1])
        share = top_v / total * 100
        even = 100 / len(points)
        label = humanize(dim.name).lower()
        statement = (f"{top_k} has the highest {humanize(measure.name).lower()}: {_fmt(top_v)} of {_fmt(total)} "
                     f"({share:.1f}% across {len(points)} {label} values; an even split would be {even:.1f}% each).")
        return EvidenceInsight(
            id="concentration", kind="concentration", statement=statement, confidence=0.9,
            evidence=InsightEvidence(
                metric=measure.name, aggregation="sum", filter_context=context,
                source_columns=[measure.name, dim.name],
                calculation="top category sum ÷ total sum × 100",
                values={"top": top_k, "top_value": top_v, "total": total, "share_pct": round(share, 2),
                        "categories": len(points)},
                sql=built.sql,
            ),
        )

    def _correlation_insight(self, dataset, profile, a, b, filters, context):
        columns = _columns(profile)
        where = " AND ".join(_filter_sql(f, columns) for f in filters)
        sql = (
            f"SELECT corr({quote_identifier(a.name)}, {quote_identifier(b.name)}) AS r, "
            f"count(*) AS n FROM {quote_identifier(dataset.table_name)} "
            f"WHERE {quote_identifier(a.name)} IS NOT NULL AND {quote_identifier(b.name)} IS NOT NULL"
            + (f" AND {where}" if where else "")
        )
        try:
            result = self._run(dataset, sql)
        except SoulyError:
            return None
        if not result.rows:
            return None
        r, n = _num(result.rows[0].get("r")), _num(result.rows[0].get("n"))
        if r is None or n is None or n < 30 or abs(r) < 0.5:
            return None  # weak or under-sampled relationships are not reported
        strength = "strongly" if abs(r) >= 0.8 else "moderately"
        direction = "together" if r > 0 else "in opposite directions"
        statement = (f"{humanize(a.name)} and {humanize(b.name).lower()} move {strength} {direction} "
                     f"(Pearson r = {r:.2f} over {int(n):,} rows).")
        return EvidenceInsight(
            id="correlation", kind="correlation", statement=statement,
            confidence=0.85 if n >= 100 else 0.7,
            caveats=["Correlation is not causation; a third factor can drive both."],
            evidence=InsightEvidence(
                metric=f"{a.name}, {b.name}", aggregation="corr", filter_context=context,
                source_columns=[a.name, b.name],
                calculation="Pearson correlation coefficient over rows where both values are present",
                values={"r": round(r, 4), "n": int(n)}, sql=sql,
            ),
        )

    @staticmethod
    def _quality_insight(profile: DatasetProfileData) -> EvidenceInsight | None:
        sparse = [(c.name, c.null_percentage) for c in profile.column_profiles if c.null_percentage >= 20]
        dup = profile.quality.duplicate_percentage
        if not sparse and dup < 1:
            return None
        parts = []
        if sparse:
            listed = ", ".join(f"{n} ({p:.0f}% missing)" for n, p in sorted(sparse, key=lambda x: -x[1])[:4])
            parts.append(f"{len(sparse)} column{'s' if len(sparse) != 1 else ''} {'are' if len(sparse) != 1 else 'is'} mostly incomplete: {listed}")
        if dup >= 1:
            parts.append(f"{dup:.1f}% of rows are exact duplicates")
        return EvidenceInsight(
            id="quality", kind="quality", statement="; ".join(parts) + ". Totals that include these rows may be affected.",
            confidence=0.95,
            evidence=InsightEvidence(
                source_columns=[n for n, _ in sparse],
                calculation="null count ÷ row count per column; duplicate rows ÷ rows (profiling)",
                values={"duplicate_pct": dup, "sparse_columns": dict(sparse)},
            ),
        )

    @staticmethod
    def _notes(measures, dimensions, time_col) -> list[str]:
        notes = []
        if not measures:
            notes.append("No numeric measure was found, so charts count rows. Mark a column as a measure in Schema → Column meaning.")
        if time_col is None:
            notes.append("No date column suitable for a trend was found.")
        if not dimensions:
            notes.append("No grouping column with 2–50 values was found for breakdowns.")
        return notes
