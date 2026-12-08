import io
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest
from sqlalchemy import text

from app.models import DataColumn, Dataset
from app.database import SessionLocal
from app.services.ingestion_service import DatasetIngestionService

pytestmark = pytest.mark.usefixtures("db_engine")


def _csv(content: str) -> bytes:
    return content.encode("utf-8")


def _ingest(db_session, name: str, content: str) -> Dataset:
    return DatasetIngestionService(db_session).ingest(name, _csv(content))


def _columns(client, dataset_id) -> dict:
    body = client.get(f"/datasets/{dataset_id}/schema").json()
    return {column["name"]: column for column in body["columns"]}


def _payload(state: dict, **overrides) -> dict:
    item = {
        "id": state["id"],
        "name": overrides.pop("name", state["name"]),
        "final_type": overrides.pop("final_type", state["final_type"]),
        "nullable": overrides.pop("nullable", state["nullable"]),
        "is_primary_key": overrides.pop("is_primary_key", state["is_primary_key"]),
        "is_unique": overrides.pop("is_unique", state["is_unique"]),
        "excluded": overrides.pop("excluded", state["excluded"]),
    }
    item.update(overrides)
    return item


# --------------------------------------------------------------- detection


def test_partial_numeric_column_is_text_and_values_are_preserved(db_session, client):
    dataset = _ingest(
        db_session,
        "mixed.csv",
        "amount\n10\n20\n30\nnot-a-number\n",
    )
    columns = _columns(client, dataset.id)
    amount = columns["amount"]

    assert amount["detected_type"] == "string"
    assert amount["invalid_count"] == 1
    assert "not-a-number" in amount["invalid_samples"]
    assert any("kept as TEXT" in issue for issue in amount["issues"])

    rows = db_session.execute(
        text(f'SELECT amount FROM "{dataset.table_name}" ORDER BY _row_id')
    ).scalars().all()
    assert rows == ["10", "20", "30", "not-a-number"]


def test_empty_column_is_flagged_not_guessed(db_session, client):
    dataset = _ingest(db_session, "empty.csv", "id,notes\n1,\n2,\n")
    notes = _columns(client, dataset.id)["notes"]
    assert notes["detected_type"] == "text"
    assert notes["confidence"] == 0
    assert notes["null_percentage"] == 100.0
    assert any("empty" in issue.lower() for issue in notes["issues"])


def test_literal_null_marker_in_text_is_preserved(db_session, client):
    dataset = _ingest(db_session, "marker.csv", "value\n\\N\nok\n")
    rows = db_session.execute(
        text(f'SELECT value FROM "{dataset.table_name}" ORDER BY _row_id')
    ).scalars().all()
    assert rows == ["\\N", "ok"]


def test_date_formats_and_ambiguity_are_reported(db_session, client):
    dataset = _ingest(
        db_session,
        "dates.csv",
        "uk_date,ambiguous\n31/01/2024,03/04/2024\n29/02/2024,05/06/2024\n",
    )
    columns = _columns(client, dataset.id)
    assert columns["uk_date"]["detected_type"] == "date"
    assert columns["ambiguous"]["detected_type"] == "date"
    assert any("Ambiguous day/month" in issue for issue in columns["ambiguous"]["issues"])


def test_dotted_and_compact_date_formats_are_detected(db_session, client):
    dataset = _ingest(
        db_session,
        "formats.csv",
        "dotted,compact\n31.01.2024,20240131\n29.02.2024,20240229\n",
    )
    columns = _columns(client, dataset.id)
    assert columns["dotted"]["detected_type"] == "date"
    # Compact YYYYMMDD is numerically indistinguishable from an integer; it is
    # reported with both candidates rather than guessed as a date.
    assert columns["compact"]["detected_type"] == "integer"
    assert any(candidate["type"] == "date" for candidate in columns["compact"]["candidates"])


def test_numeric_identifiers_are_not_automatically_measures(db_session, client):
    dataset = _ingest(
        db_session,
        "orders.csv",
        "order_id,revenue\n1,10.5\n2,20.5\n3,30.5\n",
    )
    columns = _columns(client, dataset.id)
    assert columns["order_id"]["detected_type"] == "integer"
    assert columns["order_id"]["role"] == "likely_identifier"
    assert columns["revenue"]["role"] == "likely_measure"


