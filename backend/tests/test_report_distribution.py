"""Phase 22 report distribution tests: exports (PDF/PPTX), share links, public
shared access, refresh, schedules, deliveries, and security.

Analyses come from the REAL pipeline (scripted LLM, real Postgres) exactly as
in test_reports.py, so exports render genuine verified results. Export files
are written to a tmp LocalFileStorage, never the repo's storage/ dir.
"""

import asyncio
import io
import re
import uuid
import zlib
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai.provider import get_ai_provider, get_optional_ai_provider
from app.config import get_settings
from app.dependencies import get_db
from app.main import app
from app.models import Analysis, Report
from app.models.report_distribution import ReportSchedule
from app.reports.distribution_service import (
    ReportExportService,
    ReportRefreshService,
    ReportScheduleService,
    ReportSharingService,
)
from app.schemas.analysis import SQLGenerationResult
from app.reports.distribution_router import get_export_storage
from app.services.ingestion_service import DatasetIngestionService
from app.storage.files import LocalFileStorage
from tests.test_analysis import FakeAIProvider

_AI_HOLDER: dict = {"ai": None}


def _override_ai(factory) -> None:
    app.dependency_overrides[get_ai_provider] = factory
    app.dependency_overrides[get_optional_ai_provider] = factory


@pytest.fixture()
def api(db_session):
    def _override():
        yield db_session

    _AI_HOLDER["ai"] = FakeAIProvider()
    app.dependency_overrides[get_db] = _override
    _override_ai(lambda: _AI_HOLDER["ai"])
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_ai_provider, None)
    app.dependency_overrides.pop(get_optional_ai_provider, None)


@pytest.fixture()
def tmp_storage(tmp_path):
    return LocalFileStorage(root=str(tmp_path / "exports"))


def _use_tmp_storage(storage: LocalFileStorage) -> None:
    """Point the API's export/download routes at the test's storage dir."""
    app.dependency_overrides[get_export_storage] = lambda: storage


@pytest.fixture()
def dataset_with_analyses(db_session, api):
    """A ready dataset with two completed analyses made by the real pipeline."""
    dataset = DatasetIngestionService(db_session).ingest(
        "sales.csv", b"region,revenue\nNorth,100\nSouth,200\nEast,150\nWest,50\n"
    )
    questions = {
        "What is total revenue?": 'SELECT SUM(revenue) AS total_revenue FROM "{t}"',
        "What is revenue by region?": (
            'SELECT region, SUM(revenue) AS revenue FROM "{t}" GROUP BY region ORDER BY region'
        ),
    }
    analysis_ids = []
    for question, sql_template in questions.items():
        _AI_HOLDER["ai"] = FakeAIProvider(
            response=SQLGenerationResult(
                supported=True,
                analysis_type="kpi" if "total" in question else "aggregation",
                confidence=0.95,
                sql=sql_template.format(t=dataset.table_name),
                clarification_needed=False,
                clarification_question=None,
            )
        )
        res = api.post("/analysis/query", json={"dataset_id": str(dataset.id), "question": question})
        assert res.status_code == 201 and res.json()["status"] == "completed", res.text
        analysis_ids.append(res.json()["analysis_id"])
    return dataset, analysis_ids


def _create_report(api, dataset_id, name="Q3 Sales Performance"):
    res = api.post("/reports", json={"dataset_id": str(dataset_id), "name": name})
    assert res.status_code == 201, res.text
    return res.json()


def pdf_text(data: bytes) -> str:
    """Extracts searchable text from a reportlab PDF. Streams are usually
    ASCII85+Flate compressed; decode both layers, ignore undecodable streams."""
    import base64

    text = []
    for stream in re.findall(rb"stream\r?\n(.*?)endstream", data, re.DOTALL):
        raw = stream.strip(b"\r\n")
        try:
            raw = base64.a85decode(raw, adobe=True)
        except ValueError:
            pass  # not ASCII85 — try direct zlib
        try:
            text.append(zlib.decompress(raw).decode("latin-1", errors="ignore"))
        except zlib.error:
            continue
    return "".join(text)


