"""Report distribution API contracts (Phase 22). Field names are snake_case
and mirror the wire format exactly.

The SharedReportPayload is deliberately NARROWER than the owner-facing
ReportDetail: it carries presentation data only — no SQL, no dataset or table
identifiers, no internal analysis ids (spec §17). Everything in it derives
from the referenced verified analyses at read time; nothing is recomputed.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

# --------------------------------------------------------------- exports ----


class ReportExportCreate(BaseModel):
    format: Literal["pdf", "pptx"]


class ReportExportRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    report_id: uuid.UUID
    format: str
    status: str
    error_message: str | None = None
    snapshot: dict[str, Any] | None = None
    has_file: bool = False
    created_at: datetime
    completed_at: datetime | None = None


class ReportExportListResponse(BaseModel):
    exports: list[ReportExportRead]


# ---------------------------------------------------------------- sharing ----


class ReportShareCreate(BaseModel):
    """Phase 22 supports exactly one access mode: anyone-with-the-link.
    Absence of a share row IS the 'Private' state (spec §15)."""

    access: Literal["link"] = "link"


class ReportShareRead(BaseModel):
    """The owner's view of sharing. `url` is present only while a share is
    active; the token inside it is sensitive and never logged."""

    status: Literal["none", "active", "revoked"]
    url: str | None = None
    created_at: datetime | None = None
    revoked_at: datetime | None = None


# --------------------------------------------------------------- refresh ----


class ReportRefreshItem(BaseModel):
    analysis_id: uuid.UUID
    question: str
    status: Literal["updated", "failed", "skipped"]
    error: str | None = None


class ReportRefreshResponse(BaseModel):
    results: list[ReportRefreshItem]
    updated_count: int
    failed_count: int
    skipped_count: int


# -------------------------------------------------------------- schedules ----


class ReportScheduleCreate(BaseModel):
    frequency: Literal["daily", "weekly", "monthly"]
    time_of_day: str = Field(min_length=4, max_length=5, pattern=r"^\d{2}:\d{2}$")
    timezone: str = "UTC"
    recipient_email: str = Field(min_length=5, max_length=255)
    day_of_week: int | None = Field(default=None, ge=0, le=6)  # 0=Monday..6=Sunday
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    refresh_before_send: bool = True
    attach_pdf: bool = True


class ReportScheduleUpdate(BaseModel):
    """PATCH semantics: absent fields stay unchanged. Any field change resets
    next_run_at so the new cadence takes effect immediately."""

    frequency: Literal["daily", "weekly", "monthly"] | None = None
    time_of_day: str | None = Field(default=None, min_length=4, max_length=5, pattern=r"^\d{2}:\d{2}$")
    timezone: str | None = None
    recipient_email: str | None = Field(default=None, min_length=5, max_length=255)
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    refresh_before_send: bool | None = None
    attach_pdf: bool | None = None
    enabled: bool | None = None


class ReportScheduleRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    report_id: uuid.UUID
    enabled: bool
    frequency: str
    day_of_week: int | None
    day_of_month: int | None
    time_of_day: str
    timezone: str
    recipient_email: str
    refresh_before_send: bool
    attach_pdf: bool
    last_run_at: datetime | None
    next_run_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ReportScheduleListResponse(BaseModel):
    schedules: list[ReportScheduleRead]


# ------------------------------------------------------------- deliveries ----


class ReportDeliveryRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    report_id: uuid.UUID
    schedule_id: uuid.UUID | None
    delivery_type: str
    status: str
    recipient: str | None
    error_message: str | None
    export_id: uuid.UUID | None
    created_at: datetime
    completed_at: datetime | None


class ReportDeliveryListResponse(BaseModel):
    deliveries: list[ReportDeliveryRead]


# ----------------------------------------------------------- public share ----


class SharedAnalysis(BaseModel):
    """The ONLY analysis surface a public share exposes: the verified result,
    its visualization recommendation, and insights. No SQL, no ids, no source
    table names (spec §17/§21)."""

    question: str
    analysis_type: str | None = None
    result: dict[str, Any] | None = None
    visualization: dict[str, Any] | None = None
    insights: dict[str, Any] | None = None
    summary: str | None = None


class SharedBlock(BaseModel):
    block_type: str
    title: str | None = None
    description: str | None = None
    content: dict[str, Any] | None = None
    # KPI blocks: the result column the report author picked to show.
    kpi_metric: str | None = None
    width: int
    position: int
    # Positional reference into `sections` (null = report start) so the public
    # page can group blocks WITHOUT exposing any internal ids (spec §17).
    section_index: int | None = None
    analysis: SharedAnalysis | None = None
    analysis_available: bool = True


class SharedSection(BaseModel):
    title: str
    description: str | None = None
    position: int


class SharedReportPayload(BaseModel):
    """Presentation-first public report (spec §34/§35): content and branding,
    no editing surface, no internal identifiers."""

    name: str
    description: str | None = None
    source_label: str
    status: str
    sections: list[SharedSection]
    blocks: list[SharedBlock]
    shared_at: str
    branding: str = "Powered by Souly AI"
