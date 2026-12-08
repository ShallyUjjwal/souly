"""Dataset-adaptive dashboard starter templates.

Templates are code, not data blobs: they only emit a widget when the profile
contains the required columns. A missing cost column means no profit/margin
widget is shown, not a placeholder with fabricated data.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from sqlalchemy.orm import Session

from app.dashboards.schemas import (
    DashboardTemplateSummary,
    DashboardWidgetChartConfiguration,
    DashboardWidgetSpec,
)
from app.schemas.profile import ColumnProfile, DatasetProfileData

_NUMERIC = {"integer", "float", "numeric"}
_DATE = {"date", "datetime"}


@dataclass(frozen=True)
class TemplateDefinition:
    id: str
    name: str
    description: str
    build: Callable[[DatasetProfileData], tuple[list[DashboardWidgetSpec], list[str]]]


def _columns(profile: DatasetProfileData) -> dict[str, ColumnProfile]:
    return {column.name: column for column in profile.column_profiles}


def _numeric_columns(profile: DatasetProfileData) -> list[ColumnProfile]:
    return [column for column in profile.column_profiles if column.type in _NUMERIC]


def _preferred_measure(profile: DatasetProfileData) -> ColumnProfile | None:
    columns = _numeric_columns(profile)
    if not columns:
        return None
    preferred = ("revenue", "sales", "amount", "total", "value", "orders", "quantity")
    for name in preferred:
        for column in columns:
            if column.name.lower() == name:
                return column
    for column in columns:
        if column.role == "likely_measure":
            return column
    return columns[0]


def _find_dimension(profile: DatasetProfileData, names: tuple[str, ...]) -> ColumnProfile | None:
    by_name = {column.name.lower(): column for column in profile.column_profiles}
    for name in names:
        if name in by_name and by_name[name].type not in _NUMERIC | _DATE:
            return by_name[name]
    for column in profile.column_profiles:
        if column.role in {"likely_dimension", "categorical"} and column.type not in _NUMERIC | _DATE:
            return column
    return None


def _find_date(profile: DatasetProfileData) -> ColumnProfile | None:
    by_name = {column.name.lower(): column for column in profile.column_profiles}
    for name in ("order_date", "date", "created_at", "month", "period"):
        if name in by_name and by_name[name].type in _DATE:
            return by_name[name]
    for column in profile.column_profiles:
        if column.type in _DATE:
            return column
    return None


def _widget(
    widget_type: str,
    title: str,
    metric: str,
    aggregation: str,
    *,
    dimension: str | None = None,
    time_column: str | None = None,
    time_granularity: str = "month",
    limit: int = 20,
) -> DashboardWidgetSpec:
    return DashboardWidgetSpec(
        widget_type=widget_type,  # type: ignore[arg-type]
        title=title,
        metric=metric,
        aggregation=aggregation,  # type: ignore[arg-type]
        dimension=dimension,
        time_column=time_column,
        time_granularity=time_granularity,  # type: ignore[arg-type]
        chart_configuration=DashboardWidgetChartConfiguration(limit=limit),
    )


def _dedupe(specs: list[DashboardWidgetSpec]) -> list[DashboardWidgetSpec]:
    seen: set[tuple] = set()
    result: list[DashboardWidgetSpec] = []
    for spec in specs:
        key = (
            spec.widget_type,
            spec.metric,
            spec.aggregation,
            spec.dimension,
            spec.time_column,
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(spec)
    return result


def _sales(profile: DatasetProfileData) -> tuple[list[DashboardWidgetSpec], list[str]]:
    warnings: list[str] = []
    specs: list[DashboardWidgetSpec] = []
    measure = _preferred_measure(profile)
    region = _find_dimension(profile, ("region", "territory", "country", "market"))
    product = _find_dimension(profile, ("product", "product_name", "category", "segment"))
    date_col = _find_date(profile)
    columns = _columns(profile)

    if measure:
        specs.append(_widget("kpi", f"Total {measure.name.replace('_', ' ').title()}", measure.name, "sum"))
    else:
        warnings.append("No numeric measure was found, so revenue KPIs were skipped.")
    if measure and date_col:
        specs.append(
            _widget(
                "line",
                f"Monthly {measure.name.replace('_', ' ').title()}",
                measure.name,
                "sum",
                time_column=date_col.name,
                limit=200,
            )
        )
    if measure and product:
        specs.append(
            _widget("bar", f"Top {product.name.replace('_', ' ').title()} by {measure.name.replace('_', ' ').title()}", measure.name, "sum", dimension=product.name, limit=10)
        )
    elif not product:
        warnings.append("No product/category dimension was found, so the product ranking was skipped.")
    if measure and region:
        specs.append(
            _widget("bar", f"{measure.name.replace('_', ' ').title()} by {region.name.replace('_', ' ').title()}", measure.name, "sum", dimension=region.name, limit=10)
        )
    elif not region:
        warnings.append("No regional dimension was found, so regional performance was skipped.")
    if "revenue" in columns and "cost" in columns and columns["revenue"].type in _NUMERIC and columns["cost"].type in _NUMERIC:
        specs.append(_widget("kpi", "Profit Margin", "margin", "sum"))
    else:
        warnings.append("Profit margin needs numeric revenue and cost columns, so it was skipped.")
    return _dedupe(specs), warnings


def _finance(profile: DatasetProfileData) -> tuple[list[DashboardWidgetSpec], list[str]]:
    warnings: list[str] = []
    specs: list[DashboardWidgetSpec] = []
    columns = _columns(profile)
    date_col = _find_date(profile)
    revenue = columns.get("revenue")
    cost = columns.get("cost")

    if revenue and revenue.type in _NUMERIC:
        specs.append(_widget("kpi", "Total Revenue", "revenue", "sum"))
    else:
        warnings.append("No numeric revenue column was found.")
    if cost and cost.type in _NUMERIC:
        specs.append(_widget("kpi", "Total Cost", "cost", "sum"))
    else:
        warnings.append("No numeric cost column was found, so cost and profit widgets were skipped.")
    if revenue and cost and revenue.type in _NUMERIC and cost.type in _NUMERIC:
        specs.append(_widget("kpi", "Profit", "profit", "sum"))
        specs.append(_widget("kpi", "Profit Margin", "margin", "sum"))
    if revenue and date_col:
        specs.append(
            _widget("line", "Monthly Revenue", "revenue", "sum", time_column=date_col.name, limit=200)
        )
    if not specs:
        measure = _preferred_measure(profile)
        if measure:
            specs.append(_widget("kpi", f"Total {measure.name.replace('_', ' ').title()}", measure.name, "sum"))
    return _dedupe(specs), warnings


def _marketing(profile: DatasetProfileData) -> tuple[list[DashboardWidgetSpec], list[str]]:
    warnings: list[str] = []
    specs: list[DashboardWidgetSpec] = []
    measure = _preferred_measure(profile)
    channel = _find_dimension(profile, ("channel", "source", "campaign", "medium", "region"))
    date_col = _find_date(profile)

    specs.append(_widget("kpi", "Total Records", "*", "count"))
    if measure:
        specs.append(_widget("kpi", f"Total {measure.name.replace('_', ' ').title()}", measure.name, "sum"))
    else:
        warnings.append("No numeric measure was found, so value KPIs were skipped.")
    if measure and channel:
        specs.append(
            _widget("bar", f"{measure.name.replace('_', ' ').title()} by {channel.name.replace('_', ' ').title()}", measure.name, "sum", dimension=channel.name, limit=10)
        )
    else:
        warnings.append("No channel/source/campaign dimension was found, so the channel breakdown was skipped.")
    if measure and date_col:
        specs.append(
            _widget("line", f"Monthly {measure.name.replace('_', ' ').title()}", measure.name, "sum", time_column=date_col.name, limit=200)
        )
    return _dedupe(specs), warnings


def _operations(profile: DatasetProfileData) -> tuple[list[DashboardWidgetSpec], list[str]]:
    warnings: list[str] = []
    specs: list[DashboardWidgetSpec] = []
    measure = _preferred_measure(profile)
    dimension = _find_dimension(profile, ("status", "category", "region", "warehouse", "team", "owner"))
    date_col = _find_date(profile)

    specs.append(_widget("kpi", "Total Records", "*", "count"))
    if measure:
        specs.append(_widget("kpi", f"Total {measure.name.replace('_', ' ').title()}", measure.name, "sum"))
    else:
        warnings.append("No numeric measure was found, so operational value KPIs were skipped.")
    if dimension:
        specs.append(
            _widget("bar", f"Records by {dimension.name.replace('_', ' ').title()}", "*", "count", dimension=dimension.name, limit=10)
        )
    else:
        warnings.append("No status/category/team dimension was found, so the operational breakdown was skipped.")
    if date_col:
        specs.append(_widget("line", "Record Volume Over Time", "*", "count", time_column=date_col.name, limit=200))
    return _dedupe(specs), warnings


def _general(profile: DatasetProfileData) -> tuple[list[DashboardWidgetSpec], list[str]]:
    warnings: list[str] = []
    specs: list[DashboardWidgetSpec] = []
    measure = _preferred_measure(profile)
    dimension = _find_dimension(profile, ("region", "category", "segment", "status", "product"))
    date_col = _find_date(profile)

    if measure:
        specs.append(_widget("kpi", f"Total {measure.name.replace('_', ' ').title()}", measure.name, "sum"))
    else:
        warnings.append("No numeric measure was found, so a KPI could not be created.")
    if measure and dimension:
        specs.append(
            _widget("bar", f"{measure.name.replace('_', ' ').title()} by {dimension.name.replace('_', ' ').title()}", measure.name, "sum", dimension=dimension.name, limit=10)
        )
    else:
        warnings.append("No usable grouping dimension was found, so the breakdown was skipped.")
    if measure and date_col:
        specs.append(
            _widget("line", f"{measure.name.replace('_', ' ').title()} Over Time", measure.name, "sum", time_column=date_col.name, limit=200)
        )
    if not specs:
        specs.append(_widget("table", "Record Count", "*", "count", limit=50))
    return _dedupe(specs), warnings


TEMPLATES: dict[str, TemplateDefinition] = {
    "sales": TemplateDefinition("sales", "Sales", "Revenue, growth, product, region and margin.", _sales),
    "finance": TemplateDefinition("finance", "Finance", "Revenue, cost, profit and margin.", _finance),
    "marketing": TemplateDefinition("marketing", "Marketing", "Volume, value and channel performance.", _marketing),
    "operations": TemplateDefinition("operations", "Operations", "Volume, operational mix and trends.", _operations),
    "general": TemplateDefinition("general", "General analytics", "A safe starting point for any dataset.", _general),
}


def build_template_specs(template_id: str, profile: DatasetProfileData) -> tuple[list[DashboardWidgetSpec], list[str]]:
    definition = TEMPLATES.get(template_id)
    if definition is None:
        from app.utils.errors import ValidationFailedError

        raise ValidationFailedError(code="DASHBOARD_TEMPLATE_NOT_FOUND", message="That dashboard template does not exist.")
    return definition.build(profile)


def apply_template(
    db: Session,
    dashboard,
    template_id: str,
    *,
    commit: bool = True,
):
    """Apply a template to a dashboard, rebuilding only supported widgets."""
    from app.dashboards.schemas import DashboardWidgetCreate
    from app.dashboards.widget_service import DashboardWidgetService
    from app.models import Dataset, DatasetProfile

    dataset = db.get(Dataset, dashboard.dataset_id)
    if dataset is None:
        from app.utils.errors import NotFoundError

        raise NotFoundError(code="DATASET_NOT_FOUND", message="This dashboard's dataset no longer exists.")
    record = db.query(DatasetProfile).filter_by(dataset_id=dataset.id).one_or_none()
    if record is None:
        from app.utils.errors import ValidationFailedError

        raise ValidationFailedError(code="PROFILE_NOT_FOUND", message="This dataset has no profile yet.")
    profile = DatasetProfileData.model_validate(record.profile_data)
    specs, warnings = build_template_specs(template_id, profile)
    if not specs:
        from app.utils.errors import ValidationFailedError

        raise ValidationFailedError(
            code="DASHBOARD_TEMPLATE_EMPTY",
            message="This template has no widgets supported by this dataset.",
            details={"warnings": warnings[:20]},
        )

    widget_service = DashboardWidgetService(db)
    try:
        y = 0
        x = 0
        row_height = 0
        for spec in specs:
            if spec.widget_type == "kpi":
                width, height = 3, 2
            elif spec.widget_type == "table":
                width, height = 12, 5
            else:
                width, height = 6, 4
            if x + width > 12:
                x = 0
                y += row_height
                row_height = 0
            widget_service.create_widget(
                dashboard,
                DashboardWidgetCreate(
                    widget=spec,
                    position_x=x,
                    position_y=y,
                    width=width,
                    height=height,
                ),
                commit=False,
            )
            x += width
            row_height = max(row_height, height)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return widget_service.dashboard_detail(dashboard), warnings


def template_catalog(profile: DatasetProfileData) -> list[DashboardTemplateSummary]:
    summaries: list[DashboardTemplateSummary] = []
    for definition in TEMPLATES.values():
        specs, warnings = definition.build(profile)
        summaries.append(
            DashboardTemplateSummary(
                id=definition.id,
                name=definition.name,
                description=definition.description,
                widget_count=len(specs),
                supported_widget_count=len(specs),
                warnings=warnings,
            )
        )
    return summaries
