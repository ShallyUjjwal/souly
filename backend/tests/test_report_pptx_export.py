"""PPTX export hardening (Phase 4).

Renders representative and adversarial report payloads -- the exact
ReportDetail shape the export service hands the renderer -- and checks the
deck that comes out: every KPI is shown with the metric the author chose,
charts carry their notes, long and wide tables are split across slides with
repeated headers and stated limits, text never runs off a slide, section
titles label their slides, there are no blank slides, the summary falls back
correctly, and every slide after the cover has a source footer and a slide
number. Through the service, the download is named after the report and is
only reachable from the owning workspace.
"""

from __future__ import annotations

import io
import re

import pytest
from pptx import Presentation
from pptx.util import Emu

from app.models import Report, ReportExport
from app.reports.distribution_service import ReportExportService
from app.reports.rendering.pptx_renderer import ReportPptxRenderer
from app.services.ingestion_service import DatasetIngestionService
from tests.test_auth_workspaces import (  # noqa: F401  (auth_enabled is a fixture)
    _context,
    _dataset,
    _use,
    _user_workspace,
    auth_enabled,
)
from tests.test_report_builder_hardening import _completed_analysis
from tests.test_report_distribution import api  # noqa: F401  (fixture)
from tests.test_report_pdf_export import (  # noqa: F401  (tmp_storage is a fixture)
    INJECTION,
    MULTI_SERIES,
    TOTALS,
    UNICODE,
    _analysis,
    _block,
    _payload,
    _section,
    tmp_storage,
)

SLIDE_W = Emu(12192000)  # 13.333 in
SLIDE_H = Emu(6858000)  # 7.5 in
FOOTER_TOP = int(6.8 * 914400)

# ---------------------------------------------------------------- helpers


def _deck(payload):
    return Presentation(io.BytesIO(ReportPptxRenderer().render(payload)))


def _shape_text(shape) -> str:
    if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        return shape.text_frame.text
    if getattr(shape, "has_table", False) and shape.has_table:
        return "\n".join(cell.text for row in shape.table.rows for cell in row.cells)
    return ""


def _slide_text(slide) -> str:
    return "\n".join(_shape_text(s) for s in slide.shapes)


def _named(slide, name):
    return [s for s in slide.shapes if s.name == name]


def _tables(slide):
    return [s.table for s in slide.shapes if getattr(s, "has_table", False) and s.has_table]


def _table_rows(table) -> list[list[str]]:
    return [[cell.text for cell in row.cells] for row in table.rows]


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _kpi_slides(deck):
    return [s for s in deck.slides if _named(s, "souly:kpi")]


def _many_kpis(count):
    return [
        _block(
            "kpi",
            title=f"KPI {i}",
            analysis=_analysis(f"KPI {i}?", [{"name": f"metric_{i}", "type": "integer"}], [{f"metric_{i}": 1000 + i}]),
        )
        for i in range(count)
    ]


def _wide_table(columns=16, rows=4):
    return _analysis(
        "Customer detail export",
        [{"name": f"attribute_column_{c:02d}", "type": "string"} for c in range(columns)],
        [{f"attribute_column_{c:02d}": f"value {r}-{c}" for c in range(columns)} for r in range(rows)],
    )


def _long_table(rows, **extra):
    return _analysis(
        "Orders by customer",
        [{"name": "customer", "type": "string"}, {"name": "orders", "type": "integer"}, {"name": "revenue", "type": "numeric"}],
        [{"customer": f"Customer {i:03d}", "orders": i, "revenue": f"{i * 1000}.25"} for i in range(rows)],
        **extra,
    )


# -------------------------------------------------------------------- KPIs


