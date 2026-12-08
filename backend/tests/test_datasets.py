import uuid

import pytest
from sqlalchemy import text

from app.models import Analysis, Conversation, ConversationMessage, DataColumn, Dataset, DatasetProfile
from app.services.ingestion_service import DatasetIngestionService

pytestmark = pytest.mark.usefixtures("db_engine")


def _ingest(db_session, filename: str, csv_text: str) -> Dataset:
    return DatasetIngestionService(db_session).ingest(filename, csv_text.encode("utf-8"))


# ----------------------------------------------------------------------- list


def test_list_empty(client):
    response = client.get("/datasets")
    assert response.status_code == 200
    assert response.json() == {"datasets": []}


def test_list_multiple_datasets_metadata(client):
    client.post("/datasets/upload", files={"file": ("a.csv", b"x\n1\n2\n", "text/csv")})
    client.post("/datasets/upload", files={"file": ("b.csv", b"y\n3\n4\n", "text/csv")})

    response = client.get("/datasets")
    assert response.status_code == 200
    body = response.json()
    assert len(body["datasets"]) == 2
    names = {d["name"] for d in body["datasets"]}
    assert names == {"A", "B"}
    for d in body["datasets"]:
        assert set(d.keys()) == {
            "id", "name", "original_filename", "source_type", "sheet_name",
            "row_count", "column_count", "status", "created_at", "updated_at",
        }
        # CSV uploads have no worksheet scope.
        assert d["sheet_name"] is None
        # never leaks columns, profile, or rows in the list view
        assert "columns" not in d
        assert "profile" not in d


# -------------------------------------------------------------------- detail


def test_dataset_detail_valid(client):
    upload = client.post(
        "/datasets/upload", files={"file": ("sales.csv", b"order_date,revenue\n2024-01-01,100\n", "text/csv")}
    )
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == dataset_id
    assert body["status"] == "ready"
    assert body["row_count"] == 1
    assert body["column_count"] == 2
    column_names = [c["name"] for c in body["columns"]]
    assert column_names == ["order_date", "revenue"]
    assert body["columns"][0]["type"] == "date"

    # never leaks the full profile in the detail view
    assert "profile" not in body
    assert "quality" not in body


def test_dataset_detail_missing_returns_404(client):
    response = client.get(f"/datasets/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DATASET_NOT_FOUND"


# -------------------------------------------------------------------- rename


def test_rename_dataset_updates_display_name_only(client, db_session):
    upload = client.post(
        "/datasets/upload", files={"file": ("q1.csv", b"region,revenue\nNorth,10\n", "text/csv")}
    )
    dataset_id = upload.json()["id"]
    original = db_session.get(Dataset, uuid.UUID(dataset_id))
    table_name = original.table_name

    response = client.patch(f"/datasets/{dataset_id}", json={"name": "  Q1 Revenue  "})
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Q1 Revenue"
    assert body["original_filename"] == "q1.csv"
    assert [c["name"] for c in body["columns"]] == ["region", "revenue"]

    stored = db_session.get(Dataset, uuid.UUID(dataset_id))
    db_session.refresh(stored)
    assert stored.name == "Q1 Revenue"
    assert stored.table_name == table_name

    listed = client.get("/datasets").json()["datasets"]
    assert listed[0]["name"] == "Q1 Revenue"


def test_rename_rejects_blank_or_overlong_name(client):
    upload = client.post(
        "/datasets/upload", files={"file": ("x.csv", b"a\n1\n", "text/csv")}
    )
    dataset_id = upload.json()["id"]
    for name in ("   ", "", "x" * 256):
        response = client.patch(f"/datasets/{dataset_id}", json={"name": name})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"


def test_rename_missing_dataset_returns_404(client):
    response = client.patch(f"/datasets/{uuid.uuid4()}", json={"name": "New name"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DATASET_NOT_FOUND"


# ------------------------------------------------------------------- preview


def test_preview_default_limit_and_offset(client):
    rows = "\n".join(f"{i},value_{i}" for i in range(1, 61))  # 60 rows
    upload = client.post("/datasets/upload", files={"file": ("t.csv", f"n,label\n{rows}\n".encode(), "text/csv")})
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}/preview")
    assert response.status_code == 200
    body = response.json()
    assert body["columns"] == ["n", "label"]
    assert len(body["rows"]) == 50
    assert body["pagination"] == {
        "limit": 50, "offset": 0, "returned": 50, "total_rows": 60, "has_more": True,
    }
    assert body["rows"][0] == [1, "value_1"]


def test_preview_custom_limit_and_offset(client):
    rows = "\n".join(f"{i}" for i in range(1, 21))  # 20 rows
    upload = client.post("/datasets/upload", files={"file": ("t2.csv", f"n\n{rows}\n".encode(), "text/csv")})
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}/preview?limit=5&offset=10")
    assert response.status_code == 200
    body = response.json()
    assert len(body["rows"]) == 5
    assert body["rows"][0] == [11]
    assert body["pagination"] == {"limit": 5, "offset": 10, "returned": 5, "total_rows": 20, "has_more": True}


def test_preview_maximum_limit_boundary(client):
    upload = client.post("/datasets/upload", files={"file": ("t3.csv", b"n\n1\n2\n", "text/csv")})
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}/preview?limit=100&offset=0")
    assert response.status_code == 200


