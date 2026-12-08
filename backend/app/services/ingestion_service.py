"""Turns an uploaded CSV/XLSX/XLS/JSON file into a queryable PostgreSQL table
plus the Dataset/DataColumn records that describe it.

The upload path has two phases by design:

1. Parse and retain an all-text raw snapshot. This is the only place original
   values live, so a later manual schema correction can validate conversions
   without guessing or losing cells that the first detector refused to coerce.
2. Build the typed analytical table and profile it.

Small uploads keep the original synchronous contract (`ingest`). The UI can use
`stage_upload` + `process_staged` through the background endpoint so a slow file
does not block the initial response; both paths share the exact same processing
code and therefore the same accuracy/security rules.

A workbook may hold several worksheets. `inspect_workbook` is a read-only sheet
listing; `ingest_workbook` imports each selected worksheet as its OWN dataset
(never concatenated), isolating per-sheet failures so one bad sheet cannot undo
or corrupt the sheets that succeeded.
"""

from __future__ import annotations

import io
import csv
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

import pandas as pd
from sqlalchemy import BigInteger, Column, MetaData, Table, Text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.guest.fence import acquire as acquire_guest_fence
from app.models import DataColumn, Dataset
from app.services.profiling_service import ProfilingService
from app.services.semantic_service import SemanticService
from app.services.schema_service import (
    ROW_ID_COLUMN,
    coerce_series,
    detect_dataframe,
    snapshot_columns,
    sqlalchemy_type_for,
)
from app.utils import file_validation
from app.utils.errors import SoulyError, ValidationFailedError
from app.utils.sql_identifiers import quote_identifier

_MAX_IDENTIFIER_LEN = 63
_RESERVED_COLUMN_NAMES = {"_row_id"}

# Upper bound on worksheets imported in one request. Each sheet is a full
# dataset (table + profile), so this bounds both request time and data volume.
MAX_WORKBOOK_SHEETS = 20
_WORKBOOK_SOURCE_TYPES = ("xlsx", "xls")


