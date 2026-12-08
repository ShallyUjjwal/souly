"""PowerPoint rendering for reports (Phase 22, spec §9/§10; hardened Phase 4).

One slide per STRUCTURAL unit — never one per database row — and nothing
runs off a slide: long text continues on "(continued)" slides, long and wide
tables are split across slides with their header repeated, KPIs sit six to a
slide in report order, and titles shrink (then shorten) to fit their area.
Every slide after the cover carries the report name, its source and the
slide number. Consumes the same rendered ReportDetail payload as the PDF
(spec §11): values are presented, never recomputed; AI text is emitted
verbatim (spec §49).

Text fitting is estimated with DejaVu Sans metrics, which are wider than
PowerPoint's default Calibri, so estimates err toward more lines and never
toward overflow. Full-width characters (CJK, emoji) count one em each.
"""

from __future__ import annotations

import io
import math
import re
import struct
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Emu, Inches, Pt
from reportlab.pdfbase.pdfmetrics import stringWidth

from app.reports.rendering import charts as chart_engine
from app.reports.rendering.pdf_renderer import _FONT, _FONT_BOLD, _natural_width, plan_table_columns
from app.reports.rendering.values import NUMERIC_TYPES, kpi_metrics, kpi_value, result_columns, result_rows, row_limit_note

_ACCENT = RGBColor(0x4F, 0x6D, 0xF5)
_TEXT = RGBColor(0x1E, 0x29, 0x3B)
_MUTED = RGBColor(0x64, 0x74, 0x8B)
_SUBTLE = RGBColor(0x94, 0xA3, 0xB8)
_SUCCESS = RGBColor(0x16, 0xA3, 0x4A)
_BORDER = RGBColor(0xE2, 0xE8, 0xF0)
_SURFACE = RGBColor(0xF1, 0xF5, 0xF9)
_HEADER_FILL = RGBColor(0xEE, 0xF2, 0xFF)
_WHITE = RGBColor(0xFF, 0xFF, 0xFF)

_ANALYSIS_BACKED = ("kpi", "chart", "table", "insight", "possible_driver", "analysis")

# Geometry, in inches, on a 16:9 slide.
_SLIDE_W = 13.333
_SLIDE_H = 7.5
_MARGIN = 0.75
_CONTENT_W = _SLIDE_W - 2 * _MARGIN
_SECTION_Y, _SECTION_H = 0.4, 0.32
_TITLE_Y, _TITLE_H = 0.72, 0.92
_CONTENT_TOP = 1.95
_CONTENT_BOTTOM = 6.7
_RULE_Y = 6.86
_FOOTER_Y, _FOOTER_H = 6.92, 0.32
_CAPTION_H = 0.32

_PAD_X = 0.1  # text frame inner margins
_PAD_Y = 0.05
_LINE = 1.2  # PowerPoint single line spacing, as a multiple of the font size
_PT = 72.0

_TITLE_SIZES = ((28, 1), (24, 2), (20, 2), (16, 3))
_BODY_SIZES = (18, 16)
_BODY_MIN = 14
_KPI_PER_ROW = 3
_KPI_PER_SLIDE = 6
_MAX_INSIGHTS = 6
TABLE_MAX_ROWS = 50  # table blocks: at most this many rows across all of a table's slides
CHART_FALLBACK_MAX_ROWS = 15  # charts that cannot be drawn show as a short table
_CELL_MAX_CHARS = 200
_TABLE_FONT = 10.0
_CELL_PAD_X = 0.08
_CELL_PAD_Y = 0.04
_TABLE_MIN_W = 5.0  # a table narrower than its slide is sized to its content, never below this

_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f-\x9f￾￿\ud800-\udfff]")


# ------------------------------------------------------------------ text


