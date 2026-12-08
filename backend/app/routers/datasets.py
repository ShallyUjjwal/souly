import asyncio
import contextlib
import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile
from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai.provider import AIProvider, get_ai_provider, get_optional_ai_provider
from app.auth import current_auth
from app.authorization import (
    assert_dataset_access,
    current_guest_session_id,
    current_workspace_id,
    require_workspace_access,
)
from app.config import get_settings
from app.database import SessionLocal
from app.dependencies import get_db, require_api_key
from app.models import Dataset, DatasetProfile
from app.schemas.anomaly import AnomalyDetectionRequest, AnomalyDetectionResponse
from app.schemas.dataset import (
    DatasetColumn,
    DatasetDetail,
    DatasetGridRequest,
    DatasetListResponse,
    DatasetPreviewResponse,
    DatasetRenameRequest,
    DatasetSummary,
    DatasetUploadResponse,
    PaginationMetadata,
    WorkbookInspectResponse,
    WorkbookSheetError,
    WorkbookUploadResponse,
)
from app.schemas.profile import DatasetProfileData, DatasetProfileResponse
from app.schemas.semantics import DatasetSemanticsResponse, SemanticOverrideRequest
from app.schemas.overview import DatasetOverviewResponse
from app.dashboards.schemas import DashboardFilter
from app.schemas.schema import (
    DatasetSchemaResponse,
    SchemaAIResponse,
    SchemaSaveRequest,
    SchemaValidationRequest,
    SchemaValidationResponse,
)
from app.services.anomaly_service import AnomalyService
from app.services.dataset_service import DatasetService
from app.services.ingestion_service import DatasetIngestionService
from app.services.schema_service import SchemaService
from app.services.semantic_service import SemanticService
from app.services.dataset_overview_service import DatasetOverviewService
from app.utils.errors import NotFoundError, SoulyError, ValidationFailedError

_FILTER_LIST = TypeAdapter(list[DashboardFilter])

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/datasets",
    tags=["datasets"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)

_MIN_LIMIT = 1
_MAX_LIMIT = 100


# Upload concurrency gate (M3). Parsing a 50 MB file into a DataFrame, then
# profiling it, can hold hundreds of megabytes; unbounded parallelism is how a
# small VM runs out of memory. The gate is process-wide, which matches the
# single-instance architecture (see docs/deployment/DEPLOYMENT.md). Parsing runs in the
# threadpool so a held slot never blocks the event loop; otherwise requests
# could not overlap and the gate would never be contended.
_upload_slots: asyncio.Semaphore | None = None
_upload_slots_limit: int | None = None

def _upload_gate() -> asyncio.Semaphore:
    global _upload_slots, _upload_slots_limit
    limit = max(1, int(get_settings().max_concurrent_uploads))
    if _upload_slots is None or _upload_slots_limit != limit:
        _upload_slots = asyncio.Semaphore(limit)
        _upload_slots_limit = limit
    return _upload_slots

def reset_upload_slots() -> None:
    """Test helper: forget the current gate so a limit change takes effect."""
    global _upload_slots, _upload_slots_limit
    _upload_slots = None
    _upload_slots_limit = None

@contextlib.asynccontextmanager
async def _upload_slot():
    """Holds one upload slot, or fails fast when every slot is busy.

    Failing fast (429) is deliberate: queueing uploads would move the same
    memory pressure behind a longer timeout. The client can retry.
    """
    gate = _upload_gate()
    if gate.locked():
        error = SoulyError(
            code="UPLOAD_BUSY",
            message="The server is already processing the maximum number of uploads. Try again shortly.",
            status_code=429,
        )
        error.headers = {"Retry-After": "10"}
        raise error
    await gate.acquire()
    try:
        yield
    finally:
        gate.release()


async def _read_upload(file: UploadFile) -> bytes:
    """Read at most the configured limit + 1 byte: never buffer an arbitrarily
    large upload into memory just to reject it afterwards."""
    max_bytes = get_settings().max_upload_size_mb * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise ValidationFailedError(
            code="FILE_TOO_LARGE",
            message=f"The uploaded file exceeds the maximum allowed size of {get_settings().max_upload_size_mb} MB.",
        )
    return content