def test_every_kpi_is_shown_across_slides_in_block_order():
    narrative = _block("text", title="Context", content={"body": "Narrative before the KPIs."})
    deck = _deck(_payload([narrative] + _many_kpis(8)))
    kpi_slides = _kpi_slides(deck)
    assert len(kpi_slides) == 2  # 6 + 2, nothing dropped
    joined = "\n".join(_slide_text(s) for s in kpi_slides)
    for i in range(8):
        assert f"METRIC_{i} · ✓ VERIFIED" in joined
        assert f"1,00{i}" in joined
    assert "Showing 3 of" not in joined
    assert "KPIs 1–6 of 8" in _slide_text(kpi_slides[0])
    assert "KPIs 7–8 of 8" in _slide_text(kpi_slides[1])
    assert all(len(_named(s, "souly:kpi")) <= 6 for s in kpi_slides)
    assert "KPI 7 of 7" in _slide_text(_kpi_slides(_deck(_payload(_many_kpis(7))))[1])
    # The narrative block came first in the report, so it comes first here.
    texts = [_slide_text(s) for s in deck.slides]
    narrative_at = next(i for i, t in enumerate(texts) if "Narrative before the KPIs." in t)
    assert narrative_at < deck.slides.index(kpi_slides[0])


@pytest.mark.parametrize(
    ("configuration", "content", "expected", "absent"),
    [
        ({"metric": "order_count"}, None, ["ORDER_COUNT · ✓ VERIFIED", "4,821"], ["1,250,000.5"]),
        ({"metric": "total_revenue"}, None, ["TOTAL_REVENUE · ✓ VERIFIED", "1,250,000.5"], ["4,821"]),
        ({"metric": "total_revenue"}, {"kpi_label": "Net revenue"}, ["NET REVENUE · ✓ VERIFIED", "1,250,000.5"], ["4,821"]),
        (None, None, ["VALUE · UNSUPPORTED", "—", "Several verified values; no metric was chosen."], ["4,821", "1,250,000.5"]),
    ],
)
def test_kpi_shows_the_metric_the_author_chose(configuration, content, expected, absent):
    block = _block("kpi", analysis=TOTALS, configuration=configuration, content=content)
    text = _slide_text(_kpi_slides(_deck(_payload([block])))[0])
    for value in expected:
        assert value in text
    for value in absent:
        assert value not in text


def test_kpi_values_are_exact_and_unavailable_kpis_say_so():
    margin = _analysis("Average margin?", [{"name": "avg_margin_pct", "type": "numeric"}], [{"avg_margin_pct": 0.3125}])
    severed = _block("kpi", title="Severed KPI")
    text = _slide_text(_kpi_slides(_deck(_payload([_block("kpi", analysis=margin), severed])))[0])
    assert "0.3125" in text
    assert "KPI · UNAVAILABLE" in text and "Analysis unavailable" in text


def test_long_kpi_values_and_captions_stay_inside_their_card():
    long_value = _analysis(
        "A very long question about the total number of distinct customers across every region " * 3,
        [{"name": "a_very_long_metric_column_name_for_distinct_customers", "type": "numeric"}],
        [{"a_very_long_metric_column_name_for_distinct_customers": "123456789012345.123456"}],
    )
    deck = _deck(_payload([_block("kpi", analysis=long_value)]))
    card = _named(_kpi_slides(deck)[0], "souly:kpi")[0]
    assert "123,456,789,012,345.123456" in card.text_frame.text  # exact, never compacted
    sizes = [run.font.size.pt for p in card.text_frame.paragraphs for run in p.runs if run.font.size]
    assert max(sizes) <= 36


# ------------------------------------------------------------------ charts


def test_chart_slide_draws_the_chart_with_its_title_and_verified_marker():
    deck = _deck(_payload([_block("chart", title="Quarterly chart", analysis=MULTI_SERIES)]))
    slide = next(s for s in deck.slides if "Quarterly chart" in _slide_text(s))
    pictures = [s for s in slide.shapes if s.shape_type == 13]  # MSO_SHAPE_TYPE.PICTURE
    assert len(pictures) == 1
    assert "Verified analysis" in _slide_text(slide)


def test_chart_point_limit_note_is_shown_on_the_slide():
    many = _analysis(
        "Revenue by store",
        [{"name": "store", "type": "string"}, {"name": "revenue", "type": "numeric"}],
        [{"store": f"Store {i:02d}", "revenue": i * 10} for i in range(45)],
        viz="bar",
    )
    deck = _deck(_payload([_block("chart", analysis=many)]))
    text = "\n".join(_slide_text(s) for s in deck.slides)
    assert "Chart shows the first 30 of 45 rows" in text


