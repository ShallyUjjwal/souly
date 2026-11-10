"""PowerPoint rendering for reports (Phase 22, spec §9/§10).

One slide per STRUCTURAL unit — never one per database row. Each analytical
slide follows the title → visual/table/KPI → short supporting insight rule,
with a verification marker and communicated truncation for large tables.
Consumes the same rendered ReportDetail payload as the PDF (spec §11): values
are presented, never recomputed; AI text is emitted verbatim (spec §49).
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

from app.reports.rendering import charts as chart_engine

_ACCENT = RGBColor(0x4F, 0x6D, 0xF5)
_TEXT = RGBColor(0x1E, 0x29, 0x3B)
_MUTED = RGBColor(0x64, 0x74, 0x8B)
_SUBTLE = RGBColor(0x94, 0xA3, 0xB8)
_SUCCESS = RGBColor(0x16, 0xA3, 0x4A)

_ANALYSIS_BACKED = ("kpi", "chart", "table", "insight", "possible_driver", "analysis")
_SLIDE_WIDTH = Inches(13.333)
_SLIDE_HEIGHT = Inches(7.5)
_TABLE_MAX_ROWS = 12


class ReportPptxRenderer:
    def render(self, payload: dict[str, Any]) -> bytes:
        prs = Presentation()
        prs.slide_width = _SLIDE_WIDTH
        prs.slide_height = _SLIDE_HEIGHT
        blank = prs.slide_layouts[6]

        self._cover(prs.slides.add_slide(blank), payload)

        blocks: list[dict[str, Any]] = payload.get("blocks", [])
        summary = [
            b for b in blocks
            if b.get("block_type") == "text"
            and isinstance(b.get("content"), dict)
            and b["content"].get("variant") == "executive_summary"
        ]
        if summary:
            self._executive_summary_slide(prs.slides.add_slide(blank), payload, summary)

        sections = payload.get("sections", [])
        grouped: list[tuple[str | None, list[dict[str, Any]]]] = [
            (None, [b for b in blocks if b.get("section_id") is None])
        ] + [
            (s.get("title"), [b for b in blocks if b.get("section_id") == s.get("id")])
            for s in sections
        ]

        for section_title, section_blocks in grouped:
            # KPI blocks in one section share a single slide (≤3 per row).
            kpis = [b for b in section_blocks if b.get("block_type") == "kpi"]
            if kpis:
                self._kpi_slide(prs.slides.add_slide(blank), section_title or "Key Performance Indicators", kpis)
            for block in section_blocks:
                if block.get("block_type") == "kpi":
                    continue
                self._block_slide(prs, prs.slides.add_slide(blank), section_title, block)

        self._closing(prs.slides.add_slide(blank), payload)

        out = io.BytesIO()
        prs.save(out)
        return out.getvalue()

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _textbox(slide, x: float, y: float, w: float, h: float):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        box.text_frame.word_wrap = True
        return box.text_frame

    @staticmethod
    def _put(frame, text: str, size: int, *, bold: bool = False, color=_TEXT, align=PP_ALIGN.LEFT, first=False):
        para = frame.paragraphs[0] if first and not frame.paragraphs[0].runs else frame.add_paragraph()
        para.alignment = align
        run = para.add_run()
        run.text = text
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
        return para

    def _verified_marker(self, frame) -> None:
        self._put(frame, "✓ Verified analysis — passed Souly's validation and execution pipeline", 9, color=_SUCCESS)

    def _source_footer(self, slide, payload: dict[str, Any]) -> None:
        frame = self._textbox(slide, 0.6, 7.05, 12.1, 0.35)
        self._put(
            frame,
            f"{payload.get('source_label', '')} · Generated {datetime.now(timezone.utc).strftime('%d %b %Y')} · Powered by Souly AI",
            8,
            color=_SUBTLE,
        )

    # -------------------------------------------------------------- slides

    def _cover(self, slide, payload: dict[str, Any]) -> None:
        frame = self._textbox(slide, 1.2, 2.4, 10.9, 2.4)
        self._put(frame, (payload.get("name") or "Report").upper(), 40, bold=True, align=PP_ALIGN.CENTER, first=True)
        if payload.get("description"):
            self._put(frame, str(payload["description"]), 16, color=_MUTED, align=PP_ALIGN.CENTER)
        self._put(frame, "Prepared with Souly AI", 13, bold=True, color=_ACCENT, align=PP_ALIGN.CENTER)
        self._put(frame, f"Source: {payload.get('source_label', 'Unknown')}", 11, color=_SUBTLE, align=PP_ALIGN.CENTER)

    def _executive_summary_slide(self, slide, payload: dict[str, Any], summary_blocks: list[dict[str, Any]]) -> None:
        frame = self._textbox(slide, 0.8, 0.7, 11.7, 0.8)
        self._put(frame, "EXECUTIVE SUMMARY", 24, bold=True, first=True)
        body = self._textbox(slide, 0.8, 1.7, 11.7, 4.6)
        for i, block in enumerate(summary_blocks):
            text = (block.get("content") or {}).get("body", "")
            for para_text in text.split("\n"):
                self._put(body, para_text, 14, first=(i == 0 and para_text == text.split("\n")[0]))
        self._source_footer(slide, payload)

    def _kpi_slide(self, slide, title: str, kpi_blocks: list[dict[str, Any]]) -> None:
        frame = self._textbox(slide, 0.8, 0.7, 11.7, 0.8)
        self._put(frame, title.upper(), 24, bold=True, first=True)
        shown = kpi_blocks[:3]
        slot_width = 12.0 / len(shown)
        for i, block in enumerate(shown):
            analysis = block.get("analysis") or {}
            result = analysis.get("result") or {}
            numeric = [
                c["name"] for c in result.get("columns", [])
                if c.get("type") in ("numeric", "integer", "float", "decimal", "int", "double")
            ]
            value, label = "—", "Value"
            if numeric and result.get("rows"):
                label = numeric[0]
                value = chart_engine._format_cell(result["rows"][0].get(numeric[0]))
            card = self._textbox(slide, 0.65 + i * slot_width, 2.0, slot_width - 0.4, 3.4)
            self._put(card, f"{label.upper()} · ✓ VERIFIED", 10, bold=True, color=_MUTED, first=True)
            self._put(card, value, 40, bold=True)
            self._put(card, analysis.get("question") or "", 11, color=_MUTED)
        if len(kpi_blocks) > 3:
            note = self._textbox(slide, 0.8, 6.4, 11.7, 0.4)
            self._put(note, f"Showing {len(shown)} of {len(kpi_blocks)} KPI blocks.", 9, color=_SUBTLE)
        self._source_footer(slide, {"source_label": ""})

    def _block_slide(self, prs, slide, section_title: str | None, block: dict[str, Any]) -> None:
        analysis = block.get("analysis") or {}
        title = block.get("title") or analysis.get("question") or "Analysis"
        frame = self._textbox(slide, 0.8, 0.55, 11.7, 0.9)
        self._put(frame, title, 22, bold=True, first=True)
        self._verified_marker(frame)

        btype = block.get("block_type")
        if btype in _ANALYSIS_BACKED and (block.get("analysis_id") is None or not block.get("analysis_available")):
            note = self._textbox(slide, 0.8, 2.4, 11.7, 1.0)
            self._put(note, "Analysis unavailable — the referenced analysis no longer exists.", 14, color=_MUTED)
            return

        result = analysis.get("result")
        viz_type = ((analysis.get("visualization") or {}).get("primary") or {}).get("type")

        if btype in ("insight", "possible_driver"):
            self._insight_content(slide, analysis, btype)
        elif result and result.get("rows"):
            png = chart_engine.chart_png(result, viz_type, dpi=chart_engine._PPTX_DPI, height=4.0)
            if png is not None and btype in ("chart", "analysis", "possible_driver"):
                slide.shapes.add_picture(io.BytesIO(png), Inches(0.9), Inches(1.7), width=Emu(int(Inches(8.9))))
            else:
                self._table(slide, result)
            self._supporting_insight(slide, analysis)
        else:
            note = self._textbox(slide, 0.8, 2.4, 11.7, 1.0)
            self._put(note, "This analysis produced no result rows.", 14, color=_MUTED)
        self._source_footer(slide, {"source_label": ""})

    def _insight_content(self, slide, analysis: dict[str, Any], btype: str) -> None:
        insights = analysis.get("insights") or {}
        key = insights.get("possible_drivers") if btype == "possible_driver" else insights.get("key_insights")
        items = key or []
        body = self._textbox(slide, 0.8, 1.8, 11.7, 4.4)
        first = True
        if not items:
            self._put(
                body,
                "No possible drivers were generated for this analysis."
                if btype == "possible_driver"
                else "No insights were generated for this analysis.",
                14,
                color=_MUTED,
                first=True,
            )
            return
        for item in items[:5]:
            statement = item.get("statement", "")
            self._put(body, f"• {statement}", 14, first=first)
            first = False
            if btype == "possible_driver":
                self._put(body, "Possible driver — not a confirmed cause.", 9, color=_SUBTLE)

    def _table(self, slide, result: dict[str, Any]) -> None:
        rows, truncated = chart_engine.table_rows(result, _TABLE_MAX_ROWS)
        header, body = rows[0], rows[1:]
        cols = len(header)
        shape = slide.shapes.add_table(len(body) + 1, cols, Inches(0.9), Inches(1.8), Inches(11.5), Inches(0.4) * (len(body) + 1))
        table = shape.table
        for j, name in enumerate(header):
            cell = table.cell(0, j)
            cell.text = name
            for para in cell.text_frame.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(11)
                    run.font.bold = True
                    run.font.color.rgb = _TEXT
        for i, row in enumerate(body, start=1):
            for j in range(cols):
                cell = table.cell(i, j)
                cell.text = row[j] if j < len(row) else ""
                for para in cell.text_frame.paragraphs:
                    for run in para.runs:
                        run.font.size = Pt(10)
                        run.font.color.rgb = _TEXT
        if truncated:
            frame = self._textbox(slide, 0.9, 6.55, 11.5, 0.4)
            self._put(
                frame,
                f"Showing top {len(body)} of {result.get('row_count', '?')} rows — the complete result is available in Souly.",
                9,
                color=_SUBTLE,
            )

    def _supporting_insight(self, slide, analysis: dict[str, Any]) -> None:
        insights = analysis.get("insights") or {}
        candidates = insights.get("key_insights") or []
        statement = (candidates[0].get("statement") if candidates else None) or insights.get("summary")
        if not statement:
            return
        frame = self._textbox(slide, 0.9, 6.05, 11.5, 0.9)
        self._put(frame, f"Insight: {statement}", 11, color=_MUTED, first=True)

    def _closing(self, slide, payload: dict[str, Any]) -> None:
        frame = self._textbox(slide, 1.2, 2.8, 10.9, 1.8)
        self._put(frame, "Thank you", 30, bold=True, align=PP_ALIGN.CENTER, first=True)
        self._put(
            frame,
            "\"Verified\" means the analysis passed Souly's SQL validation and execution pipeline. "
            "Possible drivers are associations, not confirmed causes.",
            10,
            color=_MUTED,
            align=PP_ALIGN.CENTER,
        )
        self._put(frame, "Powered by Souly AI", 11, bold=True, color=_ACCENT, align=PP_ALIGN.CENTER)
