"""Turns an uploaded CSV/XLSX/XLS file into a queryable PostgreSQL table plus the
Dataset/DataColumn records that describe it.

Flow: validate -> parse (Pandas) -> normalize column names -> detect column types
-> create Dataset(status=processing) -> create physical table + bulk insert +
DataColumn rows + Dataset(status=ready), all in one transaction -> on any failure
in that second phase, roll back (Postgres DDL is transactional, so the physical
table disappears too) and mark the already-persisted Dataset as failed.
"""

import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Sequence

import pandas as pd
from sqlalchemy import BigInteger, Boolean, Column, Date, MetaData, Numeric, Table, Text
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import DataColumn, Dataset
from app.services.profiling_service import ProfilingService
from app.utils import file_validation
from app.utils.data_types import detect_and_coerce, to_json_safe
from app.utils.errors import SoulyError, ValidationFailedError

_MAX_IDENTIFIER_LEN = 63
_RESERVED_COLUMN_NAMES = {"_row_id"}
_ROW_ID_COLUMN = "_row_id"


@dataclass(frozen=True)
class ColumnProfile:
    original_name: str
    normalized_name: str
    detected_type: str
    nullable: bool
    null_count: int
    unique_count: int
    sample_values: list[Any] = field(default_factory=list)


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
    ) -> Dataset:
        validated = file_validation.validate_upload(filename, content, self.settings.max_upload_size_mb)
        df = self._parse(validated.content, validated.source_type)
        self._reject_if_empty(df)

        column_meta = _normalize_columns(list(df.columns))
        df.columns = [c["normalized_name"] for c in column_meta]
        profiles = self._profile_columns(df, column_meta)

        dataset = Dataset(
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            name=_friendly_name(filename),
            original_filename=filename,
            source_type=validated.source_type,
            table_name=_generate_table_name(self.settings.dataset_table_prefix),
            row_count=0,
            column_count=0,
            status="processing",
        )
        self.db.add(dataset)
        self.db.commit()
        self.db.refresh(dataset)

        try:
            self._materialize(dataset, df, profiles)
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            dataset.status = "failed"
            self.db.commit()
            raise SoulyError(
                code="INGESTION_FAILED",
                message="The dataset could not be ingested and has been marked as failed.",
                status_code=500,
            ) from exc

        self.db.refresh(dataset)
        return dataset

    # --------------------------------------------------------------- parsing

    def _parse(self, content: bytes, source_type: str) -> pd.DataFrame:
        try:
            if source_type == "csv":
                return self._parse_csv(content)
            return self._parse_excel(content, source_type)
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
    def _parse_excel(content: bytes, source_type: str) -> pd.DataFrame:
        engine = "openpyxl" if source_type == "xlsx" else "xlrd"
        # openpyxl/xlrd never execute macros or formulas -- cell values only.
        return pd.read_excel(io.BytesIO(content), engine=engine)

    @staticmethod
    def _reject_if_empty(df: pd.DataFrame) -> None:
        if df.shape[1] == 0:
            raise ValidationFailedError(code="INVALID_DATASET", message="The uploaded file has no usable columns.")
        if df.shape[0] == 0:
            raise ValidationFailedError(code="INVALID_DATASET", message="The uploaded file has no data rows.")

    # ------------------------------------------------------------- profiling

    def _profile_columns(self, df: pd.DataFrame, column_meta: list[dict[str, str]]) -> list[ColumnProfile]:
        profiles: list[ColumnProfile] = []
        for meta in column_meta:
            col_name = meta["normalized_name"]
            detected_type, coerced = detect_and_coerce(df[col_name])
            df[col_name] = coerced

            null_mask = coerced.isna() if hasattr(coerced, "isna") else pd.isna(coerced)
            null_count = int(null_mask.sum())
            unique_count = int(coerced.dropna().nunique()) if hasattr(coerced, "dropna") else 0

            profiles.append(
                ColumnProfile(
                    original_name=meta["original_name"],
                    normalized_name=col_name,
                    detected_type=detected_type,
                    nullable=null_count > 0,
                    null_count=null_count,
                    unique_count=unique_count,
                    sample_values=_sample_values(coerced, self.settings.max_sample_values),
                )
            )
        return profiles

    # ---------------------------------------------------------- materialize

    def _materialize(self, dataset: Dataset, df: pd.DataFrame, profiles: list[ColumnProfile]) -> None:
        table = _build_dynamic_table(dataset.table_name, profiles)
        connection = self.db.connection()
        table.create(bind=connection)

        records = _dataframe_to_records(df, profiles)
        if records:
            connection.execute(table.insert(), records)

        for profile in profiles:
            self.db.add(
                DataColumn(
                    dataset_id=dataset.id,
                    column_name=profile.normalized_name,
                    detected_type=profile.detected_type,
                    nullable=profile.nullable,
                    null_count=profile.null_count,
                    unique_count=profile.unique_count,
                    sample_values=profile.sample_values,
                )
            )

        dataset.row_count = len(df)
        dataset.column_count = len(profiles)

        # Make the DataColumn rows and updated row/column counts visible to the
        # profiling queries below (autoflush is off -- see app/database.py).
        self.db.flush()

        # Profiling runs inside this same transaction: if it fails, the exact same
        # rollback-and-mark-failed handling in ingest() applies, so a dataset is
        # never left "ready" without also having a profile.
        ProfilingService(self.db).profile_and_store(dataset)

        dataset.status = "ready"


