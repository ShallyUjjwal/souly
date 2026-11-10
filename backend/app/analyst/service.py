"""Investigation service (Phase 25): lifecycle management and the report /
dashboard bridges.

Lifecycle rules:
- create → draft (planning is an explicit AI call);
- plan (AI) → awaiting_approval — the user gate (§9); nothing runs before it;
- approve → run (the runner owns the running/completed/failed transitions);
- cancel/pause anytime: completed analyses are NEVER deleted (§36) — running
  steps finish recording, pending steps are marked cancelled/skipped;
- resume: pending steps continue from persisted state (§37).

Report/dashboard creation reference EXISTING verified analyses only — nothing
is recomputed (§22/§23). The AI never publishes; the user edits before saving.
"""

import logging
import uuid

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.analyst.runner import InvestigationRunner
from app.analyst.schemas import InvestigationCreate, InvestigationSummary
from app.analyst.validation import source_is_ready
from app.config import get_settings
from app.models import Analysis, DataModel, Dataset, Investigation
from app.utils.errors import NotFoundError, ValidationFailedError

logger = logging.getLogger(__name__)


class AnalystService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------- CRUD

    def create(self, payload: InvestigationCreate) -> Investigation:
        if (payload.dataset_id is None) == (payload.data_model_id is None):
            raise ValidationFailedError(
                code="INVESTIGATION_SOURCE_INVALID",
                message="Choose exactly one source: a dataset or a data model.",
            )
        ready, message = source_is_ready(self.db, payload.dataset_id, payload.data_model_id)
        if not ready:
            raise ValidationFailedError(code="MODEL_NOT_AVAILABLE", message=message)
        investigation = Investigation(
            dataset_id=payload.dataset_id,
            data_model_id=payload.data_model_id,
            title=payload.title.strip(),
            original_question=payload.goal.strip(),
            status="draft",
            max_steps=get_settings().max_investigation_steps,
            state={"goal": payload.goal.strip()},
        )
        self.db.add(investigation)
        self.db.commit()
        self.db.refresh(investigation)
        logger.info("investigation_created id=%s", investigation.id)
        return investigation

    def get(self, investigation_id: uuid.UUID) -> Investigation:
        investigation = self.db.get(Investigation, investigation_id)
        if investigation is None:
            raise NotFoundError(
                code="INVESTIGATION_NOT_FOUND",
                message="This investigation does not exist.",
            )
        return investigation

    def list(self, workspace_id: uuid.UUID | None = None) -> list[Investigation]:
        query = self.db.query(Investigation)
        if workspace_id is not None:
            query = (
                query.outerjoin(Dataset, Investigation.dataset_id == Dataset.id)
                .outerjoin(DataModel, Investigation.data_model_id == DataModel.id)
                .filter(
                    or_(
                        Dataset.workspace_id == workspace_id,
                        DataModel.workspace_id == workspace_id,
                    )
                )
            )
        return query.order_by(Investigation.created_at.desc()).limit(100).all()

    # -------------------------------------------------------------- lifecycle

    def cancel(self, investigation: Investigation) -> Investigation:
        if investigation.status in ("completed", "cancelled", "failed"):
            raise ValidationFailedError(
                code="INVESTIGATION_INVALID_STATE",
                message=f"This investigation is already {investigation.status}.",
            )
        investigation.status = "cancelled"
        for step in investigation.steps:
            if step.status in ("pending", "running"):
                step.status = "cancelled"
        state = dict(investigation.state or {})
        state["stop_reason"] = "The investigation was cancelled. Completed analyses remain available."
        investigation.state = state
        self.db.commit()
        self.db.refresh(investigation)
        logger.info("investigation_cancelled id=%s", investigation.id)
        return investigation

    def pause(self, investigation: Investigation) -> Investigation:
        if investigation.status != "running":
            raise ValidationFailedError(
                code="INVESTIGATION_INVALID_STATE",
                message="Only a running investigation can be paused.",
            )
        investigation.status = "paused"
        self.db.commit()
        self.db.refresh(investigation)
        return investigation

    def resume(self, investigation: Investigation) -> Investigation:
        if investigation.status != "paused":
            raise ValidationFailedError(
                code="INVESTIGATION_INVALID_STATE",
                message="Only a paused investigation can be resumed.",
            )
        return investigation

    # ----------------------------------------------------------------- bridges

    def create_report(self, investigation: Investigation, title: str | None) -> dict:
        """§22: a report over the investigation's verified analyses. Sections
        mirror the plan (Findings first), blocks reference the EXISTING
        Analysis ids — no computation is duplicated."""
        from app.models import Report, ReportBlock, ReportSection

        steps = [s for s in investigation.steps if s.analysis_id is not None]
        analyses = (
            self.db.query(Analysis).filter(Analysis.id.in_([s.analysis_id for s in steps])).all()
            if steps
            else []
        )
        by_id = {a.id: a for a in analyses}
        completed = [s for s in steps if by_id.get(s.analysis_id) is not None]
        if not completed:
            raise ValidationFailedError(
                code="INSUFFICIENT_DATA",
                message="This investigation has no verified analyses to report on yet.",
            )
        state = investigation.state or {}
        report = Report(
            dataset_id=investigation.dataset_id,
            data_model_id=investigation.data_model_id,
            name=(title or investigation.title or investigation.original_question)[:255],
            description=f"Created from the AI Analyst investigation: {investigation.original_question[:1800]}",
        )
        self.db.add(report)
        self.db.flush()

        # Executive summary from the investigation's verified synthesis.
        summary = state.get("summary")
        if summary:
            self.db.add(
                ReportSection(
                    report_id=report.id,
                    title="Executive Summary",
                    position=0,
                )
            )
            self.db.flush()
            section = (
                self.db.query(ReportSection).filter_by(report_id=report.id, title="Executive Summary").one()
            )
            self.db.add(
                ReportBlock(
                    report_id=report.id,
                    section_id=section.id,
                    block_type="text",
                    title="Executive Summary",
                    content={"body": summary, "variant": "executive_summary"},
                    position=0,
                    width=2,
                )
            )
        start = 1 if summary else 0
        for i, step in enumerate(completed):
            section = ReportSection(
                report_id=report.id,
                title=step.title[:255],
                description=step.objective,
                position=start + i,
            )
            self.db.add(section)
            self.db.flush()
            self.db.add(
                ReportBlock(
                    report_id=report.id,
                    section_id=section.id,
                    block_type="analysis",
                    analysis_id=step.analysis_id,
                    title=step.title[:255],
                    position=0,
                )
            )
        self.db.commit()
        logger.info("investigation_report_created id=%s report=%s", investigation.id, report.id)
        sections = self.db.query(ReportSection).filter_by(report_id=report.id).count()
        blocks = self.db.query(ReportBlock).filter_by(report_id=report.id).count()
        return {"report_id": report.id, "sections": sections, "blocks": blocks}

    def create_dashboard(self, investigation: Investigation, title: str | None) -> dict:
        """§23: a dashboard whose items reference the investigation's verified
        chart-able analyses. Dataset dashboards only (existing constraint)."""
        from app.dashboards.schemas import DashboardCreate, DashboardItemCreate
        from app.dashboards.service import DashboardService

        if investigation.dataset_id is None:
            raise ValidationFailedError(
                code="MODEL_NOT_AVAILABLE",
                message=(
                    "Dashboards are per-dataset; create one from a single-table "
                    "investigation, or build the report instead."
                ),
            )
        steps = [
            s
            for s in investigation.steps
            if s.analysis_id is not None and s.status == "completed"
        ]
        analyses = (
            self.db.query(Analysis).filter(Analysis.id.in_([s.analysis_id for s in steps])).all()
            if steps
            else []
        )
        by_id = {a.id: a for a in analyses}
        usable = [s for s in steps if by_id.get(s.analysis_id) is not None]
        if not usable:
            raise ValidationFailedError(
                code="INSUFFICIENT_DATA",
                message="This investigation has no completed analyses to visualize yet.",
            )
        service = DashboardService(self.db)
        dashboard = service.create_dashboard(
            DashboardCreate(
                dataset_id=investigation.dataset_id,
                name=(title or investigation.title or investigation.original_question)[:255],
                description=f"Created from the AI Analyst investigation: {investigation.original_question[:1800]}",
            )
        )
        for i, step in enumerate(usable[:12]):
            service.add_item(
                dashboard.id,
                DashboardItemCreate(
                    analysis_id=step.analysis_id,
                    item_type="chart",
                    title=step.title[:255],
                    position_x=(i % 3) * 4,
                    position_y=(i // 3) * 3,
                ),
            )
        logger.info("investigation_dashboard_created id=%s dashboard=%s", investigation.id, dashboard.id)
        return {"dashboard_id": dashboard.id, "items": len(usable[:12])}

    # ------------------------------------------------------------------ helper

    @staticmethod
    def to_summary(investigation: Investigation) -> InvestigationSummary:
        steps = investigation.steps
        findings = (investigation.state or {}).get("findings", [])
        if investigation.dataset_id is not None and investigation.dataset is not None:
            label = investigation.dataset.name
        elif investigation.data_model_id is not None and investigation.data_model is not None:
            label = investigation.data_model.name
        else:
            label = "Unknown source"
        return InvestigationSummary(
            id=investigation.id,
            title=investigation.title,
            goal=investigation.original_question,
            status=investigation.status,
            source_label=label,
            dataset_id=investigation.dataset_id,
            data_model_id=investigation.data_model_id,
            step_count=len(steps),
            completed_steps=sum(1 for s in steps if s.status == "completed"),
            finding_count=len(findings),
            created_at=investigation.created_at,
            updated_at=investigation.created_at,
        )
