"""Dashboard API contracts.

Field names mirror the database/API exactly; there is no adapter layer. Grid
values are logical units (columns/rows), not pixels.

Dashboard widgets are *specifications*, not SQL. The backend validates every
specification against the dataset profile, builds safe SQL with the existing
safe execution architecture, and stores the resulting Analysis reference on the
existing DashboardItem. The AI never supplies executable frontend code.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.conversations.schemas import AnalysisBrief

DashboardItemType = Literal["kpi", "chart", "table", "insight"]
DashboardWidgetType = Literal["kpi", "line", "bar", "pie", "donut", "area", "table"]
DashboardAggregation = Literal["sum", "avg", "count", "count_distinct", "min", "max"]
DashboardTimeGranularity = Literal["day", "week", "month", "quarter", "year"]
DashboardFilterOperator = Literal[
    "eq", "neq", "gt", "gte", "lt", "lte", "in", "between", "is_null", "not_null"
]


class DashboardFilter(BaseModel):
    """A structured dataset-column filter.

    It is never interpolated as raw SQL: the widget query builder validates the
    column and renders safe literals before the existing SQL validator sees the
    query.
    """

    column: str = Field(min_length=1, max_length=255)
    operator: DashboardFilterOperator = "eq"
    value: Any = None


class DashboardWidgetChartConfiguration(BaseModel):
    """Presentation-only chart options. No executable content, CSS or JS."""

    sort: Literal["asc", "desc"] = "desc"
    # None = the query builder's per-type default (200 time buckets for
    # line/area, 10 slices for pie/donut, 20 otherwise). A fixed default of 20
    # here silently truncated every line chart to its first 20 periods.
    limit: int | None = Field(default=None, ge=1, le=200)
    show_legend: bool = True
    stacked: bool = False
    orientation: Literal["vertical", "horizontal"] = "vertical"


class DashboardWidgetSpec(BaseModel):
    """The typed specification an AI or a manual builder may produce.

    The backend validates every field against the dataset profile before a
    widget is persisted. This object is stored in DashboardItem.configuration
    and is never treated as executable frontend code.
    """

    widget_id: str | None = None
    widget_type: DashboardWidgetType
    title: str | None = Field(default=None, max_length=255)
    dataset_id: uuid.UUID | None = None
    metric: str = Field(min_length=1, max_length=255)
    aggregation: DashboardAggregation = "sum"
    dimension: str | None = Field(default=None, max_length=255)
    time_column: str | None = Field(default=None, max_length=255)
    time_granularity: DashboardTimeGranularity = "month"
    filters: list[DashboardFilter] = []
    chart_configuration: DashboardWidgetChartConfiguration = DashboardWidgetChartConfiguration()
    query_reference: str | None = None
    validation_status: Literal["validated", "unsupported"] = "validated"


class DashboardCreate(BaseModel):
    dataset_id: uuid.UUID
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    filters: list[DashboardFilter] = []


class DashboardUpdate(BaseModel):
    """PATCH semantics: every field optional; absent fields stay unchanged."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    filters: list[DashboardFilter] | None = None