def test_supporting_insight_is_shown_below_the_chart():
    analysis = dict(MULTI_SERIES, insights={"key_insights": [{"statement": "Q4 revenue was the highest."}]})
    deck = _deck(_payload([_block("chart", analysis=analysis)]))
    slide = next(s for s in deck.slides if "Q4 revenue was the highest." in _slide_text(s))
    picture = next(s for s in slide.shapes if s.shape_type == 13)
    insight = next(s for s in slide.shapes if "Q4 revenue was the highest." in _shape_text(s))
    assert insight.top >= picture.top + picture.height  # below, never overlapping


@pytest.mark.parametrize(
    "result",
    [
        {"columns": [{"type": "numeric"}, "junk", None], "rows": [1, "x", None]},
        {"columns": [{"name": "region", "type": "string"}, {"name": "revenue", "type": "numeric"}], "rows": [{"region": "N"}, "bad"]},
        {"columns": "nope", "rows": {"a": 1}},
        {"columns": [{"name": "revenue", "type": "numeric"}], "rows": [{"revenue": "not a number"}, {"revenue": None}]},
        {},
    ],
)
def test_malformed_chart_data_never_crashes_the_export(result):
    analysis = _analysis("Broken?", [], [])
    analysis["result"] = result
    deck = _deck(_payload([_block("chart", title="Broken chart", analysis=analysis), _block("kpi", analysis=analysis)]))
    assert len(deck.slides) >= 3
    assert any("Broken chart" in _slide_text(s) for s in deck.slides)


def test_chart_with_no_rows_says_so():
    empty = _analysis("Nothing?", [{"name": "revenue", "type": "numeric"}], [])
    deck = _deck(_payload([_block("chart", title="Empty chart", analysis=empty)]))
    slide = next(s for s in deck.slides if "Empty chart" in _slide_text(s))
    assert "This analysis produced no result rows." in _slide_text(slide)


def test_unplottable_chart_falls_back_to_a_table_with_a_note():
    text_only = _analysis(
        "Regions",
        [{"name": "region", "type": "string"}, {"name": "manager", "type": "string"}],
        [{"region": "North", "manager": "Asha"}, {"region": "South", "manager": "Ben"}],
        viz="bar",
    )
    deck = _deck(_payload([_block("chart", title="Regions chart", analysis=text_only)]))
    slide = next(s for s in deck.slides if "Regions chart" in _slide_text(s))
    assert "cannot be drawn as a chart" in _slide_text(slide)
    assert _table_rows(_tables(slide)[0])[0] == ["region", "manager"]


# ------------------------------------------------------------------ tables


def test_long_tables_are_split_across_slides_with_repeated_headers():
    deck = _deck(_payload([_block("table", title="Orders table", analysis=_long_table(40))]))
    slides = [s for s in deck.slides if _tables(s)]
    assert len(slides) >= 2
    seen: list[str] = []
    for slide in slides:
        rows = _table_rows(_tables(slide)[0])
        assert rows[0] == ["customer", "orders", "revenue"]  # header on every slide
        seen += [r[0] for r in rows[1:]]
        assert "Orders table" in _slide_text(slide)
    assert seen == [f"Customer {i:03d}" for i in range(40)]  # every row once, in order
    assert "Rows 1–" in _slide_text(slides[0])
    assert "(continued)" in _slide_text(slides[1])


def test_wide_tables_are_split_into_column_groups_with_the_first_column_repeated():
    deck = _deck(_payload([_block("table", title="Wide table", analysis=_wide_table(16))]))
    slides = [s for s in deck.slides if _tables(s)]
    assert len(slides) >= 2
    headers = [_table_rows(_tables(s)[0])[0] for s in slides]
    covered = {h for header in headers for h in header}
    assert covered == {f"attribute_column_{c:02d}" for c in range(16)}
    assert all(header[0] == "attribute_column_00" for header in headers)
    assert all(len(header) <= 12 for header in headers)
    assert "Columns 1–" in _slide_text(slides[0])
    assert "attribute_column_00 repeated for reference" in _slide_text(slides[1])


def test_table_row_limit_and_capped_results_are_stated():
    deck = _deck(_payload([_block("table", analysis=_long_table(120, row_count=120, truncated=True))]))
    slides = [s for s in deck.slides if _tables(s)]
    shown = sum(len(_table_rows(_tables(s)[0])) - 1 for s in slides)
    assert shown == 50
    last = _slide_text(slides[-1])
    assert "Showing the first 50 of 120 rows." in last
    assert "capped at the row limit" in last


