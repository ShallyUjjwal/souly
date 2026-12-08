"""Apply / dismiss lifecycle for AI report actions (Phase 24, spec §7/§20/§21).

Apply is the ONLY path from an AI proposal into the report, and it re-executes
every change through the EXISTING Phase 21 report services (update_report,
update_section, add_block, reorder_sections, reorder_blocks, update_block) --
so every mutation passes the same validation as a manual edit:
- text targets must resolve to real report fields / narrative blocks;
- restructure orders must contain exactly the report's CURRENT sections
  (stale actions against a changed report fail cleanly, never mis-apply);
- executive summaries / conclusions become ordinary text blocks with a
  variant marker -- verified numbers remain owned by their analyses;
- the whole apply is one transaction (all changes land, or none do);
- text with unsupported claims is refused, never written.
Dismiss just records the decision; a dismissed action can never be applied.
"""

import logging
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Analysis, Report, ReportAIAction, ReportBlock, ReportSection
from app.utils.errors import NotFoundError, SoulyError, ValidationFailedError

logger = logging.getLogger(__name__)


class AIReportActionService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ read

    def list_actions(self, report: Report, status: str | None = None) -> list[ReportAIAction]:
        query = self.db.query(ReportAIAction).filter_by(report_id=report.id)
        if status is not None:
            if status not in ("suggested", "applied", "dismissed"):
                raise ValidationFailedError(
                    code="INVALID_ACTION_STATUS", message="Unknown action status filter."
                )
            query = query.filter(ReportAIAction.status == status)
        return query.order_by(ReportAIAction.created_at.desc()).limit(100).all()

    def get_action(self, report: Report, action_id: uuid.UUID) -> ReportAIAction:
        action = self.db.get(ReportAIAction, action_id)
        if action is None or action.report_id != report.id:
            raise NotFoundError(
                code="AI_ACTION_NOT_FOUND",
                message="This AI action does not exist for the report.",
            )
        return action

    # --------------------------------------------------------------- dismiss

    def dismiss(self, report: Report, action_id: uuid.UUID, reviewed_by: str | None) -> ReportAIAction:
        action = self.get_action(report, action_id)
        if action.status != "suggested":
            raise ValidationFailedError(
                code="AI_ACTION_NOT_DISMISSIBLE",
                message=f"This action was already {action.status}.",
            )
        action.status = "dismissed"
        action.reviewed_by = reviewed_by or "user"
        self.db.commit()
        self.db.refresh(action)
        logger.info("ai_action_dismissed report_id=%s action_id=%s", report.id, action.id)
        return action

    # ----------------------------------------------------------------- apply

    def apply(self, report: Report, action_id: uuid.UUID, reviewed_by: str | None) -> dict:
        """Applies a SUGGESTED action through the existing report services.

        The whole apply is ONE transaction: every step only flushes, and the
        action is marked applied in the same commit. Any failure (a stale
        target, an unsupported claim, a database error) rolls everything back,
        so a proposal either lands completely or not at all.

        Text that would put an unverified number (or an invented citation)
        into the report is refused with AI_ACTION_UNSUPPORTED_CLAIMS. The
        check uses both the verdict stored when the suggestion was made AND a
        re-check against the report's CURRENT verified results, because the
        report's analyses may have changed since."""
        action = self.get_action(report, action_id)
        if action.status != "suggested":
            raise ValidationFailedError(
                code="AI_ACTION_NOT_APPLICABLE",
                message=f"This action was already {action.status}.",
            )

        from app.reports.service import ReportService

        service = ReportService(self.db, autocommit=False)
        result = action.result or {}
        kind = result.get("kind") or action.action_type
        target = result.get("target")
        report_id = report.id
        action_type = action.action_type

        try:
            if action_type == "restructure" or kind == "restructure":
                applied = self._apply_restructure(service, report, result)
            elif action_type in ("executive_summary", "conclusion") or (
                kind == "text" and target in ("report.executive_summary", "report.conclusion")
            ):
                applied = self._apply_summary_block(service, report, result, action)
            elif action_type == "rewrite" or kind == "text":
                applied = self._apply_text_changes(service, report, result, action)
            elif action_type in ("check", "missing_analysis") or kind == "suggestions":
                # Pure advice: nothing in the report changes; recording the
                # apply marks the suggestions as acknowledged.
                applied = {"acknowledged": True, "suggestion_count": len(result.get("suggestions") or [])}
            else:
                raise ValidationFailedError(
                    code="AI_ACTION_NOT_APPLICABLE",
                    message="This action type cannot be applied to the report.",
                )

            action.status = "applied"
            action.applied_at = datetime.now(timezone.utc)
            action.reviewed_by = reviewed_by or "user"
            self.db.commit()
        except Exception:
            self.db.rollback()
            logger.warning(
                "ai_action_apply_failed report_id=%s action_id=%s type=%s", report_id, action_id, action_type
            )
            raise
        logger.info("ai_action_applied report_id=%s action_id=%s type=%s", report_id, action_id, action_type)
        return applied

    # ------------------------------------------------------------ claim gating

    def _report_analysis_ids(self, report_id: uuid.UUID) -> set[uuid.UUID]:
        return {
            row.analysis_id
            for row in self.db.query(ReportBlock.analysis_id).filter(ReportBlock.report_id == report_id)
            if row.analysis_id is not None
        }

    def _current_verified_values(self, report_id: uuid.UUID) -> list[float]:
        """Numbers the report's analyses verify RIGHT NOW (the same source the
        assistant uses when it makes a suggestion)."""
        from app.insights.evidence import extract_verified_facts
        from app.schemas.analysis_result import AnalysisResult

        ids = self._report_analysis_ids(report_id)
        if not ids:
            return []
        values: list[float] = []
        for analysis in self.db.query(Analysis).filter(Analysis.id.in_(ids)).all():
            result_data = (analysis.result_metadata or {}).get("result")
            if not result_data:
                continue
            try:
                parsed = AnalysisResult.model_validate(result_data)
            except Exception:
                continue
            values.extend(extract_verified_facts(parsed).numeric_values())
        return values

    @staticmethod
    def _refuse(message: str) -> None:
        raise ValidationFailedError(code="AI_ACTION_UNSUPPORTED_CLAIMS", message=message)

    def _require_supported_new_text(self, report_id: uuid.UUID, text: str, payload: dict) -> None:
        """Gate for text the AI wrote from scratch (summary, conclusion,
        assistant text): no claim may be unsupported, and every sentence with
        a number must still be backed by a currently verified value."""
        from app.insights.evidence import statement_numbers_are_supported

        # Plain narrative sentences (no numbers) are allowed; only claims the
        # assistant marked unsupported -- an unverified number or an invented
        # source citation -- block the apply.
        claims = payload.get("claims") or []
        if any(isinstance(c, dict) and c.get("status") == "unsupported" for c in claims):
            self._refuse(
                "This suggestion contains claims that are not backed by the report's verified "
                "results, so it cannot be applied. Edit the text yourself or ask again."
            )
        verified = self._current_verified_values(report_id)
        for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
            if re.search(r"\d", sentence) and not statement_numbers_are_supported(sentence, verified):
                self._refuse(
                    "A number in this suggestion is not backed by the report's current analyses, "
                    "so it cannot be applied. Ask for a new suggestion."
                )

    # ------------------------------------------------------- apply internals

    def _apply_restructure(self, service, report: Report, result: dict) -> dict:
        from app.reports.schemas import ReportSectionReorder, ReportSectionUpdate

        stale = ValidationFailedError(
            code="INVALID_REORDER",
            message="The report changed since this suggestion was made; review it again.",
        )
        current = {s.id for s in self.db.query(ReportSection).filter_by(report_id=report.id).all()}
        try:
            order = [uuid.UUID(str(sid)) for sid in result.get("order") or []]
        except ValueError:
            raise stale
        if len(set(order)) != len(order) or set(order) != current:
            raise stale
        # Every rename is validated BEFORE anything is written.
        renames: list[tuple[uuid.UUID, str]] = []
        for sid, title in (result.get("renames") or {}).items():
            try:
                section_id = uuid.UUID(str(sid))
            except ValueError:
                raise stale
            cleaned = title.strip() if isinstance(title, str) else ""
            if section_id not in current or not cleaned or len(cleaned) > 255:
                raise stale
            renames.append((section_id, cleaned))
        service.reorder_sections(report.id, ReportSectionReorder(section_ids=order))
        for section_id, title in renames:
            service.update_section(report.id, section_id, ReportSectionUpdate(title=title))
        return {"reordered": len(order), "renamed": len(renames)}

    def _apply_summary_block(self, service, report: Report, result: dict, action: ReportAIAction) -> dict:
        from app.reports.schemas import ReportBlockCreate, ReportBlockUpdate

        text = result.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValidationFailedError(
                code="AI_ACTION_NOT_APPLICABLE", message="The action carries no text to apply."
            )
        self._require_supported_new_text(report.id, text, result)
        provenance = {
            "ai_action_id": str(action.id),
            "source_analysis_ids": self._source_ids(action, report.id),
        }
        is_conclusion = result.get("target") == "report.conclusion" or action.action_type == "conclusion"

        if not is_conclusion:
            # The single executive-summary write path: replaces any existing
            # summary (collapsing duplicates) and keeps it first in the report.
            existed = bool(service._variant_blocks(report.id, "executive_summary"))
            block = service.upsert_executive_summary(report, text, provenance=provenance)
            return {"block_id": str(block.id), "replaced": existed, "variant": "executive_summary"}

        conclusions = service._variant_blocks(report.id, "conclusion")
        content = {"body": text, "variant": "conclusion", **provenance}
        if conclusions:
            keep = conclusions[0]
            for duplicate in conclusions[1:]:
                self.db.delete(duplicate)
            service.update_block(report.id, keep.id, ReportBlockUpdate(content=content))
            return {"block_id": str(keep.id), "replaced": True, "variant": "conclusion"}
        block = service.add_block(
            report.id,
            ReportBlockCreate(block_type="text", title="Conclusion", content=content, width=2),
        )
        return {"block_id": str(block.id), "replaced": False, "variant": "conclusion"}

    def _apply_text_changes(self, service, report: Report, result: dict, action: ReportAIAction) -> dict:
        """Rewrites existing text blocks. Every target is resolved and every
        change is checked before the first write."""
        from app.reports.ai_assistant import _numbers_preserved
        from app.reports.schemas import ReportBlockUpdate

        changes = result.get("changes")
        new_text_mode = False
        if changes is None and isinstance(result.get("text"), str):
            # Assistant text aimed at one block: a single change of new text.
            changes = [{"target": result.get("target"), "after": result["text"]}]
            new_text_mode = True

        verified: list[float] | None = None
        planned: list[tuple[ReportBlock, str]] = []
        for change in changes or []:
            if not isinstance(change, dict):
                continue
            try:
                block_id = uuid.UUID(str(change.get("target")))
            except (TypeError, ValueError):
                continue  # report.* pseudo-targets have no direct block
            after = change.get("after")
            if not isinstance(after, str) or not after.strip():
                raise ValidationFailedError(
                    code="AI_ACTION_NOT_APPLICABLE", message="A proposed change has no text to apply."
                )
            block = self.db.get(ReportBlock, block_id)
            if block is None or block.report_id != report.id or block.block_type != "text":
                raise NotFoundError(
                    code="BLOCK_NOT_FOUND",
                    message="A text block this suggestion changes no longer exists. Ask for a new suggestion.",
                )
            planned.append((block, after))
            if new_text_mode:
                self._require_supported_new_text(report.id, after, result)
                continue
            current_text = (block.content or {}).get("body", "") or block.title or ""
            if "before" in change and change["before"] != current_text:
                raise SoulyError(
                    code="REPORT_EDIT_CONFLICT",
                    message="This text was edited after the suggestion was made. Ask for a new suggestion.",
                    status_code=409,
                )
            if verified is None:
                verified = self._current_verified_values(report.id)
            if change.get("numbers_preserved") is False or not _numbers_preserved(current_text, after, verified):
                self._refuse(
                    "This rewrite changes or adds numbers that are not in the original text or the "
                    "report's verified results, so it cannot be applied."
                )
        if not planned:
            raise ValidationFailedError(
                code="AI_ACTION_NOT_APPLICABLE",
                message="None of the changes target existing report text.",
            )
        for block, after in planned:
            service.update_block(
                report.id,
                block.id,
                ReportBlockUpdate(content={"body": after, "ai_action_id": str(action.id)}),
            )
        return {"updated_blocks": [str(block.id) for block, _ in planned]}

    def _source_ids(self, action: ReportAIAction, report_id: uuid.UUID) -> list[str]:
        """AI-declared sources, kept only when they are analyses in this report."""
        proposed = action.proposed_changes or {}
        ids = proposed.get("source_analysis_ids")
        if not isinstance(ids, list):
            return []
        in_report = {str(i) for i in self._report_analysis_ids(report_id)}
        return [str(i) for i in ids if str(i) in in_report][:25]
