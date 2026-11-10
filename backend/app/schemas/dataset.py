import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class DatasetColumn(BaseModel):
    name: str
    type: str


class DatasetUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    original_filename: str
    source_type: str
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
    row_count: int
    column_count: int
    status: str
    created_at: datetime
    updated_at: datetime


class DatasetListResponse(BaseModel):
    datasets: list[DatasetSummary]


class DatasetDetail(BaseModel):
    """Metadata + columns, but not the full profile (see GET /datasets/{id}/profile)."""

    id: uuid.UUID
    name: str
    original_filename: str
    source_type: str
    status: str
    row_count: int
    column_count: int
    created_at: datetime
    updated_at: datetime
    columns: list[DatasetColumn]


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