def _clean(value: Any) -> str:
    """Text safe for PowerPoint XML: line breaks normalised to "\\n", tabs to
    spaces, other control characters (which python-pptx cannot store)
    removed. Everything else — markup-like text included — is kept as is."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    for old, new in (("\r\n", "\n"), ("\r", "\n"), ("\x0b", "\n"), ("\x0c", "\n"), (" ", "\n"), (" ", "\n"), ("\t", " ")):
        text = text.replace(old, new)
    return _CONTROL.sub("", text)


def _plain(value: Any) -> str:
    """One line of clean text (titles, labels)."""
    return " ".join(_clean(value).split())


def _is_wide(ch: str) -> bool:
    return unicodedata.east_asian_width(ch) in ("W", "F")


def _width(text: str, size: float, bold: bool = False) -> float:
    """Estimated printed width in points (see the module note)."""
    wide = sum(1 for ch in text if _is_wide(ch))
    narrow = "".join(ch for ch in text if not _is_wide(ch)) if wide else text
    return stringWidth(narrow, _FONT_BOLD if bold else _FONT, size) + wide * size


def _wrap(text: str, size: float, width: float, bold: bool = False) -> list[tuple[str, bool]]:
    """Greedy word wrap of one paragraph into lines of at most `width`
    points. Each line is (text, breaks_word): a word wider than a line is
    broken by character, as PowerPoint does."""
    lines: list[tuple[str, bool]] = []
    space = _width(" ", size, bold)
    current, used = "", 0.0
    for word in text.split():
        w = _width(word, size, bold)
        if current and used + space + w <= width:
            current, used = f"{current} {word}", used + space + w
            continue
        if current:
            lines.append((current, False))
            current, used = "", 0.0
        if w <= width:
            current, used = word, w
            continue
        piece, piece_w = "", 0.0
        for ch in word:
            cw = _width(ch, size, bold)
            if piece and piece_w + cw > width:
                lines.append((piece, True))
                piece, piece_w = "", 0.0
            piece, piece_w = piece + ch, piece_w + cw
        current, used = piece, piece_w
    if current or not lines:
        lines.append((current, False))
    return lines


def _join(lines: list[tuple[str, bool]]) -> str:
    out = ""
    for index, (line, _) in enumerate(lines):
        if index and not lines[index - 1][1]:
            out += " "
        out += line
    return out


def _line_count(text: str, size: float, width: float, bold: bool = False) -> int:
    return sum(len(_wrap(part, size, width, bold)) for part in text.split("\n"))


def _ellipsize(text: str, size: float, width: float, max_lines: int, bold: bool = False, suffix: str = "") -> str:
    """`text` + `suffix` in at most `max_lines` lines; when it does not fit,
    `text` is shortened with "…" and the suffix is kept."""
    if _line_count(text + suffix, size, width, bold) <= max_lines:
        return text + suffix
    lines = _wrap(" ".join(text.split()), size, width, bold)[:max_lines]
    last = lines[-1][0]
    while last and _width(last + "…" + suffix, size, bold) > width:
        last = last[:-1]
    lines[-1] = (last.rstrip() + "…" + suffix, False)
    return _join(lines)


def _choose(text: str, width: float, options, bold: bool = False, suffix: str = "") -> tuple[float, str]:
    """The largest (size, max_lines) option `text` fits; otherwise the last
    option with the text shortened."""
    for size, max_lines in options:
        if _line_count(text + suffix, size, width, bold) <= max_lines:
            return size, text + suffix
    size, max_lines = options[-1]
    return size, _ellipsize(text, size, width, max_lines, bold, suffix)


def _inner(width_in: float) -> float:
    """Usable text width, in points, of a text box `width_in` inches wide."""
    return (width_in - 2 * _PAD_X) * _PT


def _paginate(paragraphs: list[str], size: float, width: float, height: float, gap: float, bold: bool = False) -> list[list[str]]:
    """Flows paragraphs into pages at most `height` points tall. A paragraph
    that does not fit is split at a line boundary and continues on the next
    page; a lone first line is not left at the bottom of a page."""
    line_h = size * _LINE
    pages: list[list[str]] = [[]]
    used = 0.0
    for text in paragraphs:
        lines = _wrap(text, size, width, bold)
        start = 0
        while start < len(lines):
            room = int((height - used + 0.01) // line_h)
            left = len(lines) - start
            if pages[-1] and (room <= 0 or (room == 1 and left > 1)):
                pages.append([])
                used = 0.0
                continue
            take = min(max(room, 1), left)
            pages[-1].append(_join(lines[start : start + take]))
            used += take * line_h + gap
            start += take
    return [page for page in pages if page]


def _paginate_rows(heights: list[float], header_h: float, max_h: float) -> list[list[int]]:
    """Row indexes per slide: as few slides as fit `max_h` points each
    (header included), with the rows spread evenly so the last slide is not
    left with one or two rows."""

    def greedy(limit: float) -> list[list[int]]:
        pages: list[list[int]] = []
        page: list[int] = []
        used = header_h
        for index, height in enumerate(heights):
            if page and used + height > limit:
                pages.append(page)
                page, used = [], header_h
            page.append(index)
            used += height
        pages.append(page)
        return pages

    pages = greedy(max_h)
    if len(pages) < 2:
        return pages
    low, high = header_h + max(heights), max_h
    for _ in range(24):  # smallest limit that needs no extra slide
        middle = (low + high) / 2
        if len(greedy(middle)) <= len(pages):
            high = middle
        else:
            low = middle
    return greedy(high)


@dataclass
class _P:
    text: str
    size: float
    bold: bool = False
    color: RGBColor = _TEXT
    align: Any = PP_ALIGN.LEFT
    after: float = 0.0  # points of space after the paragraph


def _height(paragraphs: list[_P], width_in: float) -> float:
    """Estimated height, in inches, of a text box holding `paragraphs`."""
    width = _inner(width_in)
    points = sum(_line_count(p.text, p.size, width, p.bold) * p.size * _LINE + p.after for p in paragraphs)
    return (points + 2 * _PAD_Y * _PT) / _PT


def _text_pages(paragraphs: list[str], width_in: float, height_in: float) -> tuple[float, list[list[str]]]:
    """(font size, pages): the largest body size that fits one slide, else
    the minimum size spread over as many slides as needed."""
    width, height = _inner(width_in), height_in * _PT - 2 * _PAD_Y * _PT
    for size in _BODY_SIZES:
        pages = _paginate(paragraphs, size, width, height, size * 0.5)
        if len(pages) == 1:
            return size, pages
    return _BODY_MIN, _paginate(paragraphs, _BODY_MIN, width, height, _BODY_MIN * 0.5)


def _cell_text(value: str) -> str:
    value = _plain(value)
    if len(value) <= _CELL_MAX_CHARS:
        return value
    return f"{value[:_CELL_MAX_CHARS]}… [{len(value) - _CELL_MAX_CHARS:,} more characters in Souly]"


def _png_size(png: bytes) -> tuple[int, int]:
    try:
        width, height = struct.unpack(">II", png[16:24])
        if width and height:
            return width, height
    except struct.error:
        pass
    return 1000, 440


def _is_executive_summary(block: Any) -> bool:
    return (
        isinstance(block, dict)
        and block.get("block_type") == "text"
        and isinstance(block.get("content"), dict)
        and block["content"].get("variant") == "executive_summary"
    )


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


# -------------------------------------------------------------- renderer


class ReportPptxRenderer:
    def render(self, payload: dict[str, Any]) -> bytes:
        prs = Presentation()
        prs.slide_width = Inches(_SLIDE_W)
        prs.slide_height = Inches(_SLIDE_H)
        self._prs = prs
        self._blank = prs.slide_layouts[6]

        self._cover(payload)
        self._executive_summary(payload)
        for section, blocks in self._grouped(payload):
            section_title = (_plain(section.get("title")) or "Untitled section") if section is not None else None
            self._section(section_title, blocks)
        self._closing()
        self._footers(payload)

        out = io.BytesIO()
        prs.save(out)
        return out.getvalue()

    # ------------------------------------------------------------ helpers

    def _slide(self):
        return self._prs.slides.add_slide(self._blank)

    @staticmethod
    def _fill_frame(frame, paragraphs: list[_P], anchor=MSO_ANCHOR.TOP) -> None:
        frame.word_wrap = True
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.vertical_anchor = anchor
        for index, spec in enumerate(paragraphs):
            para = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            para.alignment = spec.align
            if spec.after:
                para.space_after = Pt(spec.after)
            run = para.add_run()
            run.text = spec.text
            run.font.size = Pt(spec.size)
            run.font.bold = spec.bold
            run.font.color.rgb = spec.color

    def _box(self, slide, name: str, x: float, y: float, w: float, h: float, paragraphs: list[_P], anchor=MSO_ANCHOR.TOP):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        box.name = name
        frame = box.text_frame
        frame.margin_left = frame.margin_right = Inches(_PAD_X)
        frame.margin_top = frame.margin_bottom = Inches(_PAD_Y)
        self._fill_frame(frame, paragraphs, anchor)
        return box

    def _header(self, slide, title: str | None, section: str | None, *, verified: bool = False, continued: bool = False) -> None:
        """Section label, fitted title and (for analyses) the verified marker,
        all above `_CONTENT_TOP`."""
        if section:
            label = _ellipsize(section, 11, _inner(_CONTENT_W), 1, bold=True)
            self._box(slide, "souly:section", _MARGIN, _SECTION_Y, _CONTENT_W, _SECTION_H, [_P(label, 11, True, _ACCENT)])
        bottom = _TITLE_Y
        if title:
            size, text = _choose(title, _inner(_CONTENT_W), _TITLE_SIZES, bold=True, suffix=" (continued)" if continued else "")
            spec = [_P(text, size, True)]
            height = min(_height(spec, _CONTENT_W), _TITLE_H)
            self._box(slide, "souly:title", _MARGIN, _TITLE_Y, _CONTENT_W, height, spec)
            bottom = _TITLE_Y + height
        if verified:
            self._box(
                slide,
                "souly:verified",
                _MARGIN,
                bottom,
                _CONTENT_W,
                0.28,
                [_P("✓ Verified analysis — passed Souly's validation and execution pipeline", 10, color=_SUCCESS)],
            )

    def _note_slide(self, title: str, section: str | None, message: str, *, verified: bool = False) -> None:
        slide = self._slide()
        self._header(slide, title, section, verified=verified)
        self._box(slide, "souly:note", _MARGIN, _CONTENT_TOP + 0.3, _CONTENT_W, 1.2, [_P(message, 16, color=_MUTED)])

    # ------------------------------------------------------- cover/summary

    def _cover(self, payload: dict[str, Any]) -> None:
        width = _inner(10.9)
        size, name = _choose(_plain(payload.get("name")) or "Untitled Report", width, ((40, 2), (32, 2), (26, 3)), bold=True)
        spec = [_P(name, size, True, align=PP_ALIGN.CENTER, after=10)]
        description = _clean(payload.get("description")).strip()
        if description:
            d_size, d_text = _choose(" ".join(description.split()), width, ((16, 3), (13, 4)))
            spec.append(_P(d_text, d_size, color=_MUTED, align=PP_ALIGN.CENTER, after=14))
        source = _plain(payload.get("source_label")) or "Unknown"
        generated = datetime.now(timezone.utc).strftime("%d %b %Y")
        spec += [
            _P("Prepared with Souly AI", 13, True, _ACCENT, PP_ALIGN.CENTER, after=4),
            _P(_ellipsize(f"Source: {source}", 11, width, 2), 11, color=_SUBTLE, align=PP_ALIGN.CENTER, after=4),
            _P(f"Generated {generated} · every analytical value comes from verified analyses", 10, color=_SUBTLE, align=PP_ALIGN.CENTER),
        ]
        height = min(_height(spec, 10.9), _SLIDE_H - 1.0)
        self._box(self._slide(), "souly:cover", 1.2, (_SLIDE_H - height) / 2, 10.9, height, spec)

    def _executive_summary(self, payload: dict[str, Any]) -> None:
        """The persisted summary (first non-blank one in report order, so a
        legacy duplicate never shows twice); otherwise the report's
        deterministic verified-evidence summary; otherwise no slide."""
        body = ""
        for block in payload.get("blocks") or []:
            if _is_executive_summary(block):
                body = _clean(block["content"].get("body")).strip()
                if body:
                    break
        if not body:
            body = _clean(payload.get("executive_summary")).strip()
        if body:
            self._text_slides("Executive summary", None, body)

    def _text_slides(self, title: str | None, section: str | None, body: str) -> None:
        paragraphs = [" ".join(p.split()) for p in body.split("\n") if p.strip()]
        if not paragraphs:
            return
        top = _CONTENT_TOP if title else _TITLE_Y
        height = _CONTENT_BOTTOM - top
        size, pages = _text_pages(paragraphs, _CONTENT_W, height)
        for number, page in enumerate(pages):
            slide = self._slide()
            self._header(slide, title, section, continued=number > 0)
            self._box(slide, "souly:body", _MARGIN, top, _CONTENT_W, height, [_P(text, size, after=size * 0.5) for text in page])

    # ------------------------------------------------------------ sections

    @staticmethod
    def _grouped(payload: dict[str, Any]) -> list[tuple[dict[str, Any] | None, list[dict[str, Any]]]]:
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

    def _section(self, section: str | None, blocks: list[dict[str, Any]]) -> None:
        kpis: list[dict[str, Any]] = []
        for block in blocks:
            btype = block.get("block_type")
            if btype == "kpi":
                kpis.append(block)  # consecutive KPIs share slides, in order
                continue
            if kpis:
                self._kpi_slides(section, kpis)
                kpis = []
            if btype == "divider":
                self._divider_slide(section, block)
            elif btype == "title":
                self._title_slide(section, block)
            elif btype == "text":
                content = _dict(block.get("content"))
                title = _plain(block.get("title")) or ("Conclusion" if content.get("variant") == "conclusion" else None)
                self._text_slides(title, section, _clean(content.get("body")))
            elif btype in _ANALYSIS_BACKED:
                self._analysis_slides(section, block)
            else:
                self._note_slide(
                    _plain(block.get("title")) or "Block",
                    section,
                    f"Block type '{_plain(btype)}' is not supported in presentation export.",
                )
        if kpis:
            self._kpi_slides(section, kpis)

    def _divider_slide(self, section: str | None, block: dict[str, Any]) -> None:
        text = _plain(_dict(block.get("content")).get("text")) or _plain(block.get("title")) or section or "Section"
        size, fitted = _choose(text, _inner(10.9), ((32, 2), (26, 3), (20, 4)), bold=True)
        spec = [_P("SECTION", 11, True, _ACCENT, PP_ALIGN.CENTER, after=8), _P(fitted, size, True, align=PP_ALIGN.CENTER)]
        height = _height(spec, 10.9)
        self._box(self._slide(), "souly:divider", 1.2, (_SLIDE_H - height) / 2 - 0.2, 10.9, height, spec)

    def _title_slide(self, section: str | None, block: dict[str, Any]) -> None:
        text = _plain(_dict(block.get("content")).get("text")) or _plain(block.get("title"))
        if not text:
            return  # an empty title block makes no slide
        slide = self._slide()
        self._header(slide, None, section)
        size, fitted = _choose(text, _inner(10.9), ((36, 2), (28, 3), (22, 4)), bold=True)
        spec = [_P(fitted, size, True, align=PP_ALIGN.CENTER)]
        height = _height(spec, 10.9)
        self._box(slide, "souly:title", 1.2, (_SLIDE_H - height) / 2 - 0.2, 10.9, height, spec)

    # ---------------------------------------------------------------- KPIs

    def _kpi_slides(self, section: str | None, blocks: list[dict[str, Any]]) -> None:
        total = len(blocks)
        gap = 0.25
        card_w = (_CONTENT_W - gap * (_KPI_PER_ROW - 1)) / _KPI_PER_ROW
        for start in range(0, total, _KPI_PER_SLIDE):
            chunk = blocks[start : start + _KPI_PER_SLIDE]
            slide = self._slide()
            self._header(slide, "Key performance indicators", section, continued=start > 0)
            top = _CONTENT_TOP
            if total > _KPI_PER_SLIDE:
                if len(chunk) == 1:
                    caption = f"KPI {start + 1} of {total}"
                else:
                    caption = f"KPIs {start + 1}–{start + len(chunk)} of {total}"
                self._box(slide, "souly:caption", _MARGIN, top, _CONTENT_W, _CAPTION_H, [_P(caption, 10, color=_MUTED)])
                top += _CAPTION_H
            rows = math.ceil(len(chunk) / _KPI_PER_ROW)
            card_h = min(2.15, (_CONTENT_BOTTOM - top - gap * (rows - 1)) / rows)
            for index, block in enumerate(chunk):
                row, col = divmod(index, _KPI_PER_ROW)
                self._kpi_card(slide, _MARGIN + col * (card_w + gap), top + row * (card_h + gap), card_w, card_h, block)

    def _kpi_card(self, slide, x: float, y: float, w: float, h: float, block: dict[str, Any]) -> None:
        label, value, hint, caption = self._kpi_lines(block)
        pad = 0.16
        width = (w - 2 * pad) * _PT
        budget = (h - 2 * pad) * _PT

        label_text = _ellipsize(label, 11, width, 2, bold=True)
        spec = [_P(label_text, 11, True, _MUTED, after=4)]
        v_size, v_text = _choose(value, width, ((36, 1), (30, 1), (24, 1), (20, 2)), bold=True)
        spec.append(_P(v_text, v_size, True, after=4))
        if hint:
            spec.append(_P(_ellipsize(hint, 10, width, 2), 10, color=_MUTED, after=2))
        used = sum(_line_count(p.text, p.size, width, p.bold) * p.size * _LINE + p.after for p in spec)
        lines_left = min(3, int((budget - used) // (11 * _LINE)))
        if caption and lines_left > 0:
            spec.append(_P(_ellipsize(caption, 11, width, lines_left), 11, color=_MUTED))

        card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        card.name = "souly:kpi"
        card.adjustments[0] = 0.06
        card.fill.solid()
        card.fill.fore_color.rgb = _SURFACE
        card.line.color.rgb = _BORDER
        card.line.width = Pt(0.75)
        card.shadow.inherit = False
        frame = card.text_frame
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Inches(pad)
        self._fill_frame(frame, spec)

    @staticmethod
    def _kpi_lines(block: dict[str, Any]) -> tuple[str, str, str, str]:
        """(label, value, hint, caption). A KPI is one unambiguous verified
        value: the metric the author chose, or the only numeric measure of a
        one-row result. Anything else shows "—" and says why (no guessing)."""
        analysis = _dict(block.get("analysis"))
        caption = _plain(block.get("title")) or _plain(analysis.get("question"))
        severed = (
            not analysis
            or block.get("analysis_available") is False
            or ("analysis_id" in block and block.get("analysis_id") is None)
        )
        if severed:
            return "KPI · UNAVAILABLE", "Analysis unavailable", "", caption or "The referenced analysis no longer exists."
        result = analysis.get("result")
        chosen = kpi_value(result, _dict(block.get("configuration")).get("metric"))
        custom = _plain(_dict(block.get("content")).get("kpi_label"))
        if chosen is None:
            rows, _ = result_rows(result)
            if len(kpi_metrics(result)) >= 2:
                hint = "Several verified values; no metric was chosen."
            elif len(rows) > 1:
                hint = "Several result rows; a KPI shows one verified value."
            else:
                hint = "No single verified value to show."
            return f"{(custom or 'Value').upper()} · UNSUPPORTED", "—", hint, caption
        return f"{(custom or _plain(chosen[0])).upper()} · ✓ VERIFIED", chosen[1], "", caption

    # ------------------------------------------------------------ analyses

    def _analysis_slides(self, section: str | None, block: dict[str, Any]) -> None:
        analysis = _dict(block.get("analysis"))
        title = _plain(block.get("title")) or _plain(analysis.get("question")) or "Analysis"
        if block.get("analysis_id") is None or not block.get("analysis_available"):
            self._note_slide(title, section, "Analysis unavailable — the referenced analysis no longer exists. Nothing is shown in its place.")
            return
        btype = block.get("block_type")
        if btype in ("insight", "possible_driver"):
            self._insight_slides(section, title, analysis, btype)
            return
        result = analysis.get("result") if isinstance(analysis.get("result"), dict) else None
        if not result or not result.get("rows"):
            self._note_slide(title, section, "This analysis produced no result rows.", verified=True)
            return
        if btype == "table":
            self._table_slides(section, title, result, TABLE_MAX_ROWS)
            return
        primary = _dict(_dict(analysis.get("visualization")).get("primary"))
        chart = chart_engine.render_chart(result, primary.get("type"), dpi=chart_engine._PPTX_DPI, width=8.4, height=3.7)
        if chart is None:
            self._table_slides(
                section, title, result, CHART_FALLBACK_MAX_ROWS, lead="Shown as a table: this result cannot be drawn as a chart."
            )
            return
        self._chart_slide(section, title, chart, analysis)

    def _chart_slide(self, section: str | None, title: str, chart, analysis: dict[str, Any]) -> None:
        slide = self._slide()
        self._header(slide, title, section, verified=True)
        width = _inner(_CONTENT_W)
        below = [_P(_ellipsize(_plain(note), 10, width, 2), 10, color=_MUTED, after=2) for note in chart.notes]
        insight = self._supporting_insight(analysis)
        if insight:
            below.append(_P(_ellipsize(f"Insight: {insight}", 12, width, 4), 12, color=_MUTED))
        below_h = _height(below, _CONTENT_W) if below else 0.0

        px_w, px_h = _png_size(chart.png)
        ratio = px_h / px_w
        available = _CONTENT_BOTTOM - _CONTENT_TOP - below_h - (0.1 if below else 0.0)
        w = _CONTENT_W
        h = w * ratio
        if h > available:
            h = available
            w = h / ratio
        picture = slide.shapes.add_picture(
            io.BytesIO(chart.png), Inches(_MARGIN + (_CONTENT_W - w) / 2), Inches(_CONTENT_TOP), Inches(w), Inches(h)
        )
        picture.name = "souly:chart"
        if below:
            self._box(slide, "souly:note", _MARGIN, _CONTENT_TOP + h + 0.1, _CONTENT_W, below_h, below)

    @staticmethod
    def _supporting_insight(analysis: dict[str, Any]) -> str:
        insights = _dict(analysis.get("insights"))
        for item in insights.get("key_insights") or []:
            if isinstance(item, dict) and _plain(item.get("statement")):
                return _plain(item.get("statement"))
        return _plain(insights.get("summary"))

    def _insight_slides(self, section: str | None, title: str, analysis: dict[str, Any], btype: str) -> None:
        insights = _dict(analysis.get("insights"))
        key = insights.get("possible_drivers") if btype == "possible_driver" else insights.get("key_insights")
        items = [_plain(i.get("statement")) for i in (key if isinstance(key, list) else []) if isinstance(i, dict)]
        items = [i for i in items if i]
        if not items:
            message = (
                "No possible drivers were generated for this analysis."
                if btype == "possible_driver"
                else "No insights were generated for this analysis."
            )
            self._note_slide(title, section, message, verified=True)
            return
        suffix = " (possible driver — not a confirmed cause)" if btype == "possible_driver" else ""
        bullets = [f"• {item}{suffix}" for item in items[:_MAX_INSIGHTS]]
        note = (
            [_P(f"Showing {_MAX_INSIGHTS} of {len(items)} items; the rest are available in Souly.", 10, color=_MUTED)]
            if len(items) > _MAX_INSIGHTS
            else []
        )
        note_h = _height(note, _CONTENT_W) if note else 0.0
        height = _CONTENT_BOTTOM - _CONTENT_TOP - note_h
        size, pages = _text_pages(bullets, _CONTENT_W, height)
        for number, page in enumerate(pages):
            slide = self._slide()
            self._header(slide, title, section, verified=True, continued=number > 0)
            self._box(slide, "souly:body", _MARGIN, _CONTENT_TOP, _CONTENT_W, height, [_P(t, size, after=size * 0.5) for t in page])
            if note:
                self._box(slide, "souly:note", _MARGIN, _CONTENT_BOTTOM - note_h, _CONTENT_W, note_h, note)

    # -------------------------------------------------------------- tables

    def _table_slides(self, section: str | None, title: str, result: dict[str, Any], max_rows: int, lead: str = "") -> None:
        rows, _ = chart_engine.table_rows(result, max_rows)
        header = [_cell_text(name) for name in rows[0]]
        body = [[_cell_text(cell) for cell in row] for row in rows[1:]]
        if not header or not body:
            self._note_slide(title, section, " ".join(filter(None, [lead, "No rows to display."])), verified=True)
            return
        numeric = [kind in NUMERIC_TYPES for _, kind in result_columns(result)]
        # Column planning measures at the PDF's 8.5 pt; scale the slide
        # width into that unit so columns stay readable at 10 pt.
        groups = plan_table_columns(header, body, available_width=_CONTENT_W * _PT * 8.5 / _TABLE_FONT)

        limit = row_limit_note(len(body), result)
        notes = [_P(limit, 10, color=_MUTED)] if limit else []
        notes_h = _height(notes, _CONTENT_W) if notes else 0.0
        table_top = _CONTENT_TOP + _CAPTION_H
        max_h = (_CONTENT_BOTTOM - table_top - (notes_h + 0.08 if notes else 0.0)) * _PT

        slides: list[tuple[int, Any, list[float], list[int], list[float], float]] = []
        for number, group in enumerate(groups):
            # Natural widths are measured at 8.5 pt; the slide prints at 10 pt.
            natural = [_natural_width(header[c], [r[c] for r in body if c < len(r)]) for c in group.columns]
            table_w = min(_CONTENT_W, max(sum(natural) * _TABLE_FONT / 8.5 / _PT * 1.2, _TABLE_MIN_W))
            share = sum(group.widths) or 1.0
            widths = [w / share * table_w for w in group.widths]
            header_h = self._row_height([header[c] for c in group.columns], widths, bold=True)
            heights = [self._row_height([row[c] for c in group.columns], widths) for row in body]
            for page in _paginate_rows(heights, header_h, max_h):
                slides.append((number, group, widths, page, heights, header_h))

        pages_per_group = {n: sum(1 for s in slides if s[0] == n) for n in range(len(groups))}
        for position, (number, group, widths, page, heights, header_h) in enumerate(slides):
            slide = self._slide()
            self._header(slide, title, section, verified=True, continued=position > 0)
            parts = [lead] if lead else []
            if pages_per_group[number] > 1:
                parts.append(f"Rows {page[0] + 1}–{page[-1] + 1} of {len(body)}")
            if len(groups) > 1:
                own = [c for c in group.columns if not (number > 0 and c == 0)]
                if own[0] == own[-1]:
                    columns = f"Column {own[0] + 1} of {len(header)}"
                else:
                    columns = f"Columns {own[0] + 1}–{own[-1] + 1} of {len(header)}"
                if number > 0:
                    columns += f" ({header[0]} repeated for reference)"
                parts.append(columns)
            if parts:
                caption = _ellipsize(" · ".join(parts), 10, _inner(_CONTENT_W), 1)
                self._box(slide, "souly:caption", _MARGIN, _CONTENT_TOP, _CONTENT_W, _CAPTION_H, [_P(caption, 10, color=_MUTED)])

            row_heights = [header_h] + [heights[i] for i in page]
            total_w = Inches(sum(widths))
            shape = slide.shapes.add_table(
                len(row_heights), len(group.columns), Inches(_MARGIN), Inches(table_top), total_w, Emu(int(sum(row_heights) * 12700))
            )
            shape.name = "souly:table"
            table = shape.table
            table.first_row = True
            table.horz_banding = False
            emus = [int(Inches(w)) for w in widths]
            emus[-1] = int(total_w) - sum(emus[:-1])
            for j, emu in enumerate(emus):
                table.columns[j].width = Emu(emu)
            for i, row_h in enumerate(row_heights):
                table.rows[i].height = Emu(int(row_h * 12700))
            for j, c in enumerate(group.columns):
                align = PP_ALIGN.RIGHT if c < len(numeric) and numeric[c] else PP_ALIGN.LEFT
                self._cell(table.cell(0, j), header[c], bold=True, fill=_HEADER_FILL, align=align)
                for i, index in enumerate(page, start=1):
                    fill = _WHITE if i % 2 else _SURFACE
                    self._cell(table.cell(i, j), body[index][c] if c < len(body[index]) else "", bold=False, fill=fill, align=align)
            if notes:
                self._box(slide, "souly:note", _MARGIN, table_top + sum(row_heights) / _PT + 0.08, _CONTENT_W, notes_h, notes)

    @staticmethod
    def _row_height(cells: list[str], widths: list[float], bold: bool = False) -> float:
        """Estimated row height in points for the given cell texts."""
        lines = 1
        for text, width in zip(cells, widths):
            inner = (width - 2 * _CELL_PAD_X) * _PT
            lines = max(lines, _line_count(text, _TABLE_FONT, inner, bold))
        return lines * _TABLE_FONT * _LINE + 2 * _CELL_PAD_Y * _PT + 2

    @staticmethod
    def _cell(cell, text: str, *, bold: bool, fill: RGBColor, align) -> None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill
        cell.margin_left = cell.margin_right = Inches(_CELL_PAD_X)
        cell.margin_top = cell.margin_bottom = Inches(_CELL_PAD_Y)
        cell.vertical_anchor = MSO_ANCHOR.TOP
        frame = cell.text_frame
        frame.word_wrap = True
        para = frame.paragraphs[0]
        para.alignment = align
        run = para.add_run()
        run.text = text
        run.font.size = Pt(_TABLE_FONT)
        run.font.bold = bold
        run.font.color.rgb = _TEXT

    # ---------------------------------------------------- closing & footer

    def _closing(self) -> None:
        spec = [
            _P("Thank you", 30, True, align=PP_ALIGN.CENTER, after=12),
            _P(
                "\"Verified\" means the analysis passed Souly's SQL validation and execution pipeline. "
                "Possible drivers are associations, not confirmed causes.",
                11,
                color=_MUTED,
                align=PP_ALIGN.CENTER,
                after=10,
            ),
            _P("Powered by Souly AI", 12, True, _ACCENT, PP_ALIGN.CENTER),
        ]
        height = _height(spec, 10.9)
        self._box(self._slide(), "souly:closing", 1.2, (_SLIDE_H - height) / 2 - 0.2, 10.9, height, spec)

    def _footers(self, payload: dict[str, Any]) -> None:
        """Every slide after the cover: report name and source on the left,
        "n / N" on the right, under a thin rule."""
        name = _plain(payload.get("name")) or "Untitled Report"
        source = _plain(payload.get("source_label"))
        suffix = f" · Source: {source}" if source else ""
        page_w = 1.2
        text_w = _inner(_CONTENT_W - page_w)
        if _width(suffix, 9) > text_w * 0.6:
            footer = _ellipsize(name + suffix, 9, text_w, 1)
        else:
            footer = _ellipsize(name, 9, text_w, 1, suffix=suffix)
        slides = list(self._prs.slides)
        total = len(slides)
        for number, slide in enumerate(slides, start=1):
            if number == 1:
                continue
            rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(_MARGIN), Inches(_RULE_Y), Inches(_CONTENT_W), Pt(0.75))
            rule.name = "souly:rule"
            rule.fill.solid()
            rule.fill.fore_color.rgb = _BORDER
            rule.line.fill.background()
            rule.shadow.inherit = False
            self._box(slide, "souly:footer", _MARGIN, _FOOTER_Y, _CONTENT_W - page_w, _FOOTER_H, [_P(footer, 9, color=_SUBTLE)])
            self._box(
                slide,
                "souly:page",
                _SLIDE_W - _MARGIN - page_w,
                _FOOTER_Y,
                page_w,
                _FOOTER_H,
                [_P(f"{number} / {total}", 9, color=_SUBTLE, align=PP_ALIGN.RIGHT)],
            )
