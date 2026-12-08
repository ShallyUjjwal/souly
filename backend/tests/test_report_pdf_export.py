"""PDF export hardening (Phase 3).

Renders representative and adversarial report payloads -- the exact
ReportDetail shape the export service hands the renderer -- and checks the
document that comes out: user text is escaped (never interpreted as
ReportLab markup), Unicode survives, the executive summary falls back
correctly, every chart series is drawn, wide/long tables stay readable and
communicate their limits, KPIs show the metric the author chose, headings
stay with their content, and the download is named after the report and is
only reachable from the owning workspace.
"""

from __future__ import annotations

import re
import uuid
import zlib

import pytest

from app.main import app
from app.models import Report, ReportExport
from app.reports.distribution_router import get_export_storage
from app.reports.distribution_service import ReportExportService
from app.reports.rendering import charts
from app.reports.rendering.pdf_renderer import ReportPdfRenderer, plan_table_columns
from app.services.ingestion_service import DatasetIngestionService
from app.storage.files import LocalFileStorage
from tests.test_auth_workspaces import (  # noqa: F401  (auth_enabled is a fixture)
    _context,
    _dataset,
    _use,
    _user_workspace,
    auth_enabled,
)
from tests.test_report_builder_hardening import _completed_analysis
from tests.test_report_distribution import api, pdf_text, pdf_words  # noqa: F401  (api is a fixture)

# ---------------------------------------------------------------- helpers

INJECTION = '<b>bold?</b> Revenue < 5 & growth > 3 <font size=40 color=red>BIG</font> <img src="C:/Windows/win.ini"/> <unclosed'
UNICODE = "Résumé — naïve café · €1,200 · ₹950 · ≥ 3% → growth · Ελληνικά · Кириллица"


@pytest.fixture()
def tmp_storage(tmp_path):
    storage = LocalFileStorage(root=str(tmp_path / "exports"))
    app.dependency_overrides[get_export_storage] = lambda: storage
    yield storage
    app.dependency_overrides.pop(get_export_storage, None)


def _analysis(question, columns, rows, *, viz=None, insights=None, row_count=None, truncated=False):
    return {
        "analysis_id": str(uuid.uuid4()),
        "status": "completed",
        "question": question,
        "analysis_type": "aggregation",
        "result": {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows) if row_count is None else row_count,
            "truncated": truncated,
        },
        "visualization": {"primary": {"type": viz}} if viz else None,
        "insights": insights,
    }


def _block(block_type, *, section=None, title=None, content=None, analysis=None, configuration=None):
    return {
        "id": str(uuid.uuid4()),
        "block_type": block_type,
        "section_id": section,
        "analysis_id": analysis["analysis_id"] if analysis else None,
        "analysis_available": analysis is not None,
        "analysis": analysis,
        "title": title,
        "content": content,
        "configuration": configuration,
    }


def _payload(blocks, sections=(), **extra):
    return {
        "name": extra.pop("name", "Export Check"),
        "description": extra.pop("description", None),
        "source_label": extra.pop("source_label", "sales.csv"),
        "executive_summary": extra.pop("executive_summary", None),
        "sections": list(sections),
        "blocks": list(blocks),
        **extra,
    }


def _section(title, position, description=None):
    return {"id": str(uuid.uuid4()), "title": title, "description": description, "position": position}


def _streams(data: bytes) -> list[bytes]:
    out = []
    for raw in re.findall(rb"stream\r?\n(.*?)endstream", data, re.DOTALL):
        raw = raw.strip(b"\r\n")
        try:
            import base64

            raw = base64.a85decode(raw, adobe=True)
        except ValueError:
            pass
        try:
            out.append(zlib.decompress(raw))
        except zlib.error:
            continue
    return out


def pdf_pages(data: bytes) -> list[str]:
    """Each page's decoded content stream, in page order (Kids order)."""
    objects = {
        int(m.group(1)): m.group(2)
        for m in re.finditer(rb"(\d+) 0 obj\r?\n(.*?)endobj", data, re.DOTALL)
    }
    kids: list[int] = []
    for body in objects.values():
        if re.search(rb"/Type /Pages\b", body):
            kids = [int(k) for k in re.findall(rb"(\d+) 0 R", re.search(rb"/Kids \[(.*?)\]", body, re.S).group(1))]
            break
    pages = []
    for kid in kids:
        content_ref = int(re.search(rb"/Contents (\d+) 0 R", objects[kid]).group(1))
        streams = _streams(objects[content_ref])
        pages.append(streams[0].decode("latin-1", errors="ignore") if streams else "")
    return pages