def _upload_response(dataset: Dataset, columns: list[DatasetColumn] | None = None) -> DatasetUploadResponse:
    return DatasetUploadResponse(
        id=dataset.id,
        name=dataset.name,
        original_filename=dataset.original_filename,
        source_type=dataset.source_type,
        sheet_name=dataset.sheet_name,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        status=dataset.status,
        table_name=dataset.table_name,
        columns=columns
        if columns is not None
        else [DatasetColumn(name=col.column_name, type=col.effective_type) for col in dataset.columns],
    )


@router.post("/upload", response_model=DatasetUploadResponse, status_code=201)
async def upload_dataset(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    background: bool = Query(False, description="Process the file after returning; poll the dataset status."),
    db: Session = Depends(get_db),
) -> DatasetUploadResponse:
    content = await _read_upload(file)
    guest_session_id = current_guest_session_id()
    if guest_session_id is not None:
        # Exclusive fence: dataset creation and the session-wide dataset cap
        # must be decided in the same transaction that first writes the row.
        from app.guest.fence import acquire as acquire_guest_fence
        from app.guest.service import consume_quota, ensure_dataset_capacity

        acquire_guest_fence(db, guest_session_id, exclusive=True)
        ensure_dataset_capacity(db, guest_session_id)
        consume_quota(db, guest_session_id, "upload")

    service = DatasetIngestionService(db)
    # Only the parse/profile step holds a slot: the read above is bounded by
    # MAX_UPLOAD_SIZE_MB and would otherwise let a burst of uploads pin memory.
    async with _upload_slot():
        if background:
            dataset, path = await run_in_threadpool(
                service.stage_upload,
                filename=file.filename or "",
                content=content,
                workspace_id=current_workspace_id(),
                created_by_user_id=current_auth().user_id,
                guest_session_id=guest_session_id,
            )
            background_tasks.add_task(_process_upload_background, dataset.id, path)
            return _upload_response(dataset, columns=[])

        dataset = await run_in_threadpool(
            service.ingest,
            filename=file.filename or "",
            content=content,
            workspace_id=current_workspace_id(),
            created_by_user_id=current_auth().user_id,
            guest_session_id=guest_session_id,
        )
        return _upload_response(dataset)


@router.post("/inspect", response_model=WorkbookInspectResponse)
async def inspect_workbook(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> WorkbookInspectResponse:
    """Worksheet names and shapes for a workbook. Read-only: creates nothing."""
    content = await _read_upload(file)
    async with _upload_slot():
        info = await run_in_threadpool(
            DatasetIngestionService(db).inspect_workbook, file.filename or "", content
        )
    return WorkbookInspectResponse(**info)


@router.post("/upload/workbook", response_model=WorkbookUploadResponse, status_code=201)
async def upload_workbook(
    file: UploadFile = File(...),
    sheets: list[str] = Form(..., description="Worksheet to import; repeat the field for each sheet."),
    db: Session = Depends(get_db),
) -> WorkbookUploadResponse:
    """Import each selected worksheet as its own dataset, in the same request.

    Deliberately synchronous (the dataset page does not poll): every sheet is
    either ready, failed or reported as a per-sheet error when the response
    returns, so a partial import never looks complete.
    """
    content = await _read_upload(file)
    guest_session_id = current_guest_session_id()
    before_create = None
    if guest_session_id is not None:
        # Same exclusive fence as a single upload, taken before any row exists.
        # The capacity check runs from inside ingest_workbook, once the number
        # of datasets to create is known (one per selected worksheet).
        from app.guest.fence import acquire as acquire_guest_fence
        from app.guest.service import consume_quota, ensure_dataset_capacity

        acquire_guest_fence(db, guest_session_id, exclusive=True)

        def before_create(count: int) -> None:
            ensure_dataset_capacity(db, guest_session_id, requested=count)
            consume_quota(db, guest_session_id, "upload")

    async with _upload_slot():
        created, errors, source_type = await run_in_threadpool(
            DatasetIngestionService(db).ingest_workbook,
            filename=file.filename or "",
            content=content,
            sheet_names=sheets,
            workspace_id=current_workspace_id(),
            created_by_user_id=current_auth().user_id,
            guest_session_id=guest_session_id,
            before_create=before_create,
        )
    return WorkbookUploadResponse(
        filename=file.filename or "",
        source_type=source_type,
        datasets=[_upload_response(dataset) for dataset in created],
        errors=[WorkbookSheetError(**error) for error in errors],
        imported_count=len(created),
        failed_count=len(errors),
    )


def _process_upload_background(dataset_id: uuid.UUID, path: str) -> None:
    """Run after the response. The request session is already closed, so this
    deliberately owns a fresh SQLAlchemy session and commits its own progress."""
    db = SessionLocal()
    try:
        DatasetIngestionService(db).process_staged(dataset_id, path)
    except Exception:
        # process_staged already persisted a sanitized failed state; log without
        # file paths or contents.
        logger.exception("dataset_background_processing_failed dataset_id=%s", dataset_id)
    finally:
        db.close()


@router.get("", response_model=DatasetListResponse)
def list_datasets(db: Session = Depends(get_db)) -> DatasetListResponse:
    service = DatasetService(db)
    datasets = service.list_datasets(
        workspace_id=current_workspace_id(),
        guest_session_id=current_guest_session_id(),
    )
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
        sheet_name=dataset.sheet_name,
        status=dataset.status,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        created_at=dataset.created_at,
        updated_at=dataset.updated_at,
        columns=[DatasetColumn(name=c.column_name, type=c.effective_type) for c in columns],
    )


