"""Deterministic server-side PDF rendering for reports (Phase 22, spec §4-§8).

Consumes the rendered ReportDetail — the SAME one-request payload the UI
renders — so an export represents exactly the report state the user is
viewing (spec §11). Every analytical value comes from the referenced
analysis's verified result; nothing is recomputed here and no SQL is ever
executed (spec §48). AI text is emitted verbatim: no rewriting can turn a
"possible driver" into a confirmed cause (spec §49).

Layout: A4, restrained print-first styling, Cover → Executive Summary →
sections. Intelligent page breaks (spec §6): KeepTogether around headings +
first content, KPI cards grouped, charts unsplittable, long tables continue
across pages with repeated headers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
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

_ACCENT = colors.HexColor("#4f6df5")
_TEXT = colors.HexColor("#1e293b")
_MUTED = colors.HexColor("#64748b")
_SUBTLE = colors.HexColor("#94a3b8")
_SURFACE = colors.HexColor("#f1f5f9")
_BORDER = colors.HexColor("#e2e8f0")
_SUCCESS = colors.HexColor("#16a34a")

_ANALYSIS_BACKED = ("kpi", "chart", "table", "insight", "possible_driver", "analysis")


class ReportPdfRenderer:
    """Builds the PDF bytes for one rendered report payload."""

    def render(self, payload: dict[str, Any]) -> bytes:
        buffer = __import__("io").BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=16 * mm,
            bottomMargin=18 * mm,
            title=str(payload.get("name") or "Report"),
            author="Souly AI",
        )
        story: list = []
        story.extend(self._cover(payload))
        story.append(PageBreak())

        summary_block = self._executive_summary(payload)
        if summary_block:
            story.extend(summary_block)

        blocks: list[dict[str, Any]] = payload.get("blocks", [])
        sections: list[dict[str, Any]] = payload.get("sections", [])
        grouped = self._grouped(blocks, sections)

        for section, section_blocks in grouped:
            if section is not None:
                story.append(
                    KeepTogether(
                        [
                            Spacer(1, 6),
                            Paragraph(section.get("title", ""), self._style("section")),
                            (Paragraph(section.get("description"), self._style("muted")) if section.get("description") else Spacer(1, 2)),
                            Spacer(1, 4),
                        ]
                    )
                )
                story.append(Spacer(1, 2))
            flow = self._section_flow(section_blocks)
            if flow:
                story.extend(flow)

        footer = self._conclusion_footer(payload)
        if footer:
            story.append(Spacer(1, 14))
            story.append(footer)

        doc.build(story, onFirstPage=self._page_decoration, onLaterPages=self._page_decoration)
        return buffer.getvalue()

    # ---------------------------------------------------------------- cover

    def _cover(self, payload: dict[str, Any]) -> list:
        width = A4[0] - 36 * mm
        title = Paragraph(
            (payload.get("name") or "Untitled Report").upper(),
            ParagraphStyle(
                "cover-title",
                fontName="Helvetica-Bold",
                fontSize=24,
                leading=30,
                textColor=_TEXT,
                alignment=TA_CENTER,
            ),
        )
        rows = [[title]]
        if payload.get("description"):
            rows.append(
                [
                    Paragraph(
                        str(payload["description"]),
                        ParagraphStyle(
                            "cover-desc", fontName="Helvetica", fontSize=12, leading=17, textColor=_MUTED, alignment=TA_CENTER
                        ),
                    )
                ]
            )
        rows.append(
            [
                Paragraph(
                    "Prepared with Souly AI",
                    ParagraphStyle(
                        "cover-brand", fontName="Helvetica-Bold", fontSize=10, leading=14, textColor=_ACCENT, alignment=TA_CENTER
                    ),
                )
            ]
        )
        rows.append(
            [
                Paragraph(
                    f"Source: {payload.get('source_label', 'Unknown')}",
                    ParagraphStyle("cover-src", fontName="Helvetica", fontSize=10, leading=14, textColor=_SUBTLE, alignment=TA_CENTER),
                )
            ]
        )
        table = Table(rows, colWidths=[width])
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
                ParagraphStyle(
                    "cover-meta", fontName="Helvetica", fontSize=9, leading=12, textColor=_SUBTLE, alignment=TA_CENTER
                ),
            ),
        ]

    # ---------------------------------------------------- executive summary

    def _executive_summary(self, payload: dict[str, Any]) -> list | None:
        summaries = [
            b for b in payload.get("blocks", [])
            if b.get("block_type") == "text"
            and isinstance(b.get("content"), dict)
            and b["content"].get("variant") == "executive_summary"
        ]
        if not summaries:
            return None
        out: list = [
            Paragraph("EXECUTIVE SUMMARY", self._style("section")),
            Spacer(1, 4),
        ]
        for block in summaries:
            body = block.get("content", {}).get("body", "")
            out.append(Paragraph(body.replace("\n", "<br/>"), self._style("body")))
            out.append(Spacer(1, 6))
        out.append(Spacer(1, 4))
        return out

    # -------------------------------------------------------------- blocks

    def _grouped(self, blocks: list[dict[str, Any]], sections: list[dict[str, Any]]) -> list:
        groups: list[tuple[dict[str, Any] | None, list[dict[str, Any]]]] = [
            (None, [b for b in blocks if b.get("section_id") is None])
        ]
        for section in sections:
            groups.append(
                (section, [b for b in blocks if b.get("section_id") == section.get("id")])
            )
        return groups

    def _section_flow(self, blocks: list[dict[str, Any]]) -> list:
        flow: list = []
        kpi_group: list[dict[str, Any]] = []

        def flush_kpis():
            nonlocal kpi_group
            if kpi_group:
                cards = [self._kpi_card(b) for b in kpi_group]
                if cards:
                    width = (A4[0] - 36 * mm) / len(cards)
                    flow.append(Table([cards], colWidths=[width] * len(cards), style=_kpi_grid_style()))
                    flow.append(Spacer(1, 6))
                kpi_group = []

        for block in blocks:
            btype = block.get("block_type")
            if btype == "divider":
                flush_kpis()
                flow.append(Spacer(1, 6))
                flow.append(_rule())
                flow.append(Spacer(1, 6))
            elif btype == "title":
                flush_kpis()
                flow.append(KeepTogether([Paragraph(str((block.get("content") or {}).get("text", "")), self._style("block_title")), Spacer(1, 3)]))
            elif btype == "text":
                flush_kpis()
                flow.append(Paragraph(str((block.get("content") or {}).get("body", "")), self._style("body")))
                flow.append(Spacer(1, 6))
            elif btype == "kpi":
                kpi_group.append(block)
                if len(kpi_group) == 3:
                    flush_kpis()
            else:
                flush_kpis()
                flow.extend(self._analysis_block(block))
        flush_kpis()
        return flow

    # ------------------------------------------------- analytical elements

    def _analysis_block(self, block: dict[str, Any]) -> list:
        title = block.get("title") or (block.get("analysis") or {}).get("question") or "Analysis"
        if block.get("block_type") in _ANALYSIS_BACKED and (
            block.get("analysis_id") is None or not block.get("analysis_available")
        ):
            return self._unavailable(title)

        analysis = block.get("analysis") or {}
        result = analysis.get("result")
        viz_type = ((analysis.get("visualization") or {}).get("primary") or {}).get("type")
        heading = KeepTogether(
            [
                Paragraph(title, self._style("block_title")),
                Paragraph("VERIFIED ANALYSIS — passed Souly's validation and execution pipeline", self._style("verified")),
                Spacer(1, 3),
            ]
        )

        btype = block.get("block_type")
        if btype == "kpi":
            return [heading, self._kpi_card(block), Spacer(1, 6)]
        if btype in ("insight", "possible_driver"):
            return [heading, *self._insight_list(analysis, btype), Spacer(1, 6)]
        if not result or not result.get("rows"):
            return [heading, Paragraph("This analysis produced no result rows.", self._style("muted")), Spacer(1, 6)]

        if btype == "table":
            return [heading, *self._result_table(result, max_rows=40), Spacer(1, 6)]

        png = chart_engine.chart_png(result, viz_type)
        if png is None:
            if btype == "chart":
                return [heading, *self._result_table(result, max_rows=12), Spacer(1, 6)]
            return [heading, *self._result_table(result, max_rows=12), Spacer(1, 6)]
        image = Image(__import__("io").BytesIO(png), width=162 * mm, height=76 * mm)
        image.hAlign = "LEFT"
        return [heading, image, Spacer(1, 6)]

    def _unavailable(self, title: str) -> list:
        inner = Paragraph(
            "Analysis unavailable — the referenced analysis no longer exists. "
            "Nothing is shown in its place.",
            self._style("muted"),
        )
        table = Table([[Paragraph(title, self._style("block_title"))], [inner]], colWidths=[A4[0] - 36 * mm])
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
        return [table, Spacer(1, 6)]

    def _kpi_card(self, block: dict[str, Any]) -> Paragraph:
        analysis = block.get("analysis") or {}
        result = analysis.get("result") or {}
        value = "—"
        label = "Value"
        numeric = [
            c["name"]
            for c in result.get("columns", [])
            if c.get("type") in ("numeric", "integer", "float", "decimal", "int", "double")
        ]
        rows = result.get("rows", [])
        if numeric and rows:
            label = numeric[0]
            value = chart_engine._format_cell(rows[0].get(numeric[0]))
        question = analysis.get("question") or block.get("title") or ""
        return Paragraph(
            f"<font size=8 color=#64748b>{label.upper()} · VERIFIED</font><br/>"
            f"<font size=18 color=#1e293b><b>{value}</b></font><br/>"
            f"<font size=8 color=#64748b>{question}</font>",
            ParagraphStyle("kpi", fontName="Helvetica", leading=13, textColor=_TEXT),
        )

    def _insight_list(self, analysis: dict[str, Any], btype: str) -> list:
        insights = analysis.get("insights") or {}
        key = insights.get("possible_drivers") if btype == "possible_driver" else insights.get("key_insights")
        items = key or []
        if not items:
            note = (
                "No possible drivers were generated for this analysis."
                if btype == "possible_driver"
                else "No insights were generated for this analysis."
            )
            return [Paragraph(note, self._style("muted"))]
        out: list = []
        for item in items[:6]:
            statement = item.get("statement", "")
            if btype == "possible_driver":
                out.append(
                    Paragraph(
                        f"• {statement} <font size=8 color=#94a3b8>(possible driver — not a confirmed cause)</font>",
                        self._style("body"),
                    )
                )
            else:
                out.append(Paragraph(f"• {statement}", self._style("body")))
        return out

    def _result_table(self, result: dict[str, Any], max_rows: int) -> list:
        rows, truncated = chart_engine.table_rows(result, max_rows)
        if len(rows) <= 1:
            return [Paragraph("No rows to display.", self._style("muted"))]
        header, body = rows[0], rows[1:]
        data = [[Paragraph(f"<b>{h}</b>", self._style("th")) for h in header]]
        for row in body:
            data.append([Paragraph(str(cell), self._style("td")) for cell in row])
        table = Table(data, repeatRows=1, colWidths=None)
        table.setStyle(
            TableStyle(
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
        )
        out: list = [table]
        if truncated:
            total = result.get("row_count", "?")
            out.append(
                Paragraph(
                    f"Showing first {len(body)} of {total} rows — the complete result is available in Souly.",
                    self._style("verified"),
                )
            )
        return out

    def _conclusion_footer(self, payload: dict[str, Any]) -> Any:
        return Paragraph(
            "Generated with Souly AI · \"Verified\" means the analysis passed Souly's SQL validation and "
            "execution pipeline. Possible drivers are associations, not confirmed causes.",
            ParagraphStyle(
                "foot", fontName="Helvetica", fontSize=8, leading=11, textColor=_SUBTLE, alignment=TA_LEFT
            ),
        )

    # -------------------------------------------------------------- styles

    def _style(self, name: str) -> ParagraphStyle:
        styles = {
            "section": ParagraphStyle("s", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=_TEXT, spaceBefore=10),
            "block_title": ParagraphStyle("bt", fontName="Helvetica-Bold", fontSize=11, leading=15, textColor=_TEXT),
            "body": ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=15, textColor=_TEXT),
            "muted": ParagraphStyle("m", fontName="Helvetica", fontSize=9.5, leading=14, textColor=_MUTED),
            "verified": ParagraphStyle("v", fontName="Helvetica", fontSize=8, leading=11, textColor=_SUCCESS),
            "th": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=_TEXT),
            "td": ParagraphStyle("td", fontName="Helvetica", fontSize=8.5, leading=11, textColor=_TEXT),
        }
        return styles[name]

    def _page_decoration(self, canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(_SUBTLE)
        name = (doc.title or "")[:70]
        canvas.drawString(18 * mm, 10 * mm, name)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.setStrokeColor(_BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(18 * mm, 13 * mm, A4[0] - 18 * mm, 13 * mm)
        canvas.restoreState()


def _rule() -> Table:
    table = Table([[""]], colWidths=[A4[0] - 36 * mm], rowHeights=[1])
    table.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.7, _BORDER)]))
    return table


def _kpi_grid_style() -> TableStyle:
    return TableStyle(
        [
            ("BOX", (0, 0), (-1, -1), 0.8, _BORDER),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, _BORDER),
            ("BACKGROUND", (0, 0), (-1, -1), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ]
    )
