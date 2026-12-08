"""Server-side chart rendering for report exports (Phase 22, spec §7).

This is NOT a second visualization system: it consumes the SAME inputs the UI
charts consume — the verified result (columns/rows) and the visualization
recommendation produced by the existing VisualizationRecommender — and draws
them with matplotlib for document embedding. Types map 1:1 to the existing
VisualizationType vocabulary; anything unsupported falls back to a bar chart
or a table. Values are only ever PRESENTED (parsing exact strings into
pixels), never recomputed or re-aggregated.

Every numeric measure is drawn as its own series (with a legend when there
is more than one). Anything the chart cannot show — rows beyond the point
limit, rows without a numeric value, measures beyond the series limit, extra
measures on a pie — is reported in `ChartImage.notes` so the document states
it instead of silently dropping data.

Figures are built on matplotlib's object API (no pyplot global state), so
concurrent exports cannot draw into each other's figures. Text is literal:
mathtext is disabled, so a label such as "$0-$50" prints as written.
"""

from __future__ import annotations

import contextlib
import io
import logging
from dataclasses import dataclass, field
from typing import Any, Iterator

import matplotlib

matplotlib.use("Agg")  # headless: documents render without a display

import matplotlib.ticker as mticker  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from app.reports.rendering.values import (  # noqa: E402
    DATE_TYPES,
    NUMERIC_TYPES,
    format_value,
    result_columns,
    result_rows,
)
from app.reports.rendering.values import to_float as _to_float  # noqa: E402

logger = logging.getLogger(__name__)

# Categorical series colours: the brand accent first, then hues validated
# (dataviz validate_palette, light surface) for colour-blind separation.
SERIES_COLORS = ["#4f6df5", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]
_ACCENT = SERIES_COLORS[0]
_TEXT = "#1e293b"
_MUTED = "#64748b"
_GRID = "#e2e8f0"

_PLOT_TYPES = {"bar", "horizontal_bar", "line", "area", "pie", "donut", "scatter", "histogram"}
_PPTX_DPI = 144
_PDF_DPI = 200

MAX_SERIES = len(SERIES_COLORS)
# Points a chart can show legibly; the rest is stated in a note.
_MAX_POINTS = {"bar": 30, "horizontal_bar": 30, "histogram": 30, "pie": 12, "donut": 12, "line": 200, "area": 200, "scatter": 500}
_MAX_TICK_LABEL = 22


@dataclass
class ChartImage:
    png: bytes
    chart_type: str
    series: list[str]
    x_label: str | None
    legend: bool
    plotted_points: int
    total_points: int
    notes: list[str] = field(default_factory=list)


@contextlib.contextmanager
def chart_style() -> Iterator[None]:
    """Literal text (no mathtext) and the font the PDF body also uses."""
    with matplotlib.rc_context(
        {
            "text.parse_math": False,
            "font.family": "DejaVu Sans",
            "axes.unicode_minus": False,
        }
    ):
        yield


# Kept for callers that import it from here.
to_float = _to_float


def _numeric_columns(result: dict[str, Any]) -> list[str]:
    return [name for name, kind in result_columns(result) if kind in NUMERIC_TYPES]


def _date_columns(result: dict[str, Any]) -> list[str]:
    return [name for name, kind in result_columns(result) if kind in DATE_TYPES]


def _other_columns(result: dict[str, Any]) -> list[str]:
    return [name for name, kind in result_columns(result) if kind not in NUMERIC_TYPES and kind not in DATE_TYPES]


def derived_chart_type(result: dict[str, Any]) -> str:
    """The shape-based fallback, mirroring the frontend's rule."""
    numeric = _numeric_columns(result)
    dates = _date_columns(result)
    others = _other_columns(result)
    rows, _ = result_rows(result)
    if len(rows) == 1 and len(numeric) == 1:
        return "kpi"
    if dates and numeric:
        return "line"
    if len(numeric) == 1 and len(others) == 1 and len(rows) > 1:
        return "bar"
    if len(numeric) == 2:
        return "scatter"
    return "table"