class DatasetIngestionService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()

    # ------------------------------------------------------------------ public

    def ingest(
        self,
        filename: str,
        content: bytes,
        workspace_id: uuid.UUID | None = None,
        created_by_user_id: uuid.UUID | None = None,
        guest_session_id: uuid.UUID | None = None,
    ) -> Dataset:
        """Synchronous compatibility path used by tests and small uploads."""
        validated = file_validation.validate_upload(filename, content, self.settings.max_upload_size_mb)
        df = self._parse(validated.content, validated.source_type)
        self._reject_if_empty(df)

        dataset = self._new_dataset(
            filename=filename,
            source_type=validated.source_type,
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            guest_session_id=guest_session_id,
            stage="parsing",
            progress=10,
        )
        self.db.add(dataset)
        self.db.commit()
        self.db.refresh(dataset)

        try:
            self._process_frame(dataset, df)
            self.db.commit()
        except Exception as exc:
            self._mark_failed(dataset, exc)
            raise SoulyError(
                code="INGESTION_FAILED",
                message="The dataset could not be ingested and has been marked as failed.",
                status_code=500,
            ) from exc

        self.db.refresh(dataset)
        return dataset

    def stage_upload(
        self,
        filename: str,
        content: bytes,
        workspace_id: uuid.UUID | None = None,
        created_by_user_id: uuid.UUID | None = None,
        guest_session_id: uuid.UUID | None = None,
    ) -> tuple[Dataset, str]:
        """Persist the upload for background processing and return immediately.

        Validation still happens before the response (type, magic bytes, size,
        empty file); only the expensive parse/materialize/profile work is deferred.
        """
        validated = file_validation.validate_upload(filename, content, self.settings.max_upload_size_mb)
        dataset = self._new_dataset(
            filename=filename,
            source_type=validated.source_type,
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            guest_session_id=guest_session_id,
            stage="queued",
            progress=2,
        )
        self.db.add(dataset)
        self.db.commit()
        self.db.refresh(dataset)

        upload_dir = Path(self.settings.upload_dir)
        upload_dir.mkdir(parents=True, exist_ok=True)
        path = upload_dir / f"{dataset.id}.upload"
        path.write_bytes(validated.content)
        return dataset, str(path)

    def process_staged(self, dataset_id: uuid.UUID, path: str) -> Dataset:
        """Background entry point. Uses the dataset's own session/transaction."""
        dataset = self.db.get(Dataset, dataset_id)
        if dataset is None:
            raise SoulyError(code="DATASET_NOT_FOUND", message="The uploaded dataset is no longer available.", status_code=404)
        dataset.processing_started_at = datetime.now(timezone.utc)
        dataset.processing_stage = "parsing"
        dataset.processing_progress = 10
        self.db.commit()
        try:
            content = Path(path).read_bytes()
            df = self._parse(content, dataset.source_type, dataset.sheet_name)
            self._reject_if_empty(df)
            self._process_frame(dataset, df)
            self.db.commit()
            self.db.refresh(dataset)
            return dataset
        except Exception as exc:
            self._mark_failed(dataset, exc)
            raise
        finally:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass

    # ---------------------------------------------------------------- workbook

    def inspect_workbook(self, filename: str, content: bytes) -> dict[str, Any]:
        """Read-only worksheet metadata so the UI can offer a selection.

        Nothing is written: no dataset row and no table is created here.
        """
        validated, frames = self._workbook_frames(filename, content)
        sheets = [
            {
                "name": str(name),
                "row_count": int(frame.shape[0]),
                "column_count": int(frame.shape[1]),
                "columns": _display_columns(frame),
            }
            for name, frame in frames.items()
        ]
        return {
            "filename": filename,
            "source_type": validated.source_type,
            "sheets": sheets,
            "sheet_count": len(sheets),
            "max_sheets": MAX_WORKBOOK_SHEETS,
        }

    def ingest_workbook(
        self,
        filename: str,
        content: bytes,
        sheet_names: Sequence[str],
        workspace_id: uuid.UUID | None = None,
        created_by_user_id: uuid.UUID | None = None,
        guest_session_id: uuid.UUID | None = None,
        before_create: Callable[[int], None] | None = None,
    ) -> tuple[list[Dataset], list[dict[str, Any]], str]:
        """Import each selected worksheet as its own dataset.

        Returns (ready datasets, per-sheet errors, source_type). A failing sheet
        is marked failed and reported without rolling back sheets that already
        committed, so a partial import is honest rather than all-or-nothing.
        `before_create` runs once with the number of datasets about to be
        created, inside the caller's transaction, before any row is written.
        """
        validated, frames = self._workbook_frames(filename, content)
        selected = _dedupe_sheet_names(sheet_names)

        if not selected:
            raise ValidationFailedError(
                code="NO_SHEETS_SELECTED",
                message="Select at least one worksheet to import.",
            )
        if len(selected) > MAX_WORKBOOK_SHEETS:
            raise ValidationFailedError(
                code="TOO_MANY_SHEETS",
                message=f"Select at most {MAX_WORKBOOK_SHEETS} worksheets per import.",
                details={"max_sheets": MAX_WORKBOOK_SHEETS, "requested": len(selected)},
            )

        # Sheet names come from the request, so they are only ever matched
        # against the workbook's own keys -- never used to build SQL or a path.
        available = {str(name) for name in frames}
        unknown = [name for name in selected if name not in available]
        if unknown:
            raise ValidationFailedError(
                code="SHEET_NOT_FOUND",
                message="One or more selected worksheets are not in this workbook.",
                details={"sheets": unknown},
            )

        if before_create is not None:
            before_create(len(selected))

        base_name = _friendly_name(filename)
        created: list[Dataset] = []
        errors: list[dict[str, Any]] = []

        for name in selected:
            frame = frames[name]
            if frame.shape[0] == 0 or frame.shape[1] == 0:
                # Empty/header-only sheets are reported, not stored as empty
                # datasets that would pollute the dataset list.
                errors.append(
                    {
                        "sheet_name": name,
                        "code": "EMPTY_SHEET",
                        "message": "The worksheet has no data rows to import.",
                        "dataset_id": None,
                    }
                )
                continue

            dataset = self._create_and_process(
                filename=filename,
                source_type=validated.source_type,
                frame=frame,
                name=_sheet_dataset_name(base_name, name),
                sheet_name=name,
                workspace_id=workspace_id,
                created_by_user_id=created_by_user_id,
                guest_session_id=guest_session_id,
            )
            if dataset.status == "ready":
                created.append(dataset)
            else:
                errors.append(
                    {
                        "sheet_name": name,
                        "code": "INGESTION_FAILED",
                        "message": "The worksheet could not be ingested and has been marked as failed.",
                        "dataset_id": dataset.id,
                    }
                )

        return created, errors, validated.source_type

    # --------------------------------------------------------------- dataset

    def _new_dataset(
        self,
        *,
        filename: str,
        source_type: str,
        workspace_id: uuid.UUID | None,
        created_by_user_id: uuid.UUID | None,
        guest_session_id: uuid.UUID | None,
        stage: str,
        progress: int,
        sheet_name: str | None = None,
        name: str | None = None,
    ) -> Dataset:
        return Dataset(
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            guest_session_id=guest_session_id,
            name=name or _friendly_name(filename),
            original_filename=filename,
            source_type=source_type,
            sheet_name=sheet_name,
            table_name=_generate_table_name(self.settings.dataset_table_prefix),
            row_count=0,
            column_count=0,
            status="processing",
            schema_version=1,
            schema_status="processing",
            processing_stage=stage,
            processing_progress=progress,
        )

    def _create_and_process(
        self,
        *,
        filename: str,
        source_type: str,
        frame: pd.DataFrame,
        name: str,
        sheet_name: str,
        workspace_id: uuid.UUID | None,
        created_by_user_id: uuid.UUID | None,
        guest_session_id: uuid.UUID | None,
    ) -> Dataset:
        """Create one dataset row and materialize its frame.

        Never raises on processing failure: the row is marked failed and the
        caller decides whether to continue (workbook) or fail the request
        (single dataset). A failed sheet therefore leaves a visible, sanitized
        failed dataset rather than a half-built table.
        """
        dataset = self._new_dataset(
            filename=filename,
            source_type=source_type,
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            guest_session_id=guest_session_id,
            stage="parsing",
            progress=10,
            sheet_name=sheet_name,
            name=name,
        )
        self.db.add(dataset)
        self.db.commit()
        self.db.refresh(dataset)
        try:
            self._process_frame(dataset, frame)
            self.db.commit()
        except Exception as exc:
            self._mark_failed(dataset, exc)
            stored = self.db.get(Dataset, dataset.id)
            return stored or dataset
        self.db.refresh(dataset)
        return dataset

    def _process_frame(self, dataset: Dataset, df: pd.DataFrame) -> None:
        column_meta = _normalize_columns(list(df.columns))
        df.columns = [c["normalized_name"] for c in column_meta]
        detections = detect_dataframe(df, column_meta)

        dataset.processing_stage = "materializing"
        dataset.processing_progress = 45
        self.db.commit()
        self._materialize(dataset, df, detections)

        dataset.status = "ready"
        dataset.processing_stage = "ready"
        dataset.processing_progress = 100
        dataset.processing_error = None
        dataset.processing_completed_at = datetime.now(timezone.utc)

    def _materialize(self, dataset: Dataset, df: pd.DataFrame, detections) -> None:
        # The progress commits above ended the previous transaction, so the
        # guest fence must be re-acquired in *this* transaction before any DDL
        # runs. If the session was purged or claimed in between, this raises
        # and no table is created.
        if dataset.guest_session_id is not None:
            acquire_guest_fence(self.db, dataset.guest_session_id, exclusive=True)
        raw_table = f"{self.settings.dataset_table_prefix}raw_{uuid.uuid4().hex[:18]}"
        self._create_raw_table(raw_table, df, detections)
        dataset.raw_table_name = raw_table

        final_df = self._build_final_frame(df, detections)
        self._create_typed_table(dataset.table_name, final_df, detections)

        for ordinal, detection in enumerate(detections):
            details = {
                "raw_name": detection.name,
                "original_name": detection.original_name,
                "role": detection.role,
                "candidates": [c.model_dump() for c in detection.candidates],
                "date_patterns": detection.date_patterns,
                "min_value": detection.min_value,
                "max_value": detection.max_value,
                "primary_key_candidate": detection.primary_key_candidate,
                "detected_invalid_count": detection.invalid_count,
                "detected_invalid_samples": detection.invalid_samples,
                "issues": detection.issues,
            }
            self.db.add(
                DataColumn(
                    dataset_id=dataset.id,
                    column_name=detection.name,
                    original_name=detection.original_name,
                    detected_type=detection.detected_type,
                    final_type=detection.detected_type,
                    ai_suggested_type=None,
                    type_confidence=detection.confidence,
                    inference_details=details,
                    is_primary_key=False,
                    is_unique=False,
                    is_excluded=False,
                    ordinal=ordinal,
                    nullable=detection.nullable,
                    null_count=detection.null_count,
                    unique_count=detection.unique_count,
                    sample_values=detection.sample_values,
                )
            )

        dataset.row_count = len(final_df)
        dataset.column_count = len(detections)
        self.db.flush()

        columns = (
            self.db.query(DataColumn)
            .filter_by(dataset_id=dataset.id)
            .order_by(DataColumn.ordinal)
            .all()
        )
        dataset.schema_version = 1
        detected = snapshot_columns(columns, dataset, "detected")
        dataset.detected_schema = detected
        dataset.final_schema = detected
        dataset.schema_status = "detected"
        dataset.final_schema["authority"] = "detected_pending_review"

        # Semantic meaning (rules only, bounded sample of the in-memory frame).
        # Runs before profiling so evidence-backed dimensions inform roles; it
        # never raises, so it cannot fail an upload.
        SemanticService(self.db).detect_from_frame(dataset, columns, final_df)

        dataset.processing_stage = "profiling"
        dataset.processing_progress = 80
        self.db.flush()
        ProfilingService(self.db).profile_and_store(dataset)

    def _mark_failed(self, dataset: Dataset, exc: Exception) -> None:
        try:
            self.db.rollback()
            stored = self.db.get(Dataset, dataset.id)
            if stored is not None:
                stored.status = "failed"
                stored.schema_status = "failed"
                stored.processing_stage = "failed"
                stored.processing_progress = 100
                # Never leak internal details or file paths to the browser.
                stored.processing_error = "Processing failed. Check the file and try again."
                stored.processing_completed_at = datetime.now(timezone.utc)
                self.db.commit()
        except Exception:
            self.db.rollback()

    # --------------------------------------------------------------- parsing

    def _parse(self, content: bytes, source_type: str, sheet_name: str | None = None) -> pd.DataFrame:
        try:
            if source_type == "csv":
                return self._parse_csv(content)
            if source_type == "json":
                return self._parse_json(content)
            return self._parse_excel(content, source_type, sheet_name)
        except ValidationFailedError:
            raise
        except Exception as exc:
            raise ValidationFailedError(
                code="INVALID_DATASET",
                message="The uploaded file could not be parsed as a valid dataset.",
            ) from exc

    @staticmethod
    def _parse_csv(content: bytes) -> pd.DataFrame:
        try:
            return pd.read_csv(io.BytesIO(content), encoding="utf-8-sig", on_bad_lines="error")
        except UnicodeDecodeError:
            return pd.read_csv(io.BytesIO(content), encoding="latin-1", on_bad_lines="error")

    @staticmethod
    def _parse_json(content: bytes) -> pd.DataFrame:
        """Parse a single JSON document whose top level is an array of objects.

        NDJSON/JSON Lines is deliberately not accepted: one document, one
        dataset, so a malformed byte fails loudly instead of silently becoming
        a differently-shaped dataset.
        """
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValidationFailedError(
                code="INVALID_DATASET",
                message="The JSON file must be UTF-8 encoded.",
            ) from exc
        if not text.strip():
            raise ValidationFailedError(code="EMPTY_FILE", message="The uploaded file is empty.")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            if "Extra data" in exc.msg:
                message = (
                    "The file contains more than one JSON document. JSON Lines (NDJSON) "
                    "is not supported; upload a single top-level array of objects."
                )
            else:
                message = f"The file is not valid JSON ({exc.msg} at line {exc.lineno}, column {exc.colno})."
            raise ValidationFailedError(code="INVALID_DATASET", message=message) from exc

        if not isinstance(payload, list):
            raise ValidationFailedError(
                code="INVALID_DATASET",
                message="A JSON dataset must be a top-level array of objects.",
            )

        rows: list[dict[str, Any]] = []
        for index, item in enumerate(payload):
            if not isinstance(item, dict):
                raise ValidationFailedError(
                    code="INVALID_DATASET",
                    message=f"Row {index + 1} is not a JSON object.",
                    details={"row": index + 1},
                )
            rows.append(_flatten_json_object(item))

        # Column order follows first appearance, so the original document's
        # field order is what the dataset shows.
        ordered: list[str] = []
        seen: set[str] = set()
        for row in rows:
            for key in row:
                if key not in seen:
                    seen.add(key)
                    ordered.append(key)

        # Missing keys appear as NaN here and become NULL in the raw/typed
        # tables; a present null is ALSO NULL, which is the documented contract.
        return pd.DataFrame(rows, columns=ordered)

    @staticmethod
    def _parse_excel(content: bytes, source_type: str, sheet_name: str | None = None) -> pd.DataFrame:
        engine = _excel_engine(source_type)
        # openpyxl/xlrd never execute macros or formulas -- cell values only.
        # pandas treats sheet_name=None as "all sheets"; 0 means the first one.
        return pd.read_excel(
            io.BytesIO(content),
            engine=engine,
            sheet_name=sheet_name if sheet_name is not None else 0,
        )

    def _workbook_frames(self, filename: str, content: bytes) -> tuple[file_validation.ValidatedUpload, dict[str, pd.DataFrame]]:
        validated = file_validation.validate_upload(filename, content, self.settings.max_upload_size_mb)
        if validated.source_type not in _WORKBOOK_SOURCE_TYPES:
            raise ValidationFailedError(
                code="UNSUPPORTED_FILE_TYPE",
                message="Worksheet selection is only available for .xlsx and .xls workbooks.",
            )
        try:
            frames = pd.read_excel(
                io.BytesIO(validated.content),
                engine=_excel_engine(validated.source_type),
                sheet_name=None,
            )
        except ValidationFailedError:
            raise
        except Exception as exc:
            raise ValidationFailedError(
                code="INVALID_DATASET",
                message="The uploaded file could not be read as a valid Excel workbook.",
            ) from exc
        return validated, frames

    @staticmethod
    def _reject_if_empty(df: pd.DataFrame) -> None:
        if df.shape[1] == 0:
            raise ValidationFailedError(code="INVALID_DATASET", message="The uploaded file has no usable columns.")
        if df.shape[0] == 0:
            raise ValidationFailedError(code="INVALID_DATASET", message="The uploaded file has no data rows.")

    # ------------------------------------------------------------ materialize

    def _create_raw_table(self, table_name: str, df: pd.DataFrame, detections) -> None:
        metadata = MetaData()
        columns = [Column(ROW_ID_COLUMN, BigInteger, primary_key=True, autoincrement=True)]
        columns.extend(Column(detection.name, Text(), nullable=True) for detection in detections)
        table = Table(table_name, metadata, *columns)
        connection = self.db.connection()
        table.create(bind=connection)
        names = [detection.name for detection in detections]
        # The raw snapshot is intentionally all TEXT. Vectorized conversion is
        # much faster than a Python cell loop and keeps every original value.
        raw_frame = df[names].astype(str).where(df[names].notna(), None)
        self._copy_frame(connection, table, raw_frame, names)

    def _build_final_frame(self, df: pd.DataFrame, detections) -> pd.DataFrame:
        result: dict[str, pd.Series] = {}
        for detection in detections:
            coerced = coerce_series(df[detection.name], detection.detected_type, "reject")
            if coerced.invalid_count:
                # Detection should never select a type it cannot convert. Treat
                # this as a bug, not as permission to drop values.
                raise ValidationFailedError(
                    code="SCHEMA_DETECTION_INCONSISTENT",
                    message=f"Column '{detection.original_name}' could not be converted safely.",
                )
            result[detection.name] = coerced.series
        return pd.DataFrame(result)

    def _create_typed_table(self, table_name: str, df: pd.DataFrame, detections) -> None:
        metadata = MetaData()
        columns = [Column(ROW_ID_COLUMN, BigInteger, primary_key=True, autoincrement=True)]
        columns.extend(
            Column(
                detection.name,
                sqlalchemy_type_for(detection.detected_type),
                nullable=detection.nullable,
            )
            for detection in detections
        )
        table = Table(table_name, metadata, *columns)
        connection = self.db.connection()
        table.create(bind=connection)
        names = [detection.name for detection in detections]
        # pandas' object conversion yields native Python scalars (and survives
        # SQLAlchemy / psycopg2 adaptation) without a per-cell function call.
        safe_frame = df[names].astype(object).where(df[names].notna(), None)
        self._copy_frame(connection, table, safe_frame, names)

    @staticmethod
    def _copy_frame(connection, table: Table, frame: pd.DataFrame, columns: list[str]) -> None:
        """Bulk-load a frame with PostgreSQL COPY.

        QUOTE_MINIMAL leaves the na_rep unquoted so COPY can recognize NULL,
        while a genuinely blank string remains an empty CSV field (which COPY
        treats as an empty string, not NULL).
        """
        table_name = table.name
        if frame.empty:
            return
        # `\\N` is COPY's NULL marker. If a real text cell contains exactly that
        # sequence, fall back to parameterized inserts so the value round-trips
        # instead of being read back as NULL.
        if bool((frame.astype(str) == r"\N").to_numpy().any()):
            connection.execute(table.insert(), frame.to_dict("records"))
            return
        buffer = io.StringIO()
        frame.to_csv(
            buffer,
            index=False,
            header=False,
            na_rep=r"\N",
            quoting=csv.QUOTE_MINIMAL,
            lineterminator="\n",
        )
        buffer.seek(0)
        column_sql = ", ".join(quote_identifier(name) for name in columns)
        statement = (
            f"COPY {quote_identifier(table_name)} ({column_sql}) "
            "FROM STDIN WITH (FORMAT csv, NULL '\\N')"
        )
        # psycopg2's COPY runs on the same DBAPI connection, so SQLAlchemy's
        # transaction and rollback semantics remain intact.
        cursor = connection.connection.cursor()
        try:
            cursor.copy_expert(statement, buffer)
        finally:
            cursor.close()


