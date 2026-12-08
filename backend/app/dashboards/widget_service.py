"""Persist dashboard widgets as verified analyses.

A widget is never rendered from fabricated frontend data. Each widget spec is
compiled to safe SQL by ``query_builder``, validated by the existing SQL
validator, executed by the existing read-only executor, and stored as an
ordinary Analysis row. The DashboardItem references that Analysis exactly like
the pre-existing "Add to Board" flow does.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.dashboards.query_builder import build_widget_query, widget_item_type
from app.dashboards.schemas import (
    DashboardDetail,
    DashboardFilter,
    DashboardItemDetail,
    DashboardItemResponse,
    DashboardWidgetCreate,
    DashboardWidgetPreview,
    DashboardWidgetSpec,
    DashboardWidgetUpdate,
)
from app.models import Analysis, Dashboard, DashboardItem, Dataset, DatasetProfile
from app.schemas.profile import DatasetProfileData
from app.services.analysis_response_service import build_analysis_brief
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_validation_service import SQLValidationService
from app.utils.errors import NotFoundError, SoulyError, ValidationFailedError

logger = logging.getLogger(__name__)


class DashboardWidgetService:
    def __init__(self, db: Session):
        self.db = db
        self._settings = get_settings()

    # ------------------------------------------------------------------ setup

    def _dataset(self, dashboard: Dashboard) -> Dataset:
        dataset = self.db.get(Dataset, dashboard.dataset_id)
        if dataset is None:
            raise NotFoundError(code="DATASET_NOT_FOUND", message="This dashboard's dataset no longer exists.")
        if dataset.status != "ready":
            raise ValidationFailedError(
                code="DATASET_NOT_READY",
                message="This dataset is not ready for dashboard queries.",
            )
        return dataset

    def _profile(self, dataset: Dataset) -> DatasetProfileData:
        record = self.db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
        if record is None:
            raise ValidationFailedError(
                code="PROFILE_NOT_FOUND",
                message="This dataset has no profile yet, so widgets cannot be validated.",
            )
        return DatasetProfileData.model_validate(record.profile_data)

    def _validate_layout(self, *, width: int, height: int) -> None:
        if not (self._settings.min_dashboard_item_width <= width <= self._settings.max_dashboard_item_width):
            raise ValidationFailedError(code="INVALID_ITEM_SIZE", message="Widget width is outside the dashboard grid bounds.")
        if not (self._settings.min_dashboard_item_height <= height <= self._settings.max_dashboard_item_height):
            raise ValidationFailedError(code="INVALID_ITEM_SIZE", message="Widget height is outside the dashboard grid bounds.")

    def _item_count(self, dashboard_id: uuid.UUID) -> int:
        return self.db.query(DashboardItem).filter_by(dashboard_id=dashboard_id).count()

    # ------------------------------------------------------------------ SQL

    def _execute_analysis(
        self,
        *,
        dataset: Dataset,
        profile: DatasetProfileData,
        spec: DashboardWidgetSpec,
        dashboard_filters: list,
    ) -> tuple[Analysis, str, str]:
        compiled = build_widget_query(dataset, profile, spec, dashboard_filters=dashboard_filters)
        validation = SQLValidationService(dataset.table_name).validate(compiled.sql)
        if not validation.valid:
            raise ValidationFailedError(
                code="WIDGET_SQL_VALIDATION_FAILED",
                message="The dashboard query was blocked by SQL safety validation.",
                details={"errors": validation.validation_errors},
            )

        analysis = Analysis(
            dataset_id=dataset.id,
            user_question=compiled.question,
            generated_sql=validation.normalized_sql,
            analysis_type=compiled.plan.analysis_type.value,
            execution_status="pending",
        )
        self.db.add(analysis)
        self.db.flush()
        metadata: dict = {
            "confidence": 1.0,
            "source": "dashboard_builder",
            "plan": compiled.plan.model_dump(mode="json"),
            "validation": validation.model_dump(mode="json"),
        }

        try:
            result, execution = SQLExecutionService().execute(dataset, validation.normalized_sql)
        except SoulyError as exc:
            analysis.execution_status = "execution_failed"
            metadata["error"] = {"code": exc.code, "message": exc.message}
            analysis.result_metadata = metadata
            self.db.flush()
            raise ValidationFailedError(
                code="WIDGET_QUERY_FAILED",
                message="The widget query could not be executed against this dataset.",
                details={"reason": exc.code},
            ) from exc

        metadata["result"] = result.model_dump(mode="json")
        metadata["execution"] = execution.model_dump(mode="json")
        analysis.execution_status = "completed"
        analysis.completed_at = datetime.now(timezone.utc)
        analysis.result_metadata = metadata
        self.db.flush()
        return analysis, compiled.question, validation.normalized_sql

    def _spec_with_reference(
        self,
        spec: DashboardWidgetSpec,
        *,
        item_id: uuid.UUID,
        analysis_id: uuid.UUID,
        dataset_id: uuid.UUID,
    ) -> dict:
        stored = spec.model_copy(
            update={
                "widget_id": str(item_id),
                "dataset_id": dataset_id,
                "query_reference": str(analysis_id),
                "validation_status": "validated",
            }
        )
        return {"widget": stored.model_dump(mode="json")}

    # ------------------------------------------------------------------ create

    def create_widget(
        self,
        dashboard: Dashboard,
        payload: DashboardWidgetCreate,
        *,
        commit: bool = True,
    ) -> DashboardItemDetail:
        dataset = self._dataset(dashboard)
        profile = self._profile(dataset)
        self._validate_layout(width=payload.width, height=payload.height)
        if self._item_count(dashboard.id) >= self._settings.max_dashboard_items:
            raise ValidationFailedError(
                code="DASHBOARD_FULL",
                message=f"A dashboard can hold at most {self._settings.max_dashboard_items} widgets.",
            )
        if payload.widget.dataset_id is not None and payload.widget.dataset_id != dashboard.dataset_id:
            raise ValidationFailedError(code="INVALID_WIDGET_DATASET", message="This widget belongs to a different dataset.")

        analysis, question, _ = self._execute_analysis(
            dataset=dataset,
            profile=profile,
            spec=payload.widget,
            dashboard_filters=self._dashboard_filters(dashboard),
        )
        item = DashboardItem(
            dashboard_id=dashboard.id,
            analysis_id=analysis.id,
            item_type=widget_item_type(payload.widget.widget_type),
            title=(payload.widget.title or question)[:255],
            position_x=payload.position_x,
            position_y=payload.position_y,
            width=payload.width,
            height=payload.height,
        )
        self.db.add(item)
        self.db.flush()
        item.configuration = self._spec_with_reference(
            payload.widget,
            item_id=item.id,
            analysis_id=analysis.id,
            dataset_id=dashboard.dataset_id,
        )
        self.db.execute(
            update(Dashboard).where(Dashboard.id == dashboard.id).values(updated_at=func.now())
        )
        self.db.flush()
        if commit:
            self.db.commit()
            self.db.refresh(item)
        return self._detail(item, dashboard)

    # ------------------------------------------------------------------ update

    def update_widget(
        self,
        dashboard: Dashboard,
        item_id: uuid.UUID,
        payload: DashboardWidgetUpdate,
        *,
        commit: bool = True,
    ) -> DashboardItemDetail:
        item = self.db.get(DashboardItem, item_id)
        if item is None or item.dashboard_id != dashboard.id:
            raise NotFoundError(code="DASHBOARD_ITEM_NOT_FOUND", message="This dashboard widget does not exist.")

        if payload.width is not None and payload.height is not None:
            self._validate_layout(width=payload.width, height=payload.height)
        elif payload.width is not None:
            self._validate_layout(width=payload.width, height=item.height)
        elif payload.height is not None:
            self._validate_layout(width=item.width, height=payload.height)

        if payload.widget is not None:
            dataset = self._dataset(dashboard)
            profile = self._profile(dataset)
            if payload.widget.dataset_id is not None and payload.widget.dataset_id != dashboard.dataset_id:
                raise ValidationFailedError(code="INVALID_WIDGET_DATASET", message="This widget belongs to a different dataset.")
            analysis, question, _ = self._execute_analysis(
                dataset=dataset,
                profile=profile,
                spec=payload.widget,
                dashboard_filters=self._dashboard_filters(dashboard),
            )
            item.analysis_id = analysis.id
            item.item_type = widget_item_type(payload.widget.widget_type)
            item.title = (payload.title or payload.widget.title or question)[:255]
            item.configuration = self._spec_with_reference(
                payload.widget,
                item_id=item.id,
                analysis_id=analysis.id,
                dataset_id=dashboard.dataset_id,
            )
        else:
            if payload.title is not None:
                item.title = payload.title.strip() or item.title
            if payload.configuration is not None:
                self._validate_legacy_configuration(payload.configuration)
                item.configuration = {**(item.configuration or {}), **payload.configuration}

        for field in ("position_x", "position_y", "width", "height"):
            value = getattr(payload, field)
            if value is not None:
                setattr(item, field, value)

        self.db.execute(
            update(Dashboard).where(Dashboard.id == dashboard.id).values(updated_at=func.now())
        )
        self.db.flush()
        if commit:
            self.db.commit()
            self.db.refresh(item)
        return self._detail(item, dashboard)

    def _validate_legacy_configuration(self, configuration: dict) -> None:
        allowed = {"show_title", "show_description", "show_legend"}
        unknown = set(configuration) - allowed
        if unknown:
            raise ValidationFailedError(
                code="INVALID_CONFIGURATION",
                message="Configuration contains unsupported keys.",
                details={"unsupported_keys": sorted(unknown)[:10]},
            )
        if any(not isinstance(value, bool) for value in configuration.values()):
            raise ValidationFailedError(code="INVALID_CONFIGURATION", message="Configuration values must be true or false.")

    # ------------------------------------------------------------------ refresh

    def refresh_item(
        self,
        dashboard: Dashboard,
        item: DashboardItem,
        *,
        commit: bool = True,
    ) -> DashboardItemDetail:
        widget_data = (item.configuration or {}).get("widget")
        if not widget_data:
            # Legacy analysis-backed cards cannot be rebuilt from a spec; keep
            # their existing verified analysis and make that explicit.
            return self._detail(item, dashboard)
        spec = DashboardWidgetSpec.model_validate(widget_data)
        dataset = self._dataset(dashboard)
        profile = self._profile(dataset)
        analysis, question, _ = self._execute_analysis(
            dataset=dataset,
            profile=profile,
            spec=spec,
            dashboard_filters=self._dashboard_filters(dashboard),
        )
        item.analysis_id = analysis.id
        item.title = (item.title or question)[:255]
        item.configuration = self._spec_with_reference(
            spec,
            item_id=item.id,
            analysis_id=analysis.id,
            dataset_id=dashboard.dataset_id,
        )
        self.db.flush()
        if commit:
            self.db.commit()
            self.db.refresh(item)
        return self._detail(item, dashboard)

    # ------------------------------------------------------------------ read

    def _dashboard_filters(self, dashboard: Dashboard) -> list:
        from app.dashboards.schemas import DashboardFilter

        return [DashboardFilter.model_validate(f) for f in (dashboard.filters or [])]

    def preview_widget(
        self,
        dataset_id: uuid.UUID,
        spec: DashboardWidgetSpec,
        filters: list[DashboardFilter] | None = None,
    ) -> DashboardWidgetPreview:
        """Validate and execute a widget spec for Explore without persisting it.

        The SQL still goes through the normal validator and read-only executor.
        The transient Analysis row is rolled back after its brief is built, so
        iterative exploration never pollutes analysis history or dashboards.
        """
        dataset = self.db.get(Dataset, dataset_id)
        if dataset is None:
            raise NotFoundError(code="DATASET_NOT_FOUND", message="This dataset no longer exists.")
        if dataset.status != "ready":
            raise ValidationFailedError(
                code="DATASET_NOT_READY",
                message="This dataset is not ready for exploration queries.",
            )
        profile = self._profile(dataset)
        if spec.dataset_id is not None and spec.dataset_id != dataset.id:
            raise ValidationFailedError(
                code="INVALID_WIDGET_DATASET",
                message="This widget belongs to a different dataset.",
            )
        try:
            analysis, _, _ = self._execute_analysis(
                dataset=dataset,
                profile=profile,
                spec=spec,
                dashboard_filters=filters or [],
            )
            brief = build_analysis_brief(analysis, dataset.id)
        finally:
            self.db.rollback()
        if brief is None:
            raise ValidationFailedError(
                code="WIDGET_QUERY_FAILED",
                message="The exploration query produced no renderable result.",
            )
        return DashboardWidgetPreview(analysis=brief)

    def _detail(self, item: DashboardItem, dashboard: Dashboard) -> DashboardItemDetail:
        analysis = self.db.get(Analysis, item.analysis_id)
        base = DashboardItemResponse.model_validate(item)
        brief = build_analysis_brief(analysis, dashboard.dataset_id) if analysis else None
        if brief is None:
            raise SoulyError(
                code="ANALYSIS_NOT_AVAILABLE",
                message="The analysis backing this dashboard widget is unavailable.",
                status_code=409,
            )
        return DashboardItemDetail(**base.model_dump(), analysis=brief)

    def dashboard_detail(self, dashboard: Dashboard) -> DashboardDetail:
        items = (
            self.db.query(DashboardItem)
            .filter_by(dashboard_id=dashboard.id)
            .order_by(DashboardItem.position_y, DashboardItem.position_x)
            .all()
        )
        dataset = self.db.get(Dataset, dashboard.dataset_id)
        return DashboardDetail(
            id=dashboard.id,
            dataset_id=dashboard.dataset_id,
            dataset_name=dataset.name if dataset else "",
            name=dashboard.name,
            description=dashboard.description,
            items=[self._detail(item, dashboard) for item in items],
            filters=self._dashboard_filters(dashboard),
            created_at=dashboard.created_at,
            updated_at=dashboard.updated_at,
        )