_PDF_STRING = re.compile(r"\(((?:\\.|[^\\)])*)\)\s*Tj")


def _unescape(text: str) -> str:
    return re.sub(r"\\([()\\])", r"\1", text)


def _page_words(data: bytes) -> list[str]:
    """The text each page draws, joined in drawing order without whitespace.
    ReportLab draws escaped entities (&lt; &amp; ...) as separate fragments,
    so matching must happen on the joined text, not on single strings."""
    return ["".join(_unescape(s) for s in _PDF_STRING.findall(page)).replace(" ", "") for page in pdf_pages(data)]


def visible_words(data: bytes) -> str:
    return "".join(_page_words(data))


def _squash(text: str) -> str:
    return text.replace(" ", "")


def _unicode_mapped(data: bytes) -> set[int]:
    """Every code point some embedded font maps through its ToUnicode CMap."""
    mapped: set[int] = set()
    for stream in _streams(data):
        if b"begincmap" not in stream:
            continue
        for hexes in re.findall(rb"<[0-9A-Fa-f]+>\s*<([0-9A-Fa-f]+)>", stream):
            mapped.add(int(hexes, 16))
    return mapped


def _image_count(data: bytes) -> int:
    return len(re.findall(rb"/Subtype /Image", data))


MULTI_SERIES = _analysis(
    "Revenue, cost and profit by quarter",
    [
        {"name": "quarter", "type": "string"},
        {"name": "revenue", "type": "numeric"},
        {"name": "cost", "type": "numeric"},
        {"name": "profit", "type": "numeric"},
    ],
    [
        {"quarter": "Q1", "revenue": 1200, "cost": 800, "profit": 400},
        {"quarter": "Q2", "revenue": 1500, "cost": 900, "profit": 600},
        {"quarter": "Q3", "revenue": 900, "cost": 950, "profit": -50},
        {"quarter": "Q4", "revenue": 2100, "cost": 1100, "profit": 1000},
    ],
    viz="bar",
)
TOTALS = _analysis(
    "What are total revenue and orders?",
    [{"name": "total_revenue", "type": "numeric"}, {"name": "order_count", "type": "integer"}],
    [{"total_revenue": "1250000.5", "order_count": 4821}],
)


# --------------------------------------------------------- text & escaping


def test_user_text_is_printed_literally_never_interpreted_as_markup():
    special = _analysis(
        "Revenue by band <script>",
        [{"name": "band <tier>", "type": "string"}, {"name": "revenue & cost", "type": "numeric"}],
        [{"band <tier>": "$0-$50 <b>x</b>", "revenue & cost": 300}, {"band <tier>": "A & B", "revenue & cost": 200}],
    )
    insights = {"key_insights": [{"statement": "<i>North</i> & South > West"}], "possible_drivers": []}
    section = _section(INJECTION, 0, INJECTION)
    payload = _payload(
        [
            _block("text", content={"body": INJECTION, "variant": "executive_summary"}),
            _block("title", section=section["id"], content={"text": INJECTION}),
            _block("text", section=section["id"], content={"body": INJECTION + "\nsecond line"}),
            _block("table", section=section["id"], title=INJECTION, analysis=special),
            _block("insight", section=section["id"], analysis={**special, "insights": insights}),
        ],
        [section],
        name=INJECTION,
        description=INJECTION,
        source_label="evil <src> & co",
    )

    data = ReportPdfRenderer().render(payload)  # must not raise

    words = visible_words(data)
    # The literal characters reach the page; nothing became bold/huge/an image.
    assert words.count(_squash("<b>bold?</b> Revenue < 5 & growth > 3 <font size=40 color=red>BIG</font>")) >= 6
    assert words.count(_squash('<img src="C:/Windows/win.ini"/> <unclosed')) >= 5
    assert _squash("$0-$50 <b>x</b>") in words and "A&B" in words
    assert "band<tier>" in words and "revenue&cost" in words
    assert _squash("<i>North</i> & South > West") in words
    assert _squash("evil <src> & co") in words
    assert _image_count(data) == 0  # no <img> was ever loaded from disk

    # Escaped tags are drawn in the regular font: no <b> switched to bold,
    # no <font size=40> changed the size.
    only_text = ReportPdfRenderer().render(_payload([_block("text", content={"body": INJECTION})]))
    page = pdf_pages(only_text)[1].split("ET", 1)[1]  # skip the canvas's own default-font setup
    assert len(set(re.findall(r"/(F\d+)(?:\+\d+)? [\d.]+ Tf", page))) == 1
    assert not re.search(r"/F\d+(?:\+\d+)? 40 Tf", page)


