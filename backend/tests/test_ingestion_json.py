"""JSON ingestion: one document, top-level array of objects, lossless flattening."""

import json

import pytest
from sqlalchemy import text

from app.models import DataColumn, Dataset
from app.services.ingestion_service import DatasetIngestionService
from app.utils.errors import ValidationFailedError

pytestmark = pytest.mark.usefixtures("db_engine")


def _json_bytes(payload) -> bytes:
    return json.dumps(payload).encode("utf-8")


def _columns(dataset, db_session) -> dict[str, DataColumn]:
    return {
        column.column_name: column
        for column in db_session.query(DataColumn).filter_by(dataset_id=dataset.id)
    }


def _rows(dataset, db_session):
    return (
        db_session.execute(text(f'SELECT * FROM "{dataset.table_name}" ORDER BY _row_id'))
        .mappings()
        .all()
    )


# --------------------------------------------------------------------- valid


def test_json_array_of_objects_creates_dataset_and_table(db_session):
    payload = [
        {"id": 1, "customer": "Alice", "revenue": 1200.5},
        {"id": 2, "customer": "Bob", "revenue": 999},
    ]
    dataset = DatasetIngestionService(db_session).ingest("sales.json", _json_bytes(payload))

    assert dataset.status == "ready"
    assert dataset.source_type == "json"
    assert dataset.sheet_name is None
    assert dataset.name == "Sales"
    assert dataset.row_count == 2
    assert dataset.column_count == 3

    columns = _columns(dataset, db_session)
    assert set(columns) == {"id", "customer", "revenue"}
    assert columns["id"].detected_type == "integer"
    assert columns["revenue"].detected_type == "float"

    rows = _rows(dataset, db_session)
    assert rows[0]["customer"] == "Alice"
    assert rows[1]["id"] == 2


def test_nested_objects_become_dot_paths(db_session):
    payload = [{"user": {"name": "Ana", "address": {"city": "Lisbon"}}, "total": 10}]
    dataset = DatasetIngestionService(db_session).ingest("nested.json", _json_bytes(payload))

    columns = _columns(dataset, db_session)
    assert set(columns) == {"user_name", "user_address_city", "total"}

    rows = _rows(dataset, db_session)
    assert rows[0]["user_name"] == "Ana"
    assert rows[0]["user_address_city"] == "Lisbon"


def test_arrays_are_stored_as_compact_json_text(db_session):
    payload = [{"tags": ["a", "b"], "meta": [1, {"k": "v"}]}]
    dataset = DatasetIngestionService(db_session).ingest("arrays.json", _json_bytes(payload))

    rows = _rows(dataset, db_session)
    assert rows[0]["tags"] == '["a","b"]'
    assert rows[0]["meta"] == '[1,{"k":"v"}]'


def test_missing_keys_become_null(db_session):
    payload = [{"a": 1}, {"b": 2}]
    dataset = DatasetIngestionService(db_session).ingest("sparse.json", _json_bytes(payload))

    assert dataset.row_count == 2
    columns = _columns(dataset, db_session)
    assert columns["a"].null_count == 1
    assert columns["b"].null_count == 1

    rows = _rows(dataset, db_session)
    assert rows[0]["b"] is None
    assert rows[1]["a"] is None


def test_explicit_null_and_missing_are_both_null(db_session):
    payload = [{"value": None}, {}]
    dataset = DatasetIngestionService(db_session).ingest("nulls.json", _json_bytes(payload))

    rows = _rows(dataset, db_session)
    assert len(rows) == 2
    assert rows[0]["value"] is None
    assert rows[1]["value"] is None


def test_duplicate_rows_are_preserved(db_session):
    payload = [{"a": 1, "b": "x"}, {"a": 1, "b": "x"}]
    dataset = DatasetIngestionService(db_session).ingest("dupes.json", _json_bytes(payload))

    assert dataset.row_count == 2
    assert len(_rows(dataset, db_session)) == 2


