"""Server-side chart rendering for report exports (Phase 22, spec §7).

This is NOT a second visualization system: it consumes the SAME inputs the UI
charts consume — the verified result (columns/rows) and the visualization
recommendation produced by the existing VisualizationRecommender — and draws
them with matplotlib for document embedding. Types map 1:1 to the existing
VisualizationType vocabulary; anything unsupported falls back to a bar chart
or a table image. Values are only ever PRESENTED (parsing exact strings into
pixels), never recomputed or re-aggregated.
"""

from __future__ import annotations

import io
import logging
from typing import Any

import matplotlib

matplotlib.use("Agg")  # headless: documents render without a display

import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402

logger = logging.getLogger(__name__)

# A restrained, print-friendly palette (hex without '#').
_PALETTE = ["4f6df5", "7c9cf5", "a7b7f7", "94a3b8", "64748b", "334155", "cbd5e1"]
_ACCENT = "#4f6df5"
_TEXT = "#1e293b"
_GRID = "#e2e8f0"

_PLOT_TYPES = {"bar", "horizontal_bar", "line", "area", "pie", "donut", "scatter", "histogram"}
_PPTX_DPI = 144
_PDF_DPI = 200


def _numeric_columns(result: dict[str, Any]) -> list[str]:
    numeric_types = {"numeric", "integer", "float", "decimal", "int", "double"}
    return [c["name"] for c in result.get("columns", []) if c.get("type") in numeric_types]


def _other_columns(result: dict[str, Any]) -> list[str]:
    numeric_types = {"numeric", "integer", "float", "decimal", "int", "double"}
    date_types = {"date", "datetime", "timestamp"}
    return [
        c["name"]
        for c in result.get("columns", [])
        if c.get("type") not in numeric_types and c.get("type") not in date_types
    ]


def _date_columns(result: dict[str, Any]) -> list[str]:
    date_types = {"date", "datetime", "timestamp"}
    return [c["name"] for c in result.get("columns", []) if c.get("type") in date_types]


def to_float(value: Any) -> float | None:
    """Presentation-only conversion of exact values to pixels."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def derived_chart_type(result: dict[str, Any]) -> str:
    """The shape-based fallback, mirroring the frontend's rule."""
    numeric = _numeric_columns(result)
    dates = _date_columns(result)
    others = _other_columns(result)
    rows = result.get("rows", [])
    if len(rows) == 1 and len(numeric) == 1:
        return "kpi"
    if dates and numeric:
        return "line"
    if len(numeric) == 1 and len(others) == 1 and len(rows) > 1:
        return "bar"
    if len(numeric) == 2:
        return "scatter"
    return "table"


