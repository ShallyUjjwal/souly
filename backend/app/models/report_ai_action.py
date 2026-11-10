"""AI report actions (Phase 24): the audit/provenance foundation for the AI
Report Assistant.

A ReportAIAction is ONE structured AI proposal about a report (executive
summary, rewrite, restructure, conclusion, assistant answer, check). Actions
are UNTRUSTED: creating one never touches the report. Only an explicit user
Apply -- which re-validates every change against the CURRENT report state
through the existing Phase 21 report services -- mutates the report, and the
action row records who approved what and when (spec §21). Dismissed actions
are kept for auditability but can never be applied afterwards.

`proposed_changes` stores the raw validated AI output; `result` stores the
backend-NORMALIZED payload (verified ids, per-change claim status) that the
UI previews and applies. AI prompts/providers are never recorded here, and
this table is never exposed on shared reports (spec §30).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

AI_ACTION_STATUSES = ("suggested", "applied", "dismissed")
AI_ACTION_TYPES = (
    "assistant",
    "executive_summary",
    "restructure",
    "rewrite",
    "conclusion",
    "check",
    "missing_analysis",
)


class ReportAIAction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One AI proposal for a report, pending user approval."""

    __tablename__ = "report_ai_actions"
    __table_args__ = (
        Index("ix_report_ai_actions_report_id", "report_id"),
        CheckConstraint(f"action_type IN {AI_ACTION_TYPES}", name="ck_report_ai_actions_type"),
        CheckConstraint(f"status IN {AI_ACTION_STATUSES}", name="ck_report_ai_actions_status"),
    )

    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(30), nullable=False)
    # SHA-256 of (report id, report updated_at, request) -- auditability
    # foundation (spec §21): lets a future version-history phase detect that
    # an action was proposed against a different report state.
    input_context_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Raw structured AI output (schema-validated) -- kept for audit only.
    proposed_changes: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Backend-normalized payload: verified target ids, per-change claim
    # status, preview (before/after) data. This is what the UI shows.
    result: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="suggested")
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)

    report: Mapped["Report"] = relationship("Report", back_populates="ai_actions")  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"ReportAIAction(id={self.id!r}, report_id={self.report_id!r}, "
            f"action_type={self.action_type!r}, status={self.status!r})"
        )