def pdf_words(data: bytes) -> str:
    return "".join(pdf_text(data).split())


def _report_with_blocks(api, dataset_id, analysis_ids, name="Q3 Sales Performance"):
    report = _create_report(api, dataset_id, name)
    section = api.post(f"/reports/{report['id']}/sections", json={"title": "Revenue"})
    assert section.status_code == 201
    section_id = section.json()["id"]
    for i, aid in enumerate(analysis_ids):
        block_type = "kpi" if i == 0 else "chart"
        res = api.post(
            f"/reports/{report['id']}/blocks",
            json={"block_type": block_type, "analysis_id": aid, "section_id": section_id},
        )
        assert res.status_code == 201, res.text
    return report


# ------------------------------------------------------------------ exports


def test_export_pdf_and_download(api, db_session, dataset_with_analyses, tmp_storage):
    dataset, (a1, a2) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1, a2])

    def _db_override():
        yield db_session

    app.dependency_overrides[get_db] = _db_override
    _use_tmp_storage(tmp_storage)
    service = ReportExportService(db_session, storage=tmp_storage)
    record = service.export(report["id"], "pdf")
    assert record.status == "completed"
    assert record.file_path and tmp_storage.exists(record.file_path)
    assert record.snapshot["block_count"] == 2
    assert record.snapshot["generated_at"]

    export_id = str(record.id)
    res = api.get(f"/reports/{report['id']}/exports/{export_id}")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/pdf")
    assert res.content[:5] == b"%PDF-"


def test_export_pptx_and_download(api, db_session, dataset_with_analyses, tmp_storage):
    dataset, (a1, a2) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1, a2])
    _use_tmp_storage(tmp_storage)
    service = ReportExportService(db_session, storage=tmp_storage)
    record = service.export(report["id"], "pptx")
    assert record.status == "completed"
    res = api.get(f"/reports/{report['id']}/exports/{str(record.id)}")
    assert res.status_code == 200
    assert "presentationml" in res.headers["content-type"]
    # PPTX is a ZIP container.
    assert res.content[:2] == b"PK"


def test_export_history_records_snapshots(api, db_session, dataset_with_analyses, tmp_storage):
    dataset, (a1, _) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1])
    _use_tmp_storage(tmp_storage)
    service = ReportExportService(db_session, storage=tmp_storage)
    first = service.export(report["id"], "pdf")
    second = service.export(report["id"], "pdf")
    assert first.id != second.id
    res = api.get(f"/reports/{report['id']}/exports")
    assert res.status_code == 200
    exports = res.json()["exports"]
    assert len(exports) == 2
    assert all(e["status"] == "completed" for e in exports)
    assert all(e["has_file"] for e in exports)
    assert all(e["snapshot"]["report_id"] == report["id"] for e in exports)


def test_export_missing_report_404(api, tmp_storage):
    res = api.post("/reports", json={})  # sanity: api works
    assert res.status_code == 422
    res = api.post("/reports/00000000-0000-0000-0000-00000000abcd/export", json={"format": "pdf"})
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "REPORT_NOT_FOUND"


def test_export_invalid_format_rejected(api, dataset_with_analyses, tmp_storage):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(f"/reports/{report['id']}/export", json={"format": "xlsx"})
    assert res.status_code == 422  # pydantic Literal rejects unknown formats


def test_export_with_deleted_analysis_renders_unavailable(api, db_session, dataset_with_analyses, tmp_storage):
    dataset, (a1, a2) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1, a2])
    # Sever one reference exactly like production: delete the analysis row.
    db_session.execute(Analysis.__table__.delete().where(Analysis.id == uuid.UUID(a2)))
    db_session.commit()
    _use_tmp_storage(tmp_storage)
    service = ReportExportService(db_session, storage=tmp_storage)
    record = service.export(report["id"], "pdf")
    assert record.status == "completed"  # the report stays exportable
    data = tmp_storage.read(record.file_path)
    # The unavailable block is explicitly communicated in the document.
    assert "Analysisunavailable" in pdf_words(data)


