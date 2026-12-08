"""Report distribution services (Phase 22).

Four focused services over the Phase 21 report, all sharing one principle:
the Report is a presentation layer. Exports render the CURRENT verified
report state (no SQL execution, no recomputation); refresh is the ONLY path
that re-runs analyses, and it goes through the existing verified pipeline
(plan → SQL → AST validation → safe execution) with the report owner's normal
authorization context; sharing exposes only presentation data through a
cryptographically random capability token.
"""

import hashlib
import logging
import re
import secrets
import unicodedata
import uuid
from datetime import datetime, time as dt_time, timedelta, timezone
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Analysis, Report, ReportBlock
from app.models.report_distribution import (
    ReportDelivery,
    ReportExport,
    ReportSchedule,
    ReportShare,
)
from app.notifications.email import (
    EmailAttachment,
    EmailDeliveryError,
    EmailProvider,
    build_report_email,
)
from app.reports.distribution_schemas import (
    ReportDeliveryRead,
    ReportExportRead,
    ReportRefreshItem,
    ReportRefreshResponse,
    ReportScheduleRead,
    SharedAnalysis,
    SharedBlock,
    SharedReportPayload,
    SharedSection,
)
from app.reports.rendering.pdf_renderer import ReportPdfRenderer
from app.reports.rendering.pptx_renderer import ReportPptxRenderer
from app.reports.service import ReportService
from app.storage.files import FileStorage, get_file_storage
from app.utils.errors import NotFoundError, SoulyError, ValidationFailedError

logger = logging.getLogger(__name__)


def _sha256(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


_FILENAME_UNSAFE = re.compile(r"[^\w.-]+")
_ASCII_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")
_FILENAME_MAX = 80


def _filename_stem(text: str, unsafe: re.Pattern[str]) -> str:
    stem = re.sub(r"-{2,}", "-", unsafe.sub("-", text)).strip("-._")
    return stem[:_FILENAME_MAX].strip("-._")


def export_filename(report_name: str | None, created_at: datetime, export_format: str) -> tuple[str, str]:
    """Download names for an export: "<report name>-<YYYY-MM-DD>.<format>".
    Returns (ASCII fallback, Unicode name). Anything that is not a letter,
    digit, "_", "." or "-" becomes "-", so quotes, slashes and line breaks
    can never reach the Content-Disposition header."""
    unicode_stem = _filename_stem(report_name or "", _FILENAME_UNSAFE)
    ascii_text = unicodedata.normalize("NFKD", unicode_stem).encode("ascii", "ignore").decode("ascii")
    ascii_stem = _filename_stem(ascii_text, _ASCII_UNSAFE) or "report"
    day = created_at.strftime("%Y-%m-%d")
    return f"{ascii_stem}-{day}.{export_format}", f"{unicode_stem or 'report'}-{day}.{export_format}"


def content_disposition(filename: tuple[str, str]) -> str:
    """RFC 6266 attachment header with an RFC 5987 UTF-8 name."""
    ascii_name, unicode_name = filename
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(unicode_name, safe='')}"


def _build_snapshot(db: Session, report: Report, detail: dict[str, Any]) -> dict[str, Any]:
    """The lightweight export snapshot (spec §12): which report state this
    export represents — never full contents, never raw data."""
    return {
        "report_id": str(report.id),
        "report_updated_at": report.updated_at.isoformat() if report.updated_at else None,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_label": detail.get("source_label"),
        "section_count": len(detail.get("sections", [])),
        "block_count": len(detail.get("blocks", [])),
        "analysis_ids": sorted({b["analysis_id"] for b in detail.get("blocks", []) if b.get("analysis_id")}),
    }


