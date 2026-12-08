"""Dashboard API. Thin router: validation and rules live in services.

Every resource route is protected by the same API-key and workspace-access
dependencies as the rest of Souly. `require_workspace_access` resolves the
`dashboard_id` path parameter to its dataset's workspace before the route body
runs, so a board id from another workspace is indistinguishable from a missing
one.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.ai.provider import AIProvider, get_ai_provider
from app.authorization import (
    assert_dataset_access,
    current_workspace_id,
    is_guest_principal,
    require_account,
    require_workspace_access,
)
from app.dashboards.ai_service import DashboardAIService
from app.dashboards.export_service import export_dashboard
from app.dashboards.schemas import (
    DashboardAIRequest,
    DashboardCreate,
    DashboardDetail,
    DashboardEditProposal,
    DashboardEditRequest,
    DashboardItemCreate,
    DashboardItemDetail,
    DashboardItemResponse,
    DashboardItemUpdate,
    DashboardListResponse,
    DashboardSummary,
    DashboardTemplateApply,
    DashboardTemplateSummary,
    DashboardUpdate,
    DashboardWidgetCreate,
    DashboardWidgetPreview,
    DashboardWidgetPreviewRequest,
    DashboardWidgetUpdate,
)
from app.dashboards.service import DashboardService
from app.dashboards.templates import TEMPLATES, apply_template, template_catalog
from app.dashboards.widget_service import DashboardWidgetService
from app.dependencies import get_db, require_api_key
from app.models import Dataset, DatasetProfile
from app.schemas.profile import DatasetProfileData
from app.utils.errors import NotFoundError

router = APIRouter(
    prefix="/dashboards",
    tags=["dashboards"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)


def _summary(dashboard, count: int) -> DashboardSummary:
    return DashboardSummary(
        id=dashboard.id,
        dataset_id=dashboard.dataset_id,
        name=dashboard.name,
        description=dashboard.description,
        item_count=count,
        created_at=dashboard.created_at,
        updated_at=dashboard.updated_at,
    )


def _profile(db: Session, dataset_id: uuid.UUID) -> DatasetProfileData:
    record = db.query(DatasetProfile).filter_by(dataset_id=dataset_id).one_or_none()
    if record is None:
        raise NotFoundError(code="PROFILE_NOT_FOUND", message="This dataset has no profile yet.")
    return DatasetProfileData.model_validate(record.profile_data)


@router.post("", response_model=DashboardDetail, status_code=201)
def create_dashboard(payload: DashboardCreate, db: Session = Depends(get_db)) -> DashboardDetail:
    """Creates a blank board scoped to an existing dataset (verified server-side)."""
    require_account("Dashboards")
    assert_dataset_access(db, payload.dataset_id, "editor")
    dashboard = DashboardService(db).create_dashboard(payload)
    return DashboardService(db).get_dashboard_detail(dashboard.id)


@router.get("", response_model=DashboardListResponse)
def list_dashboards(
    dataset_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
) -> DashboardListResponse:
    """Board library (metadata + item counts; no items).

    A guest has no workspace, so there is nothing to filter by and no board
    they may see. Returning an empty library (rather than an unfiltered one)
    is what keeps the workspace's boards out of a guest response.
    """
    if is_guest_principal():
        return DashboardListResponse(dashboards=[])
    service = DashboardService(db)
    pairs = service.list_dashboards(dataset_id, current_workspace_id())
    return DashboardListResponse(dashboards=[_summary(d, c) for d, c in pairs])


# ------------------------------------------------------------------ templates


@router.get("/templates", response_model=list[DashboardTemplateSummary])
def list_templates(
    dataset_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> list[DashboardTemplateSummary]:
    assert_dataset_access(db, dataset_id, "viewer")
    return template_catalog(_profile(db, dataset_id))


@router.post("/from-template", response_model=DashboardDetail, status_code=201)
def create_from_template(
    payload: DashboardTemplateApply,
    db: Session = Depends(get_db),
) -> DashboardDetail:
    assert_dataset_access(db, payload.dataset_id, "editor")
    if payload.template_id not in TEMPLATES:
        raise NotFoundError(code="DASHBOARD_TEMPLATE_NOT_FOUND", message="That dashboard template does not exist.")
    dataset = db.get(Dataset, payload.dataset_id)
    dashboard = DashboardService(db).create_dashboard(
        DashboardCreate(
            dataset_id=payload.dataset_id,
            name=(payload.name or f"{TEMPLATES[payload.template_id].name} dashboard")[:255],
            description=TEMPLATES[payload.template_id].description,
            filters=[],
        )
    )
    try:
        detail, warnings = apply_template(db, dashboard, payload.template_id)
    except Exception:
        DashboardService(db).delete_dashboard(dashboard.id)
        raise
    detail.warnings = warnings
    return detail


@router.post("/preview-widget", response_model=DashboardWidgetPreview)
def preview_widget(
    payload: DashboardWidgetPreviewRequest,
    db: Session = Depends(get_db),
) -> DashboardWidgetPreview:
    """Explore's read-only query path: execute a spec without saving it."""
    assert_dataset_access(db, payload.dataset_id, "viewer")
    return DashboardWidgetService(db).preview_widget(
        payload.dataset_id, payload.widget, payload.filters
    )