def test_table_values_are_exact_and_long_cells_are_capped_with_a_note():
    analysis = _analysis(
        "Exact values",
        [{"name": "id", "type": "string"}, {"name": "amount", "type": "numeric"}, {"name": "comment", "type": "string"}],
        [{"id": "00710", "amount": "1234567.891", "comment": "x" * 900}],
    )
    deck = _deck(_payload([_block("table", analysis=analysis)]))
    rows = _table_rows(_tables(next(s for s in deck.slides if _tables(s)))[0])
    assert rows[1][0] == "00710" and rows[1][1] == "1,234,567.891"
    assert rows[1][2].endswith("more characters in Souly]")
    assert len(rows[1][2]) < 300


# -------------------------------------------------------------------- text


def test_long_narrative_continues_on_following_slides_without_losing_text():
    body = " ".join(f"Sentence number {i} explains the regional revenue movement in detail." for i in range(160))
    deck = _deck(_payload([_block("text", title="Commentary", content={"body": body})]))
    slides = [s for s in deck.slides if "Commentary" in _slide_text(s)]
    assert len(slides) >= 2
    assert all("(continued)" in _slide_text(s) for s in slides[1:])
    rendered = "".join(_squash(b.text_frame.text) for s in slides for b in _named(s, "souly:body"))
    assert rendered == _squash(body)


def test_long_titles_shrink_and_stay_inside_the_title_area():
    title = "Revenue by region and product category for the trailing twelve months " * 6
    deck = _deck(_payload([_block("chart", title=title, analysis=MULTI_SERIES)]))
    slide = next(s for s in deck.slides if _named(s, "souly:title") and "Revenue by region" in _named(s, "souly:title")[0].text_frame.text)
    box = _named(slide, "souly:title")[0]
    sizes = {run.font.size.pt for p in box.text_frame.paragraphs for run in p.runs}
    assert max(sizes) < 28
    assert box.top + box.height <= int(1.95 * 914400)


def test_empty_text_and_title_blocks_never_make_blank_slides():
    deck = _deck(
        _payload(
            [
                _block("text", title="Empty", content={"body": "   "}),
                _block("title", content={"text": ""}),
                _block("text", content=None),
                _block("chart", title="Real chart", analysis=MULTI_SERIES),
            ]
        )
    )
    assert len(deck.slides) == 3  # cover, chart, closing
    for slide in deck.slides:
        body = [s for s in slide.shapes if s.name not in ("souly:footer", "souly:page", "souly:rule")]
        assert any(_shape_text(s).strip() or s.shape_type == 13 for s in body)


def test_control_characters_and_unicode_never_break_the_deck():
    nasty = "Bad\x00\x0b\x1f\x7f text￾ ok\r\nnext\tline"
    deck = _deck(
        _payload(
            [
                _block("text", content={"variant": "executive_summary", "body": UNICODE + "\n" + nasty}),
                _block("text", title=INJECTION, content={"body": UNICODE}),
                _block("table", title=nasty, analysis=MULTI_SERIES),
            ],
            [],
            name="Résumé \x0b Report",
        )
    )
    joined = "\n".join(_slide_text(s) for s in deck.slides)
    assert UNICODE in joined
    assert INJECTION in joined  # literal, never interpreted
    assert "\x00" not in joined and "\x1f" not in joined and "￾" not in joined
    assert "Bad text ok" in joined.replace("\n", " ") or "Badtextok" in _squash(joined)


# ------------------------------------------------------- summary & sections


def test_persisted_executive_summary_is_shown_once():
    deck = _deck(
        _payload(
            [
                _block("text", content={"variant": "executive_summary", "body": "   "}),
                _block("text", content={"variant": "executive_summary", "body": "Canonical summary."}),
                _block("text", content={"variant": "executive_summary", "body": "Legacy duplicate."}),
            ],
            executive_summary="Fallback summary.",
        )
    )
    joined = "\n".join(_slide_text(s) for s in deck.slides)
    assert joined.count("Canonical summary.") == 1
    assert "Legacy duplicate." not in joined and "Fallback summary." not in joined
    assert "Executive summary" in _slide_text(deck.slides[1])