# ------------------------------------------------------------------ helpers


def _slugify(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower())
    return slug.strip("_")


def _normalize_columns(raw_columns: Sequence[Any]) -> list[dict[str, str]]:
    """Maps raw headers to safe, unique SQL identifiers, preserving the header."""
    used: set[str] = set()
    results: list[dict[str, str]] = []

    for i, raw in enumerate(raw_columns):
        is_missing = raw is None or (isinstance(raw, float) and pd.isna(raw))
        original = "" if is_missing else str(raw).strip()

        base = _slugify(original) or "column"
        if base[0].isdigit():
            base = f"col_{base}"
        base = base[:_MAX_IDENTIFIER_LEN]

        candidate = base
        suffix_n = 2
        while candidate in used or candidate in _RESERVED_COLUMN_NAMES:
            suffix = f"_{suffix_n}"
            candidate = f"{base[: _MAX_IDENTIFIER_LEN - len(suffix)]}{suffix}"
            suffix_n += 1
        used.add(candidate)

        results.append({"original_name": original or f"Column {i + 1}", "normalized_name": candidate})

    return results


def _escape_json_key(key: str) -> str:
    """Escapes a literal `.` (and `\\`) so a flat key stays distinct from a path.

    `{"a.b": 1}` becomes `a\\.b` while `{"a": {"b": 1}}` becomes `a.b`; the
    identifiers are still deduped deterministically by `_normalize_columns`,
    so neither value can overwrite the other.
    """
    return key.replace("\\", "\\\\").replace(".", "\\.")