class ReportSharingService:
    """Share-link lifecycle. Private by default: NO share row means private."""

    def __init__(self, db: Session):
        self.db = db

    def _get_report(self, report_id: uuid.UUID) -> Report:
        report = self.db.get(Report, report_id)
        if report is None:
            raise NotFoundError(code="REPORT_NOT_FOUND", message="The requested report does not exist.")
        return report

    def create_share(self, report_id: uuid.UUID) -> tuple[ReportShare, str]:
        """Creates a new active share link, revoking any previous one (a
        re-created link is a NEW capability token; old links die immediately)."""
        report = self._get_report(report_id)
        previous = (
            self.db.query(ReportShare)
            .filter_by(report_id=report.id, status="active")
            .all()
        )
        token = secrets.token_urlsafe(32)  # 256 bits of entropy
        share = ReportShare(
            report_id=report.id,
            token=token,
            token_hash=_sha256(token),
            status="active",
        )
        for old in previous:
            old.status = "revoked"
            old.revoked_at = datetime.now(timezone.utc)
        self.db.add(share)
        self.db.commit()
        self.db.refresh(share)
        logger.info("report_share_created report_id=%s", report.id)
        return share, token

    def get_share(self, report_id: uuid.UUID) -> ReportShare | None:
        return (
            self.db.query(ReportShare)
            .filter_by(report_id=report_id)
            .order_by(ReportShare.created_at.desc())
            .first()
        )

    def revoke_share(self, report_id: uuid.UUID) -> bool:
        share = self.get_share(report_id)
        if share is None or share.status != "active":
            return False
        share.status = "revoked"
        share.revoked_at = datetime.now(timezone.utc)
        self.db.commit()
        logger.info("report_share_revoked report_id=%s", report_id)
        return True

    def share_url(self, token: str) -> str:
        return f"{get_settings().public_base_url.rstrip('/')}/reports/shared/{token}"

    def resolve_public(self, token: str) -> SharedReportPayload:
        """Public share-token access (spec §20): validates the token by hash
        lookup (constant-disclosure; tokens are random so lookup leaks nothing),
        checks status, and returns ONLY the sanitized presentation payload."""
        share = (
            self.db.query(ReportShare).filter_by(token_hash=_sha256(token)).one_or_none()
        )
        if share is None or share.status != "active":
            raise NotFoundError(
                code="SHARE_LINK_NOT_FOUND",
                message="This report link is no longer available.",
            )
        report = self.db.get(Report, share.report_id)
        if report is None:
            raise NotFoundError(
                code="SHARE_LINK_NOT_FOUND",
                message="This report link is no longer available.",
            )
        detail = ReportService(self.db).get_report_detail(report.id).model_dump(mode="json")
        return self._to_shared_payload(report, detail)

    @staticmethod
    def _to_shared_payload(report: Report, detail: dict[str, Any]) -> SharedReportPayload:
        sections = detail.get("sections", [])
        section_index_by_id = {s.get("id"): i for i, s in enumerate(sections)}
        shared_sections = [
            SharedSection(
                title=s.get("title", ""),
                description=s.get("description"),
                position=s.get("position", 0),
            )
            for s in sections
        ]
        shared_blocks = [
            SharedBlock(
                block_type=b.get("block_type", "text"),
                title=b.get("title"),
                description=b.get("description"),
                content=_public_content(b.get("block_type"), b.get("content")),
                kpi_metric=_public_kpi_metric(b.get("block_type"), b.get("configuration")),
                width=b.get("width", 1),
                position=b.get("position", 0),
                section_index=section_index_by_id.get(b.get("section_id")),
                analysis_available=bool(b.get("analysis_available")),
                analysis=(
                    SharedAnalysis(
                        question=(b.get("analysis") or {}).get("question", ""),
                        analysis_type=(b.get("analysis") or {}).get("analysis_type"),
                        result=(b.get("analysis") or {}).get("result"),
                        visualization=(b.get("analysis") or {}).get("visualization"),
                        insights=(b.get("analysis") or {}).get("insights"),
                        summary=(b.get("analysis") or {}).get("summary"),
                    )
                    if b.get("analysis_available") and b.get("analysis")
                    else None
                ),
            )
            for b in detail.get("blocks", [])
        ]
        return SharedReportPayload(
            name=report.name,
            description=report.description,
            source_label=detail.get("source_label", "Unknown"),
            status=report.status,
            sections=shared_sections,
            blocks=shared_blocks,
            shared_at=datetime.now(timezone.utc).isoformat(),
        )