def test_unicode_text_is_embedded_with_a_unicode_font():
    payload = _payload(
        [_block("text", content={"body": UNICODE})],
        name="Résumé ₹ Ελληνικά",
        description=UNICODE,
    )

    data = ReportPdfRenderer().render(payload)

    mapped = _unicode_mapped(data)
    for char in "éï€₹≥→ΕλКи—·":
        assert ord(char) in mapped, f"{char!r} has no glyph mapping in the PDF"
    assert b"DejaVuSans" in data


def test_long_paragraphs_flow_across_pages_without_losing_text():
    long_text = " ".join(f"Sentence {i} keeps the paragraph flowing onto another page." for i in range(400))
    data = ReportPdfRenderer().render(_payload([_block("text", content={"body": long_text})]))

    words = pdf_words(data)
    assert len(pdf_pages(data)) >= 4  # cover + several pages of text
    for i in (0, 199, 399):
        assert f"Sentence{i}keeps" in words


def test_unbroken_long_names_and_titles_do_not_break_rendering():
    long_word = "Averyveryverylongunbrokenreportnamewithoutanyspaces" * 6
    section = _section(long_word, 0)
    data = ReportPdfRenderer().render(
        _payload(
            [_block("table", section=section["id"], title=long_word, analysis=MULTI_SERIES)],
            [section],
            name=long_word,
        )
    )
    assert pdf_words(data).count(long_word[:40]) >= 2


# ------------------------------------------------------- executive summary


def test_persisted_executive_summary_is_printed_once_before_sections():
    section = _section("Revenue", 0)
    payload = _payload(
        [
            _block("text", section=section["id"], content={"body": "Body text."}),
            _block("text", content={"body": "Persisted summary.", "variant": "executive_summary"}),
            _block("text", content={"body": "Older duplicate.", "variant": "executive_summary"}),
        ],
        [section],
        executive_summary="Deterministic fallback.",
    )
    words = pdf_words(ReportPdfRenderer().render(payload))
    assert words.count("EXECUTIVESUMMARY") == 1
    assert words.count("Persistedsummary.") == 1
    assert "Olderduplicate" not in words
    assert "Deterministicfallback" not in words
    assert words.index("Persistedsummary.") < words.index("Bodytext.")


def test_executive_summary_falls_back_to_the_report_summary():
    data = ReportPdfRenderer().render(
        _payload([_block("kpi", analysis=TOTALS, configuration={"metric": "order_count"})], executive_summary="Revenue was 1,000.")
    )
    words = pdf_words(data)
    assert words.count("EXECUTIVESUMMARY") == 1
    assert words.count("Revenuewas1,000.") == 1


def test_blank_persisted_summary_uses_the_fallback():
    data = ReportPdfRenderer().render(
        _payload(
            [_block("text", content={"body": "   ", "variant": "executive_summary"})],
            executive_summary="Fallback summary text.",
        )
    )
    assert pdf_words(data).count("Fallbacksummarytext.") == 1


def test_no_summary_at_all_prints_no_empty_summary_heading():
    data = ReportPdfRenderer().render(_payload([_block("text", content={"body": "Only text."})]))
    assert "EXECUTIVESUMMARY" not in pdf_words(data)


# ------------------------------------------------------------------ charts


