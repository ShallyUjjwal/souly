"""Workbook ingestion: inspect sheets, import each selection as its own dataset."""

import io

import pandas as pd
import pytest
from sqlalchemy import text

from app.guest import service as guest_service
from app.models import DataColumn, Dataset
from app.models.guest import GUEST_DATASET_LIMIT
from app.services import ingestion_service as mod
from app.services.ingestion_service import MAX_WORKBOOK_SHEETS, DatasetIngestionService
from app.utils.errors import SoulyError, ValidationFailedError

pytestmark = pytest.mark.usefixtures("db_engine")

_EXCEL_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _workbook_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False)
    return buffer.getvalue()


def _two_sheet_book() -> bytes:
    return _workbook_bytes(
        {
            "Sales": pd.DataFrame({"Product": ["Widget", "Gadget"], "Revenue": [10, 20]}),
            "Returns": pd.DataFrame({"Product": ["Widget"], "Refund": [5]}),
        }
    )


# ------------------------------------------------------------------- inspect


def test_inspect_lists_every_worksheet_without_creating_datasets(db_session):
    before = db_session.query(Dataset).count()
    info = DatasetIngestionService(db_session).inspect_workbook("quarterly.xlsx", _two_sheet_book())

    assert info["source_type"] == "xlsx"
    assert info["sheet_count"] == 2
    assert info["max_sheets"] == MAX_WORKBOOK_SHEETS
    assert [sheet["name"] for sheet in info["sheets"]] == ["Sales", "Returns"]

    sales = info["sheets"][0]
    assert sales["row_count"] == 2
    assert sales["column_count"] == 2
    assert sales["columns"] == ["Product", "Revenue"]

    # Read-only: inspection must not create a dataset row or a table.
    assert db_session.query(Dataset).count() == before


def test_inspect_rejects_non_workbook(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).inspect_workbook(
            "data.csv", b"a,b\n1,2\n"
        )
    assert exc_info.value.code == "UNSUPPORTED_FILE_TYPE"


# ---------------------------------------------------------------- import


def test_single_dataset_upload_still_reads_first_sheet_only(db_session):
    # Backward compatibility: POST /datasets/upload keeps using the first sheet.
    dataset = DatasetIngestionService(db_session).ingest("quarterly.xlsx", _two_sheet_book())

    assert dataset.status == "ready"
    assert dataset.sheet_name is None
    assert dataset.row_count == 2
    columns = {c.column_name for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id)}
    assert columns == {"product", "revenue"}


def test_import_multiple_sheets_creates_one_dataset_per_sheet(db_session):
    created, errors, source_type = DatasetIngestionService(db_session).ingest_workbook(
        "quarterly.xlsx", _two_sheet_book(), ["Sales", "Returns"]
    )

    assert errors == []
    assert source_type == "xlsx"
    assert len(created) == 2
    assert [d.name for d in created] == ["Quarterly — Sales", "Quarterly — Returns"]
    assert [d.sheet_name for d in created] == ["Sales", "Returns"]
    assert [d.row_count for d in created] == [2, 1]
    assert all(d.status == "ready" for d in created)
    assert len({d.table_name for d in created}) == 2

    sales_rows = db_session.execute(text(f'SELECT * FROM "{created[0].table_name}"')).mappings().all()
    assert sales_rows[0]["product"] == "Widget"


def test_import_selected_subset_only(db_session):
    created, errors, _ = DatasetIngestionService(db_session).ingest_workbook(
        "quarterly.xlsx", _two_sheet_book(), ["Returns"]
    )

    assert errors == []
    assert len(created) == 1
    assert created[0].sheet_name == "Returns"
    assert db_session.query(Dataset).count() == 1


def test_empty_sheet_reported_without_creating_a_dataset(db_session):
    book = _workbook_bytes(
        {
            "Sales": pd.DataFrame({"Product": ["Widget"], "Revenue": [10]}),
            "Empty": pd.DataFrame({"a": [], "b": []}),
        }
    )
    created, errors, _ = DatasetIngestionService(db_session).ingest_workbook(
        "book.xlsx", book, ["Sales", "Empty"]
    )

    assert len(created) == 1
    assert created[0].sheet_name == "Sales"
    assert len(errors) == 1
    assert errors[0]["sheet_name"] == "Empty"
    assert errors[0]["code"] == "EMPTY_SHEET"
    assert errors[0]["dataset_id"] is None
    # Only the successful sheet created a dataset row.
    assert db_session.query(Dataset).count() == 1