def _flatten_json_object(
    payload: dict[str, Any], prefix: str = "", out: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Flattens nested objects to dot paths; arrays stay compact JSON text.

    Missing keys are simply absent, which becomes NULL; an explicit null stays
    NULL. Nothing is dropped: an empty object is retained as `{}` text.
    """
    result: dict[str, Any] = {} if out is None else out
    for key, value in payload.items():
        path = f"{prefix}.{_escape_json_key(str(key))}" if prefix else _escape_json_key(str(key))
        if isinstance(value, dict):
            if value:
                _flatten_json_object(value, path, result)
            else:
                result[path] = "{}"
        elif isinstance(value, list):
            result[path] = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        else:
            result[path] = value
    return result


def _excel_engine(source_type: str) -> str:
    return "openpyxl" if source_type == "xlsx" else "xlrd"


def _display_columns(frame: pd.DataFrame) -> list[str]:
    """Header labels for the sheet picker, with unnamed columns made readable."""
    labels: list[str] = []
    for index, column in enumerate(frame.columns):
        text = str(column).strip()
        if not text or text.startswith("Unnamed:"):
            labels.append(f"Column {index + 1}")
        else:
            labels.append(text)
    return labels


def _dedupe_sheet_names(sheet_names: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in sheet_names:
        name = str(raw)
        if name in seen:
            continue
        seen.add(name)
        result.append(name)
    return result


def _sheet_dataset_name(base: str, sheet_name: str) -> str:
    cleaned = " ".join(sheet_name.split()) or "Sheet"
    return f"{base} — {cleaned}"[:255]


def _generate_table_name(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:20]}"


def _friendly_name(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    words = [w for w in re.split(r"[_\-\s]+", stem.strip()) if w]
    if not words:
        return "Untitled Dataset"
    return " ".join(w.capitalize() for w in words)