# ---------------------------------------------------------------- validation


def test_invalid_conversion_is_rejected_with_row_counts_and_samples(client):
    upload = client.post(
        "/datasets/upload",
        files={"file": ("bad.csv", b"amount\n10\n20\noops\n", "text/csv")},
    )
    dataset_id = upload.json()["id"]
    state = _columns(client, dataset_id)["amount"]
    payload = {
        "columns": [_payload(state, final_type="integer", nullable=True)],
        "invalid_value_strategy": "reject",
    }

    response = client.post(f"/datasets/{dataset_id}/schema/validate", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["can_save"] is False
    assert body["columns"][0]["invalid_count"] == 1
    assert body["columns"][0]["invalid_samples"] == ["oops"]


def test_explicit_null_conversion_is_allowed_and_visible(client):
    upload = client.post(
        "/datasets/upload",
        files={"file": ("bad.csv", b"amount\n10\n20\noops\n", "text/csv")},
    )
    dataset_id = upload.json()["id"]
    state = _columns(client, dataset_id)["amount"]
    response = client.post(
        f"/datasets/{dataset_id}/schema/validate",
        json={
                            "columns": [_payload(state, final_type="integer", nullable=True)],
                "invalid_value_strategy": "null",
        },
    )
    body = response.json()
    assert body["can_save"] is True
    assert body["columns"][0]["invalid_count"] == 1
    assert any("become NULL" in warning for warning in body["warnings"])


def test_manual_rename_type_and_exclusion_rebuilds_final_table(db_session, client):
    upload = client.post(
        "/datasets/upload",
        files={
            "file": (
                "manual.csv",
                b"order_id,amount,note\n1,10.5,hello\n2,20.5,world\n",
                "text/csv",
            )
        },
    )
    dataset_id = upload.json()["id"]
    schema = client.get(f"/datasets/{dataset_id}/schema").json()
    by_name = {column["name"]: column for column in schema["columns"]}

    body = {
        "expected_version": schema["schema_version"],
        "columns": [
            _payload(by_name["order_id"], name="order_key", is_primary_key=True),
            _payload(by_name["amount"], final_type="decimal"),
            _payload(by_name["note"], excluded=True),
        ],
        "invalid_value_strategy": "reject",
    }
    response = client.put(f"/datasets/{dataset_id}/schema", json=body)
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["schema_version"] == 2
    assert updated["schema_status"] == "reviewed"

    dataset = db_session.get(Dataset, uuid.UUID(dataset_id))
    db_session.refresh(dataset)
    assert dataset.column_count == 2
    assert dataset.raw_table_name
    physical = db_session.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name=:table ORDER BY ordinal_position"
        ),
        {"table": dataset.table_name},
    ).scalars().all()
    assert physical == ["_row_id", "order_key", "amount"]

    profile = client.get(f"/datasets/{dataset_id}/profile").json()["profile"]
    profile_types = {column["name"]: column["type"] for column in profile["column_profiles"]}
    assert profile_types["amount"] == "float"
    assert "note" not in profile_types


def test_primary_key_duplicates_block_save(client):
    upload = client.post(
        "/datasets/upload",
        files={"file": ("dupes.csv", b"id,value\n1,a\n1,b\n", "text/csv")},
    )
    dataset_id = upload.json()["id"]
    schema = client.get(f"/datasets/{dataset_id}/schema").json()
    by_name = {column["name"]: column for column in schema["columns"]}
    response = client.post(
        f"/datasets/{dataset_id}/schema/validate",
        json={
            "columns": [
                _payload(by_name["id"], is_primary_key=True),
                _payload(by_name["value"]),
            ],
            "invalid_value_strategy": "reject",
        },
    )
    body = response.json()
    assert body["can_save"] is False
    assert any("primary key" in error.lower() for error in body["errors"])


