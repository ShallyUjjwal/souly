"""Dashboard business logic (Phase 19).

The mandatory rule enforced here: a DashboardItem may only reference an
Analysis that belongs to the SAME dataset as its Dashboard. Everything else
(CRUD, layout bounds, item cap) is ordinary validation.

Rendering data comes from the persisted Analysis rows via
AnalysisResponseService -- the same builder the conversation turns use -- so
opening a board never re-executes SQL and never creates a second execution
path.
"""

import logging
import uuid

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.dashboards.query_builder import validate_filters
from app.dashboards.schemas import (
    DashboardCreate,
    DashboardDetail,
    DashboardFilter,
    DashboardItemCreate,
    DashboardItemDetail,
    DashboardItemResponse,
    DashboardItemUpdate,
    DashboardSummary,
    DashboardUpdate,
)
from app.models import Analysis, Dashboard, DashboardItem, Dataset, DatasetProfile
from app.schemas.profile import DatasetProfileData
from app.utils.errors import NotFoundError, ValidationFailedError

logger = logging.getLogger(__name__)


class DashboardService:
    def __init__(self, db: Session):
        self.db = db
        self._settings = get_settings()

    # ------------------------------------------------------------------ helpers

    def _get_dashboard(self, dashboard_id: uuid.UUID) -> Dashboard:
        dashboard = self.db.get(Dashboard, dashboard_id)
        if dashboard is None:
            raise NotFoundError(
                code="DASHBOARD_NOT_FOUND", message="This dashboard does not exist."
            )
        return dashboard

    def _require_analysis_in_dataset(self, dashboard: Dashboard, analysis_id: uuid.UUID) -> Analysis:
        """THE dataset-isolation rule: dashboard.dataset_id == analysis.dataset_id."""
        analysis = self.db.get(Analysis, analysis_id)
        if analysis is None:
            raise NotFoundError(
                code="ANALYSIS_NOT_FOUND", message="This analysis does not exist."
            )
        if analysis.dataset_id != dashboard.dataset_id:
            raise ValidationFailedError(
                code="DATASET_MISMATCH",
                message="This analysis belongs to a different dataset, so it can't be added to this dashboard.",
                details={"dashboard_dataset_id": str(dashboard.dataset_id), "analysis_dataset_id": str(analysis.dataset_id)},
            )
        return analysis

    @staticmethod
    def _validate_layout(payload: DashboardItemCreate | DashboardItemUpdate) -> None:
        width = getattr(payload, "width", None)
        height = getattr(payload, "height", None)
        settings = get_settings()
        if width is not None and not (settings.min_dashboard_item_width <= width <= settings.max_dashboard_item_width):
            raise ValidationFailedError(
                code="INVALID_ITEM_SIZE",
                message=f"Item width must be between {settings.min_dashboard_item_width} and {settings.max_dashboard_item_width}.",
            )
        if height is not None and not (settings.min_dashboard_item_height <= height <= settings.max_dashboard_item_height):
            raise ValidationFailedError(
                code="INVALID_ITEM_SIZE",
                message=f"Item height must be between {settings.min_dashboard_item_height} and {settings.max_dashboard_item_height}.",
            )

    def _validate_dashboard_filters(self, dataset: Dataset, filters: list[DashboardFilter]) -> None:
        if not filters:
            return
        record = self.db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
        if record is None:
            raise ValidationFailedError(
                code="PROFILE_NOT_FOUND",
                message="This dataset has no profile yet, so filters cannot be validated.",
            )
        validate_filters(DatasetProfileData.model_validate(record.profile_data), filters)

    def _validate_configuration(self, configuration: dict | None) -> None:
        """Presentation hints only. Reject anything that could smuggle content
        or semantics into the board (the Analysis stays authoritative)."""
        if configuration is None:
            return
        if not isinstance(configuration, dict):
            raise ValidationFailedError(
                code="INVALID_CONFIGURATION", message="Configuration must be a JSON object."
            )
        allowed = {"show_title", "show_description", "show_legend"}
        unknown = set(configuration.keys()) - allowed
        if unknown:
            raise ValidationFailedError(
                code="INVALID_CONFIGURATION",
                message="Configuration contains unsupported keys.",
                details={"unsupported_keys": sorted(unknown)[:10]},
            )
        for key, value in configuration.items():
            if not isinstance(value, bool):
                raise ValidationFailedError(
                    code="INVALID_CONFIGURATION",
                    message="Configuration values must be true or false.",
                    details={"key": key},
                )

    # ------------------------------------------------------------------ boards

    def create_dashboard(self, payload: DashboardCreate) -> Dashboard:
        dataset = self.db.get(Dataset, payload.dataset_id)
        if dataset is None:
            raise NotFoundError(
                code="DATASET_NOT_FOUND", message="The requested dataset does not exist."
            )
        self._validate_dashboard_filters(dataset, payload.filters)
        dashboard = Dashboard(
            dataset_id=dataset.id,
            name=payload.name.strip(),
            description=payload.description,
            filters=[item.model_dump(mode="json") for item in payload.filters],
        )
        self.db.add(dashboard)
        self.db.commit()
        self.db.refresh(dashboard)
        return dashboard

    def list_dashboards(
        self,
        dataset_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
    ) -> list[tuple[Dashboard, int]]:
        query = self.db.query(Dashboard)
        if dataset_id is not None:
            query = query.filter(Dashboard.dataset_id == dataset_id)
        if workspace_id is not None:
            query = query.join(Dataset, Dataset.id == Dashboard.dataset_id).filter(
                Dataset.workspace_id == workspace_id
            )
        dashboards = query.order_by(Dashboard.updated_at.desc()).all()
        counts = dict(
            self.db.query(DashboardItem.dashboard_id, func.count("*"))
            .group_by(DashboardItem.dashboard_id)
            .all()
        )
        return [(d, counts.get(d.id, 0)) for d in dashboards]

    def get_dashboard_detail(self, dashboard_id: uuid.UUID) -> DashboardDetail:
        dashboard = self._get_dashboard(dashboard_id)
        dataset = self.db.get(Dataset, dashboard.dataset_id)
        items = self.list_item_details(dashboard)
        return DashboardDetail(
            id=dashboard.id,
            dataset_id=dashboard.dataset_id,
            dataset_name=dataset.name if dataset else "",
            name=dashboard.name,
            description=dashboard.description,
            items=items,
            filters=[DashboardFilter.model_validate(f) for f in (dashboard.filters or [])],
            created_at=dashboard.created_at,
            updated_at=dashboard.updated_at,
        )

    def update_dashboard(self, dashboard_id: uuid.UUID, payload: DashboardUpdate) -> Dashboard:
        dashboard = self._get_dashboard(dashboard_id)
        # True PATCH semantics: a field explicitly sent (even as null) is set;
        # absent fields stay unchanged.
        if "name" in payload.model_fields_set and payload.name is not None:
            dashboard.name = payload.name.strip()
        if "description" in payload.model_fields_set:
            dashboard.description = payload.description
        if "filters" in payload.model_fields_set:
            filters = payload.filters or []
            dataset = self.db.get(Dataset, dashboard.dataset_id)
            if dataset is None:
                raise NotFoundError(code="DATASET_NOT_FOUND", message="This dashboard's dataset no longer exists.")
            self._validate_dashboard_filters(dataset, filters)
            dashboard.filters = [item.model_dump(mode="json") for item in filters]
        self.db.commit()
        self.db.refresh(dashboard)
        return dashboard

    def delete_dashboard(self, dashboard_id: uuid.UUID) -> None:
        """Deletes the board and its items. Referenced Analyses are NOT
        touched -- they belong to the dataset's analytical history (and the DB
        FK is RESTRICT, so a stray direct delete would be blocked, not silent)."""
        dashboard = self._get_dashboard(dashboard_id)
        self.db.delete(dashboard)
        self.db.commit()

    def refresh_dashboard(self, dashboard_id: uuid.UUID) -> DashboardDetail:
        """Re-execute spec-backed widgets with the board's current filters.

        Legacy analysis-backed cards are left untouched: they have no query
        specification to rebuild and are still valid persisted analyses.
        """
        dashboard = self._get_dashboard(dashboard_id)
        items = (
            self.db.query(DashboardItem)
            .filter_by(dashboard_id=dashboard.id)
            .order_by(DashboardItem.position_y, DashboardItem.position_x)
            .all()
        )
        try:
            from app.dashboards.widget_service import DashboardWidgetService

            widget_service = DashboardWidgetService(self.db)
            for item in items:
                if (item.configuration or {}).get("widget"):
                    widget_service.refresh_item(dashboard, item, commit=False)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.get_dashboard_detail(dashboard.id)

    # ------------------------------------------------------------------- items

    def _item_count(self, dashboard_id: uuid.UUID) -> int:
        return self.db.query(DashboardItem).filter_by(dashboard_id=dashboard_id).count()

    def _to_item_response(self, item: DashboardItem) -> DashboardItemResponse:
        return DashboardItemResponse.model_validate(item)

    def add_item(self, dashboard_id: uuid.UUID, payload: DashboardItemCreate) -> DashboardItemDetail:
        dashboard = self._get_dashboard(dashboard_id)
        # Mandatory isolation check first (the dataset-isolation rule), then cap.
        analysis = self._require_analysis_in_dataset(dashboard, payload.analysis_id)

        if self._item_count(dashboard.id) >= self._settings.max_dashboard_items:
            raise ValidationFailedError(
                code="DASHBOARD_FULL",
                message=f"A dashboard can hold at most {self._settings.max_dashboard_items} items.",
            )
        self._validate_layout(payload)
        self._validate_configuration(payload.configuration)

        item = DashboardItem(
            dashboard_id=dashboard.id,
            analysis_id=analysis.id,
            item_type=payload.item_type,
            title=(payload.title or "").strip() or None,
            position_x=payload.position_x,
            position_y=payload.position_y,
            width=payload.width,
            height=payload.height,
            configuration=payload.configuration,
        )
        self.db.add(item)
        # Bump the parent's updated_at so library ordering reflects board edits.
        self.db.execute(
            update(Dashboard).where(Dashboard.id == dashboard.id).values(updated_at=func.now())
        )
        self.db.commit()
        self.db.refresh(item)
        # Return the renderable card (with its analysis brief) in one shape.
        from app.services.analysis_response_service import build_analysis_brief

        return DashboardItemDetail(
            **DashboardItemResponse.model_validate(item).model_dump(),
            analysis=build_analysis_brief(analysis, dashboard.dataset_id),
        )

    def list_items(self, dashboard: Dashboard) -> list[DashboardItemResponse]:
        items = (
            self.db.query(DashboardItem)
            .filter_by(dashboard_id=dashboard.id)
            .order_by(DashboardItem.position_y, DashboardItem.position_x)
            .all()
        )
        return [self._to_item_response(i) for i in items]

    def list_item_details(self, dashboard: Dashboard) -> list[DashboardItemDetail]:
        """Board cards with embedded analysis briefs. Uses the SHARED brief
        builder (same one conversation turns use) over the persisted analysis
        rows -- opening a board never re-executes SQL."""
        from app.services.analysis_response_service import build_analysis_brief

        items = (
            self.db.query(DashboardItem)
            .filter_by(dashboard_id=dashboard.id)
            .order_by(DashboardItem.position_y, DashboardItem.position_x)
            .all()
        )
        details: list[DashboardItemDetail] = []
        for item in items:
            analysis = self.db.get(Analysis, item.analysis_id)
            brief = build_analysis_brief(analysis, dashboard.dataset_id) if analysis else None
            base = DashboardItemResponse.model_validate(item)
            details.append(
                DashboardItemDetail(
                    **base.model_dump(),
                    analysis=brief,
                )
            )
        return details

    def update_item(
        self, dashboard_id: uuid.UUID, item_id: uuid.UUID, payload: DashboardItemUpdate
    ) -> DashboardItem:
        dashboard = self._get_dashboard(dashboard_id)
        item = self.db.get(DashboardItem, item_id)
        if item is None or item.dashboard_id != dashboard.id:
            raise NotFoundError(
                code="DASHBOARD_ITEM_NOT_FOUND", message="This dashboard item does not exist."
            )
        self._validate_layout(payload)
        self._validate_configuration(payload.configuration)

        for field in ("title", "position_x", "position_y", "width", "height", "configuration"):
            value = getattr(payload, field)
            if value is not None:
                setattr(item, field, (value.strip() if field == "title" and isinstance(value, str) else value))
        self.db.commit()
        self.db.refresh(item)
        return item

    def remove_item(self, dashboard_id: uuid.UUID, item_id: uuid.UUID) -> None:
        dashboard = self._get_dashboard(dashboard_id)
        item = self.db.get(DashboardItem, item_id)
        if item is None or item.dashboard_id != dashboard.id:
            raise NotFoundError(
                code="DASHBOARD_ITEM_NOT_FOUND", message="This dashboard item does not exist."
            )
        self.db.delete(item)
        self.db.commit()