# Presentation keys a shared (public) block may carry. Provenance keys such
# as ai_action_id / source_analysis_ids are internal ids and never leave.
_PUBLIC_CONTENT_KEYS = {"text": ("body", "variant"), "title": ("text",)}


def _public_content(block_type: str | None, content: Any) -> dict[str, Any] | None:
    if not isinstance(content, dict):
        return None
    keys = _PUBLIC_CONTENT_KEYS.get(block_type or "")
    if keys is None:
        return None
    return {k: content[k] for k in keys if k in content}


def _public_kpi_metric(block_type: str | None, configuration: Any) -> str | None:
    if block_type != "kpi" or not isinstance(configuration, dict):
        return None
    metric = configuration.get("metric")
    return metric if isinstance(metric, str) else None


class ReportExportService:
    """Renders the current report state to PDF/PPTX, stores the file via the
    FileStorage abstraction, and records the export (spec §47/§13)."""

    def __init__(self, db: Session, storage: FileStorage | None = None):
        self.db = db
        self._storage = storage or get_file_storage()

    def _get_report(self, report_id: uuid.UUID) -> Report:
        report = self.db.get(Report, report_id)
        if report is None:
            raise NotFoundError(code="REPORT_NOT_FOUND", message="The requested report does not exist.")
        return report

    def _rendered_payload(self, report: Report) -> dict[str, Any]:
        """The one-request report payload the UI renders — the exact same
        state an export represents (spec §11). Raises REPORT_EXPORT_FAILED
        with a safe message if rendering fails."""
        try:
            return ReportService(self.db).get_report_detail(report.id).model_dump(mode="json")
        except SoulyError:
            raise
        except Exception as exc:
            raise SoulyError(
                code="REPORT_EXPORT_FAILED",
                message="The report could not be prepared for export.",
                status_code=500,
            ) from exc

    def export(self, report_id: uuid.UUID, export_format: str) -> ReportExport:
        """Synchronous export (spec §38: acceptable while rendering is fast).
        Creates the history row first as 'processing', renders, stores, and
        marks completed — or failed with a safe message. Exports NEVER execute
        SQL or regenerate AI content (spec §48/§49)."""
        report = self._get_report(report_id)
        record = ReportExport(report_id=report.id, format=export_format, status="processing")
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)

        logger.info("report_export_started export_id=%s report_id=%s format=%s", record.id, report.id, export_format)
        try:
            payload = self._rendered_payload(report)
            snapshot = _build_snapshot(self.db, report, payload)
            if export_format == "pdf":
                data = ReportPdfRenderer().render(payload)
            elif export_format == "pptx":
                data = ReportPptxRenderer().render(payload)
            else:
                raise ValidationFailedError(
                    code="INVALID_BLOCK", message="Unsupported export format."
                )
            relative = f"exports/{record.id}.{export_format}"
            self._storage.save(relative, data)
            record.file_path = relative
            record.status = "completed"
            record.snapshot = snapshot
            record.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            self.db.refresh(record)
            logger.info(
                "report_export_completed export_id=%s format=%s bytes=%d",
                record.id, export_format, len(data),
            )
        except SoulyError as exc:
            record.status = "failed"
            record.error_message = exc.message
            self.db.commit()
            self.db.refresh(record)
            logger.warning("report_export_failed export_id=%s code=%s", record.id, exc.code)
            raise
        except Exception as exc:
            record.status = "failed"
            record.error_message = "The export could not be generated."
            self.db.commit()
            self.db.refresh(record)
            logger.exception("report_export_failed export_id=%s", record.id)
            if isinstance(exc, (ModuleNotFoundError, ImportError)):
                raise SoulyError(
                    code="PDF_RENDER_FAILED" if export_format == "pdf" else "PPTX_RENDER_FAILED",
                    message="Export dependencies are not installed on this server.",
                    status_code=500,
                ) from exc
            raise SoulyError(
                code="PDF_RENDER_FAILED" if export_format == "pdf" else "PPTX_RENDER_FAILED",
                message="The export could not be generated.",
                status_code=500,
            ) from exc
        return record

    def list_exports(self, report_id: uuid.UUID) -> list[ReportExport]:
        self._get_report(report_id)
        return (
            self.db.query(ReportExport)
            .filter_by(report_id=report_id)
            .order_by(ReportExport.created_at.desc())
            .limit(100)
            .all()
        )

    def get_export_file(self, report_id: uuid.UUID, export_id: uuid.UUID) -> tuple[ReportExport, tuple[str, str], bytes]:
        """Returns (export, filename, bytes) for download. The export must
        belong to the report and have a stored file."""
        record = self.db.get(ReportExport, export_id)
        if record is None or record.report_id != report_id:
            raise NotFoundError(code="REPORT_NOT_FOUND", message="Export not found.")
        if record.status != "completed" or not record.file_path:
            raise SoulyError(
                code="REPORT_EXPORT_FAILED",
                message="This export did not complete successfully.",
                status_code=409,
            )
        try:
            data = self._storage.read(record.file_path)
        except FileNotFoundError as exc:
            raise SoulyError(
                code="REPORT_EXPORT_FAILED",
                message="The exported file is no longer available (it may have been cleaned up). Generate a new export.",
                status_code=410,
            ) from exc
        report = self.db.get(Report, report_id)
        filename = export_filename(report.name if report else None, record.created_at, record.format)
        return record, filename, data

    def read_export(self, record: ReportExport) -> ReportExportRead:
        read = ReportExportRead.model_validate(record)
        read.has_file = bool(record.file_path) and self._storage.exists(record.file_path)
        return read