def test_export_empty_report(api, db_session, dataset_with_analyses, tmp_storage):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    service = ReportExportService(db_session, storage=tmp_storage)
    record = service.export(report["id"], "pdf")
    assert record.status == "completed"  # an empty report is still a document


# ------------------------------------------------------------------ sharing


def test_share_lifecycle_create_get_revoke(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    rid = report["id"]

    # Private by default (spec §15).
    state = api.get(f"/reports/{rid}/share").json()
    assert state["status"] == "none"

    created = api.post(f"/reports/{rid}/share", json={"access": "link"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "active"
    assert "/reports/shared/" in body["url"]
    token = body["url"].rsplit("/", 1)[-1]
    # The token is a long random capability, not an id (spec §16).
    assert len(token) >= 40 and token != rid

    # GET re-reveals the same URL (owner can copy again).
    again = api.get(f"/reports/{rid}/share").json()
    assert again["url"] == body["url"]

    revoked = api.delete(f"/reports/{rid}/share").json()
    assert revoked["status"] == "revoked"
    # After revocation the public page is gone.
    public = api.get(f"/shared/reports/{token}")
    assert public.status_code == 404
    assert public.json()["error"]["code"] == "SHARE_LINK_NOT_FOUND"


def test_share_rotation_invalidates_previous_token(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    first = api.post(f"/reports/{report['id']}/share", json={}).json()
    second = api.post(f"/reports/{report['id']}/share", json={}).json()
    assert first["url"] != second["url"]
    old_token = first["url"].rsplit("/", 1)[-1]
    assert api.get(f"/shared/reports/{old_token}").status_code == 404
    assert api.get(f"/shared/reports/{second['url'].rsplit('/', 1)[-1]}").status_code == 200


def test_pdf_kpi_does_not_use_a_dimension_for_grouped_results():
    from app.reports.rendering.pdf_renderer import ReportPdfRenderer

    card = ReportPdfRenderer()._kpi_card(
        {
            "block_type": "kpi",
            "title": "Revenue by region",
            "analysis": {
                "question": "Revenue by region?",
                "result": {
                    "columns": [
                        {"name": "region", "type": "string"},
                        {"name": "revenue", "type": "numeric"},
                    ],
                    "rows": [
                        {"region": "North", "revenue": "100"},
                        {"region": "South", "revenue": "200"},
                    ],
                },
            },
        }
    )
    text = card.getPlainText()
    assert "—" in text
    assert "North" not in text
    assert "VALUE" in text.upper()


def test_pdf_renders_executive_summary_once_before_analytical_blocks():
    from app.reports.rendering.pdf_renderer import ReportPdfRenderer

    payload = {
        "name": "Summary Layout",
        "description": "Checks summary placement.",
        "source_label": "sales.csv",
        "sections": [],
        "blocks": [
            {
                "block_type": "text",
                "section_id": None,
                "title": "Executive Summary",
                "content": {"variant": "executive_summary", "body": "Canonical summary body."},
            },
            {
                "block_type": "text",
                "section_id": None,
                "title": "Executive Summary",
                "content": {"variant": "executive_summary", "body": "Legacy duplicate body."},
            },
            {
                "block_type": "title",
                "section_id": None,
                "content": {"text": "Revenue Overview"},
            },
            {
                "block_type": "text",
                "section_id": None,
                "content": {"body": "Narrative body remains."},
            },
            {
                "block_type": "table",
                "section_id": None,
                "analysis_id": "analysis-1",
                "analysis_available": True,
                "title": "Revenue Table",
                "analysis": {
                    "question": "Revenue by region?",
                    "result": {
                        "columns": [
                            {"name": "region", "type": "string"},
                            {"name": "revenue", "type": "numeric"},
                        ],
                        "rows": [{"region": "North", "revenue": 700}],
                        "row_count": 1,
                    },
                },
            },
        ],
    }

    words = pdf_words(ReportPdfRenderer().render(payload)).lower()

    assert words.count("executivesummary") == 1
    assert words.count("canonicalsummarybody") == 1
    assert "legacyduplicatebody" not in words
    assert words.count("revenueoverview") == 1
    assert words.count("narrativebodyremains") == 1
    assert words.count("revenuetable") == 1
    assert words.index("executivesummary") < words.index("revenueoverview")


def _pptx_slide_texts(data: bytes) -> list[str]:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    return [
        "\n".join(shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False))
        for slide in prs.slides
    ]


def _pptx_payload(blocks: list[dict]) -> dict:
    return {
        "name": "Presentation Layout",
        "description": "Checks structural block rendering.",
        "source_label": "sales.csv",
        "sections": [],
        "blocks": blocks,
    }


def test_pptx_renders_title_narrative_and_divider_without_fake_analysis():
    from app.reports.rendering.pptx_renderer import ReportPptxRenderer

    payload = _pptx_payload(
        [
            {
                "block_type": "text",
                "title": "Executive Summary",
                "content": {"variant": "executive_summary", "body": "Canonical summary body.\nSecond summary paragraph."},
            },
            {"block_type": "title", "content": {"text": "Revenue Overview"}},
            {"block_type": "text", "title": "Narrative", "content": {"body": "Narrative body remains."}},
            {"block_type": "divider", "title": "Appendix"},
            {
                "block_type": "kpi",
                "analysis_id": "analysis-1",
                "analysis_available": True,
                "title": "Total Revenue",
                "analysis": {
                    "question": "What is total revenue?",
                    "result": {
                        "columns": [{"name": "revenue", "type": "numeric"}],
                        "rows": [{"revenue": 700}],
                        "row_count": 1,
                    },
                },
            },
        ]
    )

    texts = _pptx_slide_texts(ReportPptxRenderer().render(payload))
    joined = "\n".join(texts)

    assert len(texts) == 7  # cover, summary, KPI, title, narrative, divider, closing
    assert texts[1].count("Canonical summary body.") == 1
    assert "Second summary paragraph." in texts[1]
    assert "Legacy" not in joined
    assert any("Revenue Overview" in text for text in texts)
    assert any("Narrative body remains." in text for text in texts)
    assert any("Appendix" in text for text in texts)
    assert any("REVENUE · ✓ VERIFIED" in text and "700" in text for text in texts)
    assert joined.count("VERIFIED") == 1
    assert "This analysis produced no result rows." not in joined


@pytest.mark.parametrize(
    "result, expected, unexpected",
    [
        (
            {
                "columns": [
                    {"name": "region", "type": "string"},
                    {"name": "revenue", "type": "numeric"},
                ],
                "rows": [{"region": "North", "revenue": 700}],
                "row_count": 1,
            },
            ("REVENUE · ✓ VERIFIED", "700"),
            (),
        ),
        (
            {
                "columns": [
                    {"name": "region", "type": "string"},
                    {"name": "revenue", "type": "numeric"},
                ],
                "rows": [
                    {"region": "North", "revenue": 700},
                    {"region": "South", "revenue": 150},
                ],
                "row_count": 2,
            },
            ("VALUE · UNSUPPORTED", "—"),
            ("North", "South", "✓ VERIFIED"),
        ),
        (
            {
                "columns": [
                    {"name": "revenue", "type": "numeric"},
                    {"name": "orders", "type": "integer"},
                ],
                "rows": [{"revenue": 700, "orders": 10}],
                "row_count": 1,
            },
            ("VALUE · UNSUPPORTED", "—"),
            ("700", "10", "✓ VERIFIED"),
        ),
    ],
)
def test_pptx_kpi_semantics_match_other_renderers(result, expected, unexpected):
    from app.reports.rendering.pptx_renderer import ReportPptxRenderer

    payload = _pptx_payload(
        [
            {
                "block_type": "kpi",
                "analysis_id": "analysis-1",
                "analysis_available": True,
                "title": "Revenue KPI",
                "analysis": {"question": "What is revenue?", "result": result},
            }
        ]
    )
    texts = _pptx_slide_texts(ReportPptxRenderer().render(payload))
    kpi_text = texts[1]

    for value in expected:
        assert value in kpi_text
    for value in unexpected:
        assert value not in kpi_text


def test_public_shared_payload_is_sanitized(api, dataset_with_analyses):
    """The public payload must never leak SQL, ids, or source tables (spec §17/§21)."""
    dataset, (a1, a2) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1, a2])
    share = api.post(f"/reports/{report['id']}/share", json={}).json()
    token = share["url"].rsplit("/", 1)[-1]

    res = api.get(f"/shared/reports/{token}")
    assert res.status_code == 200
    text = res.text
    for secret in ("SELECT", dataset.table_name, a1, a2, report["id"]):
        assert secret not in text, f"public payload leaked {secret[:40]}"
    body = res.json()
    assert body["name"] == "Q3 Sales Performance"
    assert body["source_label"] == "Sales"
    assert body["branding"] == "Powered by Souly AI"
    assert len(body["blocks"]) == 2
    kpi_block = next(b for b in body["blocks"] if b["block_type"] == "kpi")
    assert kpi_block["analysis"]["result"]["rows"][0]["total_revenue"] in ("500", 500)
    assert kpi_block["analysis_available"] is True
    assert "sql" not in kpi_block["analysis"]


def test_public_share_cannot_reach_owner_export_endpoints(api, dataset_with_analyses):
    """A public capability token grants the sanitized report page only -- never
    the authenticated export/list/download endpoints."""
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    token = api.post(f"/reports/{report['id']}/share", json={}).json()["url"].rsplit("/", 1)[-1]

    assert api.get(f"/shared/reports/{token}/exports").status_code == 404
    assert api.get(f"/shared/reports/{token}/export").status_code == 404
    assert api.get(f"/shared/reports/{token}/exports/anything").status_code == 404


def test_public_invalid_token_404(api):
    res = api.get("/shared/reports/not-a-real-token-value-1234567890")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "SHARE_LINK_NOT_FOUND"


def test_deleted_report_kills_share_access(api, db_session, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    share = api.post(f"/reports/{report['id']}/share", json={}).json()
    token = share["url"].rsplit("/", 1)[-1]
    assert api.delete(f"/reports/{report['id']}").status_code == 204
    assert api.get(f"/shared/reports/{token}").status_code == 404


# ----------------------------------------------------------------- refresh


def _sql_response(dataset) -> SQLGenerationResult:
    """A valid completed-analysis response the refresh pipeline can produce."""
    return SQLGenerationResult(
        supported=True,
        analysis_type="kpi",
        confidence=0.95,
        sql=f'SELECT SUM(revenue) AS total_revenue FROM "{dataset.table_name}"',
        clarification_needed=False,
        clarification_question=None,
    )


def test_refresh_repoints_blocks_to_new_analyses(api, db_session, dataset_with_analyses):
    dataset, (a1, a2) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1, a2])
    # The refresh pipeline re-generates SQL through the AI provider; give it a
    # real (scripted) response so both analyses complete again.
    _override_ai(lambda: FakeAIProvider(response=_sql_response(dataset)))
    res = api.post(f"/reports/{report['id']}/refresh")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["updated_count"] == 2
    assert body["failed_count"] == 0
    detail = api.get(f"/reports/{report['id']}").json()
    new_ids = {b["analysis_id"] for b in detail["blocks"]}
    assert a1 not in new_ids and a2 not in new_ids
    assert len(new_ids) == 2
    # Old analyses are untouched (history preserved); report shows the new ones.
    assert db_session.get(Analysis, uuid.UUID(a1)) is not None


