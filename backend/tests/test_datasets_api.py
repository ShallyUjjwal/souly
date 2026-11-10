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