def test_executive_summary_falls_back_to_the_report_summary():
    deck = _deck(_payload([_block("chart", analysis=MULTI_SERIES)], executive_summary="Deterministic verified summary."))
    assert "Deterministic verified summary." in _slide_text(deck.slides[1])


def test_no_summary_at_all_makes_no_summary_slide():
    deck = _deck(_payload([_block("chart", analysis=MULTI_SERIES)]))
    assert not any("Executive summary" in _slide_text(s) for s in deck.slides)


def test_sections_follow_their_position_and_label_their_slides():
    later = _section("Zeta section", 1)
    first = _section("Alpha section", 0)
    deck = _deck(
        _payload(
            [
                _block("chart", section=later["id"], title="Zeta chart", analysis=MULTI_SERIES),
                _block("text", section=first["id"], title="Alpha notes", content={"body": "Alpha body."}),
                _block("table", section=first["id"], title="Alpha table", analysis=MULTI_SERIES),
            ],
            [later, first],
        )
    )
    texts = [_slide_text(s) for s in deck.slides]
    alpha_notes = next(i for i, t in enumerate(texts) if "Alpha notes" in t)
    alpha_table = next(i for i, t in enumerate(texts) if "Alpha table" in t)
    zeta = next(i for i, t in enumerate(texts) if "Zeta chart" in t)
    assert alpha_notes < alpha_table < zeta
    for index, section_title in ((alpha_notes, "Alpha section"), (alpha_table, "Alpha section"), (zeta, "Zeta section")):
        labels = _named(deck.slides[index], "souly:section")
        assert labels and labels[0].text_frame.text == section_title


# ------------------------------------------------------------ deck geometry


def _adversarial_payload():
    section = _section("A section with a long title " * 6, 0)
    return _payload(
        [
            _block("text", content={"variant": "executive_summary", "body": "Summary sentence. " * 300}),
            *_many_kpis(7),
            _block("chart", section=section["id"], title="Chart " * 40, analysis=MULTI_SERIES),
            _block("table", section=section["id"], title="Wide", analysis=_wide_table(18, 12)),
            _block("table", section=section["id"], title="Long", analysis=_long_table(70)),
            _block("text", section=section["id"], title="Long narrative", content={"body": "Paragraph text. " * 900}),
            _block(
                "insight",
                section=section["id"],
                title="Insights",
                analysis=dict(MULTI_SERIES, insights={"key_insights": [{"statement": f"Insight {i}. " * 12} for i in range(9)]}),
            ),
        ],
        [section],
        name="Quarterly business review " * 10,
        description="Description " * 80,
    )


def test_every_shape_stays_on_the_slide_and_above_the_footer():
    deck = _deck(_adversarial_payload())
    for number, slide in enumerate(deck.slides, start=1):
        for shape in slide.shapes:
            assert shape.left >= 0 and shape.top >= 0, (number, shape.name)
            assert shape.left + shape.width <= SLIDE_W, (number, shape.name)
            assert shape.top + shape.height <= SLIDE_H, (number, shape.name)
            if shape.name not in ("souly:footer", "souly:page", "souly:rule"):
                bottom = shape.top + shape.height
                if getattr(shape, "has_table", False) and shape.has_table:
                    bottom = shape.top + sum(row.height for row in shape.table.rows)
                assert bottom <= FOOTER_TOP, (number, shape.name, _shape_text(shape)[:60])


def test_insight_lists_state_how_many_items_are_shown():
    deck = _deck(_adversarial_payload())
    joined = "\n".join(_slide_text(s) for s in deck.slides)
    assert "Showing 6 of 9 items; the rest are available in Souly." in joined


def test_every_slide_after_the_cover_has_a_source_footer_and_number():
    deck = _deck(_adversarial_payload())
    total = len(deck.slides)
    assert not _named(deck.slides[0], "souly:footer")
    for number, slide in enumerate(deck.slides, start=1):
        if number == 1:
            continue
        footer = _named(slide, "souly:footer")[0].text_frame.text
        assert footer.startswith("Quarterly business review") and "Source: sales.csv" in footer
        assert footer.endswith("sales.csv")
        assert _named(slide, "souly:page")[0].text_frame.text == f"{number} / {total}"


