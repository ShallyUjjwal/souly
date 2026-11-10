import io

import pandas as pd
import pytest
from sqlalchemy import text

from app.models import DataColumn, Dataset
from app.services.ingestion_service import DatasetIngestionService
from app.utils.errors import SoulyError, ValidationFailedError

pytestmark = pytest.mark.usefixtures("db_engine")


def _csv_bytes(text_content: str) -> bytes:
    return text_content.encode("utf-8")


def _xlsx_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_excel(buf, index=False, engine="openpyxl")
    return buf.getvalue()


# --------------------------------------------------------------------- valid


def test_valid_csv_upload_creates_dataset_columns_and_table(db_session):
    csv = _csv_bytes(
        "order_date,customer,revenue,is_active\n"
        "2024-01-05,Alice,1200.50,true\n"
        "2024-02-10,Bob,,false\n"
        "2024-03-15,Carol,999,true\n"
    )
    dataset = DatasetIngestionService(db_session).ingest("sales_data.csv", csv)

    assert dataset.status == "ready"
    assert dataset.name == "Sales Data"
    assert dataset.original_filename == "sales_data.csv"
    assert dataset.source_type == "csv"
    assert dataset.row_count == 3
    assert dataset.column_count == 4
    assert dataset.table_name.startswith("souly_dataset_")

    columns = db_session.query(DataColumn).filter_by(dataset_id=dataset.id).all()
    by_name = {c.column_name: c for c in columns}
    assert set(by_name) == {"order_date", "customer", "revenue", "is_active"}
    assert by_name["order_date"].detected_type == "date"
    assert by_name["revenue"].detected_type == "float"
    assert by_name["revenue"].null_count == 1
    assert by_name["is_active"].detected_type == "boolean"

    rows = db_session.execute(text(f'SELECT * FROM "{dataset.table_name}" ORDER BY _row_id')).mappings().all()
    assert len(rows) == 3
    assert rows[0]["customer"] == "Alice"
    assert rows[1]["revenue"] is None


def test_valid_xlsx_upload(db_session):
    df = pd.DataFrame(
        {
            "Product": ["Widget", "Gadget"],
            "Units Sold": [10, 25],
            "Unit Price": [9.99, 19.5],
        }
    )
    dataset = DatasetIngestionService(db_session).ingest("catalog.xlsx", _xlsx_bytes(df))

    assert dataset.status == "ready"
    assert dataset.source_type == "xlsx"
    assert dataset.row_count == 2
    assert dataset.column_count == 3

    rows = db_session.execute(text(f'SELECT * FROM "{dataset.table_name}" ORDER BY _row_id')).mappings().all()
    assert rows[0]["product"] == "Widget"
    assert rows[0]["units_sold"] == 10
    assert rows[1]["unit_price"] == 19.5


def test_numeric_types_integer_vs_float(db_session):
    csv = _csv_bytes("qty,price\n1,9.99\n2,19.50\n3,0.50\n")
    dataset = DatasetIngestionService(db_session).ingest("numbers.csv", csv)

    columns = {c.column_name: c for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id)}
    assert columns["qty"].detected_type == "integer"
    assert columns["price"].detected_type == "float"


def test_string_columns_never_misdetected_as_date(db_session):
    csv = _csv_bytes("product\nProduct A\nProduct B\nProduct C\n")
    dataset = DatasetIngestionService(db_session).ingest("products.csv", csv)

    columns = {c.column_name: c for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id)}
    assert columns["product"].detected_type == "string"


def test_boolean_column_detection(db_session):
    csv = _csv_bytes("active\ntrue\nfalse\ntrue\nfalse\n")
    dataset = DatasetIngestionService(db_session).ingest("flags.csv", csv)

    columns = {c.column_name: c for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id)}
    assert columns["active"].detected_type == "boolean"


def test_date_column_detection(db_session):
    csv = _csv_bytes("signup_date\n2024-01-01\n2024-06-15\n2024-12-31\n")
    dataset = DatasetIngestionService(db_session).ingest("signups.csv", csv)

    columns = {c.column_name: c for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id)}
    assert columns["signup_date"].detected_type == "date"


def test_null_values_handled(db_session):
    csv = _csv_bytes("a,b\n1,x\n,y\n3,\n")
    dataset = DatasetIngestionService(db_session).ingest("nulls.csv", csv)

    columns = {c.column_name: c for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id)}
    assert columns["a"].null_count == 1
    assert columns["b"].null_count == 1

    rows = db_session.execute(text(f'SELECT * FROM "{dataset.table_name}" ORDER BY _row_id')).mappings().all()
    assert rows[1]["a"] is None
    assert rows[2]["b"] is None