def test_preview_invalid_limit_zero_rejected(client):
    upload = client.post("/datasets/upload", files={"file": ("t4.csv", b"n\n1\n", "text/csv")})
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}/preview?limit=0")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PAGINATION"


def test_preview_invalid_limit_over_max_rejected(client):
    upload = client.post("/datasets/upload", files={"file": ("t5.csv", b"n\n1\n", "text/csv")})
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}/preview?limit=500")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PAGINATION"


def test_preview_negative_offset_rejected(client):
    upload = client.post("/datasets/upload", files={"file": ("t6.csv", b"n\n1\n", "text/csv")})
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}/preview?offset=-1")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PAGINATION"


def test_preview_has_more_false_on_last_page(client):
    rows = "\n".join(str(i) for i in range(1, 11))  # 10 rows
    upload = client.post("/datasets/upload", files={"file": ("t7.csv", f"n\n{rows}\n".encode(), "text/csv")})
    dataset_id = upload.json()["id"]

    response = client.get(f"/datasets/{dataset_id}/preview?limit=10&offset=0")
    assert response.json()["pagination"]["has_more"] is False


def test_grid_search_sort_and_invalid_sort_column(client):
    upload = client.post(
        "/datasets/upload",
        files={
            "file": (
                "grid.csv",
                b"region,revenue\nNorth,300\nSouth,100\nNorth,200\n",
                "text/csv",
            )
        },
    )
    dataset_id = upload.json()["id"]

    searched = client.post(
        f"/datasets/{dataset_id}/grid", json={"search": "north", "limit": 50, "offset": 0}
    )
    assert searched.status_code == 200
    body = searched.json()
    assert body["pagination"]["total_rows"] == 2
    assert {row[0] for row in body["rows"]} == {"North"}

    sorted_page = client.post(
        f"/datasets/{dataset_id}/grid",
        json={"sort_by": "revenue", "sort_dir": "desc", "limit": 50, "offset": 0},
    )
    assert sorted_page.status_code == 200
    assert [row[1] for row in sorted_page.json()["rows"]] == [300, 200, 100]

    invalid = client.post(
        f"/datasets/{dataset_id}/grid",
        json={"sort_by": "not_a_column", "limit": 50, "offset": 0},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_SORT_COLUMN"


def test_preview_processing_dataset_returns_409(client, db_session):
    dataset = Dataset(
        name="Pending", original_filename="p.csv", source_type="csv",
        table_name="souly_dataset_pending_preview01", row_count=0, column_count=0, status="processing",
    )
    db_session.add(dataset)
    db_session.commit()

    response = client.get(f"/datasets/{dataset.id}/preview")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATASET_NOT_READY"


def test_preview_failed_dataset_returns_409(client, db_session):
    dataset = Dataset(
        name="Broken", original_filename="b.csv", source_type="csv",
        table_name="souly_dataset_broken_preview01", row_count=0, column_count=0, status="failed",
    )
    db_session.add(dataset)
    db_session.commit()

    response = client.get(f"/datasets/{dataset.id}/preview")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATASET_INGESTION_FAILED"


# ------------------------------------------------------------------- security


def test_preview_endpoint_has_no_raw_sql_parameter(client):
    """The preview endpoint only ever accepts dataset_id/limit/offset -- there is no
    way to submit a table name or SQL through it. This test documents (and pins)
    that contract via the generated OpenAPI schema."""
    schema = client.get("/openapi.json").json()
    params = schema["paths"]["/datasets/{dataset_id}/preview"]["get"]["parameters"]
    param_names = {p["name"] for p in params}
    assert param_names == {"dataset_id", "limit", "offset"}


def test_dataset_a_cannot_preview_dataset_b(client):
    up_a = client.post("/datasets/upload", files={"file": ("a.csv", b"secret_a\nA1\nA2\n", "text/csv")})
    up_b = client.post("/datasets/upload", files={"file": ("b.csv", b"secret_b\nB1\nB2\n", "text/csv")})
    dataset_a_id = up_a.json()["id"]
    dataset_b_id = up_b.json()["id"]

    preview_a = client.get(f"/datasets/{dataset_a_id}/preview").json()
    preview_b = client.get(f"/datasets/{dataset_b_id}/preview").json()

    assert preview_a["columns"] == ["secret_a"]
    assert preview_b["columns"] == ["secret_b"]
    assert preview_a["dataset_id"] != preview_b["dataset_id"]


def test_system_tables_not_reachable_via_preview(client, db_session):
    """A dataset row can never point at a system table -- table_name is always
    system-generated at ingestion time, never user input. This confirms a dataset
    whose table_name were (hypothetically) a system table still can't leak schema
    info beyond what information_schema.columns legitimately reports for it."""
    dataset = Dataset(
        name="Fake", original_filename="fake.csv", source_type="csv",
        table_name="pg_catalog", row_count=5, column_count=1, status="ready",
    )
    db_session.add(dataset)
    db_session.commit()

    response = client.get(f"/datasets/{dataset.id}/preview")
    # pg_catalog isn't a real table in the "public" schema our lookup is scoped to,
    # so no columns are found and preview returns an empty (not system-data) result.
    assert response.status_code == 200
    assert response.json()["columns"] == []
    assert response.json()["rows"] == []


# --------------------------------------------------------------------- delete


def test_delete_dataset_removes_everything(client, db_session):
    upload = client.post(
        "/datasets/upload", files={"file": ("to_delete.csv", b"a,b\n1,2\n3,4\n", "text/csv")}
    )
    dataset_id = upload.json()["id"]
    dataset_uuid = uuid.UUID(dataset_id)
    table_name = None

    dataset = db_session.get(Dataset, dataset_uuid)
    table_name = dataset.table_name

    analysis = Analysis(dataset_id=dataset.id, user_question="Total?", execution_status="completed")
    conversation = Conversation(dataset_id=dataset.id, title="Thread")
    db_session.add_all([analysis, conversation])
    db_session.flush()
    conversation_id = conversation.id  # captured before the delete cascades
    message = ConversationMessage(conversation_id=conversation.id, role="user", content="hi")
    db_session.add(message)
    db_session.commit()

    response = client.delete(f"/datasets/{dataset_id}")
    assert response.status_code == 204

    assert db_session.get(Dataset, dataset_uuid) is None
    assert db_session.query(DataColumn).filter_by(dataset_id=dataset_uuid).count() == 0
    assert db_session.query(DatasetProfile).filter_by(dataset_id=dataset_uuid).count() == 0
    assert db_session.query(Analysis).filter_by(dataset_id=dataset_uuid).count() == 0
    assert db_session.query(Conversation).filter_by(dataset_id=dataset_uuid).count() == 0
    assert db_session.query(ConversationMessage).filter_by(conversation_id=conversation_id).count() == 0

    table_exists = db_session.execute(text("SELECT to_regclass(:name)"), {"name": table_name}).scalar()
    assert table_exists is None


def test_delete_missing_dataset_returns_404(client):
    response = client.delete(f"/datasets/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DATASET_NOT_FOUND"


def test_delete_leaves_other_datasets_untouched(client, db_session):
    up1 = client.post("/datasets/upload", files={"file": ("keep.csv", b"a\n1\n2\n", "text/csv")})
    up2 = client.post("/datasets/upload", files={"file": ("remove.csv", b"a\n1\n2\n", "text/csv")})
    keep_id, remove_id = up1.json()["id"], up2.json()["id"]

    response = client.delete(f"/datasets/{remove_id}")
    assert response.status_code == 204

    assert db_session.get(Dataset, uuid.UUID(remove_id)) is None
    kept = db_session.get(Dataset, uuid.UUID(keep_id))
    assert kept is not None
    assert kept.status == "ready"

    rows = db_session.execute(text(f'SELECT * FROM "{kept.table_name}"')).fetchall()
    assert len(rows) == 2


def test_delete_failed_dataset(client, db_session):
    dataset = Dataset(
        name="Broken", original_filename="broken.csv", source_type="csv",
        table_name="souly_dataset_broken_delete01", row_count=0, column_count=0, status="failed",
    )
    db_session.add(dataset)
    db_session.commit()
    dataset_id = dataset.id

    response = client.delete(f"/datasets/{dataset_id}")
    assert response.status_code == 204
    assert db_session.get(Dataset, dataset_id) is None