def test_final_schema_drives_sql_validation_and_execution(db_session, client):
    upload = client.post(
        "/datasets/upload",
        files={"file": ("dates.csv", b"event_on,amount\n20240131,10\n20240201,20\n", "text/csv")},
    )
    dataset_id = upload.json()["id"]
    schema = client.get(f"/datasets/{dataset_id}/schema").json()
    by_name = {column["name"]: column for column in schema["columns"]}
    # Eight-digit numbers are valid integers, so the detector cannot call them
    # dates from values alone. The user makes the final date decision here.
    assert by_name["event_on"]["detected_type"] == "integer"

    saved = client.put(
        f"/datasets/{dataset_id}/schema",
        json={
            "expected_version": 1,
            "columns": [
                _payload(by_name["event_on"], final_type="date"),
                _payload(by_name["amount"], final_type="decimal"),
            ],
            "invalid_value_strategy": "reject",
        },
    )
    assert saved.status_code == 200, saved.text
    dataset = db_session.get(Dataset, uuid.UUID(dataset_id))
    db_session.refresh(dataset)

    storage_type = db_session.execute(
        text(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name=:table AND column_name='event_on'"
        ),
        {"table": dataset.table_name},
    ).scalar_one()
    assert storage_type == "date"

    from app.services.sql_validation_service import SQLValidationService

    validator = SQLValidationService(dataset.table_name)
    result = validator.validate(
        f'SELECT EXTRACT(YEAR FROM event_on) AS yr, SUM(amount) AS total FROM "{dataset.table_name}" GROUP BY 1'
    )
    assert result.valid is True, result.validation_errors

    rows = db_session.execute(
        text(
            f'SELECT EXTRACT(YEAR FROM event_on) AS yr, SUM(amount) AS total '
            f'FROM "{dataset.table_name}" GROUP BY 1 ORDER BY 1'
        )
    ).all()
    assert rows[0].yr == 2024
    assert rows[0].total == 30


def test_unique_constraint_duplicates_block_save(client):
    upload = client.post(
        "/datasets/upload",
        files={"file": ("dupes.csv", b"code,value\nA,1\nA,2\n", "text/csv")},
    )
    dataset_id = upload.json()["id"]
    schema = client.get(f"/datasets/{dataset_id}/schema").json()
    by_name = {column["name"]: column for column in schema["columns"]}
    response = client.post(
        f"/datasets/{dataset_id}/schema/validate",
        json={
            "columns": [
                _payload(by_name["code"], is_unique=True),
                _payload(by_name["value"]),
            ],
            "invalid_value_strategy": "reject",
        },
    )
    body = response.json()
    assert body["can_save"] is False
    assert any("Unique column" in error for error in body["errors"])