# ------------------------------------------------------------------------ AI


@router.post("/ai", response_model=DashboardDetail, status_code=201)
async def generate_dashboard(
    payload: DashboardAIRequest,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> DashboardDetail:
    """Generate a complete dashboard specification, then validate and execute it."""
    assert_dataset_access(db, payload.dataset_id, "editor")
    dashboard, warnings = await DashboardAIService(db, provider).create_new(
        payload.dataset_id, payload.prompt, payload.name
    )
    detail = DashboardService(db).get_dashboard_detail(dashboard.id)
    detail.warnings = warnings
    return detail


@router.post("/{dashboard_id}/ai/generate", response_model=DashboardDetail)
async def generate_into_dashboard(
    dashboard_id: uuid.UUID,
    payload: DashboardEditRequest,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> DashboardDetail:
    """Populate an empty board from a natural-language dashboard description."""
    dashboard = DashboardService(db)._get_dashboard(dashboard_id)
    warnings, dashboard = await DashboardAIService(db, provider).generate(dashboard, payload.prompt)
    detail = DashboardService(db).get_dashboard_detail(dashboard.id)
    detail.warnings = warnings
    return detail


@router.post("/{dashboard_id}/ai/edit", response_model=DashboardEditProposal)
async def propose_dashboard_edit(
    dashboard_id: uuid.UUID,
    payload: DashboardEditRequest,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> DashboardEditProposal:
    """Ask for a proposed set of dashboard operations; nothing is applied yet."""
    dashboard = DashboardService(db)._get_dashboard(dashboard_id)
    return await DashboardAIService(db, provider).propose_edit(dashboard, payload.prompt)


@router.post("/{dashboard_id}/ai/apply", response_model=DashboardDetail)
async def apply_dashboard_edit(
    dashboard_id: uuid.UUID,
    proposal: DashboardEditProposal,
    db: Session = Depends(get_db),
) -> DashboardDetail:
    """Revalidate and atomically apply a reviewed proposal.

    No AI provider is needed here: applying a reviewed proposal is a normal
    authorized mutation, and a provider outage must not erase the user's review.
    """
    dashboard = DashboardService(db)._get_dashboard(dashboard_id)
    await DashboardAIService(db).apply_edit(dashboard, proposal)
    return DashboardService(db).get_dashboard_detail(dashboard.id)


# ------------------------------------------------------------------- widgets


@router.post("/{dashboard_id}/widgets", response_model=DashboardItemDetail, status_code=201)
def create_widget(
    dashboard_id: uuid.UUID,
    payload: DashboardWidgetCreate,
    db: Session = Depends(get_db),
) -> DashboardItemDetail:
    dashboard = DashboardService(db)._get_dashboard(dashboard_id)
    return DashboardWidgetService(db).create_widget(dashboard, payload)


@router.patch("/{dashboard_id}/widgets/{item_id}", response_model=DashboardItemDetail)
def update_widget(
    dashboard_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: DashboardWidgetUpdate,
    db: Session = Depends(get_db),
) -> DashboardItemDetail:
    dashboard = DashboardService(db)._get_dashboard(dashboard_id)
    return DashboardWidgetService(db).update_widget(dashboard, item_id, payload)


@router.delete("/{dashboard_id}/widgets/{item_id}", status_code=204)
def remove_widget(
    dashboard_id: uuid.UUID,
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> Response:
    DashboardService(db).remove_item(dashboard_id, item_id)
    return Response(status_code=204)


# ---------------------------------------------------------------- refresh/export


@router.post("/{dashboard_id}/refresh", response_model=DashboardDetail)
def refresh_dashboard(dashboard_id: uuid.UUID, db: Session = Depends(get_db)) -> DashboardDetail:
    return DashboardService(db).refresh_dashboard(dashboard_id)


@router.get("/{dashboard_id}/export")
def export_dashboard_file(
    dashboard_id: uuid.UUID,
    format: Literal["csv", "xlsx"] = Query(default="csv"),
    db: Session = Depends(get_db),
) -> Response:
    dashboard = DashboardService(db)._get_dashboard(dashboard_id)
    data, media_type, filename = export_dashboard(db, dashboard, format)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ------------------------------------------------------------------- board CRUD


@router.get("/{dashboard_id}", response_model=DashboardDetail)
def get_dashboard(dashboard_id: uuid.UUID, db: Session = Depends(get_db)) -> DashboardDetail:
    """One request renders the whole board: metadata, filters, widgets, dataset label."""
    return DashboardService(db).get_dashboard_detail(dashboard_id)


@router.patch("/{dashboard_id}", response_model=DashboardDetail)
def update_dashboard(
    dashboard_id: uuid.UUID, payload: DashboardUpdate, db: Session = Depends(get_db)
) -> DashboardDetail:
    dashboard = DashboardService(db).update_dashboard(dashboard_id, payload)
    return DashboardService(db).get_dashboard_detail(dashboard.id)


@router.delete("/{dashboard_id}", status_code=204)
def delete_dashboard(dashboard_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    DashboardService(db).delete_dashboard(dashboard_id)
    return Response(status_code=204)


# ----------------------------------------------------------------------- items


@router.post("/{dashboard_id}/items", response_model=DashboardItemDetail, status_code=201)
def add_item(
    dashboard_id: uuid.UUID,
    payload: DashboardItemCreate,
    db: Session = Depends(get_db),
) -> DashboardItemDetail:
    """Adds an EXISTING analysis to the board. Rejects analyses from a
    different dataset (DATASET_MISMATCH) -- the mandatory isolation rule."""
    return DashboardService(db).add_item(dashboard_id, payload)


@router.get("/{dashboard_id}/items", response_model=list[DashboardItemResponse])
def list_items(
    dashboard_id: uuid.UUID, db: Session = Depends(get_db)
) -> list[DashboardItemResponse]:
    dashboard = DashboardService(db)._get_dashboard(dashboard_id)
    return DashboardService(db).list_items(dashboard)


@router.patch("/{dashboard_id}/items/{item_id}", response_model=DashboardItemResponse)
def update_item(
    dashboard_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: DashboardItemUpdate,
    db: Session = Depends(get_db),
) -> DashboardItemResponse:
    item = DashboardService(db).update_item(dashboard_id, item_id, payload)
    return DashboardItemResponse.model_validate(item)


@router.delete("/{dashboard_id}/items/{item_id}", status_code=204)
def remove_item(
    dashboard_id: uuid.UUID, item_id: uuid.UUID, db: Session = Depends(get_db)
) -> Response:
    DashboardService(db).remove_item(dashboard_id, item_id)
    return Response(status_code=204)