def test_chart_draws_every_numeric_series_with_a_legend():
    chart = charts.render_chart(MULTI_SERIES["result"], "bar")
    assert chart is not None
    assert chart.series == ["revenue", "cost", "profit"]
    assert chart.legend is True
    assert chart.plotted_points == 4 and chart.total_points == 4
    assert chart.notes == []


def test_line_chart_draws_every_series():
    trend = _analysis(
        "Monthly revenue and orders",
        [{"name": "month", "type": "date"}, {"name": "revenue", "type": "numeric"}, {"name": "orders", "type": "integer"}],
        [{"month": f"2026-{m:02d}-01", "revenue": 1000 + m * 120, "orders": 40 + m} for m in range(1, 13)],
        viz="line",
    )
    chart = charts.render_chart(trend["result"], "line")
    assert chart.series == ["revenue", "orders"]
    assert chart.x_label == "month"


def test_chart_point_limit_is_communicated_in_the_document():
    many = _analysis(
        "Revenue by store",
        [{"name": "store", "type": "string"}, {"name": "revenue", "type": "numeric"}],
        [{"store": f"Store {i:03d}", "revenue": 100 + i} for i in range(80)],
        viz="bar",
    )
    chart = charts.render_chart(many["result"], "bar")
    assert chart.plotted_points < 80 and chart.total_points == 80
    assert any(f"first {chart.plotted_points} of 80" in note for note in chart.notes)

    words = pdf_words(ReportPdfRenderer().render(_payload([_block("chart", analysis=many)])))
    assert f"Chartshowsthefirst{chart.plotted_points}of80rows" in words


def test_malformed_chart_data_never_crashes_the_export():
    malformed = {
        "analysis_id": str(uuid.uuid4()),
        "status": "completed",
        "question": "Malformed chart data",
        "result": {
            "columns": [{"type": "numeric"}, {"name": "label", "type": "string"}, "not-a-column", {"name": "value", "type": "numeric"}],
            "rows": [None, ["a", 1], {"label": "x", "value": "not a number"}, {"label": "y", "value": 3}],
            "row_count": 4,
            "truncated": False,
        },
        "visualization": {"primary": {"type": "bar"}},
    }
    chart = charts.render_chart(malformed["result"], "bar")
    assert chart is not None and chart.plotted_points == 1
    assert any("3 rows" in note for note in chart.notes)

    data = ReportPdfRenderer().render(
        _payload([_block("chart", analysis=malformed), _block("kpi", analysis=malformed), _block("table", analysis=malformed)])
    )
    assert data.startswith(b"%PDF-")


def test_chart_with_no_rows_or_no_numbers_says_so():
    empty = _analysis("Nothing here", [{"name": "region", "type": "string"}, {"name": "revenue", "type": "numeric"}], [], viz="bar")
    words = pdf_words(ReportPdfRenderer().render(_payload([_block("chart", analysis=empty)])))
    assert "Thisanalysisproducednoresultrows." in words


def test_chart_labels_are_literal_text_not_mathtext():
    bands = _analysis(
        "Revenue by price band",
        [{"name": "band", "type": "string"}, {"name": "revenue", "type": "numeric"}],
        [{"band": "$0-$50", "revenue": 300}, {"band": "$50-$100", "revenue": 500}],
        viz="bar",
    )
    with charts.chart_style():
        figure, info = charts.build_figure(bands["result"], "bar")
        figure.canvas.draw()
        labels = figure.axes[0].get_xticklabels()
    assert [label.get_text() for label in labels] == ["$0-$50", "$50-$100"]
    assert not any(label.get_parse_math() for label in labels)


# ------------------------------------------------------------------ tables


def test_wide_tables_are_split_into_readable_column_groups():
    header = [f"attribute_column_{i:02d}" for i in range(16)]
    rows = [[f"value {r}-{i}" for i in range(16)] for r in range(3)]
    groups = plan_table_columns(header, rows, available_width=500.0)

    assert len(groups) > 1
    for group in groups:
        assert sum(group.widths) <= 500.0 + 0.01
        assert min(group.widths) >= 60  # every column readable, nothing squeezed
    # Every column is shown exactly once; later groups repeat the first column.
    shown = [i for group in groups for i in group.columns if not (i == 0 and group is not groups[0])]
    assert shown == list(range(16))
    assert all(group.columns[0] == 0 for group in groups)


