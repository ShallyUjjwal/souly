"""CSV/XLSX export of a persisted verified analysis.

The export is a pure read of the stored result. These tests also prove that
dataset-controlled strings cannot become live spreadsheet formulas.
"""

import csv
import io
import uuid

import pytest
from openpyxl import load_workbook

from app.models import Analysis, Dataset
from app.services.ingestion_service import DatasetIngestionService
from app.services.sql_execution_service import SQLExecutionService


@pytest.fixture()
def dataset(db_session) -> Dataset:
    return DatasetIngestionService(db_session).ingest(
        "export.csv", b"region,revenue\nNorth,100\nSouth,200\n"
    )


def _metadata(rows, columns, *, completed=True):
    return {
        "confidence": 0.9,
        "clarification_question": None,
        "validation": {"valid": True, "reason": None, "validation_errors": []},
        "result": {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": False,
        },
        "execution": {"execution_time_ms": 12},
    }


def _analysis(db_session, dataset, *, status="completed", rows=None, columns=None) -> Analysis:
    analysis = Analysis(
        dataset_id=dataset.id,
        user_question="Revenue by region?",
        generated_sql='SELECT region, revenue FROM "t"',
        analysis_type="aggregation",
        execution_status=status,
        result_metadata=(
            _metadata(rows or [], columns or [])
            if status == "completed"
            else {"confidence": 0.5, "clarification_question": "Clarify?"}
        ),
    )
    db_session.add(analysis)
    db_session.commit()
    db_session.refresh(analysis)
    return analysis


@pytest.fixture()
def completed(db_session, dataset):
    return _analysis(
        db_session,
        dataset,
        rows=[
            {"region": "North", "revenue": "100"},
            {"region": "=SUM(1,1)", "revenue": "200"},
            {"region": "+cmd", "revenue": "300"},
        ],
        columns=[
            {"name": "region", "type": "string"},
            {"name": "revenue", "type": "numeric"},
        ],
    )


def test_csv_export_has_headers_values_and_formula_escaping(client, completed):
    response = client.get(f"/analysis/{completed.id}/export?format=csv")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == (
        f'attachment; filename="souly-analysis-{completed.id}.csv"'
    )
    assert response.headers["cache-control"] == "no-store"

    text = response.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["region", "revenue"]
    assert ["North", "100"] in rows
    # Leading formula characters are neutralized, in both directions. The
    # embedded comma is quoted by csv.writer, so compare parsed cells.
    assert ["'=SUM(1,1)", "200"] in rows
    assert ["'+cmd", "300"] in rows


def test_xlsx_export_is_readable_and_formula_safe(client, completed):
    response = client.get(f"/analysis/{completed.id}/export?format=xlsx")

    assert response.status_code == 200
    assert "spreadsheetml" in response.headers["content-type"]
    workbook = load_workbook(io.BytesIO(response.content))
    sheet = workbook.active
    assert [cell.value for cell in sheet[1]] == ["region", "revenue"]
    assert sheet["A2"].value == "North"
    assert sheet["A3"].value == "'=SUM(1,1)"
    assert sheet["A3"].data_type == "s"  # text, not a formula
    assert sheet["A4"].value == "'+cmd"
    assert sheet.freeze_panes == "A2"


def test_non_completed_analysis_cannot_be_exported(client, db_session, dataset):
    analysis = _analysis(db_session, dataset, status="needs_clarification")

    response = client.get(f"/analysis/{analysis.id}/export?format=csv")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ANALYSIS_NOT_EXPORTABLE"


def test_unknown_analysis_returns_404(client):
    response = client.get(f"/analysis/{uuid.uuid4()}/export?format=csv")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ANALYSIS_NOT_FOUND"


def test_unknown_format_is_validation_error(client, completed):
    response = client.get(f"/analysis/{completed.id}/export?format=exe")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"


def test_export_never_re_executes_sql(client, completed, monkeypatch):
    def _fail(*args, **kwargs):
        raise AssertionError("export must not execute SQL")

    monkeypatch.setattr(SQLExecutionService, "execute", _fail)
    monkeypatch.setattr(SQLExecutionService, "execute_multi_table", _fail)
    response = client.get(f"/analysis/{completed.id}/export?format=csv")
    assert response.status_code == 200


def test_empty_result_exports_headers_only(client, db_session, dataset):
    analysis = _analysis(
        db_session,
        dataset,
        rows=[],
        columns=[{"name": "region", "type": "string"}],
    )
    response = client.get(f"/analysis/{analysis.id}/export?format=csv")
    assert response.status_code == 200
    assert response.content.decode("utf-8-sig").strip() == "region"