@router.patch("/{dataset_id}", response_model=DatasetDetail)
def rename_dataset(
    dataset_id: uuid.UUID,
    payload: DatasetRenameRequest,
    db: Session = Depends(get_db),
) -> DatasetDetail:
    """Rename a dataset for display. Requires editor access; no table is renamed."""
    service = DatasetService(db)
    dataset = assert_dataset_access(db, dataset_id, "editor")
    dataset = service.rename_dataset(dataset, payload.name)
    columns = service.ordered_columns(dataset)
    return DatasetDetail(
        id=dataset.id,
        name=dataset.name,
        original_filename=dataset.original_filename,
        source_type=dataset.source_type,
        sheet_name=dataset.sheet_name,
        status=dataset.status,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        created_at=dataset.created_at,
        updated_at=dataset.updated_at,
        columns=[DatasetColumn(name=c.column_name, type=c.effective_type) for c in columns],
    )


@router.get("/{dataset_id}/schema", response_model=DatasetSchemaResponse)
def get_dataset_schema(dataset_id: uuid.UUID, db: Session = Depends(get_db)) -> DatasetSchemaResponse:
    """Detected, AI-suggested and final schema state for manual review."""
    dataset = assert_dataset_access(db, dataset_id)
    return SchemaService(db).get_schema(dataset)


@router.post("/{dataset_id}/schema/validate", response_model=SchemaValidationResponse)
def validate_dataset_schema(
    dataset_id: uuid.UUID,
    payload: SchemaValidationRequest,
    db: Session = Depends(get_db),
) -> SchemaValidationResponse:
    dataset = assert_dataset_access(db, dataset_id)
    return SchemaService(db).validate(dataset, payload).response


@router.put("/{dataset_id}/schema", response_model=DatasetSchemaResponse)
def save_dataset_schema(
    dataset_id: uuid.UUID,
    payload: SchemaSaveRequest,
    db: Session = Depends(get_db),
) -> DatasetSchemaResponse:
    """Validate and atomically rebuild the typed table from the retained raw
    snapshot. This is the only write path for final_type."""
    dataset = assert_dataset_access(db, dataset_id, "editor")
    return SchemaService(db).save(dataset, payload)


