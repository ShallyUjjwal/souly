"""Deterministic server-side PDF rendering for reports (Phase 22, spec §4-§8).

Consumes the rendered ReportDetail — the SAME one-request payload the UI
renders — so an export represents exactly the report state the user is
viewing (spec §11). Every analytical value comes from the referenced
analysis's verified result; nothing is recomputed here and no SQL is ever
executed (spec §48). AI text is emitted verbatim: no rewriting can turn a
"possible driver" into a confirmed cause (spec §49).

Safety: every piece of user or data text is XML-escaped before it reaches a
ReportLab Paragraph, so it is printed literally — never interpreted as
markup (no injected <img> can make the renderer read a local file, no <font>
can restyle the document, no unbalanced tag can break the export).

Layout: A4, restrained print-first styling, Cover → Executive Summary →
sections. Intelligent page breaks (spec §6): a heading always lands on the
same page as the start of its content (charts and KPI grids move whole;
tables and long text start on the heading's page and continue with repeated
table headers); wide tables are split into readable column groups; every
limit (rows, chart points, unplottable values) is stated in the document.
Text uses DejaVu Sans (shipped with matplotlib) so Latin, Greek, Cyrillic,
currency and arrow characters render; scripts it does not cover (e.g. CJK,
emoji) show as missing-glyph boxes rather than breaking the export.
"""

from __future__ import annotations

import io
import logging
import re
import struct
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak,
    Flowable,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.reports.rendering import charts as chart_engine
from app.reports.rendering.values import kpi_metrics, kpi_value, row_limit_note

logger = logging.getLogger(__name__)

_ACCENT = colors.HexColor("#4f6df5")
_TEXT = colors.HexColor("#1e293b")
_MUTED = colors.HexColor("#64748b")
_SUBTLE = colors.HexColor("#94a3b8")
_SURFACE = colors.HexColor("#f1f5f9")
_BORDER = colors.HexColor("#e2e8f0")
_SUCCESS = colors.HexColor("#16a34a")

_ANALYSIS_BACKED = ("kpi", "chart", "table", "insight", "possible_driver", "analysis")

_MARGIN_X = 18 * mm
_MARGIN_TOP = 16 * mm
_MARGIN_BOTTOM = 18 * mm
FRAME_WIDTH = A4[0] - 2 * _MARGIN_X
FRAME_HEIGHT = A4[1] - _MARGIN_TOP - _MARGIN_BOTTOM

TABLE_MAX_ROWS = 100  # table blocks
CHART_FALLBACK_MAX_ROWS = 15  # charts that cannot be drawn print as a short table
_CELL_MAX_CHARS = 500
_MIN_COLUMN = 62.0  # ~22 mm: the narrowest readable table column
_MAX_COLUMN = 220.0
_KPI_PER_ROW = 3
_CHART_MAX_WIDTH = 170 * mm
_CHART_MAX_HEIGHT = 110 * mm


# ------------------------------------------------------------------ fonts


def _register_fonts() -> tuple[str, str]:
    """DejaVu Sans (bundled with matplotlib, so present wherever charts
    render) for broad Unicode coverage; Helvetica if it cannot be loaded."""
    try:
        import matplotlib

        base = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        faces = {
            "SoulySans": "DejaVuSans.ttf",
            "SoulySans-Bold": "DejaVuSans-Bold.ttf",
            "SoulySans-Oblique": "DejaVuSans-Oblique.ttf",
            "SoulySans-BoldOblique": "DejaVuSans-BoldOblique.ttf",
        }
        for name, filename in faces.items():
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(base / filename)))
        pdfmetrics.registerFontFamily(
            "SoulySans",
            normal="SoulySans",
            bold="SoulySans-Bold",
            italic="SoulySans-Oblique",
            boldItalic="SoulySans-BoldOblique",
        )
        return "SoulySans", "SoulySans-Bold"
    except Exception:  # noqa: BLE001 — never block exports on a font problem
        logger.exception("pdf_font_registration_failed falling_back=Helvetica")
        return "Helvetica", "Helvetica-Bold"


_FONT, _FONT_BOLD = _register_fonts()


