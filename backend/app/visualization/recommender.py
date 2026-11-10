"""Deterministic chart-type recommendation. No AI call -- see the module-level
rationale in the class docstring below. Every rule inspects only what's
already in the executed AnalysisResult (column types, row count, cardinality)
plus, optionally, the AnalysisPlan for phrasing hints (time granularity, an
explicit sort_direction) -- never re-reads raw dataset rows, never invents a
column that isn't in the result.

Priority order (most-specific first; first match wins), matching the
recommended fallback chain: clear KPI -> clear chart -> table:
  1. empty result                              -> table
  2. single value (1 row, 1 numeric column)     -> kpi
  3. one date + one numeric [+ 1 low-card cat]  -> line (+ series)
  4. one categorical + one numeric              -> bar / horizontal_bar (+pie/table alternatives)
  5. two numeric, no categorical/date           -> scatter
  6. one numeric alone, many rows               -> histogram
  7. anything else (mixed types, too complex)   -> table
"""

from app.analysis.schemas import AnalysisPlan
from app.analysis.types import TimeGranularity
from app.config import get_settings
from app.schemas.analysis_result import AnalysisResult
from app.visualization.rules import (
    categorical_columns,
    category_cardinality,
    date_columns,
    has_long_labels,
    humanize,
    infer_format,
    numeric_columns,
    title_case,
)
from app.visualization.schemas import VisualizationRecommendation, VisualizationResponse, VisualizationType

_GRANULARITY_ADVERB = {
    TimeGranularity.DAY: "Daily",
    TimeGranularity.WEEK: "Weekly",
    TimeGranularity.MONTH: "Monthly",
    TimeGranularity.QUARTER: "Quarterly",
    TimeGranularity.YEAR: "Yearly",
}

_MIN_ROWS_FOR_HISTOGRAM = 3