@router.post("/{dataset_id}/schema/ai-suggest", response_model=SchemaAIResponse)
async def suggest_dataset_schema(
    dataset_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> SchemaAIResponse:
    """Advisory AI suggestions. This endpoint never writes final_type."""
    dataset = assert_dataset_access(db, dataset_id, "editor")
    return await SchemaService(db).suggest_with_ai(dataset, provider)


@router.get("/{dataset_id}/semantics", response_model=DatasetSemanticsResponse)
def get_dataset_semantics(dataset_id: uuid.UUID, db: Session = Depends(get_db)) -> DatasetSemanticsResponse:
    """What each column means (rules, optional AI refinement, user overrides).
    Read-only: missing detections are computed on the fly, never written."""
    dataset = assert_dataset_access(db, dataset_id)
    DatasetService(db).require_ready(dataset, action="classified")
    return SemanticService(db).get(dataset)


@router.post("/{dataset_id}/semantics/ai", response_model=DatasetSemanticsResponse)
async def classify_dataset_semantics(
    dataset_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> DatasetSemanticsResponse:
    """Advisory AI refinement with calibrated confidence. Degrades to the
    rule-based result (ai_status) instead of failing when AI is unavailable."""
    dataset = assert_dataset_access(db, dataset_id, "editor")
    DatasetService(db).require_ready(dataset, action="classified")
    return await SemanticService(db).classify_with_ai(dataset, provider)


@router.put("/{dataset_id}/semantics", response_model=DatasetSemanticsResponse)
def save_dataset_semantics(
    dataset_id: uuid.UUID,
    payload: SemanticOverrideRequest,
    db: Session = Depends(get_db),
) -> DatasetSemanticsResponse:
    """User overrides (authoritative). Incompatible choices are rejected as a
    whole with per-column reasons; the profile is refreshed on success."""
    dataset = assert_dataset_access(db, dataset_id, "editor")
    DatasetService(db).require_ready(dataset, action="classified")
    return SemanticService(db).save_overrides(dataset, payload)


@router.get("/{dataset_id}/overview", response_model=DatasetOverviewResponse)
def get_dataset_overview(
    dataset_id: uuid.UUID,
    filters: str | None = Query(default=None, max_length=4000, description="JSON list of dashboard filters"),
    db: Session = Depends(get_db),
) -> DatasetOverviewResponse:
    """Schema-adaptive dashboard: KPIs, quality, slicers, recommended charts
    (validated widget specs) and deterministic evidence-backed insights for
    the given filter context. Read-only; viewers may call it."""
    dataset = assert_dataset_access(db, dataset_id)
    DatasetService(db).require_ready(dataset, action="summarized")
    try:
        parsed = _FILTER_LIST.validate_json(filters) if filters else []
    except PydanticValidationError as exc:
        raise ValidationFailedError(
            code="INVALID_WIDGET_FILTER", message="The filters could not be read."
        ) from exc
    return DatasetOverviewService(db).build(dataset, parsed)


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
    columns, rows, total = service.preview(dataset, limit, offset)
    returned = len(rows)

    return DatasetPreviewResponse(
        dataset_id=dataset.id,
        columns=columns,
        rows=rows,
        pagination=PaginationMetadata(
            limit=limit,
            offset=offset,
            returned=returned,
            total_rows=total,
            has_more=(offset + returned) < total,
        ),
    )


@router.post("/{dataset_id}/grid", response_model=DatasetPreviewResponse)
def query_dataset_grid(
    dataset_id: uuid.UUID,
    payload: DatasetGridRequest,
    db: Session = Depends(get_db),
) -> DatasetPreviewResponse:
    """Dataset table with server-side search and sorting.

    Kept separate from GET /preview so that endpoint's minimal, SQL-free
    contract remains unchanged.
    """
    service = DatasetService(db)
    dataset = assert_dataset_access(db, dataset_id)
    columns, rows, total = service.preview(
        dataset,
        payload.limit,
        payload.offset,
        search=payload.search,
        sort_by=payload.sort_by,
        sort_dir=payload.sort_dir,
    )
    returned = len(rows)
    return DatasetPreviewResponse(
        dataset_id=dataset.id,
        columns=columns,
        rows=rows,
        pagination=PaginationMetadata(
            limit=payload.limit,
            offset=payload.offset,
            returned=returned,
            total_rows=total,
            has_more=(payload.offset + returned) < total,
        ),
    )


@router.post("/{dataset_id}/anomalies", response_model=AnomalyDetectionResponse)
def detect_anomalies(
    dataset_id: uuid.UUID,
    payload: AnomalyDetectionRequest,
    db: Session = Depends(get_db),
) -> AnomalyDetectionResponse:
    """Detect statistical deviations in one metric over time.

    Read-only and deterministic: no AI call and no mutation of source data.
    """
    dataset = assert_dataset_access(db, dataset_id)
    return AnomalyService(db).detect(
        dataset,
        metric=payload.metric,
        time_column=payload.time_column,
        granularity=payload.granularity,
        method=payload.method,
    )


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    service = DatasetService(db)
    dataset = assert_dataset_access(db, dataset_id, "editor")
    service.delete_dataset(dataset)