def test_refresh_empty_report_422(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    res = api.post(f"/reports/{report['id']}/refresh")
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "REPORT_EMPTY"


def test_refresh_missing_report_404(api):
    res = api.post("/reports/00000000-0000-0000-0000-00000000abcd/refresh")
    assert res.status_code == 404


def test_refresh_partial_failure_keeps_previous_result(api, db_session, dataset_with_analyses):
    """When one analysis can no longer be produced, the report keeps the old
    verified result for it and reports the failure (spec §24)."""
    dataset, (a1, a2) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1, a2])

    class _BreakAfterFirst(FakeAIProvider):
        """First call succeeds (a real SQL result), everything after fails."""

        def __init__(self):
            super().__init__(response=_sql_response(dataset))
            self.calls = 0

        async def generate_structured_output(self, **kwargs):
            self.calls += 1
            if self.calls > 1:
                from app.ai.provider import AIProviderError

                raise AIProviderError()
            return await super().generate_structured_output(**kwargs)

    _override_ai(lambda: _BreakAfterFirst())
    res = api.post(f"/reports/{report['id']}/refresh")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["updated_count"] + body["failed_count"] == 2
    assert body["failed_count"] >= 1
    detail = api.get(f"/reports/{report['id']}").json()
    # The failed analysis's block still resolves to a completed analysis —
    # either the original or a refreshed one, never an empty/unavailable one.
    assert all(b["analysis_available"] for b in detail["blocks"])
    assert all(b["analysis"]["result"] is not None for b in detail["blocks"])