def test_wide_table_pdf_labels_each_column_group():
    wide = _analysis(
        "Customer detail export",
        [{"name": f"attribute_column_{i:02d}", "type": "string"} for i in range(16)],
        [{f"attribute_column_{i:02d}": f"v{r}-{i}" for i in range(16)} for r in range(4)],
    )
    words = pdf_words(ReportPdfRenderer().render(_payload([_block("table", analysis=wide)])))
    assert "Columns1to" in words and "of16" in words
    for i in range(16):
        assert f"attribute_column_{i:02d}" in words


def test_long_tables_repeat_headers_and_state_the_row_limit():
    long_table = _analysis(
        "Orders by customer",
        [{"name": "customer", "type": "string"}, {"name": "orders", "type": "integer"}],
        [{"customer": f"Customer {i:04d}", "orders": i} for i in range(500)],
        truncated=True,
    )
    data = ReportPdfRenderer().render(_payload([_block("table", analysis=long_table)]))
    pages = _page_words(data)
    table_pages = [p for p in pages if "Customer0001" in p or "Customer0050" in p or "Customer0099" in p]
    assert len(table_pages) >= 2
    assert all("customerorders" in p for p in table_pages)  # header on every page
    words = pdf_words(data)
    assert "Showingthefirst100of500rows." in words
    assert "Customer0099" in words and "Customer0100" not in words
    assert "rowlimit" in words  # the stored result itself was capped


def test_truncated_result_is_communicated_even_when_every_stored_row_fits():
    capped = _analysis(
        "Top customers",
        [{"name": "customer", "type": "string"}, {"name": "orders", "type": "integer"}],
        [{"customer": f"C{i}", "orders": i} for i in range(5)],
        truncated=True,
    )
    words = pdf_words(ReportPdfRenderer().render(_payload([_block("table", analysis=capped)])))
    assert "rowlimit" in words


def test_table_values_are_exact_not_rounded():
    exact = _analysis(
        "Exact values",
        [{"name": "zip", "type": "string"}, {"name": "amount", "type": "numeric"}, {"name": "rate", "type": "numeric"}],
        [{"zip": "00710", "amount": "1250000.5", "rate": 0.3125}],
    )
    words = pdf_words(ReportPdfRenderer().render(_payload([_block("table", analysis=exact)])))
    assert "1,250,000.5" in words
    assert "0.3125" in words
    assert "00710" in words  # text columns are never reformatted
    assert "1.3M" not in words


# -------------------------------------------------------------------- KPIs


@pytest.mark.parametrize(
    ("configuration", "expected", "absent"),
    [
        ({"metric": "order_count"}, ["ORDER_COUNT", "4,821"], ["1,250,000.5"]),
        ({"metric": "total_revenue"}, ["TOTAL_REVENUE", "1,250,000.5"], ["4,821"]),
    ],
)
def test_kpi_shows_the_metric_the_author_chose(configuration, expected, absent):
    words = pdf_words(ReportPdfRenderer().render(_payload([_block("kpi", analysis=TOTALS, configuration=configuration)])))
    for value in expected:
        assert value in words
    for value in absent:
        assert value not in words


def test_many_kpi_blocks_all_render_with_their_own_values():
    blocks = [
        _block(
            "kpi",
            analysis=_analysis(f"KPI {i}?", [{"name": f"metric_{i}", "type": "integer"}], [{f"metric_{i}": 1000 + i}]),
        )
        for i in range(7)
    ]
    words = pdf_words(ReportPdfRenderer().render(_payload(blocks)))
    for i in range(7):
        assert f"METRIC_{i}" in words and f"1,00{i}" in words


def test_kpi_values_are_exact_and_unavailable_kpis_say_so():
    margin = _analysis("Average margin?", [{"name": "avg_margin_pct", "type": "numeric"}], [{"avg_margin_pct": 0.3125}])
    severed = _block("kpi", title="Severed KPI")
    words = pdf_words(ReportPdfRenderer().render(_payload([_block("kpi", analysis=margin), severed])))
    assert "0.3125" in words
    assert "Analysisunavailable" in words


