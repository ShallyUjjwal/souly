"""Report distribution endpoints (Phase 22, spec §37/§36).

Every owner-facing route sits behind the standard API-key dependency. The ONE
exception is `GET /shared/reports/{token}` — public capability-token access,
explicitly unauthenticated, returning only the sanitized presentation payload
(no SQL, no internal ids, no source tables). Rate limiting hooks into whatever
infrastructure exists (currently none locally) and is documented in README.
"""

import logging
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.ai.provider import AIProvider, get_optional_ai_provider
from app.authorization import require_workspace_access
from app.dependencies import get_db, require_api_key
from app.reports.distribution_schemas import (
    ReportDeliveryListResponse,
    ReportDeliveryRead,
    ReportExportCreate,
    ReportExportListResponse,
    ReportExportRead,
    ReportRefreshResponse,
    ReportScheduleCreate,
    ReportScheduleListResponse,
    ReportScheduleRead,
    ReportScheduleUpdate,
    ReportShareCreate,
    ReportShareRead,
    SharedReportPayload,
)
from app.reports.distribution_service import (
    ReportExportService,
    ReportRefreshService,
    ReportScheduleService,
    ReportSharingService,
    content_disposition,
    schedule_to_read,
)
from app.storage.files import FileStorage, get_file_storage

logger = logging.getLogger(__name__)


def get_export_storage() -> FileStorage:
    """Storage dependency so tests can point exports/downloads at a tmp dir."""
    return get_file_storage()

router = APIRouter(
    tags=["reports"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)
public_router = APIRouter(tags=["reports"])  # NO api-key dependency: share tokens only

EXPORT_MEDIA_TYPES = {"pdf": "application/pdf", "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}


# ------------------------------------------------------------------ exports


@router.post("/reports/{report_id}/export", response_model=ReportExportRead, status_code=201)
def create_export(
    report_id: uuid.UUID,
    payload: ReportExportCreate,
    db: Session = Depends(get_db),
    storage: FileStorage = Depends(get_export_storage),
):
    service = ReportExportService(db, storage=storage)
    record = service.export(report_id, payload.format)
    return service.read_export(record)


@router.get("/reports/{report_id}/exports", response_model=ReportExportListResponse)
def list_exports(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    storage: FileStorage = Depends(get_export_storage),
):
    service = ReportExportService(db, storage=storage)
    return ReportExportListResponse(
        exports=[service.read_export(r) for r in service.list_exports(report_id)]
    )


@router.get("/reports/{report_id}/exports/{export_id}")
def download_export(
    report_id: uuid.UUID,
    export_id: uuid.UUID,
    db: Session = Depends(get_db),
    storage: FileStorage = Depends(get_export_storage),
):
    """Streams the stored export file (spec §39: binary lives in file storage,
    never in PostgreSQL)."""
    service = ReportExportService(db, storage=storage)
    record, filename, data = service.get_export_file(report_id, export_id)
    return Response(
        content=data,
        media_type=EXPORT_MEDIA_TYPES.get(record.format, "application/octet-stream"),
        headers={"Content-Disposition": content_disposition(filename)},
    )


# ------------------------------------------------------------------ sharing


@router.post("/reports/{report_id}/share", response_model=ReportShareRead, status_code=201)
def create_share(report_id: uuid.UUID, _payload: ReportShareCreate, db: Session = Depends(get_db)):
    """Creates (or rotates) the active share link. The response is the ONLY
    place the raw token URL appears; it is never logged."""
    sharing = ReportSharingService(db)
    share, token = sharing.create_share(report_id)
    return ReportShareRead(
        status="active",
        url=sharing.share_url(token),
        created_at=share.created_at,
        revoked_at=None,
    )


@router.get("/reports/{report_id}/share", response_model=ReportShareRead)
def get_share(report_id: uuid.UUID, db: Session = Depends(get_db)):
    """Owner's sharing state. 'none' = private (no share row). An active share
    re-reveals the same URL so the owner can copy it again."""
    sharing = ReportSharingService(db)
    share = sharing.get_share(report_id)
    if share is None:
        return ReportShareRead(status="none")
    if share.status != "active":
        return ReportShareRead(status="revoked", created_at=share.created_at, revoked_at=share.revoked_at)
    return ReportShareRead(
        status="active",
        url=sharing.share_url(share.token),
        created_at=share.created_at,
        revoked_at=None,
    )


@router.delete("/reports/{report_id}/share", response_model=ReportShareRead)
def revoke_share(report_id: uuid.UUID, db: Session = Depends(get_db)):
    sharing = ReportSharingService(db)
    share = sharing.get_share(report_id)
    if share is None or share.status != "active":
        return ReportShareRead(status="none")
    sharing.revoke_share(report_id)
    return ReportShareRead(status="revoked", created_at=share.created_at, revoked_at=share.revoked_at)


# ------------------------------------------------------------------- public


@public_router.get("/shared/reports/{token}", response_model=SharedReportPayload)
def get_shared_report(token: str, db: Session = Depends(get_db)):
    """Public share access (spec §17/§20/§21): token-validated, presentation-
    only payload. Logs NEVER include the token."""
    return ReportSharingService(db).resolve_public(token)


# ------------------------------------------------------------------ refresh


@router.post("/reports/{report_id}/refresh", response_model=ReportRefreshResponse)
async def refresh_report(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
):
    """Re-runs the report's analyses through the verified pipeline (spec §22).
    Partial failure is reported per analysis; previous verified results are
    kept for anything that fails (spec §24)."""
    return await ReportRefreshService(db, provider).refresh(report_id)


# ---------------------------------------------------------------- schedules


@router.post("/reports/{report_id}/schedules", response_model=ReportScheduleRead, status_code=201)
def create_schedule(report_id: uuid.UUID, payload: ReportScheduleCreate, db: Session = Depends(get_db)):
    schedule = ReportScheduleService(db).create_schedule(report_id, payload.model_dump())
    return schedule_to_read(schedule)


@router.get("/reports/{report_id}/schedules", response_model=ReportScheduleListResponse)
def list_schedules(report_id: uuid.UUID, db: Session = Depends(get_db)):
    schedules = ReportScheduleService(db).list_schedules(report_id)
    return ReportScheduleListResponse(schedules=[schedule_to_read(s) for s in schedules])


@router.patch("/reports/{report_id}/schedules/{schedule_id}", response_model=ReportScheduleRead)
def update_schedule(
    report_id: uuid.UUID, schedule_id: uuid.UUID, payload: ReportScheduleUpdate, db: Session = Depends(get_db)
):
    data = payload.model_dump(exclude_unset=True)
    schedule = ReportScheduleService(db).update_schedule(report_id, schedule_id, data)
    return schedule_to_read(schedule)


@router.delete("/reports/{report_id}/schedules/{schedule_id}", status_code=204)
def delete_schedule(report_id: uuid.UUID, schedule_id: uuid.UUID, db: Session = Depends(get_db)):
    ReportScheduleService(db).delete_schedule(report_id, schedule_id)
    return Response(status_code=204)


# --------------------------------------------------------------- deliveries


@router.get("/reports/{report_id}/deliveries", response_model=ReportDeliveryListResponse)
def list_deliveries(report_id: uuid.UUID, db: Session = Depends(get_db)):
    deliveries = ReportScheduleService(db).list_deliveries(report_id)
    return ReportDeliveryListResponse(
        deliveries=[ReportDeliveryRead.model_validate(d) for d in deliveries]
    )