class DashboardSummary(BaseModel):
    """List view: metadata only -- no items (avoids N+1 on the library page)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    name: str
    description: str | None = None
    item_count: int = 0
    created_at: datetime
    updated_at: datetime


class DashboardListResponse(BaseModel):
    dashboards: list[DashboardSummary]


class DashboardItemCreate(BaseModel):
    analysis_id: uuid.UUID
    item_type: DashboardItemType
    title: str | None = Field(default=None, max_length=255)
    position_x: int = Field(default=0, ge=0)
    position_y: int = Field(default=0, ge=0)
    width: int = Field(default=4, ge=2, le=12)
    height: int = Field(default=3, ge=1, le=12)
    # Presentation-level hints only. Never SQL, credentials, HTML or code.
    configuration: dict[str, Any] | None = None


class DashboardItemUpdate(BaseModel):
    """PATCH semantics for layout/labels. item_type and analysis_id are
    deliberately immutable through this legacy endpoint; a widget spec edit uses
    DashboardWidgetUpdate and rebuilds the analysis."""

    title: str | None = Field(default=None, max_length=255)
    position_x: int | None = Field(default=None, ge=0)
    position_y: int | None = Field(default=None, ge=0)
    width: int | None = Field(default=None, ge=2, le=12)
    height: int | None = Field(default=None, ge=1, le=12)
    configuration: dict[str, Any] | None = None


class DashboardItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dashboard_id: uuid.UUID
    analysis_id: uuid.UUID
    item_type: DashboardItemType
    title: str | None = None
    position_x: int
    position_y: int
    width: int
    height: int
    configuration: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class DashboardWidgetCreate(BaseModel):
    """Create a widget directly from a validated specification.

    The backend builds safe SQL, validates it, executes it, and persists the
    Analysis that backs the item; the browser never supplies SQL.
    """

    widget: DashboardWidgetSpec
    position_x: int = Field(default=0, ge=0)
    position_y: int = Field(default=0, ge=0)
    width: int = Field(default=4, ge=2, le=12)
    height: int = Field(default=3, ge=1, le=12)


class DashboardWidgetUpdate(BaseModel):
    """PATCH a widget.

    If `widget` is supplied, the analysis is rebuilt from the validated
    specification. Layout/title-only edits do not re-run SQL.
    """

    widget: DashboardWidgetSpec | None = None
    title: str | None = Field(default=None, max_length=255)
    position_x: int | None = Field(default=None, ge=0)
    position_y: int | None = Field(default=None, ge=0)
    width: int | None = Field(default=None, ge=2, le=12)
    height: int | None = Field(default=None, ge=1, le=12)
    configuration: dict[str, Any] | None = None


class AIDashboardWidgetDraft(BaseModel):
    """The narrow shape the AI may propose.

    It contains no dataset id, SQL, HTML or executable code; the backend maps
    it to DashboardWidgetSpec and validates it against the real profile.
    """

    widget_type: DashboardWidgetType
    title: str | None = Field(default=None, max_length=255)
    metric: str = Field(min_length=1, max_length=255)
    aggregation: DashboardAggregation = "sum"
    dimension: str | None = Field(default=None, max_length=255)
    time_column: str | None = Field(default=None, max_length=255)
    time_granularity: DashboardTimeGranularity = "month"
    filters: list[DashboardFilter] = []
    chart_configuration: DashboardWidgetChartConfiguration = DashboardWidgetChartConfiguration()


class AIDashboardDraft(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    widgets: list[AIDashboardWidgetDraft] = []
    filters: list[DashboardFilter] = []
    unsupported_requests: list[str] = []


class DashboardEditOperation(BaseModel):
    op: Literal[
        "add_widget",
        "update_widget",
        "remove_widget",
        "move_widget",
        "set_filters",
        "set_metadata",
    ]
    widget: AIDashboardWidgetDraft | None = None
    widget_id: str | None = None
    filters: list[DashboardFilter] | None = None
    name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    position_x: int | None = Field(default=None, ge=0)
    position_y: int | None = Field(default=None, ge=0)
    width: int | None = Field(default=None, ge=2, le=12)
    height: int | None = Field(default=None, ge=1, le=12)


class AIDashboardEditDraft(BaseModel):
    assistant_message: str = Field(default="", max_length=2000)
    operations: list[DashboardEditOperation] = []
    warnings: list[str] = []


class DashboardAIRequest(BaseModel):
    dataset_id: uuid.UUID
    prompt: str = Field(min_length=1, max_length=2000)
    name: str | None = Field(default=None, max_length=255)


class DashboardEditRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)


class DashboardTemplateApply(BaseModel):
    dataset_id: uuid.UUID
    template_id: str = Field(min_length=1, max_length=50)
    name: str | None = Field(default=None, max_length=255)


class DashboardEditProposal(BaseModel):
    assistant_message: str
    operations: list[DashboardEditOperation] = []
    warnings: list[str] = []


class DashboardTemplateSummary(BaseModel):
    id: str
    name: str
    description: str
    widget_count: int
    supported_widget_count: int
    warnings: list[str] = []


class DashboardWidgetPreviewRequest(BaseModel):
    """A transient Explore query: validated and executed, never persisted."""

    dataset_id: uuid.UUID
    widget: DashboardWidgetSpec
    filters: list[DashboardFilter] = []


class DashboardWidgetPreview(BaseModel):
    analysis: AnalysisBrief


class DashboardItemDetail(DashboardItemResponse):
    """A board card with its embedded analysis brief (result, visualization,
    insights) -- everything the UI needs to render WITHOUT a second request
    and WITHOUT re-executing anything."""

    analysis: AnalysisBrief


class DashboardDetail(BaseModel):
    """Enough information to render the board in ONE request."""

    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str
    name: str
    description: str | None = None
    items: list[DashboardItemDetail] = []
    filters: list[DashboardFilter] = []
    warnings: list[str] = []
    created_at: datetime
    updated_at: datetime
