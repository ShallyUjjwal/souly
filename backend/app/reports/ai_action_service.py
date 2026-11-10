"""Apply / dismiss lifecycle for AI report actions (Phase 24, spec §7/§20/§21).

Apply is the ONLY path from an AI proposal into the report, and it re-executes
every change through the EXISTING Phase 21 report services (update_report,
update_section, add_block, reorder_sections, reorder_blocks, update_block) --
so every mutation passes the same validation as a manual edit:
- text targets must resolve to real report fields / narrative blocks;
- restructure orders must contain exactly the report's CURRENT sections
  (stale actions against a changed report fail cleanly, never mis-apply);
- executive summaries / conclusions become ordinary text blocks with a
  variant marker -- verified numbers remain owned by their analyses.
Dismiss just records the decision; a dismissed action can never be applied.
"""

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Report, ReportAIAction
from app.utils.errors import NotFoundError, ValidationFailedError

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
        Re-validates against the CURRENT report state; a proposal made against
        an older report may fail cleanly (INVALID_REORDER etc.) -- it never
        half-applies."""
        action = self.get_action(report, action_id)
        if action.status != "suggested":
            raise ValidationFailedError(
                code="AI_ACTION_NOT_APPLICABLE",
                message=f"This action was already {action.status}.",
            )

        from app.reports.service import ReportService

        service = ReportService(self.db)
        result = action.result or {}
        kind = result.get("kind") or action.action_type
        applied: dict = {}

        if action.action_type == "restructure" or kind == "restructure":
            applied = self._apply_restructure(service, report, result)
        elif action.action_type in ("executive_summary", "conclusion") or (
            kind == "text" and result.get("target") in ("report.executive_summary", "report.conclusion")
        ):
            applied = self._apply_summary_block(service, report, result, action)
        elif action.action_type == "conclusion":
            # Companion action: apply the stored report-level conclusion field.
            report = service._get_report(report.id)
            existing = next(
                (b for b in report.blocks if (b.content or {}).get("variant") == "conclusion"),
                None,
            )
            if result.get("text"):
                content = {"body": result["text"], "variant": "conclusion"}
                if existing is not None:
                    service.update_block(report.id, existing.id, ReportBlockUpdate(content=content))
                    applied = {"block_id": str(existing.id), "replaced": True, "variant": "conclusion"}
                else:
                    from app.reports.schemas import ReportBlockCreate

                    block = service.add_block(
                        report.id,
                        ReportBlockCreate(
                            block_type="text",
                            title="Conclusion",
                            content=content,
                            width=2,
                        ),
                    )
                    applied = {"block_id": str(block.id), "replaced": False, "variant": "conclusion"}
            else:
                applied = {"acknowledged": True}
        elif action.action_type == "rewrite" or kind == "text":
            applied = self._apply_text_changes(service, report, result)
        elif action.action_type in ("check", "missing_analysis") or kind == "suggestions":
            # Pure advice: nothing in the report changes; recording the apply
            # marks the suggestions as acknowledged.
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
        logger.info(
            "ai_action_applied report_id=%s action_id=%s type=%s", report.id, action.id, action.action_type
        )
        return applied

    # ------------------------------------------------------- apply internals

    def _apply_restructure(self, service, report: Report, result: dict) -> dict:
        from app.reports.schemas import ReportSectionReorder, ReportSectionUpdate

        order = [uuid.UUID(sid) for sid in result.get("order") or []]
        current = {s.id for s in report.sections}
        if sorted(order) != sorted(current):
            raise ValidationFailedError(
                code="INVALID_REORDER",
                message="The report changed since this suggestion was made; review it again.",
            )
        service.reorder_sections(report.id, ReportSectionReorder(section_ids=order))
        renamed = []
        for sid, title in (result.get("renames") or {}).items():
            service.update_section(report.id, uuid.UUID(sid), ReportSectionUpdate(title=title))
            renamed.append(sid)
        return {"reordered": len(order), "renamed": len(renamed)}

    def _apply_summary_block(self, service, report: Report, result: dict, action: ReportAIAction) -> dict:
        from app.models import ReportBlock
        from app.reports.schemas import ReportBlockCreate

        text = result.get("text")
        if not text:
            raise ValidationFailedError(
                code="AI_ACTION_NOT_APPLICABLE", message="The action carries no text to apply."
            )
        variant = "conclusion" if result.get("target") == "report.conclusion" or action.action_type == "conclusion" else "executive_summary"
        title = "Conclusion" if variant == "conclusion" else "Executive Summary"
        # Replace an existing block of the same variant rather than stacking
        # duplicates; provenance of the replacement is recorded in content.
        existing = next(
            (b for b in report.blocks if (b.content or {}).get("variant") == variant),
            None,
        )
        from app.reports.schemas import ReportBlockUpdate

        if existing is not None:
            service.update_block(
                report.id,
                existing.id,
                ReportBlockUpdate(
                    content={
                        "body": text,
                        "variant": variant,
                        "ai_action_id": str(action.id),
                        "source_analysis_ids": self._source_ids(action),
                    }
                ),
            )
            return {"block_id": str(existing.id), "replaced": True, "variant": variant}
        block = service.add_block(
            report.id,
            ReportBlockCreate(
                block_type="text",
                title=title,
                content={
                    "body": text,
                    "variant": variant,
                    "ai_action_id": str(action.id),
                    "source_analysis_ids": self._source_ids(action),
                },
                width=2,
            ),
        )
        return {"block_id": str(block.id), "replaced": False, "variant": variant}

    def _apply_text_changes(self, service, report: Report, result: dict) -> dict:
        from app.reports.schemas import ReportBlockUpdate

        changed = []
        for change in result.get("changes") or []:
            block_id = change.get("target")
            try:
                bid = uuid.UUID(block_id)
            except (TypeError, ValueError):
                continue  # report.* pseudo-targets have no direct block
            after = change.get("after")
            if after is None:
                continue
            service.update_block(report.id, bid, ReportBlockUpdate(content={"body": after}))
            changed.append(str(bid))
        if not changed:
            raise ValidationFailedError(
                code="AI_ACTION_NOT_APPLICABLE",
                message="None of the changes target existing report text.",
            )
        return {"updated_blocks": changed}

    @staticmethod
    def _source_ids(action: ReportAIAction) -> list[str]:
        proposed = action.proposed_changes or {}
        ids = proposed.get("source_analysis_ids")
        if isinstance(ids, list):
            return [str(i) for i in ids][:25]
        return []