# ------------------------------------------------------------------ layout


def _filler(n):
    return [_block("text", content={"body": f"Filler line {i}."}) for i in range(n)]


@pytest.mark.parametrize("filler", range(20, 44, 2))
def test_section_heading_stays_on_the_page_with_its_chart(filler):
    section = _section("Trend section", 0)
    blocks = _filler(filler) + [_block("chart", section=section["id"], title="Quarterly chart", analysis=MULTI_SERIES)]
    pages = pdf_pages(ReportPdfRenderer().render(_payload(blocks, [section])))
    heading_page = next(p for p in pages if "(Trend section) Tj" in p)
    assert "(Quarterly chart) Tj" in heading_page
    assert " Do" in heading_page.split("(Quarterly chart) Tj", 1)[1]  # the image follows on the same page


@pytest.mark.parametrize("filler", range(20, 44, 2))
def test_table_heading_stays_on_the_page_with_its_first_rows(filler):
    section = _section("Detail section", 0)
    blocks = _filler(filler) + [_block("table", section=section["id"], title="Quarter table", analysis=MULTI_SERIES)]
    pages = _page_words(ReportPdfRenderer().render(_payload(blocks, [section])))
    heading_page = next(p for p in pages if "Detailsection" in p)
    assert "Quartertable" in heading_page
    assert "Q1" in heading_page.split("Quartertable", 1)[1]


def test_footer_has_page_x_of_y_and_a_shortened_long_title():
    long_name = "Quarterly business review " * 8
    section = _section("Text", 0)
    blocks = [_block("text", section=section["id"], content={"body": "Filler. " * 900})]
    data = ReportPdfRenderer().render(_payload(blocks, [section], name=long_name))
    pages = _page_words(data)
    total = len(pages)
    assert total >= 3
    for number, page in enumerate(pages, start=1):
        assert f"Page{number}of{total}" in page
    footer_titles = re.findall(r"\(([^()]*?)\) Tj", pdf_pages(data)[1])
    assert not any(t.strip() == long_name.strip() for t in footer_titles)


# ------------------------------------------------- export through the service


def test_pdf_export_matches_the_saved_report(api, db_session, tmp_storage):  # noqa: F811
    dataset = DatasetIngestionService(db_session).ingest("sales.csv", b"region,revenue\nNorth,100\n")
    totals = _completed_analysis(
        db_session,
        dataset.id,
        "What are total revenue and orders?",
        [{"name": "total_revenue", "type": "numeric"}, {"name": "order_count", "type": "integer"}],
        [{"total_revenue": "1250000.5", "order_count": 4821}],
    )
    quarters = _completed_analysis(
        db_session,
        dataset.id,
        "Revenue and cost by quarter",
        [{"name": "quarter", "type": "string"}, {"name": "revenue", "type": "numeric"}, {"name": "cost", "type": "numeric"}],
        [{"quarter": f"Q{i}", "revenue": 1000 * i + 7, "cost": 500 * i + 3} for i in range(1, 5)],
    )
    report = api.post("/reports", json={"dataset_id": str(dataset.id), "name": "Board Pack <Q3> & More"}).json()
    rid = report["id"]
    first = api.post(f"/reports/{rid}/sections", json={"title": "Zeta section"}).json()
    second = api.post(f"/reports/{rid}/sections", json={"title": "Alpha section"}).json()
    for body in (
        {"block_type": "kpi", "analysis_id": str(totals.id), "section_id": first["id"], "configuration": {"metric": "order_count"}},
        {"block_type": "chart", "analysis_id": str(quarters.id), "section_id": first["id"]},
        {"block_type": "text", "section_id": second["id"], "content": {"body": "Narrative <b>kept</b> literally."}},
        {"block_type": "table", "analysis_id": str(quarters.id), "section_id": second["id"]},
        {"block_type": "text", "content": {"body": "Persisted summary.", "variant": "executive_summary"}},
    ):
        res = api.post(f"/reports/{rid}/blocks", json=body)
        assert res.status_code == 201, res.text
    reorder = api.post(f"/reports/{rid}/sections/reorder", json={"section_ids": [second["id"], first["id"]]})
    assert reorder.status_code == 200, reorder.text

    record = ReportExportService(db_session, storage=tmp_storage).export(rid, "pdf")
    assert record.status == "completed", record.error_message
    data = tmp_storage.read(record.file_path)
    text, words = pdf_text(data), visible_words(data)

    assert "BoardPack<Q3>&More" in words
    assert "Narrative<b>kept</b>literally." in words
    assert words.count("Persistedsummary.") == 1
    assert words.index("Persistedsummary.") < words.index("Alphasection") < words.index("Zetasection")
    assert "ORDER_COUNT" in words and "4,821" in words
    assert "1,250,000.5" not in words  # the unchosen metric is not shown
    for i in range(1, 5):
        assert f"Q{i}" in words and f"{1000 * i + 7:,}" in words and f"{500 * i + 3:,}" in words
    source = api.get(f"/reports/{rid}").json()["source_label"]
    assert f"Source:{source}".replace(" ", "") in words
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text)  # no internal ids
    assert _image_count(data) == 1  # exactly the one chart