class VisualizationRecommender:
    """Deterministic by design (see spec: "Do not use the LLM for obvious
    visualization choices"). A chart type is a mechanical consequence of the
    result's shape -- there's nothing here for an LLM to usefully judge, and
    asking one would just add latency/cost/non-determinism to a decision that
    doesn't need it. AI-assisted visualization reasoning (for genuinely
    ambiguous cases) is left as a possible future phase, not implemented here.
    """

    def __init__(self, max_chart_categories: int | None = None, max_pie_categories: int | None = None, max_series: int | None = None):
        settings = get_settings()
        self._max_chart_categories = max_chart_categories or settings.max_chart_categories
        self._max_pie_categories = max_pie_categories or settings.max_pie_categories
        self._max_series = max_series or settings.max_series

    def recommend(self, result: AnalysisResult, plan: AnalysisPlan | None = None) -> VisualizationResponse:
        primary, alternatives = self._decide(result, plan)
        primary = self._validate(primary, result)
        alternatives = [self._validate(a, result) for a in alternatives][:2]
        return VisualizationResponse(primary=primary, alternatives=alternatives)

    # ------------------------------------------------------------------ rules

    def _decide(
        self, result: AnalysisResult, plan: AnalysisPlan | None
    ) -> tuple[VisualizationRecommendation, list[VisualizationRecommendation]]:
        if result.row_count == 0:
            return self._table(result, reason="The query returned no rows to visualize."), []

        numerics = numeric_columns(result)
        dates = date_columns(result)
        categoricals = categorical_columns(result)

        if result.row_count == 1 and len(result.columns) == 1 and len(numerics) == 1:
            return self._kpi(result, numerics[0]), [self._table(result, reason="Raw value.")]

        if len(dates) == 1 and len(numerics) == 1 and result.row_count > 1:
            if len(categoricals) == 0:
                return self._line(result, dates[0], numerics[0], plan), [self._table(result, reason="Full time series detail.")]
            if len(categoricals) == 1:
                cardinality = category_cardinality(result, categoricals[0].name)
                if cardinality <= self._max_series:
                    return (
                        self._line(result, dates[0], numerics[0], plan, series_column=categoricals[0]),
                        [self._table(result, reason="Full time series detail.")],
                    )
            # Too many series (or more than one extra categorical) to chart
            # cleanly as a single line -- a chart here would either be
            # misleading or need to drop data the table wouldn't.
            return self._table(result, reason="Too many series to chart clearly; showing the full result instead."), []

        if len(dates) >= 1 and len(numerics) >= 1 and not (len(dates) == 1 and len(numerics) == 1):
            return self._table(result, reason="Multiple time/metric columns -- not a single clear time series."), []

        if len(categoricals) == 1 and len(numerics) == 1 and len(dates) == 0:
            return self._category_metric(result, categoricals[0], numerics[0], plan)

        if len(numerics) == 2 and len(categoricals) == 0 and len(dates) == 0 and result.row_count > 1:
            return (
                self._scatter(result, numerics[0], numerics[1]),
                [self._table(result, reason="Raw paired values.")],
            )

        if (
            len(numerics) == 1
            and len(categoricals) == 0
            and len(dates) == 0
            and result.row_count >= _MIN_ROWS_FOR_HISTOGRAM
        ):
            return (
                self._histogram(result, numerics[0]),
                [self._table(result, reason="Raw values.")],
            )

        return self._table(result, reason="The result's column mix doesn't map cleanly onto a single chart type."), []

    # --------------------------------------------------------------- builders

    def _kpi(self, result: AnalysisResult, metric) -> VisualizationRecommendation:
        return VisualizationRecommendation(
            type=VisualizationType.KPI,
            title=title_case(metric.name),
            description=f"Single value: {humanize(metric.name)}.",
            y_axis=metric.name,
            format=infer_format(metric),
            reason="The result contains exactly one row and one numeric value.",
            confidence=0.97,
        )

    def _line(self, result, date_col, metric, plan, series_column=None) -> VisualizationRecommendation:
        granularity = plan.time_granularity if plan else None
        if granularity and granularity in _GRANULARITY_ADVERB:
            title = f"{_GRANULARITY_ADVERB[granularity]} {title_case(metric.name)}"
        else:
            title = f"{title_case(metric.name)} Over Time"
        reason = "The result has one temporal column (by actual value type, not just column name) and one numeric metric."
        series = [series_column.name] if series_column else []
        if series_column:
            reason += f" Grouped into a manageable number of series by {series_column.name}."
        return VisualizationRecommendation(
            type=VisualizationType.LINE,
            title=title,
            description=f"{title_case(metric.name)} across {humanize(date_col.name)}.",
            x_axis=date_col.name,
            y_axis=metric.name,
            series=series,
            sort="chronological",
            format=infer_format(metric),
            reason=reason,
            confidence=0.92 if not series_column else 0.85,
        )

    def _category_metric(
        self, result: AnalysisResult, category, metric, plan: AnalysisPlan | None
    ) -> tuple[VisualizationRecommendation, list[VisualizationRecommendation]]:
        cardinality = category_cardinality(result, category.name)
        sort = (plan.sort_direction if plan and plan.sort_direction else "desc")

        # Cardinality is completely unmanageable (e.g. a near-unique ID column
        # accidentally grouped on) -- a chart would be unreadable regardless of
        # truncation; point straight at the table instead.
        if cardinality > self._max_chart_categories * 10:
            return (
                self._table(result, reason=f"{cardinality} categories is too many to chart meaningfully."),
                [],
            )

        limit = plan.limit if plan and plan.limit else None
        if cardinality > self._max_chart_categories:
            limit = limit or min(10, self._max_chart_categories)

        chart_type = VisualizationType.HORIZONTAL_BAR if has_long_labels(result, category.name) else VisualizationType.BAR
        title = (
            f"Top {limit} {title_case(category.name)} by {title_case(metric.name)}"
            if limit
            else f"{title_case(metric.name)} by {title_case(category.name)}"
        )

        primary = VisualizationRecommendation(
            type=chart_type,
            title=title,
            description=f"{title_case(metric.name)} grouped by {humanize(category.name)}.",
            x_axis=category.name,
            y_axis=metric.name,
            sort=sort,
            limit=limit,
            format=infer_format(metric),
            reason="The result contains one categorical dimension and one numeric metric.",
            confidence=0.9 if chart_type == VisualizationType.BAR else 0.85,
        )

        alternatives = [self._table(result, reason="Full detail, including any rows beyond the chart's limit.")]
        if cardinality <= self._max_pie_categories:
            alternatives.append(
                VisualizationRecommendation(
                    type=VisualizationType.PIE,
                    title=f"{title_case(metric.name)} Composition by {title_case(category.name)}",
                    description="Part-to-whole composition -- only meaningful if these categories sum to a whole.",
                    x_axis=category.name,
                    y_axis=metric.name,
                    format=infer_format(metric),
                    reason=f"Only {cardinality} categories -- small enough for a part-to-whole view.",
                    confidence=0.6,
                )
            )
        return primary, alternatives

    def _scatter(self, result, x_metric, y_metric) -> VisualizationRecommendation:
        return VisualizationRecommendation(
            type=VisualizationType.SCATTER,
            title=f"{title_case(y_metric.name)} vs {title_case(x_metric.name)}",
            description=f"Each point is one row: {humanize(x_metric.name)} against {humanize(y_metric.name)}.",
            x_axis=x_metric.name,
            y_axis=y_metric.name,
            format=infer_format(y_metric),
            # Deliberately does not claim correlation or causation -- a scatter
            # plot visualizes a relationship, it doesn't establish one.
            reason="The result contains two numeric variables and no categorical or time dimension.",
            confidence=0.85,
        )

    def _histogram(self, result, metric) -> VisualizationRecommendation:
        return VisualizationRecommendation(
            type=VisualizationType.HISTOGRAM,
            title=f"{title_case(metric.name)} Distribution",
            description=f"Distribution of {humanize(metric.name)} across {result.row_count} rows.",
            x_axis=metric.name,
            format=infer_format(metric),
            reason="The result contains a single numeric column with no grouping or time dimension.",
            confidence=0.8,
        )

    def _table(self, result: AnalysisResult, *, reason: str) -> VisualizationRecommendation:
        return VisualizationRecommendation(
            type=VisualizationType.TABLE,
            title="Result Table",
            description="The full structured result.",
            reason=reason,
            confidence=0.99,  # table is always a safe, valid fallback
        )

    # --------------------------------------------------------------- safety

    def _validate(self, rec: VisualizationRecommendation, result: AnalysisResult) -> VisualizationRecommendation:
        """Every axis/series column a recommendation names must genuinely exist
        in the result. By construction, every builder above only ever names
        columns it read from `result.columns`, so this should never trigger --
        it exists as a hard guarantee, not a hope."""
        valid_names = {c.name for c in result.columns}
        referenced = [rec.x_axis, rec.y_axis, *rec.series]
        for name in referenced:
            if name is not None and name not in valid_names:
                return self._table(
                    result, reason=f"Recommendation referenced '{name}', which is not in the result -- rejected."
                )
        return rec

