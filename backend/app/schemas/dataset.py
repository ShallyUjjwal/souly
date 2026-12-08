import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DatasetColumn(BaseModel):
    name: str
    type: str


class DatasetUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    original_filename: str
    source_type: str
    sheet_name: str | None = None
    row_count: int
    column_count: int
    status: str
    table_name: str
    columns: list[DatasetColumn]


class DatasetSummary(BaseModel):
    """Metadata only -- no columns, no profile, no rows. Used by GET /datasets."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    original_filename: str
    source_type: str
    sheet_name: str | None = None
    row_count: int
    column_count: int
    status: str
    created_at: datetime
    updated_at: datetime


class DatasetListResponse(BaseModel):
    datasets: list[DatasetSummary]


class DatasetRenameRequest(BaseModel):
    """User-facing display name. The physical table name is never changed."""

    name: str = Field(min_length=1, max_length=255)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Dataset name cannot be blank.")
        return cleaned


class DatasetDetail(BaseModel):
    """Metadata + columns, but not the full profile (see GET /datasets/{id}/profile)."""

    id: uuid.UUID
    name: str
    original_filename: str
    source_type: str
    sheet_name: str | None = None
    status: str
    row_count: int
    column_count: int
    created_at: datetime
    updated_at: datetime
    columns: list[DatasetColumn]


class WorkbookSheet(BaseModel):
    """Read-only worksheet metadata used to build the selection dialog."""

    name: str
    row_count: int
    column_count: int
    columns: list[str]


class WorkbookInspectResponse(BaseModel):
    filename: str
    source_type: str
    sheets: list[WorkbookSheet]
    sheet_count: int
    max_sheets: int


class WorkbookSheetError(BaseModel):
    """One worksheet that produced no dataset. Never blocks the others."""

    sheet_name: str
    code: str
    message: str
    dataset_id: uuid.UUID | None = None


class WorkbookUploadResponse(BaseModel):
    filename: str
    source_type: str
    datasets: list[DatasetUploadResponse]
    errors: list[WorkbookSheetError]
    imported_count: int
    failed_count: int


class PaginationMetadata(BaseModel):
    limit: int
    offset: int
    returned: int
    total_rows: int
    has_more: bool


class DatasetPreviewResponse(BaseModel):
    dataset_id: uuid.UUID
    columns: list[str]
    rows: list[list[Any]]
    pagination: PaginationMetadata


class DatasetGridRequest(BaseModel):
    """Server-side controls for the dataset table.

    Identifiers are still validated against the physical table by the service;
    the browser never submits SQL or a table name.
    """

    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    search: str | None = Field(default=None, max_length=200)
    sort_by: str | None = Field(default=None, max_length=255)
    sort_dir: Literal["asc", "desc"] = "asc"