def test_unicode_text_preserved(db_session):
    csv = "name,note\n1,Héllo Wörld\n2,日本語テスト\n".encode("utf-8")
    dataset = DatasetIngestionService(db_session).ingest("unicode.csv", csv)

    rows = db_session.execute(text(f'SELECT * FROM "{dataset.table_name}" ORDER BY _row_id')).mappings().all()
    assert rows[0]["note"] == "Héllo Wörld"
    assert rows[1]["note"] == "日本語テスト"


def test_duplicate_and_empty_column_names_become_unique(db_session):
    df = pd.DataFrame([[1, 2, 3]], columns=["customer", "customer", ""])
    dataset = DatasetIngestionService(db_session).ingest("dupes.xlsx", _xlsx_bytes(df))

    columns = sorted(c.column_name for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id))
    assert len(columns) == 3
    assert len(set(columns)) == 3  # all distinct -- no ambiguous DB columns
    assert "customer" in columns


# ------------------------------------------------------------------- invalid


def test_unsupported_extension_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("notes.txt", b"hello world")
    assert exc_info.value.code == "UNSUPPORTED_FILE_TYPE"


def test_empty_file_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("empty.csv", b"")
    assert exc_info.value.code == "EMPTY_FILE"


def test_malformed_csv_rejected(db_session):
    # Inconsistent field counts across rows -- pandas' C parser raises ParserError.
    bad_csv = b"a,b,c\n1,2\n3,4,5,6,7\n"
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("bad.csv", bad_csv)
    assert exc_info.value.code == "INVALID_DATASET"


def test_malformed_excel_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("bad.xlsx", b"this is not a zip/xlsx file at all")
    assert exc_info.value.code == "INVALID_DATASET"


def test_oversized_file_rejected(db_session, monkeypatch):
    # Rather than uploading a real 50 MB+ file, lower the configured ceiling to
    # something a small payload already exceeds, and go through the real ingest()
    # path so this actually exercises the service's size check, not just the helper.
    service = DatasetIngestionService(db_session)
    monkeypatch.setattr(service.settings, "max_upload_size_mb", 0)

    content = b"a,b\n1,2\n" * 1000
    with pytest.raises(ValidationFailedError) as exc_info:
        service.ingest("too_big.csv", content)
    assert exc_info.value.code == "FILE_TOO_LARGE"


def test_empty_dataset_zero_rows_rejected(db_session):
    csv = _csv_bytes("a,b,c\n")  # header only, no data rows
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest("headers_only.csv", csv)
    assert exc_info.value.code == "INVALID_DATASET"


# --------------------------------------------------------------- db effects


def test_dataset_and_columns_queryable_after_upload(db_session):
    csv = _csv_bytes("x,y\n1,2\n3,4\n")
    dataset = DatasetIngestionService(db_session).ingest("xy.csv", csv)

    fetched = db_session.get(Dataset, dataset.id)
    assert fetched is not None
    assert fetched.status == "ready"
    assert fetched.row_count == 2
    assert fetched.column_count == 2

    column_count = db_session.query(DataColumn).filter_by(dataset_id=dataset.id).count()
    assert column_count == 2

    table_exists = db_session.execute(
        text("SELECT to_regclass(:name)"), {"name": dataset.table_name}
    ).scalar()
    assert table_exists is not None


# --------------------------------------------------------------- failure cleanup


def test_ingestion_failure_marks_dataset_failed_and_drops_table(db_session, monkeypatch):
    from app.services import ingestion_service as mod

    csv = _csv_bytes("a,b\n1,2\n3,4\n")

    def _boom(self, dataset, df, profiles):
        raise RuntimeError("simulated failure during materialization")

    monkeypatch.setattr(mod.DatasetIngestionService, "_materialize", _boom)

    with pytest.raises(SoulyError) as exc_info:
        DatasetIngestionService(db_session).ingest("will_fail.csv", csv)
    assert exc_info.value.code == "INGESTION_FAILED"

    datasets = db_session.query(Dataset).filter_by(original_filename="will_fail.csv").all()
    assert len(datasets) == 1
    failed = datasets[0]
    assert failed.status == "failed"

    # The physical table must not exist -- Postgres DDL is transactional, so the
    # rollback inside ingest() undoes the CREATE TABLE along with everything else
    # from the failed materialize() attempt.
    table_exists = db_session.execute(
        text("SELECT to_regclass(:name)"), {"name": failed.table_name}
    ).scalar()
    assert table_exists is None

    # No misleading "ready" dataset, and no orphaned DataColumn rows.
    assert db_session.query(DataColumn).filter_by(dataset_id=failed.id).count() == 0