# --------------------------------------------------------------- escaping

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _esc(value: Any) -> str:
    """User/data text → Paragraph-safe markup that prints literally."""
    if value is None:
        return ""
    text = _CONTROL.sub("", str(value)).replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    return _xml_escape(text).replace("\n", "<br/>")


def _plain(value: Any) -> str:
    return "" if value is None else str(value).strip()


# ------------------------------------------------------------------ styles


def _styles() -> dict[str, ParagraphStyle]:
    return {
        "section": ParagraphStyle("s", fontName=_FONT_BOLD, fontSize=13, leading=17, textColor=_TEXT, spaceBefore=12, spaceAfter=2),
        "section_desc": ParagraphStyle("sd", fontName=_FONT, fontSize=9.5, leading=14, textColor=_MUTED, spaceAfter=4),
        "block_title": ParagraphStyle("bt", fontName=_FONT_BOLD, fontSize=11, leading=15, textColor=_TEXT, spaceBefore=8),
        "body": ParagraphStyle("b", fontName=_FONT, fontSize=10, leading=15, textColor=_TEXT, spaceAfter=6),
        "label": ParagraphStyle("lb", fontName=_FONT_BOLD, fontSize=8, leading=11, textColor=_MUTED, spaceBefore=6),
        "muted": ParagraphStyle("m", fontName=_FONT, fontSize=9.5, leading=14, textColor=_MUTED, spaceAfter=6),
        "note": ParagraphStyle("n", fontName=_FONT, fontSize=8, leading=11, textColor=_MUTED, spaceBefore=2, spaceAfter=6),
        "caption": ParagraphStyle("c", fontName=_FONT, fontSize=8, leading=11, textColor=_MUTED, spaceBefore=4, spaceAfter=2),
        "verified": ParagraphStyle("v", fontName=_FONT, fontSize=8, leading=11, textColor=_SUCCESS, spaceAfter=3),
        "th": ParagraphStyle("th", fontName=_FONT_BOLD, fontSize=8.5, leading=11, textColor=_TEXT),
        "td": ParagraphStyle("td", fontName=_FONT, fontSize=8.5, leading=11, textColor=_TEXT),
        "kpi": ParagraphStyle("kpi", fontName=_FONT, fontSize=8, leading=11, textColor=_TEXT, autoLeading="max"),
        "kpi_label": ParagraphStyle("kl", fontName=_FONT, fontSize=8, leading=11, textColor=_MUTED, spaceAfter=3),
        "kpi_value": ParagraphStyle("kv", fontName=_FONT_BOLD, fontSize=18, leading=23, textColor=_TEXT, spaceAfter=3),
        "kpi_unavailable": ParagraphStyle("ku", fontName=_FONT_BOLD, fontSize=12, leading=16, textColor=_TEXT, spaceAfter=3),
        "kpi_caption": ParagraphStyle("kc", fontName=_FONT, fontSize=8, leading=11, textColor=_MUTED),
        "foot": ParagraphStyle("foot", fontName=_FONT, fontSize=8, leading=11, textColor=_SUBTLE, alignment=TA_LEFT),
    }


# ----------------------------------------------------------- table layout


@dataclass
class ColumnGroup:
    """One printable slice of a table: column indexes and their widths."""

    columns: list[int]
    widths: list[float]


def _natural_width(header: str, cells: list[str]) -> float:
    widest = stringWidth(header, _FONT_BOLD, 8.5)
    for cell in cells[:60]:
        widest = max(widest, stringWidth(cell[:120], _FONT, 8.5))
    return min(max(widest + 13, _MIN_COLUMN), _MAX_COLUMN)


def _fill(widths: list[float], available: float) -> list[float]:
    total = sum(widths)
    return [w * available / total for w in widths] if total else widths