class ReportRefreshService:
    """Re-runs a report's analyses through the EXISTING verified pipeline
    (spec §22/§46/§30). Manual and scheduled refresh both call refresh()."""

    def __init__(self, db: Session, provider):
        self.db = db
        self._provider = provider

    async def refresh(self, report_id: uuid.UUID) -> ReportRefreshResponse:
        report = self.db.get(Report, report_id)
        if report is None:
            raise NotFoundError(code="REPORT_NOT_FOUND", message="The requested report does not exist.")
        if self._provider is None:
            raise SoulyError(
                code="AI_NOT_CONFIGURED",
                message="Refreshing requires Souly's AI engine, which is not configured on this server.",
                status_code=503,
            )
        analysis_ids = [
            b.analysis_id
            for b in self.db.query(ReportBlock).filter_by(report_id=report.id).all()
            if b.analysis_id is not None
        ]
        # Deduplicate while preserving order — several blocks may share one analysis.
        unique_ids = list(dict.fromkeys(analysis_ids))
        if not unique_ids:
            raise ValidationFailedError(
                code="REPORT_EMPTY",
                message="This report has no referenced analyses to refresh.",
            )

        analyses = self.db.query(Analysis).filter(Analysis.id.in_(unique_ids)).all()
        by_id = {a.id: a for a in analyses}

        logger.info("report_refresh_started report_id=%s analyses=%d", report.id, len(unique_ids))
        results: list[ReportRefreshItem] = []
        updated = failed = skipped = 0
        for analysis_id in unique_ids:
            analysis = by_id.get(analysis_id)
            if analysis is None:
                results.append(
                    ReportRefreshItem(
                        analysis_id=analysis_id, question="Analysis unavailable",
                        status="skipped", error="The referenced analysis no longer exists.",
                    )
                )
                skipped += 1
                continue
            item = await self._refresh_one(analysis)
            results.append(item)
            if item.status == "updated":
                updated += 1
            elif item.status == "failed":
                failed += 1
            else:
                skipped += 1

        self.db.commit()
        report.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        logger.info(
            "report_refresh_completed report_id=%s updated=%d failed=%d skipped=%d",
            report.id, updated, failed, skipped,
        )
        return ReportRefreshResponse(
            results=results, updated_count=updated, failed_count=failed, skipped_count=skipped
        )

    async def _refresh_one(self, analysis: Analysis) -> ReportRefreshItem:
        """Refreshes ONE analysis by re-running the original question through
        the normal pipeline. The previous verified result is only replaced
        when the new run completes (spec §24)."""
        question = analysis.user_question
        try:
            new_analysis = await self._run_pipeline(analysis)
        except Exception as exc:
            logger.warning("report_refresh_analysis_failed analysis_id=%s error=%s", analysis.id, type(exc).__name__)
            return ReportRefreshItem(
                analysis_id=analysis.id, question=question, status="failed",
                error="The analysis could not be re-run. The previous verified result was kept.",
            )
        if new_analysis.execution_status != "completed":
            code = (new_analysis.result_metadata or {}).get("error", {}).get("code") if isinstance(
                new_analysis.result_metadata, dict
            ) else None
            message = {
                "needs_clarification": "The question now needs clarification against the current data.",
                "generation_failed": "The AI engine failed to generate a new query.",
                "validation_failed": "The regenerated query failed safety validation.",
                "execution_failed": "The regenerated query failed to execute.",
            }.get(new_analysis.execution_status, "The analysis could not be refreshed.")
            if code:
                message += f" ({code})"
            return ReportRefreshItem(
                analysis_id=analysis.id, question=question, status="failed", error=message
            )

        # Success: repoint the report's blocks at the NEW analysis row (the old
        # row keeps its history; the report keeps one row per question).
        self.db.query(ReportBlock).filter(ReportBlock.analysis_id == analysis.id).update(
            {ReportBlock.analysis_id: new_analysis.id}, synchronize_session=False
        )
        self.db.commit()
        return ReportRefreshItem(analysis_id=new_analysis.id, question=question, status="updated")

    async def _run_pipeline(self, analysis: Analysis) -> Analysis:
        """Runs the existing pipeline for the analysis's original context —
        single-table or multi-table, exactly like the original request. The
        original question is re-planned and re-generated from scratch; stored
        SQL is never re-executed (spec §22)."""
        metadata = analysis.result_metadata or {}
        if metadata.get("scope") == "multi_table":
            return await self._run_multi_table(analysis)
        from app.ai.analyst import AnalystService

        return await AnalystService(self.db, self._provider).generate_analysis(
            analysis.dataset_id, analysis.user_question
        )

    async def _run_multi_table(self, analysis: Analysis) -> Analysis:
        """Multi-table refresh: re-runs the original question through the FULL
        Phase 20 pipeline (scope detection over current tables, join path over
        CURRENT accepted relationships, fresh SQL generation, validation,
        read-only execution). If the model or its relationships no longer
        support the question, the pipeline's own structured outcomes
        (needs_clarification / failures) are returned and reported per-analysis."""
        from app.data_models.multi_table import MultiTableAnalysisService
        from app.models import DataModel

        metadata = analysis.result_metadata or {}
        model_id = metadata.get("data_model_id")
        model = self.db.get(DataModel, uuid.UUID(model_id)) if model_id else None
        if model is None:
            raise SoulyError(
                code="REPORT_REFRESH_FAILED",
                message="The data model this analysis was built on no longer exists.",
                status_code=409,
            )
        service = MultiTableAnalysisService(self.db, self._provider)
        return service.analyze_model_question(
            model, analysis.user_question, dataset_id=analysis.dataset_id
        )