def _tick(text: str) -> str:
    return text if len(text) <= _MAX_TICK_LABEL else text[: _MAX_TICK_LABEL - 1] + "…"


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def build_figure(
    result: dict[str, Any],
    viz_type: str | None,
    *,
    height: float = 3.2,
    width: float = 7.2,
    dpi: int = _PDF_DPI,
) -> tuple[Figure, ChartImage] | None:
    """Builds the figure (not yet rasterised) and what it shows. Returns
    None when the result is better shown as a table/KPI. Call inside
    `chart_style()`."""
    all_rows, malformed_rows = result_rows(result)
    total = len(all_rows) + malformed_rows
    if not all_rows:
        return None
    chart_type = viz_type if viz_type in _PLOT_TYPES else derived_chart_type(result)
    if chart_type not in _PLOT_TYPES:
        return None

    numeric = _numeric_columns(result)
    categories = _other_columns(result)
    dates = _date_columns(result)
    if not numeric:
        return None

    notes: list[str] = []
    x_col: str | None
    if chart_type == "scatter":
        if len(numeric) < 2:
            chart_type = "bar"
        else:
            x_col, series = numeric[0], numeric[1:]
    if chart_type != "scatter":
        if chart_type in ("line", "area") and dates:
            x_col = dates[0]
        else:
            x_col = categories[0] if categories else (dates[0] if dates else None)
        series = list(numeric)
    if chart_type in ("pie", "donut") and len(series) > 1:
        notes.append(f"The pie chart shows {series[0]} only; {_join(series[1:])} are not charted.")
        series = series[:1]
    if len(series) > MAX_SERIES:
        notes.append(
            f"Charting {MAX_SERIES} of {len(series)} measures; not charted: {_join(series[MAX_SERIES:])}."
        )
        series = series[:MAX_SERIES]

    # Rows with no numeric value in any charted series cannot be plotted.
    plottable = [
        row
        for row in all_rows
        if any(_to_float(row.get(s)) is not None for s in series)
        and (chart_type != "scatter" or _to_float(row.get(x_col)) is not None)
    ]
    unplottable = total - len(plottable)
    if not plottable:
        return None
    limit = _MAX_POINTS.get(chart_type, 30)
    rows = plottable[:limit]
    if len(plottable) > limit:
        notes.insert(
            0,
            f"Chart shows the first {len(rows):,} of {len(plottable):,} rows; "
            "the complete result is available in Souly.",
        )
    if unplottable:
        notes.append(f"{_plural(unplottable, 'row')} without a numeric value {'is' if unplottable == 1 else 'are'} not plotted.")

    labels = [
        format_value(row.get(x_col)) if x_col else str(index + 1) for index, row in enumerate(rows)
    ]
    values = {s: [_to_float(row.get(s)) for row in rows] for s in series}

    figure = Figure(figsize=(width, height), dpi=dpi)
    FigureCanvasAgg(figure)
    ax = figure.add_subplot()
    multi = len(series) > 1
    count = len(rows)

    if chart_type in ("pie", "donut"):
        pairs = [(label, v) for label, v in zip(labels, values[series[0]]) if v is not None and v > 0]
        if not pairs:
            return None
        skipped = count - len(pairs)
        if skipped:
            notes.append(f"{_plural(skipped, 'row')} with a zero or negative value cannot be a pie slice.")
        colors = [SERIES_COLORS[i % len(SERIES_COLORS)] for i in range(len(pairs))]
        wedges, _ = ax.pie(
            [p[1] for p in pairs],
            colors=colors,
            startangle=90,
            counterclock=False,
            wedgeprops={"width": 0.42, "edgecolor": "white"} if chart_type == "donut" else {"edgecolor": "white"},
        )
        ax.legend(
            wedges,
            [f"{_tick(p[0])}  {format_value(p[1])}" for p in pairs],
            loc="center left",
            bbox_to_anchor=(0.98, 0.5),
            fontsize=8,
            frameon=False,
        )
        ax.set_aspect("equal")
    elif chart_type == "scatter":
        xs = [_to_float(row.get(x_col)) for row in rows]
        for index, name in enumerate(series):
            pts = [(x, y) for x, y in zip(xs, values[name]) if x is not None and y is not None]
            ax.scatter([p[0] for p in pts], [p[1] for p in pts], color=SERIES_COLORS[index], s=28, label=name)
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(_compact))
    elif chart_type in ("line", "area"):
        x = list(range(count))
        for index, name in enumerate(series):
            ys = [v if v is not None else float("nan") for v in values[name]]
            color = SERIES_COLORS[index]
            ax.plot(x, ys, color=color, linewidth=2, marker="o" if count <= 40 else None, markersize=3, label=name)
            if chart_type == "area":
                ax.fill_between(x, [0 if v != v else v for v in ys], color=color, alpha=0.12)
        _category_ticks(ax, labels, axis="x")
    elif chart_type == "horizontal_bar":
        band = 0.8 / len(series)
        for index, name in enumerate(series):
            ys = [i - 0.4 + band * (index + 0.5) for i in range(count)]
            ax.barh(ys, [v or 0 for v in values[name]], height=band * 0.92, color=SERIES_COLORS[index], label=name)
        _category_ticks(ax, labels, axis="y")
        ax.invert_yaxis()
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(_compact))
    else:  # bar (default), histogram
        band = 0.8 / len(series)
        annotate = count * len(series) <= 16
        for index, name in enumerate(series):
            xs = [i - 0.4 + band * (index + 0.5) for i in range(count)]
            heights = [v or 0 for v in values[name]]
            ax.bar(xs, heights, width=band * 0.92, color=SERIES_COLORS[index], label=name)
            if annotate:
                for xpos, raw in zip(xs, values[name]):
                    if raw is None:
                        continue
                    ax.annotate(
                        _compact(raw, None),
                        (xpos, raw),
                        xytext=(0, 2 if raw >= 0 else -9),
                        textcoords="offset points",
                        ha="center",
                        fontsize=6.5 if multi else 7,
                        color=_TEXT,
                    )
        _category_ticks(ax, labels, axis="x")
        if any(v is not None and v < 0 for vs in values.values() for v in vs):
            ax.axhline(0, color=_MUTED, linewidth=0.8)

    if chart_type not in ("pie", "donut"):
        if chart_type != "horizontal_bar":
            ax.yaxis.set_major_formatter(mticker.FuncFormatter(_compact))
        ax.tick_params(colors=_TEXT, labelsize=8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color(_GRID)
        ax.grid(axis="x" if chart_type == "horizontal_bar" else "y", color=_GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        category_label = x_col
        value_label = series[0] if not multi else None
        if chart_type == "horizontal_bar":
            category_label, value_label = value_label, category_label
            ax.set_ylabel(x_col or "", fontsize=8, color=_MUTED)
            ax.set_xlabel(series[0] if not multi else "", fontsize=8, color=_MUTED)
        else:
            ax.set_xlabel(category_label or "", fontsize=8, color=_MUTED)
            ax.set_ylabel(value_label or "", fontsize=8, color=_MUTED)
        if multi:
            ax.legend(
                loc="lower left",
                bbox_to_anchor=(0, 1.01),
                ncol=min(len(series), 4),
                fontsize=8,
                frameon=False,
                handlelength=1.2,
                borderaxespad=0,
            )

    figure.tight_layout()
    info = ChartImage(
        png=b"",
        chart_type=chart_type,
        series=list(series),
        x_label=x_col,
        legend=multi or chart_type in ("pie", "donut"),
        plotted_points=len(rows),
        total_points=total,
        notes=notes,
    )
    return figure, info


def _category_ticks(ax, labels: list[str], *, axis: str) -> None:
    count = len(labels)
    positions = list(range(count))
    budget = 14 if axis == "x" else 30
    step = max(1, -(-count // budget))
    shown = [_tick(label) for label in labels]
    if axis == "y":
        ax.set_yticks(positions[::step])
        ax.set_yticklabels(shown[::step], fontsize=8)
        return
    ax.set_xticks(positions[::step])
    longest = max((len(s) for s in shown[::step]), default=0)
    crowded = longest * len(positions[::step]) > 70
    ax.set_xticklabels(
        shown[::step],
        fontsize=8,
        rotation=35 if crowded else 0,
        ha="right" if crowded else "center",
        rotation_mode="anchor" if crowded else "default",
    )


def render_chart(
    result: dict[str, Any],
    viz_type: str | None,
    *,
    dpi: int = _PDF_DPI,
    height: float = 3.2,
    width: float = 7.2,
) -> ChartImage | None:
    """Renders the recommended (or shape-derived) chart to PNG with what it
    shows. Returns None when the shape is better shown as a table/KPI (or
    nothing is plottable); never raises on malformed result data."""
    try:
        with chart_style():
            built = build_figure(result, viz_type, height=height, width=width, dpi=dpi)
            if built is None:
                return None
            figure, info = built
            buffer = io.BytesIO()
            figure.savefig(buffer, format="png", dpi=dpi, bbox_inches="tight", facecolor="white")
        info.png = _opaque_png(buffer.getvalue())
    except Exception:  # noqa: BLE001 — a chart must never break the export
        logger.exception("report_chart_render_failed viz_type=%s", viz_type)
        return None
    return info


def _opaque_png(png: bytes) -> bytes:
    """Charts sit on white: drop the alpha channel so documents embed one
    image (no separate transparency mask) and stay smaller."""
    from PIL import Image as PILImage

    with PILImage.open(io.BytesIO(png)) as image:
        if image.mode == "RGB":
            return png
        out = io.BytesIO()
        image.convert("RGB").save(out, format="PNG", optimize=True)
        return out.getvalue()


def chart_png(result: dict[str, Any], viz_type: str | None, *, dpi: int = _PDF_DPI, height: float = 3.2) -> bytes | None:
    """PNG bytes only (kept for callers that need no chart metadata)."""
    chart = render_chart(result, viz_type, dpi=dpi, height=height)
    return chart.png if chart else None


def _compact(value: float, _pos) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if abs(value) >= 10_000:
        return f"{value / 1_000:.1f}K"
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}"


def table_rows(result: dict[str, Any], max_rows: int) -> tuple[list[list[str]], bool]:
    """Presentation rows for document tables: header + exactly formatted
    values. Returns (rows, truncated) — truncation is ALWAYS communicated
    (spec §10). Malformed rows are skipped."""
    columns = result_columns(result)
    header = [name for name, _ in columns]
    rows, _ = result_rows(result)
    out = [header]
    for row in rows[:max_rows]:
        out.append([format_value(row.get(name), kind) for name, kind in columns])
    return out, len(rows) > max_rows


def _format_cell(value: Any) -> str:
    """Kept for callers without column types: numbers exact, rest as stored."""
    return format_value(value)