def test_literal_dotted_key_does_not_overwrite_nested_path(db_session):
    # "a.b" (flat key) and a -> b (nested) must both survive; the identifier
    # normalizer may rename the second, but no value may be lost.
    payload = [{"a.b": 1, "a": {"b": 2}}]
    dataset = DatasetIngestionService(db_session).ingest("collision.json", _json_bytes(payload))

    columns = sorted(c.column_name for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id))
    assert len(columns) == 2
    assert len(set(columns)) == 2

    rows = _rows(dataset, db_session)
    values = {rows[0][name] for name in columns}
    assert values == {1, 2}  # neither value overwrote the other


def test_unicode_text_preserved(db_session):
    payload = [{"name": "Héllo Wörld", "note": "日本語テスト"}]
    dataset = DatasetIngestionService(db_session).ingest("unicode.json", _json_bytes(payload))

    rows = _rows(dataset, db_session)
    assert rows[0]["name"] == "Héllo Wörld"
    assert rows[0]["note"] == "日本語テスト"


def test_empty_object_is_retained_as_json_text(db_session):
    payload = [{"id": 1, "meta": {}}, {"id": 2, "meta": {"k": 1}}]
    dataset = DatasetIngestionService(db_session).ingest("empty_object.json", _json_bytes(payload))

    columns = _columns(dataset, db_session)
    assert "meta" in columns
    assert "meta_k" in columns

    rows = _rows(dataset, db_session)
    assert rows[0]["meta"] == "{}"
    assert rows[0]["meta_k"] is None
    assert rows[1]["meta_k"] == 1


# ------------------------------------------------------------------- invalid


def test_non_array_top_level_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("object.json", _json_bytes({"a": 1}))
    assert exc_info.value.code == "INVALID_DATASET"
    assert "top-level array" in exc_info.value.message


def test_non_object_rows_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("scalars.json", _json_bytes([1, 2, 3]))
    assert exc_info.value.code == "INVALID_DATASET"
    assert "Row 1" in exc_info.value.message


def test_ndjson_is_rejected_with_a_clear_message(db_session):
    ndjson = b'{"a": 1}\n{"a": 2}\n'
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("lines.json", ndjson)
    assert exc_info.value.code == "INVALID_DATASET"
    assert "JSON Lines" in exc_info.value.message


def test_malformed_json_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("broken.json", b'[{"a": 1},]')
    assert exc_info.value.code == "INVALID_DATASET"


def test_empty_json_array_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("empty_array.json", b"[]")
    assert exc_info.value.code == "INVALID_DATASET"


def test_json_must_be_utf8(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("latin1.json", b'[{"a": "\xff\xfe"}]')
    assert exc_info.value.code == "INVALID_DATASET"
    assert "UTF-8" in exc_info.value.message


def test_empty_json_file_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("empty.json", b"")
    assert exc_info.value.code == "EMPTY_FILE"


def test_json_rejected_when_extension_does_not_match(db_session):
    # A JSON document named .csv is still parsed as CSV; this asserts the
    # dispatcher keys off the verified extension, not the content shape.
    with pytest.raises(ValidationFailedError):
        DatasetIngestionService(db_session).ingest("data.txt", _json_bytes([{"a": 1}]))


def test_failed_json_ingestion_leaves_no_ready_dataset(db_session, monkeypatch):
    from app.services import ingestion_service as mod

    def _boom(self, dataset, df, detections):
        raise RuntimeError("simulated failure during materialization")

    monkeypatch.setattr(mod.DatasetIngestionService, "_materialize", _boom)

    with pytest.raises(Exception):
        DatasetIngestionService(db_session).ingest("will_fail.json", _json_bytes([{"a": 1}]))

    datasets = db_session.query(Dataset).filter_by(original_filename="will_fail.json").all()
    assert len(datasets) == 1
    assert datasets[0].status == "failed"
    assert db_session.query(DataColumn).filter_by(dataset_id=datasets[0].id).count() == 0
