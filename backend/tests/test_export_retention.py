"""H4: export retention rules.

These tests drive `purge_records` directly (real ORM `ReportExport` instances
and a real `LocalFileStorage` on a temp directory) so every rule is exercised
without touching any existing export file: expiry, the retention window, the
delivery reference, the newest-export-per-report rule, a recently written file,
delete failures, and the disabled default.
"""

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.models import ReportExport
from app.reports.retention import purge_expired_exports, purge_records
from app.storage.files import LocalFileStorage

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
RETENTION_DAYS = 7
CUTOFF = NOW - timedelta(days=RETENTION_DAYS)


@pytest.fixture()
def storage(tmp_path):
    return LocalFileStorage(root=str(tmp_path / "exports"))


def _record(storage, *, report_id=None, age_days=30, file_age_days=None, with_file=True):
    export_id = uuid.uuid4()
    path = f"exports/{export_id}.pdf"
    if with_file:
        storage.save(path, b"%PDF-1.4")
        stamp = (NOW - timedelta(days=file_age_days if file_age_days is not None else age_days)).timestamp()
        os.utime(storage._resolve(path), (stamp, stamp))
    return ReportExport(
        id=export_id,
        report_id=report_id or uuid.uuid4(),
        format="pdf",
        status="completed",
        file_path=path,
        created_at=NOW - timedelta(days=age_days),
    )


def _path(record):
    return record.file_path


def test_expired_export_file_is_removed(storage):
    record = _record(storage, age_days=30)

    counts = purge_records([record], storage, cutoff=CUTOFF)

    assert counts["deleted"] == 1
    assert counts["retained"] == 0
    assert storage.exists(_path(record)) is False


def test_export_inside_the_retention_window_is_kept(storage):
    record = _record(storage, age_days=3)

    counts = purge_records([record], storage, cutoff=CUTOFF)

    assert counts["deleted"] == 0
    assert counts["retained"] == 1
    assert storage.exists(_path(record)) is True


def test_file_written_recently_is_kept_even_when_the_row_is_old(storage):
    record = _record(storage, age_days=90, file_age_days=0)

    counts = purge_records([record], storage, cutoff=CUTOFF)

    assert counts["deleted"] == 0
    assert counts["retained"] == 1
    assert storage.exists(_path(record)) is True


def test_export_referenced_by_a_delivery_is_kept(storage):
    record = _record(storage, age_days=30)

    counts = purge_records([record], storage, cutoff=CUTOFF, protected_ids={record.id})

    assert counts["deleted"] == 0
    assert counts["retained"] == 1
    assert storage.exists(_path(record)) is True


def test_newest_export_per_report_is_kept(storage):
    report_id = uuid.uuid4()
    newest = _record(storage, report_id=report_id, age_days=30)
    older = _record(storage, report_id=report_id, age_days=60)

    counts = purge_records([newest, older], storage, cutoff=CUTOFF, keep_ids={newest.id})

    assert counts["deleted"] == 1
    assert counts["retained"] == 1
    assert storage.exists(_path(newest)) is True
    assert storage.exists(_path(older)) is False


def test_missing_file_is_counted_as_retained(storage):
    record = _record(storage, age_days=30, with_file=False)

    counts = purge_records([record], storage, cutoff=CUTOFF)

    assert counts == {"scanned": 1, "deleted": 0, "retained": 1, "failed": 0}


def test_delete_failure_is_counted_and_does_not_stop_the_tick(storage):
    class _FailingOnce(LocalFileStorage):
        def __init__(self, root, failing_path):
            super().__init__(root=root)
            self._failing_path = failing_path

        def delete(self, relative_path):
            if relative_path == self._failing_path:
                raise OSError("file is gone")
            return super().delete(relative_path)

    failing = _FailingOnce(root=str(storage._root), failing_path="pending")
    blocked = _record(failing, age_days=30)
    removable = _record(failing, age_days=30)
    failing._failing_path = _path(blocked)

    counts = purge_records([blocked, removable], failing, cutoff=CUTOFF)

    assert counts["failed"] == 1
    assert counts["deleted"] == 1
    assert failing.exists(_path(removable)) is False


def test_zero_retention_days_disables_cleanup_entirely(storage):
    # No database is touched when retention is disabled.
    counts = purge_expired_exports(None, storage, 0)

    assert counts == {"scanned": 0, "deleted": 0, "retained": 0, "failed": 0}