def test_one_failing_sheet_does_not_corrupt_the_others(db_session, monkeypatch):
    book = _workbook_bytes(
        {
            "Good": pd.DataFrame({"value": [1, 2]}),
            "Bad": pd.DataFrame({"explode": [1]}),
        }
    )
    original = mod.DatasetIngestionService._build_final_frame

    def _flaky(self, df, detections):
        if "explode" in df.columns:
            raise RuntimeError("simulated sheet failure")
        return original(self, df, detections)

    monkeypatch.setattr(mod.DatasetIngestionService, "_build_final_frame", _flaky)

    created, errors, _ = DatasetIngestionService(db_session).ingest_workbook(
        "mixed.xlsx", book, ["Good", "Bad"]
    )

    assert [d.sheet_name for d in created] == ["Good"]
    assert created[0].status == "ready"
    assert len(errors) == 1
    assert errors[0]["sheet_name"] == "Bad"
    assert errors[0]["code"] == "INGESTION_FAILED"
    assert errors[0]["dataset_id"] is not None

    bad = db_session.get(Dataset, errors[0]["dataset_id"])
    assert bad is not None
    assert bad.status == "failed"
    assert bad.table_name is not None

    # The successful sheet's data is intact and queryable.
    good_rows = db_session.execute(text(f'SELECT * FROM "{created[0].table_name}"')).mappings().all()
    assert len(good_rows) == 2


# ---------------------------------------------------------------- validation


def test_unknown_sheet_rejected_before_creating_anything(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest_workbook(
            "quarterly.xlsx", _two_sheet_book(), ["Sales", "Nope"]
        )
    assert exc_info.value.code == "SHEET_NOT_FOUND"
    assert exc_info.value.details["sheets"] == ["Nope"]
    assert db_session.query(Dataset).count() == 0


def test_no_sheets_selected_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest_workbook("quarterly.xlsx", _two_sheet_book(), [])
    assert exc_info.value.code == "NO_SHEETS_SELECTED"
    assert db_session.query(Dataset).count() == 0


def test_too_many_sheets_rejected(db_session):
    names = [f"Sheet{i}" for i in range(1, MAX_WORKBOOK_SHEETS + 2)]
    book = _workbook_bytes({name: pd.DataFrame({"a": [1]}) for name in names})

    with pytest.raises(ValidationFailedError) as exc_info:
        DatasetIngestionService(db_session).ingest_workbook("wide.xlsx", book, names)
    assert exc_info.value.code == "TOO_MANY_SHEETS"
    assert db_session.query(Dataset).count() == 0


def test_capacity_callback_runs_before_any_dataset_is_created(db_session):
    seen: list[int] = []

    def _refuse(count: int) -> None:
        seen.append(count)
        raise SoulyError(code="GUEST_DATASET_LIMIT", message="no room", status_code=429)

    with pytest.raises(SoulyError):
        DatasetIngestionService(db_session).ingest_workbook(
            "quarterly.xlsx", _two_sheet_book(), ["Sales", "Returns"], before_create=_refuse
        )

    assert seen == [2]  # one dataset per selected sheet
    assert db_session.query(Dataset).count() == 0


def test_guest_capacity_accounts_for_every_selected_sheet(db_session):
    session, _ = guest_service.create_session(db_session)

    # Exactly at the cap is allowed...
    guest_service.ensure_dataset_capacity(db_session, session.id, requested=GUEST_DATASET_LIMIT)

    # ...one more than the cap is refused before anything is written.
    with pytest.raises(SoulyError) as exc_info:
        guest_service.ensure_dataset_capacity(
            db_session, session.id, requested=GUEST_DATASET_LIMIT + 1
        )
    assert exc_info.value.code == "GUEST_DATASET_LIMIT"
    assert db_session.query(Dataset).filter_by(guest_session_id=session.id).count() == 0
