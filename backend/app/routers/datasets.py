import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.auth import current_auth
from app.authorization import assert_dataset_access, current_workspace_id, require_workspace_access
from app.config import get_settings
from app.dependencies import get_db, require_api_key
from app.models import DatasetProfile
from app.schemas.dataset import (
    DatasetColumn,
    DatasetDetail,
    DatasetListResponse,
    DatasetPreviewResponse,
    DatasetSummary,
    DatasetUploadResponse,
    PaginationMetadata,
)
from app.schemas.profile import DatasetProfileData, DatasetProfileResponse
from app.services.dataset_service import DatasetService
from app.services.ingestion_service import DatasetIngestionService
from app.utils.errors import NotFoundError, ValidationFailedError

router = APIRouter(
    prefix="/datasets",
    tags=["datasets"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)

_MIN_LIMIT = 1
_MAX_LIMIT = 100


@router.post("/upload", response_model=DatasetUploadResponse, status_code=201)
async def upload_dataset(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> DatasetUploadResponse:
    # Read at most the configured limit + 1 byte: never buffer an arbitrarily
    # large upload into memory just to reject it afterwards.
    max_bytes = get_settings().max_upload_size_mb * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise ValidationFailedError(
            code="FILE_TOO_LARGE",
            message=f"The uploaded file exceeds the maximum allowed size of {get_settings().max_upload_size_mb} MB.",
        )
    service = DatasetIngestionService(db)
    dataset = service.ingest(
        filename=file.filename or "",
        content=content,
        workspace_id=current_workspace_id(),
        created_by_user_id=current_auth().user_id,
    )

    return DatasetUploadResponse(
        id=dataset.id,
        name=dataset.name,
        original_filename=dataset.original_filename,
        source_type=dataset.source_type,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        status=dataset.status,
        table_name=dataset.table_name,
        columns=[DatasetColumn(name=col.column_name, type=col.detected_type) for col in dataset.columns],
    )


@router.get("", response_model=DatasetListResponse)
def list_datasets(db: Session = Depends(get_db)) -> DatasetListResponse:
    service = DatasetService(db)
    datasets = service.list_datasets(workspace_id=current_workspace_id())
    return DatasetListResponse(datasets=[DatasetSummary.model_validate(d) for d in datasets])


@router.get("/{dataset_id}", response_model=DatasetDetail)
def get_dataset(dataset_id: uuid.UUID, db: Session = Depends(get_db)) -> DatasetDetail:
    service = DatasetService(db)
    dataset = assert_dataset_access(db, dataset_id)
    columns = service.ordered_columns(dataset)

    return DatasetDetail(
        id=dataset.id,
        name=dataset.name,
        original_filename=dataset.original_filename,
        source_type=dataset.source_type,
        status=dataset.status,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        created_at=dataset.created_at,
        updated_at=dataset.updated_at,
        columns=[DatasetColumn(name=c.column_name, type=c.detected_type) for c in columns],
    )


@router.get("/{dataset_id}/profile", response_model=DatasetProfileResponse)
def get_dataset_profile(dataset_id: uuid.UUID, db: Session = Depends(get_db)) -> DatasetProfileResponse:
    service = DatasetService(db)
    dataset = assert_dataset_access(db, dataset_id)
    service.require_ready(dataset, action="profiled")

    profile = db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
    if profile is None:
        raise NotFoundError(
            code="PROFILE_NOT_FOUND",
            message="This dataset is ready but no profile has been generated for it.",
        )

    return DatasetProfileResponse(
        dataset_id=dataset.id,
        profile=DatasetProfileData.model_validate(profile.profile_data),
    )


@router.get("/{dataset_id}/preview", response_model=DatasetPreviewResponse)
def preview_dataset(
    dataset_id: uuid.UUID,
    limit: int = Query(50),
    offset: int = Query(0),
    db: Session = Depends(get_db),
) -> DatasetPreviewResponse:
    if limit < _MIN_LIMIT or limit > _MAX_LIMIT or offset < 0:
        raise ValidationFailedError(
            code="INVALID_PAGINATION",
            message=f"Limit must be between {_MIN_LIMIT} and {_MAX_LIMIT}, and offset must be >= 0.",
        )

    service = DatasetService(db)
    dataset = assert_dataset_access(db, dataset_id)
    columns, rows = service.preview(dataset, limit, offset)
    returned = len(rows)

    return DatasetPreviewResponse(
        dataset_id=dataset.id,
        columns=columns,
        rows=rows,
        pagination=PaginationMetadata(
            limit=limit,
            offset=offset,
            returned=returned,
            total_rows=dataset.row_count,
            has_more=(offset + returned) < dataset.row_count,
        ),
    )


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    service = DatasetService(db)
    dataset = assert_dataset_access(db, dataset_id, "editor")
    service.delete_dataset(dataset)