class ReportScheduleService:
    """Schedule CRUD + due-run execution (spec §27-§32). The scheduler is a
    small in-process loop; every run goes through the same services as the
    manual endpoints, in the report owner's normal authorization context."""

    _EMAIL_RE = __import__("re").compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

    def __init__(self, db: Session):
        self.db = db

    def _get_report(self, report_id: uuid.UUID) -> Report:
        report = self.db.get(Report, report_id)
        if report is None:
            raise NotFoundError(code="REPORT_NOT_FOUND", message="The requested report does not exist.")
        return report

    # ------------------------------------------------------------ validation

    @staticmethod
    def _validate_time(value: str) -> None:
        try:
            hh, mm = value.split(":")
            hour, minute = int(hh), int(mm)
        except ValueError as exc:
            raise ValidationFailedError(
                code="SCHEDULE_INVALID", message="Time must be in HH:MM (24-hour) format."
            ) from exc
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValidationFailedError(code="SCHEDULE_INVALID", message="Time must be a valid 24-hour clock time.")

    @staticmethod
    def _validate_timezone(value: str) -> None:
        try:
            ZoneInfo(value)
        except Exception as exc:
            raise ValidationFailedError(
                code="SCHEDULE_INVALID", message="Timezone must be a valid IANA zone name (e.g. Asia/Kolkata)."
            ) from exc

    @classmethod
    def _validate_fields(
        cls,
        *,
        frequency: str,
        time_of_day: str,
        timezone_name: str,
        recipient_email: str,
        day_of_week: int | None,
        day_of_month: int | None,
    ) -> None:
        cls._validate_time(time_of_day)
        cls._validate_timezone(timezone_name)
        if not cls._EMAIL_RE.match(recipient_email or ""):
            raise ValidationFailedError(code="SCHEDULE_INVALID", message="A valid recipient email is required.")
        if frequency == "weekly" and day_of_week is None:
            raise ValidationFailedError(code="SCHEDULE_INVALID", message="Weekly schedules need a day of week (0=Monday..6=Sunday).")
        if frequency == "monthly" and day_of_month is None:
            raise ValidationFailedError(code="SCHEDULE_INVALID", message="Monthly schedules need a day of month (1..28).")
        if frequency == "daily" and (day_of_week is not None or day_of_month is not None):
            raise ValidationFailedError(code="SCHEDULE_INVALID", message="Daily schedules take no day fields.")

    # ------------------------------------------------------------- compute

    @staticmethod
    def compute_next_run(
        *, frequency: str, time_of_day: str, timezone_name: str,
        day_of_week: int | None, day_of_month: int | None, from_utc: datetime | None = None,
    ) -> datetime:
        now_local = (from_utc or datetime.now(timezone.utc)).astimezone(ZoneInfo(timezone_name))
        hh, mm = time_of_day.split(":")
        candidate = now_local.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        if frequency == "daily":
            if candidate <= now_local:
                candidate += timedelta(days=1)
        elif frequency == "weekly":
            target = candidate + timedelta(days=(day_of_week - candidate.weekday()) % 7)
            if target <= now_local:
                target += timedelta(days=7)
            candidate = target
        else:  # monthly (day 1..28 → always exists)
            months_added = 0
            while True:
                year = now_local.year + (now_local.month - 1 + months_added) // 12
                month = (now_local.month - 1 + months_added) % 12 + 1
                attempt = candidate.replace(year=year, month=month, day=day_of_month or 1)
                months_added += 1
                if attempt > now_local:
                    candidate = attempt
                    break
        return candidate.astimezone(timezone.utc)

    # ---------------------------------------------------------------- CRUD

    def create_schedule(self, report_id: uuid.UUID, data: dict[str, Any]) -> ReportSchedule:
        report = self._get_report(report_id)
        self._validate_fields(
            frequency=data["frequency"],
            time_of_day=data["time_of_day"],
            timezone_name=data.get("timezone") or "UTC",
            recipient_email=data["recipient_email"],
            day_of_week=data.get("day_of_week"),
            day_of_month=data.get("day_of_month"),
        )
        schedule = ReportSchedule(
            report_id=report.id,
            frequency=data["frequency"],
            time_of_day=data["time_of_day"],
            timezone=data.get("timezone") or "UTC",
            recipient_email=data["recipient_email"].strip(),
            day_of_week=data.get("day_of_week"),
            day_of_month=data.get("day_of_month"),
            refresh_before_send=data.get("refresh_before_send", True),
            attach_pdf=data.get("attach_pdf", True),
            enabled=True,
        )
        schedule.next_run_at = self.compute_next_run(
            frequency=schedule.frequency,
            time_of_day=schedule.time_of_day,
            timezone_name=schedule.timezone,
            day_of_week=schedule.day_of_week,
            day_of_month=schedule.day_of_month,
        )
        self.db.add(schedule)
        self.db.commit()
        self.db.refresh(schedule)
        logger.info("report_schedule_created schedule_id=%s report_id=%s", schedule.id, report.id)
        return schedule

    def list_schedules(self, report_id: uuid.UUID) -> list[ReportSchedule]:
        self._get_report(report_id)
        return (
            self.db.query(ReportSchedule)
            .filter_by(report_id=report_id)
            .order_by(ReportSchedule.created_at.desc())
            .all()
        )

    def update_schedule(self, report_id: uuid.UUID, schedule_id: uuid.UUID, data: dict[str, Any]) -> ReportSchedule:
        self._get_report(report_id)
        schedule = self.db.get(ReportSchedule, schedule_id)
        if schedule is None or schedule.report_id != report_id:
            raise NotFoundError(code="REPORT_NOT_FOUND", message="Schedule not found.")
        merged = {
            "frequency": data.get("frequency", schedule.frequency),
            "time_of_day": data.get("time_of_day", schedule.time_of_day),
            "timezone": data.get("timezone", schedule.timezone),
            "recipient_email": data.get("recipient_email", schedule.recipient_email),
            "day_of_week": data.get("day_of_week", schedule.day_of_week),
            "day_of_month": data.get("day_of_month", schedule.day_of_month),
        }
        self._validate_fields(
            frequency=merged["frequency"],
            time_of_day=merged["time_of_day"],
            timezone_name=merged["timezone"],
            recipient_email=merged["recipient_email"],
            day_of_week=merged["day_of_week"],
            day_of_month=merged["day_of_month"],
        )
        for key, value in data.items():
            if hasattr(schedule, key) and value is not None:
                setattr(schedule, key, value)
        # Re-derive day fields for the (possibly new) frequency.
        if merged["frequency"] == "daily":
            schedule.day_of_week = None
            schedule.day_of_month = None
        elif merged["frequency"] == "weekly" and schedule.day_of_week is None:
            schedule.day_of_week = 0
        elif merged["frequency"] == "monthly" and schedule.day_of_month is None:
            schedule.day_of_month = 1
        schedule.next_run_at = self.compute_next_run(
            frequency=schedule.frequency,
            time_of_day=schedule.time_of_day,
            timezone_name=schedule.timezone,
            day_of_week=schedule.day_of_week,
            day_of_month=schedule.day_of_month,
        )
        self.db.commit()
        self.db.refresh(schedule)
        logger.info("report_schedule_updated schedule_id=%s", schedule.id)
        return schedule

    def delete_schedule(self, report_id: uuid.UUID, schedule_id: uuid.UUID) -> None:
        self._get_report(report_id)
        schedule = self.db.get(ReportSchedule, schedule_id)
        if schedule is None or schedule.report_id != report_id:
            raise NotFoundError(code="REPORT_NOT_FOUND", message="Schedule not found.")
        self.db.delete(schedule)
        self.db.commit()

    def list_deliveries(self, report_id: uuid.UUID) -> list[ReportDelivery]:
        self._get_report(report_id)
        return (
            self.db.query(ReportDelivery)
            .filter_by(report_id=report_id)
            .order_by(ReportDelivery.created_at.desc())
            .limit(100)
            .all()
        )

    # ------------------------------------------------------- execution loop

    async def run_due_schedules(self, now_utc: datetime | None = None) -> int:
        """Finds enabled schedules whose next_run_at has passed and runs each:
        refresh (optional) → export PDF (optional) → email → record delivery.
        Returns the number of schedules attempted. Failures NEVER delete the
        schedule — the next run retries (spec §31)."""
        now_utc = now_utc or datetime.now(timezone.utc)
        due = (
            self.db.query(ReportSchedule)
            .filter(ReportSchedule.enabled.is_(True), ReportSchedule.next_run_at <= now_utc)
            .all()
        )
        email_provider = get_email_provider()
        export_service = ReportExportService(self.db)
        from app.ai.provider import get_optional_ai_provider

        refresh_service = ReportRefreshService(self.db, get_optional_ai_provider())
        for schedule in due:
            await self._run_schedule(schedule, email_provider, export_service, refresh_service)
        return len(due)

    async def _run_schedule(
        self,
        schedule: ReportSchedule,
        email_provider: EmailProvider | None,
        export_service: ReportExportService,
        refresh_service: ReportRefreshService,
    ) -> None:
        delivery = ReportDelivery(
            report_id=schedule.report_id,
            schedule_id=schedule.id,
            delivery_type="email",
            status="processing",
            recipient=schedule.recipient_email,
        )
        self.db.add(delivery)
        schedule.last_run_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(delivery)
        logger.info("report_delivery_started delivery_id=%s schedule_id=%s", delivery.id, schedule.id)

        try:
            if email_provider is None:
                raise EmailDeliveryError(
                    "Email delivery is not configured on this server (EMAIL_PROVIDER is unset)."
                )
            if schedule.refresh_before_send:
                await refresh_service.refresh(schedule.report_id)
            attachment: EmailAttachment | None = None
            export_record: ReportExport | None = None
            if schedule.attach_pdf:
                export_record = export_service.export(schedule.report_id, "pdf")
                data = export_service._storage.read(export_record.file_path or "")
                attachment = EmailAttachment(filename=f"{export_record.id}.pdf", content=data)
            report = self.db.get(Report, schedule.report_id)
            subject, body = build_report_email(
                report.name if report else "Souly",
                f"{get_settings().public_base_url.rstrip('/')}/reports/{schedule.report_id}",
            )
            email_provider.send_email(
                to=schedule.recipient_email,
                subject=subject,
                body=body,
                attachments=[attachment] if attachment else None,
            )
            delivery.status = "completed"
            delivery.export_id = export_record.id if export_record else None
            logger.info("report_delivery_completed delivery_id=%s", delivery.id)
        except Exception as exc:
            delivery.status = "failed"
            delivery.error_message = (
                exc.message if isinstance(exc, SoulyError) else "The delivery could not be completed."
            )
            logger.warning(
                "report_delivery_failed delivery_id=%s schedule_id=%s error=%s",
                delivery.id, schedule.id, type(exc).__name__,
            )
        finally:
            delivery.completed_at = datetime.now(timezone.utc)
            schedule.next_run_at = self.compute_next_run(
                frequency=schedule.frequency,
                time_of_day=schedule.time_of_day,
                timezone_name=schedule.timezone,
                day_of_week=schedule.day_of_week,
                day_of_month=schedule.day_of_month,
            )
            self.db.commit()


def schedule_to_read(schedule: ReportSchedule) -> ReportScheduleRead:
    return ReportScheduleRead.model_validate(schedule)