# ------------------------------------------------------------------ helpers


def _slugify(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower())
    return slug.strip("_")


def _normalize_columns(raw_columns: Sequence[Any]) -> list[dict[str, str]]:
    """Maps raw (possibly duplicate/empty/messy) column headers to safe, unique,
    deterministic SQL identifiers, preserving the original header for display."""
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


def _sample_values(series: pd.Series, max_samples: int) -> list[Any]:
    collected: list[Any] = []
    for value in series:
        safe = to_json_safe(value)
        if safe is None:
            continue
        if isinstance(safe, (datetime, date)):
            safe = safe.isoformat()
        if safe in collected:
            continue
        collected.append(safe)
        if len(collected) >= max_samples:
            break
    return collected


def _generate_table_name(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:20]}"


def _friendly_name(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    words = [w for w in re.split(r"[_\-\s]+", stem.strip()) if w]
    if not words:
        return "Untitled Dataset"
    return " ".join(w.capitalize() for w in words)


def _sa_type_for(detected_type: str):
    # "float" (fractional numbers) is stored as NUMERIC, not DOUBLE PRECISION:
    # a binary float would silently lose exactness on financial metrics -- e.g.
    # AVG over DOUBLE PRECISION returns an IEEE 754 double, while AVG over
    # NUMERIC returns an exact Decimal, which is what the result layer
    # guarantees to serialize as an exact string. Never float for money.
    return {
        "integer": BigInteger(),
        "float": Numeric(38, 10),
        "boolean": Boolean(),
        "date": Date(),
        "datetime": TIMESTAMP(timezone=True),
        "string": Text(),
    }[detected_type]


def _build_dynamic_table(table_name: str, profiles: list[ColumnProfile]) -> Table:
    metadata = MetaData()
    columns = [Column(_ROW_ID_COLUMN, BigInteger, primary_key=True, autoincrement=True)]
    columns += [Column(p.normalized_name, _sa_type_for(p.detected_type), nullable=True) for p in profiles]
    return Table(table_name, metadata, *columns)


def _dataframe_to_records(df: pd.DataFrame, profiles: list[ColumnProfile]) -> list[dict[str, Any]]:
    column_names = [p.normalized_name for p in profiles]
    records = []
    for row in df[column_names].itertuples(index=False, name=None):
        records.append({name: to_json_safe(value) for name, value in zip(column_names, row)})
    return records