def test_footer_without_a_source_is_never_blank_or_dangling():
    deck = _deck(_payload([_block("chart", analysis=MULTI_SERIES)], source_label="  ", name="Plain report"))
    footer = _named(deck.slides[1], "souly:footer")[0].text_frame.text
    assert footer == "Plain report"


def test_no_slide_is_blank():
    deck = _deck(_adversarial_payload())
    for slide in deck.slides:
        content = [s for s in slide.shapes if s.name not in ("souly:footer", "souly:page", "souly:rule")]
        assert any(_shape_text(s).strip() or s.shape_type == 13 for s in content)


# ------------------------------------------------- export through the service


def test_pptx_export_matches_the_saved_report(api, db_session, tmp_storage):  # noqa: F811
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

    record = ReportExportService(db_session, storage=tmp_storage).export(rid, "pptx")
    assert record.status == "completed", record.error_message
    deck = Presentation(io.BytesIO(tmp_storage.read(record.file_path)))
    texts = [_slide_text(s) for s in deck.slides]
    joined = "\n".join(texts)

    assert "Board Pack <Q3> & More" in texts[0]
    assert "Narrative <b>kept</b> literally." in joined
    assert joined.count("Persisted summary.") == 1
    summary_at = next(i for i, t in enumerate(texts) if "Persisted summary." in t)
    alpha_at = next(i for i, t in enumerate(texts) if "Narrative <b>kept</b>" in t)
    zeta_at = next(i for i, t in enumerate(texts) if "ORDER_COUNT" in t)
    assert summary_at < alpha_at < zeta_at
    assert "ORDER_COUNT · ✓ VERIFIED" in joined and "4,821" in joined
    assert "1,250,000.5" not in joined
    for i in range(1, 5):
        assert f"Q{i}" in joined and f"{1000 * i + 7:,}" in joined and f"{500 * i + 3:,}" in joined
    source = api.get(f"/reports/{rid}").json()["source_label"]
    assert f"Source: {source}" in texts[1]
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", joined)  # no internal ids
    assert sum(1 for s in deck.slides for shape in s.shapes if shape.shape_type == 13) == 1  # the one chart


def test_pptx_download_is_named_after_the_report_and_date(api, db_session, tmp_storage):  # noqa: F811
    dataset = DatasetIngestionService(db_session).ingest("sales.csv", b"region,revenue\nNorth,100\n")
    report = api.post("/reports", json={"dataset_id": str(dataset.id), "name": "Résumé — Q3 ₹ Report"}).json()
    record = ReportExportService(db_session, storage=tmp_storage).export(report["id"], "pptx")
    res = api.get(f"/reports/{report['id']}/exports/{record.id}")
    assert res.status_code == 200
    day = record.created_at.strftime("%Y-%m-%d")
    assert res.headers["content-disposition"] == (
        f"attachment; filename=\"Resume-Q3-Report-{day}.pptx\"; filename*=UTF-8''R%C3%A9sum%C3%A9-Q3-Report-{day}.pptx"
    )
    assert "presentationml" in res.headers["content-type"]
    assert res.content[:2] == b"PK"


def test_other_workspace_cannot_export_or_download_a_pptx(auth_enabled, client, db_session, tmp_storage):  # noqa: F811
    user_a, ws_a = _user_workspace(db_session, "alice")
    user_b, ws_b = _user_workspace(db_session, "bob")
    report_a = Report(dataset_id=_dataset(db_session, user_a, ws_a).id, name="Alice deck", status="draft")
    db_session.add(report_a)
    db_session.commit()

    _use(client, _context(user_a, ws_a))
    created = client.post(f"/reports/{report_a.id}/export", json={"format": "pptx"})
    assert created.status_code == 201, created.text
    export_id = created.json()["id"]
    own = client.get(f"/reports/{report_a.id}/exports/{export_id}")
    assert own.status_code == 200 and own.content[:2] == b"PK"

    _use(client, _context(user_b, ws_b))
    attempts = [
        client.post(f"/reports/{report_a.id}/export", json={"format": "pptx"}),
        client.get(f"/reports/{report_a.id}/exports/{export_id}"),
    ]
    assert [a.status_code for a in attempts] == [404, 404]
    assert not any(a.content[:2] == b"PK" for a in attempts)
    db_session.expire_all()
    assert db_session.query(ReportExport).filter_by(report_id=report_a.id).count() == 1
