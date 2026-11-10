"""Dashboard API contracts (Phase 19). Field names are snake_case and mirror
the database/API exactly; there is no adapter layer. Grid values are logical
units (columns/rows), not pixels."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.conversations.schemas import AnalysisBrief

DashboardItemType = Literal["kpi", "chart", "table", "insight"]


class DashboardCreate(BaseModel):
    dataset_id: uuid.UUID
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)


class DashboardUpdate(BaseModel):
    """PATCH semantics: every field optional; absent fields stay unchanged."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)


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
    # Presentation-level hints only (e.g. show_title/show_legend). Never SQL,
    # credentials, HTML, or executable content -- the Analysis stays authoritative.
    configuration: dict[str, Any] | None = None


class DashboardItemUpdate(BaseModel):
    """PATCH semantics for layout/labels. item_type and analysis_id are
    deliberately immutable -- move/resize/retitle a card; don't retarget it."""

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


class DashboardItemDetail(DashboardItemResponse):
    """A board card with its embedded analysis brief (result, visualization,
    insights) -- everything the UI needs to render WITHOUT a second request
    and WITHOUT re-executing anything."""

    analysis: AnalysisBrief


class DashboardDetail(BaseModel):
    """Enough information to render the board in ONE request: metadata, items
    (each with its analysis brief), and the dataset label."""

    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str
    name: str
    description: str | None = None
    items: list[DashboardItemDetail] = []
    created_at: datetime
    updated_at: datetime