def test_stale_schema_version_is_rejected(client):
    upload = client.post(
        "/datasets/upload",
        files={"file": ("v.csv", b"a\n1\n2\n", "text/csv")},
    )
    dataset_id = upload.json()["id"]
    schema = client.get(f"/datasets/{dataset_id}/schema").json()
    column = schema["columns"][0]
    response = client.put(
        f"/datasets/{dataset_id}/schema",
        json={
            "expected_version": 99,
            "columns": [_payload(column)],
            "invalid_value_strategy": "reject",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SCHEMA_VERSION_CONFLICT"


def test_non_nullable_null_conflict_is_reported(client):
    upload = client.post(
        "/datasets/upload",
        files={"file": ("nulls.csv", b"a,b\n1,x\n,y\n", "text/csv")},
    )
    dataset_id = upload.json()["id"]
    by_name = _columns(client, dataset_id)
    response = client.post(
        f"/datasets/{dataset_id}/schema/validate",
        json={
            "columns": [
                _payload(by_name["a"], nullable=False),
                _payload(by_name["b"]),
            ],
            "invalid_value_strategy": "reject",
        },
    )
    body = response.json()
    assert body["can_save"] is False
    assert any("non-nullable" in error for error in body["errors"])


# ----------------------------------------------------------------------- AI


def test_ai_suggestions_are_advisory_and_never_change_final_type(db_session, client):
    upload = client.post(
        "/datasets/upload",
        files={"file": ("ai.csv", b"when\n2024-01-01\n2024-02-01\n", "text/csv")},
    )
    dataset_id = upload.json()["id"]
    schema = client.get(f"/datasets/{dataset_id}/schema").json()
    column = schema["columns"][0]

    # Approve a final schema first: the AI pass must never overwrite it.
    approved = client.put(
        f"/datasets/{dataset_id}/schema",
        json={
            "expected_version": schema["schema_version"],
            "columns": [_payload(column)],
            "invalid_value_strategy": "reject",
        },
    )
    assert approved.status_code == 200, approved.text
    approved_column = approved.json()["columns"][0]

    class StubProvider:
        async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
            return response_model(
                columns=[
                    {
                        "id": approved_column["id"],
                            "suggested_type": "text",
                            "reason": "Deliberately wrong AI interpretation for this test",
                        "confidence": 0.95,
                    }
                ]
            )

    from app.ai.provider import get_ai_provider
    from app.main import app

    app.dependency_overrides[get_ai_provider] = lambda: StubProvider()
    try:
        response = client.post(f"/datasets/{dataset_id}/schema/ai-suggest")
    finally:
        app.dependency_overrides.pop(get_ai_provider, None)

    assert response.status_code == 200, response.text
    suggested = {c["name"]: c for c in response.json()["columns"]}["when"]
    assert suggested["ai_type"] == "text"
    assert suggested["final_type"] == approved_column["final_type"]
    assert suggested["final_type"] == "date"
    stored = db_session.get(Dataset, uuid.UUID(dataset_id))
    db_session.refresh(stored)
    assert stored.final_schema["columns"][0]["final_type"] == "date"


# -------------------------------------------------------------- async upload


def test_background_upload_returns_processing_and_completes(client, db_session):
    response = client.post(
        "/datasets/upload?background=true",
        files={"file": ("bg.csv", b"id,value\n1,10\n2,20\n", "text/csv")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "processing"
    assert body["columns"] == []

    # Starlette's TestClient runs background tasks before returning; a real
    # server returns first. Either way, polling must converge to ready.
    schema = client.get(f"/datasets/{body['id']}/schema").json()
    assert schema["status"] == "ready"
    assert schema["schema_status"] == "detected"
    assert schema["processing_progress"] == 100
    assert schema["raw_available"] is True


def test_excel_upload_reaches_schema_review(client):
    buffer = io.BytesIO()
    pd.DataFrame({"sku": ["A-1", "B-2"], "price": [1.5, 2.5]}).to_excel(
        buffer, index=False, engine="openpyxl"
    )
    response = client.post(
        "/datasets/upload",
        files={
            "file": (
                "catalog.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 201
    schema = client.get(f"/datasets/{response.json()['id']}/schema").json()
    assert schema["status"] == "ready"
    assert {c["name"] for c in schema["columns"]} == {"sku", "price"}


def test_large_csv_keeps_every_row_and_raw_value(db_session, client):
    rows = 5_000
    raw = "id,amount,label\n" + "".join(
        f"{index},{index / 10:.1f},row-{index}\n" for index in range(rows)
    )
    dataset = _ingest(db_session, "large.csv", raw)
    assert dataset.row_count == rows
    assert dataset.processing_progress == 100
    assert dataset.raw_table_name is not None

    raw_count = db_session.execute(
        text(f'SELECT COUNT(*) FROM "{dataset.raw_table_name}"')
    ).scalar_one()
    assert raw_count == rows
    final_count = db_session.execute(
        text(f'SELECT COUNT(*) FROM "{dataset.table_name}"')
    ).scalar_one()
    assert final_count == rows


def test_concurrent_uploads_use_independent_tables(db_session):
    barrier = threading.Barrier(2)

    def upload(name: str):
        with SessionLocal() as session:
            barrier.wait(timeout=20)
            dataset = DatasetIngestionService(session).ingest(
                name, _csv(f"id,value\n1,{name}\n2,{name}\n")
            )
            return dataset.id, dataset.table_name, dataset.row_count, dataset.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result(timeout=60) for future in [pool.submit(upload, "a.csv"), pool.submit(upload, "b.csv")]]

    assert len({table for _, table, _, _ in results}) == 2
    assert all(rows == 2 and status == "ready" for _, _, rows, status in results)
    for dataset_id, _, _, _ in results:
        stored = db_session.get(Dataset, dataset_id)
        db_session.refresh(stored)
        assert stored is not None and stored.status == "ready"
