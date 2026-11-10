"""Dashboard API (Phase 19). Thin router: validation and rules live in
DashboardService. Protected by the same API-key dependency as every other
business endpoint -- no second auth mechanism."""

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.dashboards.schemas import (
    DashboardCreate,
    DashboardDetail,
    DashboardItemCreate,
    DashboardItemDetail,
    DashboardItemResponse,
    DashboardItemUpdate,
    DashboardListResponse,
    DashboardSummary,
    DashboardUpdate,
)
from app.authorization import assert_dataset_access, current_workspace_id, require_workspace_access
from app.dashboards.service import DashboardService
from app.dependencies import get_db, require_api_key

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


@router.post("", response_model=DashboardDetail, status_code=201)
def create_dashboard(payload: DashboardCreate, db: Session = Depends(get_db)) -> DashboardDetail:
    """Creates a board scoped to an existing dataset (verified server-side)."""
    assert_dataset_access(db, payload.dataset_id, "editor")
    dashboard = DashboardService(db).create_dashboard(payload)
    return DashboardService(db).get_dashboard_detail(dashboard.id)


@router.get("", response_model=DashboardListResponse)
def list_dashboards(
    dataset_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
) -> DashboardListResponse:
    """Board library (metadata + item counts; no items). Optionally filtered
    by dataset -- the query parameter the Add-to-Board picker uses."""
    service = DashboardService(db)
    pairs = service.list_dashboards(dataset_id, current_workspace_id())
    return DashboardListResponse(dashboards=[_summary(d, c) for d, c in pairs])


@router.get("/{dashboard_id}", response_model=DashboardDetail)
def get_dashboard(dashboard_id: uuid.UUID, db: Session = Depends(get_db)) -> DashboardDetail:
    """One request renders the whole board: metadata, items, dataset label."""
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



