"""Report distribution models (Phase 22): exports, share links, schedules,
deliveries. Built ON TOP of the Phase 21 report — nothing here recomputes
analysis results; exports render the CURRENT verified report state, and
schedules orchestrate refresh + export + delivery through the same services
the manual endpoints use.

Security posture:
- Share links are cryptographically random capability tokens (secrets.token_urlsafe,
  256 bits). The `token_hash` column (SHA-256) is the lookup key; the raw token
  is stored so the owner can copy the link again, but it is sensitive data:
  never logged, never included in any payload except the create response and
  the owner's GET /share response.
- Exports store ONLY metadata + a file path; binaries live in the file storage
  abstraction (local `storage/exports/` in development), never in PostgreSQL.
- Deliveries record outcome metadata (who, when, status, error code) — never
  email bodies or report contents.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.report import Report

EXPORT_FORMATS = ("pdf", "pptx")
EXPORT_STATUSES = ("queued", "processing", "completed", "failed")
SHARE_STATUSES = ("active", "revoked")
SCHEDULE_FREQUENCIES = ("daily", "weekly", "monthly")
DELIVERY_TYPES = ("email", "share_link", "export")
DELIVERY_STATUSES = ("queued", "processing", "completed", "failed")


class ReportShare(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A share capability for one report. Private by default: a share row only
    exists once the owner explicitly creates a link, and revoking flips the
    status — the token itself never changes, so a re-created link is a NEW
    token (old links die with the old row's revocation)."""

    __tablename__ = "report_shares"
    __table_args__ = (
        CheckConstraint(f"status IN {SHARE_STATUSES}", name="ck_report_shares_status"),
        # One share history per report; at most one row can be 'active' is
        # enforced in the service (creating a link revokes the previous one).
        UniqueConstraint("token_hash", name="uq_report_shares_token_hash"),
    )

    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # SHA-256 hex of the raw token: the lookup key (constant-disclosure by hash).
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # The raw capability token: sensitive, never logged.
    token: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    report: Mapped["Report"] = relationship("Report", back_populates="shares")

    def __repr__(self) -> str:  # pragma: no cover
        return f"ReportShare(id={self.id!r}, report_id={self.report_id!r}, status={self.status!r})"


class ReportExport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One export run of one report (spec §13). Statuses mirror an eventual
    async pipeline; the current implementation renders synchronously, so rows
    are created directly as 'completed' (or 'failed' with a safe message). The
    `snapshot` column records the lightweight report state the export
    represents (spec §12): report updated_at, referenced analysis ids, section
    and block counts, source label, generated timestamp."""

    __tablename__ = "report_exports"
    __table_args__ = (
        CheckConstraint(f"format IN {EXPORT_FORMATS}", name="ck_report_exports_format"),
        CheckConstraint(f"status IN {EXPORT_STATUSES}", name="ck_report_exports_status"),
    )

    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    # Storage-abstraction-relative path (e.g. "exports/<export_id>.pdf"); the
    # absolute location is resolved by the FileStorage implementation.
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    report: Mapped["Report"] = relationship("Report", back_populates="exports")

    def __repr__(self) -> str:  # pragma: no cover
        return f"ReportExport(id={self.id!r}, report_id={self.report_id!r}, format={self.format!r})"


class ReportSchedule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A delivery schedule for one report (spec §27/§28). Execution is
    orchestrated by the in-process scheduler service using the report owner's
    normal authorization context — never an unrestricted database path."""

    __tablename__ = "report_schedules"
    __table_args__ = (
        CheckConstraint(f"frequency IN {SCHEDULE_FREQUENCIES}", name="ck_report_schedules_frequency"),
        CheckConstraint("day_of_week IS NULL OR (day_of_week >= 0 AND day_of_week <= 6)", name="ck_report_schedules_day_of_week"),
        CheckConstraint("day_of_month IS NULL OR (day_of_month >= 1 AND day_of_month <= 28)", name="ck_report_schedules_day_of_month"),
        CheckConstraint("char_length(recipient_email) > 3", name="ck_report_schedules_recipient_not_blank"),
        Index("ix_report_schedules_next_run", "next_run_at"),
    )

    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    frequency: Mapped[str] = mapped_column(String(20), nullable=False)
    # 0=Monday..6=Sunday, required for weekly; 1..28 for monthly (day-of-month
    # capped at 28 so every month has the day).
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    day_of_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # "HH:MM" 24h local time in `timezone`.
    time_of_day: Mapped[str] = mapped_column(String(5), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    refresh_before_send: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    attach_pdf: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    report: Mapped["Report"] = relationship("Report", back_populates="schedules")

    def __repr__(self) -> str:  # pragma: no cover
        return f"ReportSchedule(id={self.id!r}, report_id={self.report_id!r}, frequency={self.frequency!r})"


class ReportDelivery(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One delivery attempt (spec §32) — the outcome record for scheduled runs
    and manual exports alike. Never stores email bodies or report contents."""

    __tablename__ = "report_deliveries"
    __table_args__ = (
        CheckConstraint(f"delivery_type IN {DELIVERY_TYPES}", name="ck_report_deliveries_type"),
        CheckConstraint(f"status IN {DELIVERY_STATUSES}", name="ck_report_deliveries_status"),
    )

    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("report_schedules.id", ondelete="SET NULL"), nullable=True
    )
    delivery_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    recipient: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    export_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("report_exports.id", ondelete="SET NULL"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    report: Mapped["Report"] = relationship("Report", back_populates="deliveries")

    def __repr__(self) -> str:  # pragma: no cover
        return f"ReportDelivery(id={self.id!r}, report_id={self.report_id!r}, type={self.delivery_type!r})"