def test_refresh_without_ai_configured_is_clean_503(api, db_session, dataset_with_analyses):
    dataset, (a1, _) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1])
    app.dependency_overrides.pop(get_optional_ai_provider, None)
    from app.config import get_settings as gs

    if gs().ai_api_key:
        pytest.skip("AI configured; cannot simulate unconfigured provider")
    res = api.post(f"/reports/{report['id']}/refresh")
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "AI_NOT_CONFIGURED"


# --------------------------------------------------------------- schedules


def test_schedule_crud_and_next_run(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    rid = report["id"]

    created = api.post(
        f"/reports/{rid}/schedules",
        json={
            "frequency": "weekly",
            "day_of_week": 0,
            "time_of_day": "09:00",
            "timezone": "Asia/Kolkata",
            "recipient_email": "owner@example.com",
        },
    )
    assert created.status_code == 201, created.text
    schedule = created.json()
    assert schedule["enabled"] is True
    assert schedule["next_run_at"] is not None

    listed = api.get(f"/reports/{rid}/schedules").json()
    assert len(listed["schedules"]) == 1

    # Disable via PATCH.
    patched = api.patch(f"/reports/{rid}/schedules/{schedule['id']}", json={"enabled": False}).json()
    assert patched["enabled"] is False

    deleted = api.delete(f"/reports/{rid}/schedules/{schedule['id']}")
    assert deleted.status_code == 204
    assert api.get(f"/reports/{rid}/schedules").json()["schedules"] == []


def test_schedule_validation_errors(api, dataset_with_analyses):
    dataset, _ = dataset_with_analyses
    report = _create_report(api, dataset.id)
    rid = report["id"]
    base = {
        "frequency": "weekly",
        "day_of_week": 0,
        "time_of_day": "09:00",
        "recipient_email": "owner@example.com",
    }
    # Invalid time.
    res = api.post(f"/reports/{rid}/schedules", json={**base, "time_of_day": "25:99"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "SCHEDULE_INVALID"
    # Invalid timezone.
    res = api.post(f"/reports/{rid}/schedules", json={**base, "timezone": "Mars/Olympus"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "SCHEDULE_INVALID"
    # Invalid email.
    res = api.post(f"/reports/{rid}/schedules", json={**base, "recipient_email": "not-an-email"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "SCHEDULE_INVALID"
    # Weekly without day.
    res = api.post(
        f"/reports/{rid}/schedules",
        json={"frequency": "weekly", "time_of_day": "09:00", "recipient_email": "o@example.com"},
    )
    assert res.status_code == 422 and res.json()["error"]["code"] == "SCHEDULE_INVALID"


def test_delivery_history_recorded(api, db_session, dataset_with_analyses, tmp_storage, monkeypatch):
    """A due schedule runs end-to-end with the logging email provider: refresh,
    export, send, record — and the delivery appears in history."""
    from app.notifications import email as email_module

    dataset, (a1, _) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1])

    schedule_service = ReportScheduleService(db_session)
    schedule = schedule_service.create_schedule(
        report["id"],
        {
            "frequency": "daily",
            "time_of_day": "00:00",
            "timezone": "UTC",
            "recipient_email": "owner@example.com",
            "refresh_before_send": False,
            "attach_pdf": True,
        },
    )
    # Force it due.
    schedule.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    provider = email_module.LoggingEmailProvider()
    monkeypatch.setattr(email_module, "get_email_provider", lambda: provider)
    export_service = ReportExportService(db_session, storage=tmp_storage)
    refresh_service = ReportRefreshService(db_session, _AI_HOLDER["ai"])
    asyncio.run(
        schedule_service._run_schedule(schedule, provider, export_service, refresh_service)
    )

    deliveries = api.get(f"/reports/{report['id']}/deliveries").json()["deliveries"]
    assert len(deliveries) == 1
    assert deliveries[0]["status"] == "completed"
    assert deliveries[0]["recipient"] == "owner@example.com"
    assert deliveries[0]["delivery_type"] == "email"
    assert len(provider.sent) == 1
    assert "Q3 Sales Performance Report" in provider.sent[0].subject
    assert provider.sent[0].attachment_names == [f"{deliveries[0]['export_id']}.pdf"]
    # next_run_at advanced: the schedule retries tomorrow, not now.
    refreshed = db_session.get(ReportSchedule, schedule.id)
    assert refreshed.next_run_at > datetime.now(timezone.utc)


def test_delivery_failure_recorded_not_deleted(api, db_session, dataset_with_analyses, tmp_storage, monkeypatch):
    """Email failure records a failed delivery and keeps the schedule (spec §31)."""
    from app.notifications import email as email_module
    from app.notifications.email import EmailDeliveryError

    dataset, (a1, _) = dataset_with_analyses
    report = _report_with_blocks(api, dataset.id, [a1])

    schedule_service = ReportScheduleService(db_session)
    schedule = schedule_service.create_schedule(
        report["id"],
        {
            "frequency": "daily",
            "time_of_day": "00:00",
            "timezone": "UTC",
            "recipient_email": "owner@example.com",
            "refresh_before_send": False,
            "attach_pdf": False,
        },
    )
    schedule.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    class FailingProvider:
        def send_email(self, **kwargs):
            raise EmailDeliveryError("SMTP unavailable")

    monkeypatch.setattr(email_module, "get_email_provider", lambda: FailingProvider())
    export_service = ReportExportService(db_session, storage=tmp_storage)
    refresh_service = ReportRefreshService(db_session, _AI_HOLDER["ai"])
    asyncio.run(
        schedule_service._run_schedule(schedule, FailingProvider(), export_service, refresh_service)
    )

    deliveries = api.get(f"/reports/{report['id']}/deliveries").json()["deliveries"]
    assert deliveries[0]["status"] == "failed"
    assert "SMTP unavailable" in deliveries[0]["error_message"]
    # The schedule survives and will retry on its next run.
    schedules = api.get(f"/reports/{report['id']}/schedules").json()["schedules"]
    assert len(schedules) == 1 and schedules[0]["enabled"] is True
    assert schedules[0]["last_run_at"] is not None