def plan_table_columns(header: list[str], rows: list[list[str]], available_width: float = FRAME_WIDTH) -> list[ColumnGroup]:
    """Splits a table into column groups that fit the page width with every
    column readable. Later groups repeat the first column so each row stays
    identifiable. A table that fits is a single group."""
    count = len(header)
    if count == 0:
        return []
    natural = [_natural_width(header[i], [r[i] for r in rows if i < len(r)]) for i in range(count)]
    if sum(natural) <= available_width or count == 1:
        return [ColumnGroup(list(range(count)), _fill(natural, available_width))]
    groups: list[ColumnGroup] = []
    index = 0
    while index < count:
        repeat = bool(groups)
        columns = [0] if repeat else []
        used = natural[0] if repeat else 0.0
        while index < count:
            has_own_column = len(columns) > (1 if repeat else 0)
            if has_own_column and used + natural[index] > available_width:
                break
            columns.append(index)
            used += natural[index]
            index += 1
        groups.append(ColumnGroup(columns, _fill([natural[c] for c in columns], available_width)))
    return groups


# ------------------------------------------------------- page numbering


def _fit(text: str, font: str, size: float, width: float) -> str:
    if stringWidth(text, font, size) <= width:
        return text
    words = text.split()
    while words and stringWidth(" ".join(words) + "…", font, size) > width:
        words.pop()
    if words:
        return " ".join(words) + "…"
    cut = text
    while cut and stringWidth(cut + "…", font, size) > width:
        cut = cut[:-1]
    return cut + "…"


def _canvas_class(title: str):
    """A canvas that knows the total page count when it draws footers, so
    every page reads "Page N of M"."""

    class _NumberedCanvas(Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._page_states: list[dict] = []

        def showPage(self):  # noqa: N802 — ReportLab API
            self._page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._page_states)
            for state in self._page_states:
                self.__dict__.update(state)
                self._footer(total)
                Canvas.showPage(self)
            Canvas.save(self)

        def _footer(self, total: int) -> None:
            self.saveState()
            label = f"Page {self._pageNumber} of {total}"
            self.setFont(_FONT, 7.5)
            self.setFillColor(_SUBTLE)
            label_width = stringWidth(label, _FONT, 7.5)
            name = _fit(" ".join(title.split()), _FONT, 7.5, FRAME_WIDTH - label_width - 12 * mm)
            self.drawString(_MARGIN_X, 10 * mm, name)
            self.drawRightString(A4[0] - _MARGIN_X, 10 * mm, label)
            self.setStrokeColor(_BORDER)
            self.setLineWidth(0.5)
            self.line(_MARGIN_X, 13 * mm, A4[0] - _MARGIN_X, 13 * mm)
            self.restoreState()

    return _NumberedCanvas


# A unit of layout: `lead` must stay together on one page together with at
# least `follow` points of `rest` (the splittable remainder).
_Unit = tuple[list[Flowable], list[Flowable], float]


def _height(flowables: list[Flowable]) -> float:
    total = 0.0
    for f in flowables:
        _, h = f.wrap(FRAME_WIDTH, FRAME_HEIGHT)
        total += h + f.getSpaceBefore() + f.getSpaceAfter()
    return total