# ------------------------------------------------------------------ download


@pytest.mark.parametrize(
    ("name", "ascii_name", "utf8_name"),
    [
        ("Q3 Board Pack", "Q3-Board-Pack", "Q3-Board-Pack"),
        ('Q3: "North" / South', "Q3-North-South", "Q3-North-South"),
        ("Résumé — Q3 ₹ Report", "Resume-Q3-Report", "R%C3%A9sum%C3%A9-Q3-Report"),
        ("Bad\r\nX-Injected: 1", "Bad-X-Injected-1", "Bad-X-Injected-1"),
        ("<<>>", "report", "report"),
    ],
)
def test_download_is_named_after_the_report_and_date(api, db_session, tmp_storage, name, ascii_name, utf8_name):  # noqa: F811
    dataset = DatasetIngestionService(db_session).ingest("sales.csv", b"region,revenue\nNorth,100\n")
    report = api.post("/reports", json={"dataset_id": str(dataset.id), "name": name}).json()
    record = ReportExportService(db_session, storage=tmp_storage).export(report["id"], "pdf")
    res = api.get(f"/reports/{report['id']}/exports/{record.id}")
    assert res.status_code == 200
    day = record.created_at.strftime("%Y-%m-%d")
    assert res.headers["content-disposition"] == (
        f"attachment; filename=\"{ascii_name}-{day}.pdf\"; filename*=UTF-8''{utf8_name}-{day}.pdf"
    )
    assert res.content.startswith(b"%PDF-")


def test_other_workspace_cannot_export_list_or_download(auth_enabled, client, db_session, tmp_storage):  # noqa: F811
    user_a, ws_a = _user_workspace(db_session, "alice")
    user_b, ws_b = _user_workspace(db_session, "bob")
    report_a = Report(dataset_id=_dataset(db_session, user_a, ws_a).id, name="Alice report", status="draft")
    report_b = Report(dataset_id=_dataset(db_session, user_b, ws_b).id, name="Bob report", status="draft")
    db_session.add_all([report_a, report_b])
    db_session.commit()

    _use(client, _context(user_a, ws_a))
    created = client.post(f"/reports/{report_a.id}/export", json={"format": "pdf"})
    assert created.status_code == 201, created.text
    export_id = created.json()["id"]
    assert client.get(f"/reports/{report_a.id}/exports/{export_id}").status_code == 200

    _use(client, _context(user_b, ws_b))
    attempts = [
        client.post(f"/reports/{report_a.id}/export", json={"format": "pdf"}),
        client.get(f"/reports/{report_a.id}/exports"),
        client.get(f"/reports/{report_a.id}/exports/{export_id}"),
        # B's own report path cannot be used to fetch A's export either.
        client.get(f"/reports/{report_b.id}/exports/{export_id}"),
    ]
    assert [a.status_code for a in attempts] == [404] * len(attempts)
    assert not any(a.content.startswith(b"%PDF-") for a in attempts)
    db_session.expire_all()
    assert db_session.query(ReportExport).filter_by(report_id=report_a.id).count() == 1
