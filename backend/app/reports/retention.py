"""Export retention (H4, spec §40).

Generated PDF/PPTX files accumulate under the export storage root and, until
now, nothing ever removed them: `EXPORT_RETENTION_DAYS` existed but no code
called a cleanup. This module is the safe entry point.

Why the old helper was never scheduled: `cleanup_expired_exports()` deleted
every file under the storage root purely by mtime. It knew nothing about
database rows, deliveries or share links, so scheduling it could have removed a
file an emailed delivery or a download still needed.

Rules here, all conservative:

* only exports whose row is **completed** and older than the window are
  candidates;
* the file itself must also be older than the window (a re-written file is
  never deleted);
* an export referenced by any delivery row is kept — a scheduled delivery
  history still points at it;
* the newest completed export of each report is always kept, so a report never
  loses its only downloadable file;
* a delete failure is counted and logged, never raised, and every other file is
  still considered.

The export row is history and is never deleted: a later download of a removed
file answers 410 with "generate a new export"
(`ReportExportService.get_export_file`).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import ReportDelivery, ReportExport
from app.storage.files import FileStorage

logger = logging.getLogger(__name__)

_EMPTY = {"scanned": 0, "deleted": 0, "retained": 0, "failed": 0}


def purge_records(
    records: Iterable[ReportExport],
    storage: FileStorage,
    *,
    cutoff: datetime,
    protected_ids: frozenset[uuid.UUID] | set[uuid.UUID] = frozenset(),
    keep_ids: frozenset[uuid.UUID] | set[uuid.UUID] = frozenset(),
) -> dict[str, int]:
    """Deletes the files of the given (already age-filtered) export records."""
    counts = dict(_EMPTY)
    for record in records:
        counts["scanned"] += 1
        if record.id in protected_ids or record.id in keep_ids or not record.file_path:
            counts["retained"] += 1
            continue
        try:
            if not storage.exists(record.file_path):
                counts["retained"] += 1
                continue
            modified = storage.modified_at(record.file_path)
            if modified is not None and modified >= cutoff.timestamp():
                counts["retained"] += 1
                continue
            if storage.delete(record.file_path):
                counts["deleted"] += 1
            else:
                counts["retained"] += 1
        except OSError:
            counts["failed"] += 1
            logger.warning("export_cleanup_failed export_id=%s", record.id)
    return counts


def newest_completed_ids(db: Session, report_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """The most recent completed export id per report (always retained)."""
    if not report_ids:
        return set()
    rows = (
        db.query(ReportExport.id, ReportExport.report_id, ReportExport.created_at)
        .filter(
            ReportExport.report_id.in_(report_ids),
            ReportExport.status == "completed",
        )
        .all()
    )
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    newest: dict[uuid.UUID, tuple[datetime, uuid.UUID]] = {}
    for export_id, report_id, created_at in rows:
        moment = created_at or epoch
        current = newest.get(report_id)
        if current is None or moment > current[0]:
            newest[report_id] = (moment, export_id)
    return {export_id for _, export_id in newest.values()}


def referenced_export_ids(db: Session) -> set[uuid.UUID]:
    """Export ids a delivery row still references."""
    rows = (
        db.query(ReportDelivery.export_id)
        .filter(ReportDelivery.export_id.isnot(None))
        .all()
    )
    return {row[0] for row in rows}


def purge_expired_exports(
    db: Session,
    storage: FileStorage,
    retention_days: int,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Removes export files older than `retention_days`. 0 disables nothing."""
    if retention_days <= 0:
        return dict(_EMPTY)

    moment = now or datetime.now(timezone.utc)
    cutoff = moment - timedelta(days=retention_days)
    records = (
        db.query(ReportExport)
        .filter(
            ReportExport.status == "completed",
            ReportExport.file_path.isnot(None),
            ReportExport.created_at < cutoff,
        )
        .all()
    )
    if not records:
        return dict(_EMPTY)

    counts = purge_records(
        records,
        storage,
        cutoff=cutoff,
        protected_ids=referenced_export_ids(db),
        keep_ids=newest_completed_ids(db, {record.report_id for record in records}),
    )
    if counts["deleted"] or counts["failed"]:
        logger.info("export_cleanup_removed counts=%s", counts)
    return counts
