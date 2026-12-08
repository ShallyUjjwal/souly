import io
import json

import pandas as pd
from fastapi.testclient import TestClient

from app.main import app

# These two don't need the DB fixture: validation fails before any DB write.
_no_db_client = TestClient(app, raise_server_exceptions=False)


def test_upload_rejects_unsupported_file_type():
    response = _no_db_client.post("/datasets/upload", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_upload_rejects_empty_file():
    response = _no_db_client.post("/datasets/upload", files={"file": ("data.csv", b"", "text/csv")})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EMPTY_FILE"


def test_upload_returns_dataset_summary_not_raw_rows(client: TestClient):
    csv_content = b"order_date,customer,revenue\n2024-01-05,Alice,1200.50\n2024-02-10,Bob,999\n"
    response = client.post(
        "/datasets/upload",
        files={"file": ("sales.csv", csv_content, "text/csv")},
    )
    assert response.status_code == 201
    body = response.json()

    assert body["status"] == "ready"
    assert body["name"] == "Sales"
    assert body["original_filename"] == "sales.csv"
    assert body["source_type"] == "csv"
    assert body["row_count"] == 2
    assert body["column_count"] == 3
    assert body["table_name"].startswith("souly_dataset_")

    column_names = {c["name"] for c in body["columns"]}
    assert column_names == {"order_date", "customer", "revenue"}

    # The response must never leak raw dataset rows -- only the summary/schema.
    assert "rows" not in body
    assert "data" not in body


def test_health_still_works_alongside_datasets_router(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


# ------------------------------------------------------------------ JSON upload


def test_upload_accepts_json_dataset(client: TestClient):
    content = json.dumps([{"order_date": "2024-01-05", "customer": "Alice", "revenue": 12.5}]).encode()
    response = client.post("/datasets/upload", files={"file": ("sales.json", content, "application/json")})

    assert response.status_code == 201
    body = response.json()
    assert body["source_type"] == "json"
    assert body["sheet_name"] is None
    assert body["row_count"] == 1
    assert {c["name"] for c in body["columns"]} == {"order_date", "customer", "revenue"}


# -------------------------------------------------------------- workbook inspect

def _workbook_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False)
    return buffer.getvalue()


_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_inspect_returns_worksheet_metadata(client: TestClient):
    book = _workbook_bytes(
        {
            "Sales": pd.DataFrame({"Product": ["Widget"], "Revenue": [10]}),
            "Returns": pd.DataFrame({"Product": ["Widget"], "Refund": [2]}),
        }
    )
    response = client.post("/datasets/inspect", files={"file": ("book.xlsx", book, _XLSX_MIME)})

    assert response.status_code == 200
    body = response.json()
    assert body["source_type"] == "xlsx"
    assert body["sheet_count"] == 2
    assert body["max_sheets"] >= 1
    assert [s["name"] for s in body["sheets"]] == ["Sales", "Returns"]
    assert body["sheets"][0]["row_count"] == 1


def test_inspect_rejects_non_workbook(client: TestClient):
    response = client.post("/datasets/inspect", files={"file": ("data.csv", b"a,b\n1,2\n", "text/csv")})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


# --------------------------------------------------------------- workbook upload

def test_workbook_upload_creates_one_dataset_per_sheet(client: TestClient):
    book = _workbook_bytes(
        {
            "Sales": pd.DataFrame({"Product": ["Widget", "Gadget"], "Revenue": [10, 20]}),
            "Returns": pd.DataFrame({"Product": ["Widget"], "Refund": [2]}),
        }
    )
    response = client.post(
        "/datasets/upload/workbook",
        files={"file": ("book.xlsx", book, _XLSX_MIME)},
        data={"sheets": ["Sales", "Returns"]},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["imported_count"] == 2
    assert body["failed_count"] == 0
    assert body["errors"] == []
    assert [d["sheet_name"] for d in body["datasets"]] == ["Sales", "Returns"]
    assert [d["row_count"] for d in body["datasets"]] == [2, 1]

    detail = client.get(f"/datasets/{body['datasets'][1]['id']}")
    assert detail.status_code == 200
    assert detail.json()["sheet_name"] == "Returns"

    listing = client.get("/datasets")
    listed = {d["id"]: d for d in listing.json()["datasets"]}
    assert listed[body["datasets"][0]["id"]]["sheet_name"] == "Sales"


def test_workbook_upload_reports_per_sheet_errors(client: TestClient):
    book = _workbook_bytes(
        {
            "Sales": pd.DataFrame({"Product": ["Widget"]}),
            "Empty": pd.DataFrame({"a": [], "b": []}),
        }
    )
    response = client.post(
        "/datasets/upload/workbook",
        files={"file": ("book.xlsx", book, _XLSX_MIME)},
        data={"sheets": ["Sales", "Empty"]},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["imported_count"] == 1
    assert body["failed_count"] == 1
    assert body["errors"][0]["sheet_name"] == "Empty"
    assert body["errors"][0]["code"] == "EMPTY_SHEET"


def test_workbook_upload_requires_a_sheet_selection(client: TestClient):
    book = _workbook_bytes({"Sales": pd.DataFrame({"Product": ["Widget"]})})
    response = client.post(
        "/datasets/upload/workbook",
        files={"file": ("book.xlsx", book, _XLSX_MIME)},
    )
    assert response.status_code == 422