def chart_png(result: dict[str, Any], viz_type: str | None, *, dpi: int = _PDF_DPI, height: float = 3.2) -> bytes | None:
    """Renders the recommended (or shape-derived) chart to PNG bytes. Returns
    None when the shape is better shown as a table/KPI (caller renders those
    natively in the document)."""
    rows = result.get("rows", [])
    if not rows:
        return None
    chart_type = viz_type if viz_type in _PLOT_TYPES else derived_chart_type(result)
    if chart_type not in _PLOT_TYPES:
        return None

    numeric_cols = _numeric_columns(result)
    category_cols = _other_columns(result)
    date_cols = _date_columns(result)
    if not numeric_cols:
        return None

    # Bound the drawing: chart of a huge table is downsampled (spec §10:
    # communicate truncation instead of silently hiding it).
    max_points = 30
    truncated = len(rows) > max_points
    plot_rows = rows[:max_points]

    value_col = numeric_cols[0]
    label_col = date_cols[0] if (chart_type in ("line", "area") and date_cols) else (
        category_cols[0] if category_cols else (date_cols[0] if date_cols else None)
    )

    values = [to_float(r.get(value_col)) for r in plot_rows]
    pairs = [(i, v) for i, v in enumerate(values) if v is not None]
    if not pairs:
        return None
    indexes = [p[0] for p in pairs]
    clean_values = [p[1] for p in pairs]
    labels = (
        [str(plot_rows[i].get(label_col, i + 1)) for i in indexes]
        if label_col
        else [str(i + 1) for i in indexes]
    )

    fig, ax = plt.subplots(figsize=(7.2, height), dpi=dpi)
    try:
        if chart_type == "pie" or chart_type == "donut":
            colors = [f"#{_PALETTE[i % len(_PALETTE)]}" for i in range(len(clean_values))]
            wedges, _ = ax.pie(
                clean_values,
                colors=colors,
                startangle=90,
                wedgeprops={"width": 0.42} if chart_type == "donut" else None,
            )
            ax.legend(
                wedges,
                labels,
                loc="center left",
                bbox_to_anchor=(0.98, 0.5),
                fontsize=8,
                frameon=False,
            )
        elif chart_type == "horizontal_bar":
            y = range(len(clean_values))
            ax.barh(y, clean_values, color=_ACCENT, height=0.62)
            ax.set_yticks(list(y))
            ax.set_yticklabels(labels, fontsize=8)
            ax.invert_yaxis()
        elif chart_type in ("line", "area"):
            x = range(len(clean_values))
            ax.plot(x, clean_values, color=_ACCENT, linewidth=2, marker="o", markersize=3)
            if chart_type == "area":
                ax.fill_between(x, clean_values, color=_ACCENT, alpha=0.15)
            step = max(1, len(labels) // 12)
            ax.set_xticks(list(x)[::step])
            ax.set_xticklabels(labels[::step], fontsize=8, rotation=0)
        elif chart_type == "scatter":
            x_col = label_col if label_col and label_col in numeric_cols else numeric_cols[1] if len(numeric_cols) > 1 else None
            if x_col is None:
                return None
            xs = [to_float(r.get(x_col)) for r in plot_rows]
            pts = [(x, v) for x, v in zip(xs, values) if x is not None and v is not None]
            ax.scatter([p[0] for p in pts], [p[1] for p in pts], color=_ACCENT, s=28)
        else:  # bar (default)
            x = range(len(clean_values))
            ax.bar(x, clean_values, color=_ACCENT, width=0.62)
            step = max(1, len(labels) // 14)
            ax.set_xticks(list(x)[::step])
            ax.set_xticklabels(labels[::step], fontsize=8)

        if chart_type not in ("pie", "donut", "horizontal_bar"):
            ax.yaxis.set_major_formatter(mticker.FuncFormatter(_compact))
            ax.tick_params(colors=_TEXT, labelsize=8)
            ax.spines[["top", "right"]].set_visible(False)
            ax.spines[["left", "bottom"]].set_color(_GRID)
            ax.grid(axis="y", color=_GRID, linewidth=0.6)
            ax.set_axisbelow(True)
            if len(clean_values) <= 12 and chart_type == "bar":
                for i, v in zip(range(len(clean_values)), clean_values):
                    ax.annotate(_compact(v, None), (i, v), ha="center", va="bottom", fontsize=7, color=_TEXT)
        fig.tight_layout()
        buffer = io.BytesIO()
        fig.savefig(buffer, format="png", dpi=dpi, bbox_inches="tight", facecolor="white")
        return buffer.getvalue()
    finally:
        plt.close(fig)


def _compact(value: float, _pos) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if abs(value) >= 10_000:
        return f"{value / 1_000:.1f}K"
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}"


def table_rows(result: dict[str, Any], max_rows: int) -> tuple[list[list[str]], bool]:
    """Presentation rows for document tables: header + formatted values.
    Returns (rows, truncated) — truncation is ALWAYS communicated (spec §10)."""
    header = [c["name"] for c in result.get("columns", [])]
    rows = result.get("rows", [])
    out = [header]
    for row in rows[:max_rows]:
        out.append([_format_cell(row.get(h)) for h in header])
    return out, len(rows) > max_rows


def _format_cell(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return _compact(value, None)
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)