class ReportPdfRenderer:
    """Builds the PDF bytes for one rendered report payload."""

    def __init__(self) -> None:
        self._s = _styles()

    def render(self, payload: dict[str, Any]) -> bytes:
        buffer = io.BytesIO()
        title = _plain(payload.get("name")) or "Untitled Report"
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=_MARGIN_X,
            rightMargin=_MARGIN_X,
            topMargin=_MARGIN_TOP,
            bottomMargin=_MARGIN_BOTTOM,
            title=title,
            author="Souly AI",
        )
        story: list = []
        story.extend(self._cover(payload))
        story.append(PageBreak())

        summary = self._executive_summary(payload)
        if summary:
            self._emit(story, summary)

        for section, section_blocks in self._grouped(payload):
            prefix = self._section_heading(section) if section is not None else []
            units = self._section_units(section_blocks)
            if prefix:
                if units:
                    lead, rest, follow = units[0]
                    units[0] = (prefix + lead, rest, follow)
                else:
                    units = [(prefix, [], 0.0)]
            for unit in units:
                self._emit(story, unit)

        story.append(Spacer(1, 14))
        story.append(self._conclusion_footer(payload))

        doc.build(story, canvasmaker=_canvas_class(title))
        return buffer.getvalue()

    @staticmethod
    def _emit(story: list, unit: _Unit) -> None:
        lead, rest, follow = unit
        if not rest:
            story.append(KeepTogether(lead))
            return
        if lead:
            need = _height(lead) + follow
            story.append(CondPageBreak(min(need, FRAME_HEIGHT * 0.6)))
        story.extend(lead)
        story.extend(rest)

    # ---------------------------------------------------------------- cover

    def _cover(self, payload: dict[str, Any]) -> list:
        title = Paragraph(
            _esc(_plain(payload.get("name")) or "Untitled Report"),
            ParagraphStyle("cover-title", fontName=_FONT_BOLD, fontSize=24, leading=30, textColor=_TEXT, alignment=TA_CENTER),
        )
        rows = [[title]]
        if _plain(payload.get("description")):
            rows.append(
                [
                    Paragraph(
                        _esc(payload["description"]),
                        ParagraphStyle("cover-desc", fontName=_FONT, fontSize=12, leading=17, textColor=_MUTED, alignment=TA_CENTER),
                    )
                ]
            )
        rows.append(
            [
                Paragraph(
                    "Prepared with Souly AI",
                    ParagraphStyle("cover-brand", fontName=_FONT_BOLD, fontSize=10, leading=14, textColor=_ACCENT, alignment=TA_CENTER),
                )
            ]
        )
        rows.append(
            [
                Paragraph(
                    f"Source: {_esc(_plain(payload.get('source_label')) or 'Unknown')}",
                    ParagraphStyle("cover-src", fontName=_FONT, fontSize=10, leading=14, textColor=_SUBTLE, alignment=TA_CENTER),
                )
            ]
        )
        table = Table(rows, colWidths=[FRAME_WIDTH])
        table.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 1.1, _ACCENT),
                    ("TOPPADDING", (0, 0), (-1, 0), 40),
                    ("BOTTOMPADDING", (0, -1), (-1, -1), 40),
                    ("TOPPADDING", (0, 1), (-1, -1), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, -2), 10),
                    ("LEFTPADDING", (0, 0), (-1, -1), 24),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 24),
                ]
            )
        )
        generated = datetime.now(timezone.utc).strftime("%d %b %Y")
        return [
            Spacer(1, 90),
            table,
            Spacer(1, 12),
            Paragraph(
                f"Generated {generated} · every analytical value comes from verified analyses",
                ParagraphStyle("cover-meta", fontName=_FONT, fontSize=9, leading=12, textColor=_SUBTLE, alignment=TA_CENTER),
            ),
        ]

    # ---------------------------------------------------- executive summary

    def _executive_summary(self, payload: dict[str, Any]) -> _Unit | None:
        """The persisted summary (first non-blank one in report order, so a
        legacy duplicate never prints twice); otherwise the report's
        deterministic verified-evidence summary; otherwise nothing."""
        body = ""
        for block in payload.get("blocks") or []:
            if _is_executive_summary(block):
                body = _plain((block.get("content") or {}).get("body"))
                if body:
                    break
        if not body:
            body = _plain(payload.get("executive_summary"))
        if not body:
            return None
        heading = Paragraph("EXECUTIVE SUMMARY", self._s["section"])
        paragraph = Paragraph(_esc(body), self._s["body"])
        return ([heading], [paragraph, Spacer(1, 4)], min(_height([paragraph]), 45.0))

    # -------------------------------------------------------------- blocks

    @staticmethod
    def _grouped(payload: dict[str, Any]) -> list[tuple[dict[str, Any] | None, list[dict[str, Any]]]]:
        # Summary blocks are emitted once above the analytical content; if
        # they also went through normal block rendering they would appear a
        # second time in the unsectioned group.
        blocks = [b for b in payload.get("blocks") or [] if isinstance(b, dict) and not _is_executive_summary(b)]
        sections = [s for s in payload.get("sections") or [] if isinstance(s, dict)]
        if all(isinstance(s.get("position"), int) for s in sections):
            sections = sorted(sections, key=lambda s: s["position"])
        known = {s.get("id") for s in sections}
        groups: list[tuple[dict[str, Any] | None, list[dict[str, Any]]]] = [
            (None, [b for b in blocks if b.get("section_id") is None or b.get("section_id") not in known])
        ]
        for section in sections:
            groups.append((section, [b for b in blocks if b.get("section_id") == section.get("id")]))
        return groups

    def _section_heading(self, section: dict[str, Any]) -> list[Flowable]:
        out: list[Flowable] = [Paragraph(_esc(_plain(section.get("title")) or "Untitled section"), self._s["section"])]
        if _plain(section.get("description")):
            out.append(Paragraph(_esc(section["description"]), self._s["section_desc"]))
        return out

    def _section_units(self, blocks: list[dict[str, Any]]) -> list[_Unit]:
        units: list[_Unit] = []
        pending: list[Flowable] = []  # title blocks stay with what follows
        kpis: list[dict[str, Any]] = []

        def add(unit: _Unit) -> None:
            nonlocal pending
            lead, rest, follow = unit
            units.append((pending + lead, rest, follow))
            pending = []

        def flush_kpis() -> None:
            nonlocal kpis
            if kpis:
                add(self._kpi_grid(kpis))
                kpis = []

        for block in blocks:
            btype = block.get("block_type")
            if btype == "kpi":
                kpis.append(block)
                continue
            flush_kpis()
            if btype == "divider":
                add(([Spacer(1, 6), _rule(), Spacer(1, 6)], [], 0.0))
            elif btype == "title":
                text = _plain((block.get("content") or {}).get("text"))
                if text:
                    pending.append(Paragraph(_esc(text), self._s["block_title"]))
            elif btype == "text":
                unit = self._text_unit(block)
                if unit:
                    add(unit)
            else:
                for unit in self._analysis_units(block):
                    add(unit)
        flush_kpis()
        if pending:
            units.append((pending, [], 0.0))
        return units

    def _text_unit(self, block: dict[str, Any]) -> _Unit | None:
        content = block.get("content") or {}
        body = _plain(content.get("body"))
        if not body:
            return None
        paragraph = Paragraph(_esc(body), self._s["body"])
        lead: list[Flowable] = []
        if content.get("variant") == "conclusion":
            lead = [Paragraph("CONCLUSION", self._s["label"])]
        return (lead, [paragraph], min(_height([paragraph]), 45.0))

    # ------------------------------------------------- analytical elements

    def _analysis_units(self, block: dict[str, Any]) -> list[_Unit]:
        analysis = block.get("analysis") if isinstance(block.get("analysis"), dict) else {}
        title = _plain(block.get("title")) or _plain(analysis.get("question")) or "Analysis"
        if block.get("block_type") in _ANALYSIS_BACKED and (
            block.get("analysis_id") is None or not block.get("analysis_available")
        ):
            return [([self._unavailable(title)], [], 0.0)]

        result = analysis.get("result") if isinstance(analysis.get("result"), dict) else None
        primary = (analysis.get("visualization") or {}).get("primary") if isinstance(analysis.get("visualization"), dict) else None
        viz_type = primary.get("type") if isinstance(primary, dict) else None
        heading: list[Flowable] = [
            Paragraph(_esc(title), self._s["block_title"]),
            Paragraph("VERIFIED ANALYSIS — passed Souly's validation and execution pipeline", self._s["verified"]),
        ]

        btype = block.get("block_type")
        if btype in ("insight", "possible_driver"):
            items = self._insight_list(analysis, btype)
            return [(heading, items, min(_height(items[:1]), 45.0))]
        if not result or not result.get("rows"):
            return [(heading + [Paragraph("This analysis produced no result rows.", self._s["muted"])], [], 0.0)]
        if btype == "table":
            return self._table_units(heading, result, TABLE_MAX_ROWS)

        chart = chart_engine.render_chart(result, viz_type)
        if chart is None:
            fallback = [Paragraph("Shown as a table: this result cannot be drawn as a chart.", self._s["note"])]
            return self._table_units(heading + fallback, result, CHART_FALLBACK_MAX_ROWS)
        image = _chart_image(chart.png)
        notes = [Paragraph(_esc(note), self._s["note"]) for note in chart.notes]
        # Heading, chart and its notes move as one: a chart is never split
        # from its title.
        return [(heading + [image] + notes + [Spacer(1, 6)], [], 0.0)]

    def _table_units(self, heading: list[Flowable], result: dict[str, Any], max_rows: int) -> list[_Unit]:
        rows, _ = chart_engine.table_rows(result, max_rows)
        header, body = rows[0], rows[1:]
        if not header or not body:
            return [(heading + [Paragraph("No rows to display.", self._s["muted"])], [], 0.0)]
        body = [[_cell_text(cell) for cell in row] for row in body]
        groups = plan_table_columns(header, body)
        units: list[_Unit] = []
        for number, group in enumerate(groups):
            lead = list(heading) if number == 0 else []
            if len(groups) > 1:
                own = [c for c in group.columns if not (number > 0 and c == 0)]
                caption = f"Columns {own[0] + 1} to {own[-1] + 1} of {len(header)}"
                if number > 0:
                    caption += f" ({header[0]} repeated for reference)"
                lead.append(Paragraph(_esc(caption), self._s["caption"]))
            data = [[Paragraph(_esc(header[c]), self._s["th"]) for c in group.columns]]
            data += [[Paragraph(_esc(row[c]), self._s["td"]) for c in group.columns] for row in body]
            table = Table(data, colWidths=group.widths, repeatRows=1)
            table.setStyle(_table_style())
            table.wrap(FRAME_WIDTH, FRAME_HEIGHT)
            follow = float(sum(table._rowHeights[:4]))
            units.append((lead, [table], follow))
        note = row_limit_note(len(body), result)
        if note:
            lead, rest, follow = units[-1]
            units[-1] = (lead, rest + [Paragraph(_esc(note), self._s["note"])], follow)
        lead, rest, follow = units[-1]
        units[-1] = (lead, rest + [Spacer(1, 6)], follow)
        return units

    def _unavailable(self, title: str) -> Table:
        inner = Paragraph(
            "Analysis unavailable — the referenced analysis no longer exists. Nothing is shown in its place.",
            self._s["muted"],
        )
        table = Table([[Paragraph(_esc(title), self._s["block_title"])], [inner]], colWidths=[FRAME_WIDTH])
        table.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.8, _BORDER),
                    ("BACKGROUND", (0, 0), (-1, -1), _SURFACE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (-1, 0), 8),
                    ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
                ]
            )
        )
        return table

    def _kpi_grid(self, blocks: list[dict[str, Any]]) -> _Unit:
        cards = [self._kpi_cell(b) for b in blocks]
        width = FRAME_WIDTH / _KPI_PER_ROW
        rows = [cards[i : i + _KPI_PER_ROW] for i in range(0, len(cards), _KPI_PER_ROW)]
        rows[-1] = rows[-1] + [""] * (_KPI_PER_ROW - len(rows[-1]))
        commands: list = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ]
        for index in range(len(cards)):
            cell = (index % _KPI_PER_ROW, index // _KPI_PER_ROW)
            commands.append(("BOX", cell, cell, 0.8, _BORDER))
        grid = Table(rows, colWidths=[width] * _KPI_PER_ROW, style=TableStyle(commands))
        grid.wrap(FRAME_WIDTH, FRAME_HEIGHT)
        if sum(grid._rowHeights) <= 220:
            return ([grid, Spacer(1, 8)], [], 0.0)
        return ([], [grid, Spacer(1, 8)], float(grid._rowHeights[0]))

    def _kpi_card(self, block: dict[str, Any]) -> Paragraph:
        """The KPI as one paragraph (label, value, notes)."""
        return Paragraph("<br/>".join(markup for _, markup in self._kpi_lines(block)), self._s["kpi"])

    def _kpi_cell(self, block: dict[str, Any]) -> list[Flowable]:
        """The KPI for a grid cell: one paragraph per line, each with its own
        leading so the large value never touches its label."""
        return [Paragraph(markup, self._s[style]) for style, markup in self._kpi_lines(block)]

    def _kpi_lines(self, block: dict[str, Any]) -> list[tuple[str, str]]:
        analysis = block.get("analysis") if isinstance(block.get("analysis"), dict) else {}
        caption = _plain(block.get("title")) or _plain(analysis.get("question"))
        severed = (
            not analysis
            or block.get("analysis_available") is False
            or ("analysis_id" in block and block.get("analysis_id") is None)
        )
        if severed:
            return [
                ("kpi_label", "KPI · UNAVAILABLE"),
                ("kpi_unavailable", "Analysis unavailable"),
                ("kpi_caption", _esc(caption) or "The referenced analysis no longer exists."),
            ]
        result = analysis.get("result")
        configuration = block.get("configuration") if isinstance(block.get("configuration"), dict) else {}
        # A KPI is one unambiguous verified value: the metric the author
        # chose, or the only numeric measure of a one-row result. Grouped or
        # several-measure results without a choice show "—" (no guessing).
        chosen = kpi_value(result, configuration.get("metric"))
        content = block.get("content") if isinstance(block.get("content"), dict) else {}
        custom_label = content.get("kpi_label") if isinstance(content.get("kpi_label"), str) else None
        if chosen is None:
            label, value = custom_label or "Value", "—"
            hint = "Several verified values; no metric was chosen." if len(kpi_metrics(result)) >= 2 else ""
        else:
            label, value = custom_label or chosen[0], chosen[1]
            hint = ""
        lines = [("kpi_label", f"{_esc(label.upper())} · VERIFIED"), ("kpi_value", _esc(value))]
        if hint:
            lines.append(("kpi_caption", hint))
        if caption:
            lines.append(("kpi_caption", _esc(caption)))
        return lines

    def _insight_list(self, analysis: dict[str, Any], btype: str) -> list[Flowable]:
        insights = analysis.get("insights") if isinstance(analysis.get("insights"), dict) else {}
        key = insights.get("possible_drivers") if btype == "possible_driver" else insights.get("key_insights")
        items = [i for i in (key or []) if isinstance(i, dict) and _plain(i.get("statement"))]
        if not items:
            note = (
                "No possible drivers were generated for this analysis."
                if btype == "possible_driver"
                else "No insights were generated for this analysis."
            )
            return [Paragraph(note, self._s["muted"])]
        out: list[Flowable] = []
        for item in items[:6]:
            statement = _esc(item.get("statement"))
            if btype == "possible_driver":
                out.append(
                    Paragraph(
                        f"• {statement} <font size=8 color=#94a3b8>(possible driver — not a confirmed cause)</font>",
                        self._s["body"],
                    )
                )
            else:
                out.append(Paragraph(f"• {statement}", self._s["body"]))
        if len(items) > 6:
            out.append(Paragraph(f"Showing 6 of {len(items)} items; the rest are available in Souly.", self._s["note"]))
        return out

    def _conclusion_footer(self, payload: dict[str, Any]) -> Paragraph:
        return Paragraph(
            "Generated with Souly AI · \"Verified\" means the analysis passed Souly's SQL validation and "
            "execution pipeline. Possible drivers are associations, not confirmed causes.",
            self._s["foot"],
        )


def _cell_text(value: str) -> str:
    if len(value) <= _CELL_MAX_CHARS:
        return value
    return f"{value[:_CELL_MAX_CHARS]}… [{len(value) - _CELL_MAX_CHARS:,} more characters in Souly]"


def _chart_image(png: bytes) -> Image:
    """The chart at its true aspect ratio, as wide as fits."""
    try:
        width_px, height_px = struct.unpack(">II", png[16:24])
        ratio = height_px / width_px if width_px else 0.45
    except struct.error:
        ratio = 0.45
    width = min(FRAME_WIDTH, _CHART_MAX_WIDTH)
    height = width * ratio
    if height > _CHART_MAX_HEIGHT:
        height = _CHART_MAX_HEIGHT
        width = height / ratio
    image = Image(io.BytesIO(png), width=width, height=height)
    image.hAlign = "LEFT"
    return image


def _table_style() -> TableStyle:
    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), _SURFACE),
            ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
    )


def _is_executive_summary(block: Any) -> bool:
    return (
        isinstance(block, dict)
        and block.get("block_type") == "text"
        and isinstance(block.get("content"), dict)
        and block["content"].get("variant") == "executive_summary"
    )


def _rule() -> Table:
    table = Table([[""]], colWidths=[FRAME_WIDTH], rowHeights=[1])
    table.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.7, _BORDER)]))
    return table
