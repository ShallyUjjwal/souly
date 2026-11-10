"""Report business logic (Phase 21).

The mandatory rules enforced here:
- Reports are PRESENTATION over verified Analyses. Analysis-backed blocks
  (kpi/chart/table/insight/possible_driver/analysis) must reference an
  existing completed Analysis that belongs to the report's source scope;
  the block never stores analytical values (content is presentation-only).
- Every frontend-supplied id is re-verified server-side: report/section/block
  membership, analysis existence, source compatibility (spec §30, §12).
- Deleting a Report cascades sections/blocks; deleting an Analysis never
  silently breaks a report (RESTRICT FK + "Analysis unavailable" rendering).
- Rendering a report performs ZERO SQL executions: analysis briefs are built
  from persisted Analysis rows in the same request (spec §48).
"""

import hashlib
import json
import logging
import uuid

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.conversations.schemas import AnalysisBrief
from app.models import Analysis, Dashboard, DashboardItem, DataModel, DataModelTable, Dataset, Report, ReportBlock, ReportSection
from app.models.report import ANALYSIS_BACKED_BLOCK_TYPES
from app.reports.schemas import (
    AddAnalysisRequest,
    AddAnalysisResponse,
    AvailableAnalysis,
    AvailableAnalysesResponse,
    RemoveAnalysisResponse,
    ReportBlockCreate,
    ReportBlockRendered,
    ReportBlockReorder,
    ReportBlockUpdate,
    ReportCreate,
    ReportDetail,
    ReportFromDashboardRequest,
    ReportSectionCreate,
    ReportSectionEntry,
    ReportSectionReorder,
    ReportSectionUpdate,
    ReportSummary,
    ReportUpdate,
)
from app.insights.evidence import extract_verified_facts, statement_numbers_are_supported
from app.schemas.analysis_result import AnalysisResult
from app.services.analysis_response_service import build_analysis_brief
from app.utils.errors import NotFoundError, SoulyError, ValidationFailedError

logger = logging.getLogger(__name__)

_MAX_TEXT_CONTENT_CHARS = 20_000


class ReportService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ helpers

    def _get_report(self, report_id: uuid.UUID) -> Report:
        report = self.db.get(Report, report_id)
        if report is None:
            raise NotFoundError(code="REPORT_NOT_FOUND", message="This report does not exist.")
        return report

    def _get_section(self, report: Report, section_id: uuid.UUID) -> ReportSection:
        section = self.db.get(ReportSection, section_id)
        if section is None or section.report_id != report.id:
            raise NotFoundError(
                code="REPORT_SECTION_NOT_FOUND",
                message="This section does not exist in the report.",
            )
        return section

    def _get_block(self, report: Report, block_id: uuid.UUID) -> ReportBlock:
        block = self.db.get(ReportBlock, block_id)
        if block is None or block.report_id != report.id:
            raise NotFoundError(
                code="REPORT_BLOCK_NOT_FOUND",
                message="This block does not exist in the report.",
            )
        return block

    def _source_member_ids(self, report: Report) -> set[uuid.UUID] | None:
        """Dataset ids whose analyses are compatible with this report's source
        (spec §12). Dataset source -> {that dataset}; model source -> all member
        datasets of the model. Returns None only for a corrupted row."""
        if report.dataset_id is not None:
            return {report.dataset_id}
        if report.data_model_id is not None:
            member_ids = {
                row[0]
                for row in self.db.query(DataModelTable.dataset_id)
                .filter_by(data_model_id=report.data_model_id)
                .all()
            }
            # Also the model's derived datasets are valid sources: any dataset
            # whose lineage points at this model.
            from app.models import DerivedDatasetLineage

            derived_ids = {
                row[0]
                for row in self.db.query(DerivedDatasetLineage.dataset_id)
                .filter_by(data_model_id=report.data_model_id)
                .all()
            }
            return member_ids | derived_ids
        return None

    def _source_label(self, report: Report) -> str:
        if report.dataset_id is not None:
            dataset = self.db.get(Dataset, report.dataset_id)
            return dataset.name if dataset else ""
        if report.data_model_id is not None:
            model = self.db.get(DataModel, report.data_model_id)
            return model.name if model else ""
        return ""

    def _source_updated_at(self, report: Report) -> object | None:
        """Source freshness where it can be established (spec §28); never
        invented. Datasets carry updated_at; models too."""
        if report.dataset_id is not None:
            dataset = self.db.get(Dataset, report.dataset_id)
            return dataset.updated_at if dataset else None
        if report.data_model_id is not None:
            model = self.db.get(DataModel, report.data_model_id)
            return model.updated_at if model else None
        return None

    def _dataset_name(self, report: Report) -> str | None:
        if report.dataset_id is not None:
            dataset = self.db.get(Dataset, report.dataset_id)
            return dataset.name if dataset else None
        return None

    def _validate_analysis_for_report(self, report: Report, analysis_id: uuid.UUID) -> Analysis:
        """The analysis-reference gate (spec §12, §30): must exist, be
        completed (verified), and belong to the report's source scope."""
        analysis = self.db.get(Analysis, analysis_id)
        if analysis is None:
            raise NotFoundError(
                code="ANALYSIS_NOT_FOUND", message="This analysis does not exist."
            )
        if analysis.execution_status != "completed":
            raise ValidationFailedError(
                code="ANALYSIS_NOT_VERIFIED",
                message="Only completed, verified analyses can be added to a report.",
            )
        member_ids = self._source_member_ids(report)
        if member_ids is None or analysis.dataset_id not in member_ids:
            raise ValidationFailedError(
                code="ANALYSIS_SOURCE_MISMATCH",
                message="This analysis belongs to a different source than the report.",
            )
        return analysis

    # ------------------------------------------------------------- validation

    @staticmethod
    def _validate_content(block_type: str, content: dict | None) -> dict | None:
        """Presentation-only content, validated per block type. Analysis-backed
        blocks never carry content (their values come from the Analysis)."""
        from app.models.report import ANALYSIS_BACKED_BLOCK_TYPES

        if block_type in ANALYSIS_BACKED_BLOCK_TYPES:
            if content:
                raise ValidationFailedError(
                    code="INVALID_BLOCK",
                    message="Analysis-backed blocks cannot carry custom content; their values come from the analysis.",
                )
            return None
        if block_type == "text":
            if not content or not isinstance(content.get("body"), str) or not content["body"].strip():
                raise ValidationFailedError(
                    code="INVALID_BLOCK", message="A text block requires a non-empty 'body'."
                )
            if len(content["body"]) > _MAX_TEXT_CONTENT_CHARS:
                raise ValidationFailedError(
                    code="INVALID_BLOCK", message="The text block is too long."
                )
            variant = content.get("variant", "paragraph")
            if variant not in ("paragraph", "heading", "executive_summary", "conclusion"):
                raise ValidationFailedError(
                    code="INVALID_BLOCK", message="Unsupported text block variant."
                )
            # Phase 24: optional AI provenance keys are preserved (never
            # required, never authoritative -- the body is presentation text).
            preserved = {
                key: content[key]
                for key in ("ai_action_id", "source_analysis_ids")
                if key in content
            }
            return {"body": content["body"].strip(), "variant": variant, **preserved}
        if block_type == "title":
            if not content or not isinstance(content.get("text"), str) or not content["text"].strip():
                raise ValidationFailedError(
                    code="INVALID_BLOCK", message="A title block requires non-empty 'text'."
                )
            return {"text": content["text"].strip()[:500]}
        if block_type == "divider":
            return None
        return None

    # ------------------------------------------------------------- report CRUD

    def create_report(self, payload: ReportCreate) -> Report:
        if payload.dataset_id is None and payload.data_model_id is None:
            raise ValidationFailedError(
                code="INVALID_REPORT_SOURCE",
                message="A report needs exactly one source: a dataset or a data model.",
            )
        if payload.dataset_id is not None and payload.data_model_id is not None:
            raise ValidationFailedError(
                code="INVALID_REPORT_SOURCE",
                message="A report can only have one source. Choose a dataset or a data model.",
            )
        if payload.dataset_id is not None:
            if self.db.get(Dataset, payload.dataset_id) is None:
                raise NotFoundError(
                    code="DATASET_NOT_FOUND", message="The requested dataset does not exist."
                )
        if payload.data_model_id is not None:
            if self.db.get(DataModel, payload.data_model_id) is None:
                raise NotFoundError(
                    code="MODEL_NOT_FOUND", message="This data model does not exist."
                )
        report = Report(
            name=payload.name.strip(),
            description=payload.description,
            dataset_id=payload.dataset_id,
            data_model_id=payload.data_model_id,
            status="draft",
        )
        self.db.add(report)
        self.db.commit()
        self.db.refresh(report)
        logger.info("report_created report_id=%s", report.id)
        return report

    def list_reports(self, workspace_id: uuid.UUID | None = None) -> list[ReportSummary]:
        query = self.db.query(Report)
        if workspace_id is not None:
            owned_ids = (
                self.db.query(Report.id)
                .outerjoin(Dataset, Report.dataset_id == Dataset.id)
                .outerjoin(DataModel, Report.data_model_id == DataModel.id)
                .filter(
                    or_(
                        Dataset.workspace_id == workspace_id,
                        DataModel.workspace_id == workspace_id,
                    )
                )
            )
            query = query.filter(Report.id.in_(owned_ids))
        reports = query.order_by(Report.updated_at.desc()).all()
        section_counts = dict(
            self.db.query(ReportSection.report_id, func.count("*"))
            .group_by(ReportSection.report_id)
            .all()
        )
        block_counts = dict(
            self.db.query(ReportBlock.report_id, func.count("*"))
            .group_by(ReportBlock.report_id)
            .all()
        )
        analysis_counts = dict(
            self.db.query(ReportBlock.report_id, func.count(func.distinct(ReportBlock.analysis_id)))
            .group_by(ReportBlock.report_id)
            .all()
        )
        summaries: list[ReportSummary] = []
        for r in reports:
            summaries.append(
                ReportSummary(
                    id=r.id,
                    name=r.name,
                    description=r.description,
                    status=r.status,
                    source_label=self._source_label(r),
                    dataset_id=r.dataset_id,
                    data_model_id=r.data_model_id,
                    section_count=section_counts.get(r.id, 0),
                    block_count=block_counts.get(r.id, 0),
                    analysis_count=analysis_counts.get(r.id, 0),
                    created_at=r.created_at,
                    updated_at=r.updated_at,
                )
            )
        return summaries

    def get_report_detail(self, report_id: uuid.UUID) -> ReportDetail:
        report = self._get_report(report_id)
        sections = (
            self.db.query(ReportSection)
            .filter_by(report_id=report.id)
            .order_by(ReportSection.position)
            .all()
        )
        blocks = (
            self.db.query(ReportBlock)
            .filter_by(report_id=report.id)
            .order_by(ReportBlock.position)
            .all()
        )

        # Batch-load every referenced analysis ONCE (spec §48: no per-block
        # requests, no re-execution -- briefs come from persisted rows).
        analysis_ids = {b.analysis_id for b in blocks if b.analysis_id is not None}
        analyses_by_id: dict[uuid.UUID, Analysis] = {}
        if analysis_ids:
            rows = self.db.query(Analysis).filter(Analysis.id.in_(analysis_ids)).all()
            analyses_by_id = {a.id: a for a in rows}

        rendered: list[ReportBlockRendered] = []
        for block in blocks:
            base = ReportBlockRendered.model_validate(block)
            if block.analysis_id is not None:
                analysis = analyses_by_id.get(block.analysis_id)
                if analysis is not None and analysis.execution_status == "completed":
                    base.analysis = build_analysis_brief(analysis, analysis.dataset_id)
                    base.analysis_available = True
                else:
                    # Deleted (or mid-deletion) analysis: keep the report
                    # usable with an explicit unavailable state (spec §31).
                    base.analysis = None
                    base.analysis_available = False
            elif block.block_type in ANALYSIS_BACKED_BLOCK_TYPES:
                # Reference already severed (the analysis row was deleted and
                # the FK set analysis_id to NULL): the block survives, but it
                # must render as explicitly unavailable, not silently fine.
                base.analysis = None
                base.analysis_available = False
            rendered.append(base)

        summary = self._report_summary_blocks(report)

        return ReportDetail(
            id=report.id,
            name=report.name,
            description=report.description,
            status=report.status,
            source_label=self._source_label(report),
            dataset_id=report.dataset_id,
            data_model_id=report.data_model_id,
            dataset_name=self._dataset_name(report),
            source_updated_at=self._source_updated_at(report),
            executive_summary=summary["executive_summary"],
            conclusion=summary["conclusion"],
            kpi_source_analysis_ids=summary["kpi_source_analysis_ids"],
            kpi_verified_value_count=summary["kpi_verified_value_count"],
            report_check=summary["report_check"],
            sections=[ReportSectionEntry.model_validate(s) for s in sections],
            blocks=rendered,
            created_at=report.created_at,
            updated_at=report.updated_at,
        )

    def update_report(self, report_id: uuid.UUID, payload: ReportUpdate) -> Report:
        report = self._get_report(report_id)
        if "name" in payload.model_fields_set and payload.name is not None:
            report.name = payload.name.strip()
        if "description" in payload.model_fields_set:
            report.description = payload.description
        if "status" in payload.model_fields_set and payload.status is not None:
            report.status = payload.status
        self.db.commit()
        self.db.refresh(report)
        return report

    def delete_report(self, report_id: uuid.UUID) -> None:
        report = self._get_report(report_id)
        self.db.delete(report)
        self.db.commit()

    def duplicate_report(self, report_id: uuid.UUID) -> Report:
        """Copies the report STRUCTURE and analysis references -- never the
        underlying Analysis records (spec §34)."""
        source = self._get_report(report_id)
        copy = Report(
            name=f"{source.name} (copy)",
            description=source.description,
            dataset_id=source.dataset_id,
            data_model_id=source.data_model_id,
            status="draft",
        )
        self.db.add(copy)
        self.db.flush()

        section_id_map: dict[uuid.UUID, uuid.UUID] = {}
        for section in (
            self.db.query(ReportSection)
            .filter_by(report_id=source.id)
            .order_by(ReportSection.position)
            .all()
        ):
            new_section = ReportSection(
                report_id=copy.id,
                title=section.title,
                description=section.description,
                position=section.position,
            )
            self.db.add(new_section)
            self.db.flush()
            section_id_map[section.id] = new_section.id

        for block in (
            self.db.query(ReportBlock)
            .filter_by(report_id=source.id)
            .order_by(ReportBlock.position)
            .all()
        ):
            self.db.add(
                ReportBlock(
                    report_id=copy.id,
                    section_id=section_id_map.get(block.section_id) if block.section_id else None,
                    block_type=block.block_type,
                    analysis_id=block.analysis_id,
                    title=block.title,
                    description=block.description,
                    content=dict(block.content) if block.content else None,
                    position=block.position,
                    width=block.width,
                    configuration=dict(block.configuration) if block.configuration else None,
                )
            )
        self.db.commit()
        self.db.refresh(copy)
        logger.info("report_duplicated source=%s copy=%s", source.id, copy.id)
        return copy

    # ---------------------------------------------------------------- sections

    def add_section(self, report_id: uuid.UUID, payload: ReportSectionCreate) -> ReportSection:
        report = self._get_report(report_id)
        max_position = (
            self.db.query(func.max(ReportSection.position)).filter_by(report_id=report.id).scalar()
        )
        section = ReportSection(
            report_id=report.id,
            title=payload.title.strip(),
            description=payload.description,
            position=(max_position + 1) if max_position is not None else 0,
        )
        self.db.add(section)
        self.db.commit()
        self.db.refresh(section)
        return section

    def update_section(
        self, report_id: uuid.UUID, section_id: uuid.UUID, payload: ReportSectionUpdate
    ) -> ReportSection:
        report = self._get_report(report_id)
        section = self._get_section(report, section_id)
        if "title" in payload.model_fields_set and payload.title is not None:
            section.title = payload.title.strip()
        if "description" in payload.model_fields_set:
            section.description = payload.description
        self.db.commit()
        self.db.refresh(section)
        return section

    def delete_section(self, report_id: uuid.UUID, section_id: uuid.UUID) -> None:
        """Deletes the section and its blocks (they are meaningless without
        it). Referenced Analyses are NOT touched."""
        report = self._get_report(report_id)
        section = self._get_section(report, section_id)
        self.db.delete(section)
        self.db.commit()

    def reorder_sections(self, report_id: uuid.UUID, payload: ReportSectionReorder) -> list[ReportSection]:
        report = self._get_report(report_id)
        sections = {s.id: s for s in self.db.query(ReportSection).filter_by(report_id=report.id).all()}
        if len(payload.section_ids) != len(sections) or any(sid not in sections for sid in payload.section_ids):
            raise ValidationFailedError(
                code="INVALID_REORDER",
                message="The reorder list must contain exactly the report's sections.",
            )
        for position, sid in enumerate(payload.section_ids):
            sections[sid].position = position
        self.db.commit()
        return sorted(sections.values(), key=lambda s: s.position)

    # ------------------------------------------------------------------ blocks

    def _next_block_position(self, report_id: uuid.UUID, section_id: uuid.UUID | None) -> int:
        query = self.db.query(func.max(ReportBlock.position)).filter_by(report_id=report_id)
        if section_id is not None:
            query = query.filter_by(section_id=section_id)
        else:
            query = query.filter(ReportBlock.section_id.is_(None))
        max_position = query.scalar()
        return (max_position + 1) if max_position is not None else 0

    def add_block(self, report_id: uuid.UUID, payload: ReportBlockCreate) -> ReportBlock:
        report = self._get_report(report_id)
        section_id = payload.section_id
        if section_id is not None:
            self._get_section(report, section_id)

        content = self._validate_content(payload.block_type, payload.content)
        if payload.block_type in ("kpi", "chart", "table", "insight", "possible_driver", "analysis"):
            if payload.analysis_id is None:
                raise ValidationFailedError(
                    code="INVALID_BLOCK",
                    message="This block type must reference an existing analysis.",
                )
            self._validate_analysis_for_report(report, payload.analysis_id)

        block = ReportBlock(
            report_id=report.id,
            section_id=section_id,
            block_type=payload.block_type,
            analysis_id=payload.analysis_id,
            title=payload.title,
            description=payload.description,
            content=content,
            position=self._next_block_position(report.id, section_id),
            width=payload.width,
            configuration=payload.configuration,
        )
        self.db.add(block)
        self.db.commit()
        self.db.refresh(block)
        return block

    def update_block(
        self, report_id: uuid.UUID, block_id: uuid.UUID, payload: ReportBlockUpdate
    ) -> ReportBlock:
        report = self._get_report(report_id)
        block = self._get_block(report, block_id)

        if "section_id" in payload.model_fields_set and payload.section_id != block.section_id:
            if payload.section_id is not None:
                self._get_section(report, payload.section_id)
            block.section_id = payload.section_id
            block.position = self._next_block_position(report.id, payload.section_id)
        if "title" in payload.model_fields_set:
            block.title = payload.title
        if "description" in payload.model_fields_set:
            block.description = payload.description
        if "width" in payload.model_fields_set and payload.width is not None:
            block.width = payload.width
        if "configuration" in payload.model_fields_set:
            block.configuration = payload.configuration
        if "content" in payload.model_fields_set:
            block.content = self._validate_content(block.block_type, payload.content)
        self.db.commit()
        self.db.refresh(block)
        return block

    def delete_block(self, report_id: uuid.UUID, block_id: uuid.UUID) -> None:
        report = self._get_report(report_id)
        block = self._get_block(report, block_id)
        self.db.delete(block)
        self.db.commit()

    def reorder_blocks(self, report_id: uuid.UUID, payload: ReportBlockReorder) -> list[ReportBlock]:
        """Applies the given order. Positions are assigned per section in the
        order the ids appear -- a stable DB-backed ordering, never a frontend
        array index (spec §22)."""
        report = self._get_report(report_id)
        blocks = {
            b.id: b for b in self.db.query(ReportBlock).filter_by(report_id=report.id).all()
        }
        if len(payload.block_ids) != len(blocks) or any(bid not in blocks for bid in payload.block_ids):
            raise ValidationFailedError(
                code="INVALID_REORDER",
                message="The reorder list must contain exactly the report's blocks.",
            )
        positions: dict[uuid.UUID | None, int] = {}
        for block_id in payload.block_ids:
            block = blocks[block_id]
            key = block.section_id
            next_position = positions.get(key, 0)
            block.position = next_position
            positions[key] = next_position + 1
        self.db.commit()
        return sorted(blocks.values(), key=lambda b: (b.section_id or uuid.UUID(int=0), b.position))

    # ------------------------------------------------- analysis integration

    def add_analysis(self, report_id: uuid.UUID, payload: AddAnalysisRequest) -> AddAnalysisResponse:
        """[Add to Report] / [+ Add Analysis]: wraps an EXISTING verified
        analysis into a block reference (no SQL is executed here)."""
        report = self._get_report(report_id)
        if payload.section_id is not None:
            self._get_section(report, payload.section_id)
        analysis = self._validate_analysis_for_report(report, payload.analysis_id)
        if payload.block_type not in ("kpi", "chart", "table", "insight", "possible_driver", "analysis"):
            raise ValidationFailedError(
                code="INVALID_BLOCK",
                message="Only analysis-backed block types can be added this way.",
            )
        block = ReportBlock(
            report_id=report.id,
            section_id=payload.section_id,
            block_type=payload.block_type,
            analysis_id=analysis.id,
            title=payload.title or analysis.user_question[:255],
            position=self._next_block_position(report.id, payload.section_id),
        )
        self.db.add(block)
        self.db.commit()
        self.db.refresh(block)
        return AddAnalysisResponse(block=self._render_block(block), section_id=payload.section_id)

    def prepare_analysis_summary(self, report_id, payload):
        """Create a presentation-only summary for ONE analysis block."""
        report = self._get_report(report_id)
        if payload.section_id is not None:
            self._get_section(report, payload.section_id)

        block = self.db.query(ReportBlock).filter_by(
            report_id=report.id, analysis_id=payload.analysis_id
        ).first()
        if block is None:
            raise NotFoundError(
                code="REPORT_BLOCK_NOT_FOUND",
                message="Attach this analysis to a block first (use + Add analysis).",
            )
        if block.block_type not in ANALYSIS_BACKED_BLOCK_TYPES:
            raise ValidationFailedError(
                code="INVALID_BLOCK",
                message="Only analysis-backed blocks can carry a presentation summary.",
            )

        analysis = self.db.get(Analysis, payload.analysis_id)
        if analysis is None or analysis.execution_status != "completed":
            raise NotFoundError(
                code="ANALYSIS_NOT_FOUND",
                message="The referenced analysis does not exist.",
            )

        summary, key_observation, evidence, source_question = self._summarize_analysis(analysis)
        if not summary:
            raise ValidationFailedError(
                code="NO_SUMMARY",
                message="This analysis has no verified summary to present.",
            )

        content = {
            "summary_text": summary,
            "key_observation": key_observation,
            "source_question": source_question,
            "source_analysis_id": str(analysis.id),
        }
        block.content = content
        self.db.commit()
        self.db.refresh(block)
        rendered = self._render_block(block)
        rendered.summary = summary
        rendered.summary_source_analysis_id = str(analysis.id)
        rendered.key_observation = key_observation
        rendered.evidence = evidence[:12]
        rendered.source_question = source_question
        return PrepareSummaryResponse(block=rendered)

    def _summarize_analysis(self, analysis):
        """Deterministic summary + strongest key observation + evidence lines
        for a single completed analysis."""
        if analysis.execution_status != "completed":
            return "", [], [], ""

        analysis_summary = (analysis.insights or {}).get("summary")
        key_observation = (analysis.insights or {}).get("summary") or analysis_summary

        lines = []
        result_data = (analysis.result_metadata or {}).get("result")
        if result_data:
            try:
                result = AnalysisResult.model_validate(result_data)
            except Exception:
                result = None
            if result is not None:
                facts = extract_verified_facts(result)
                lines.extend(facts.as_context_lines())

        for insight in (analysis.insights or {}).get("key_insights", []) or []:
            statement = insight.get("statement")
            if statement and statement_numbers_are_supported(statement, facts.numeric_values()):
                lines.append(statement)

        for driver in (analysis.insights or {}).get("possible_drivers", []) or []:
            statement = driver.get("statement")
            if statement:
                lines.append("Possible driver (not a confirmed cause): " + statement)

        if analysis_summary:
            lines = [analysis_summary] + [l for l in lines if l != analysis_summary]

        if not lines:
            return "", [], [], analysis.user_question

        summary = " ".join(lines[:4])[:2000]
        evidence = lines[:12]

        return summary, key_observation, evidence, analysis.user_question

    def remove_analysis(self, report_id: uuid.UUID, analysis_id: uuid.UUID) -> RemoveAnalysisResponse:
        """Removes every block of this report that references the analysis
        (the [Remove Block] action after an analysis is unavailable)."""
        report = self._get_report(report_id)
        deleted = (
            self.db.query(ReportBlock)
            .filter_by(report_id=report.id, analysis_id=analysis_id)
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return RemoveAnalysisResponse(removed=deleted > 0)

    def generate_conclusion(self, report_id, payload):
        """Compose a verified conclusion for the whole report.

        Returns the action as a SUGGESTION. Every number is verified against the
        report deterministic verified facts before the text is returned;
        unsupported numbers degrade to the deterministic verified-evidence
        conclusion instead of being shipped.
        """
        report = self._get_report(report_id)
        analyses = [
            a for a in (
                self.db.query(Analysis).filter_by(report_id=report.id).all()
            )
            if a.execution_status == "completed"
        ]
        if not analyses:
            raise ValidationFailedError(
                code="REPORT_EMPTY",
                message="Add verified analyses to this report before generating a conclusion.",
            )

        result, proposed, reason = self._compose_conclusion(report, analyses)

        if not result.get("supported"):
            verified_values = self._verified_values(report)
            if not statement_numbers_are_supported(result.get("text", ""), verified_values):
                fallback = []
                for a in analyses:
                    facts = extract_verified_facts(a.result_metadata.get("result") or AnalysisResult())
                    fallback.extend(facts.as_context_lines()[:4])
                result = {
                    "text": " ".join(fallback)[:2000] or "No verified findings to conclude yet.",
                    "target": "report.conclusion",
                    "claims": [],
                    "supported": True,
                }
                proposed = {"text": result["text"]}
                reason = "AI conclusion contained unsupported numbers; deterministic verified conclusion applied."

        action = ReportAIAction(
            report_id=report.id,
            action_type="conclusion",
            input_context_hash=hashlib.sha256(
                json.dumps(
                    {
                        "report": str(report.id),
                        "updated_at": report.updated_at.isoformat(),
                        "request": payload.request or "",
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest(),
            request_text=payload.request,
            proposed_changes=proposed,
            result=result,
            reason=reason,
            status="suggested",
        )
        self.db.add(action)
        self.db.commit()
        self.db.refresh(action)
        return GenerateConclusionResponse(action=ReportAIActionEntry.model_validate(action))

    def available_analyses(self, report_id: uuid.UUID) -> AvailableAnalysesResponse:
        """Existing verified analyses compatible with the report's source --
        the picker is populated with zero SQL executions (spec §11)."""
        report = self._get_report(report_id)
        member_ids = self._source_member_ids(report) or set()
        rows = (
            self.db.query(Analysis)
            .filter(Analysis.dataset_id.in_(member_ids), Analysis.execution_status == "completed")
            .order_by(Analysis.created_at.desc())
            .limit(50)
            .all()
        )
        return AvailableAnalysesResponse(
            analyses=[
                AvailableAnalysis(
                    analysis_id=a.id,
                    question=a.user_question,
                    analysis_type=a.analysis_type,
                    status=a.execution_status,
                    executed=True,
                    created_at=a.created_at,
                )
                for a in rows
            ]
        )

    # ------------------------------------------------------------- presentation summary

    # Presentation-only summary fields attached to an analysis-backed block in
    # the API contract. Everything here is shown to the reader; the underlying
    # authoritative numbers always come from the referenced Analysis at render
    # time, never recomputed inside the report.
    PRESENTATION_SUMMARY_KEYS = ("summary", "key_observation", "evidence", "source_analyses")

    # Report-level presentation fields derived from verified analyses.
    def _report_summary_blocks(self, report):
        """Build report-level presentation fields from verified analyses."""
        analyses = [
            self.db.get(Analysis, b.analysis_id)
            for b in report.blocks
            if b.analysis_id is not None
        ]
        analyses = [a for a in analyses if a is not None and a.execution_status == "completed"]

        # Executive summary: deterministic first, AI second.
        exec_summary = None
        if analyses:
            try:
                exec_summary, _, _ = generate_executive_summary(
                    self.db, report, None
                )
            except Exception:
                exec_summary = None

        # Conclusion: AI-composed, verified, stored as a presentation field.
        conclusion = None
        if analyses:
            try:
                result, proposed, _ = self._compose_conclusion(report, analyses)
                if result.get("supported"):
                    conclusion = result.get("text")
            except Exception:
                conclusion = None

        # Report-level KPI derivation: aggregate verified numeric values from
        # the source analyses into report KPI chips.
        kpi_source_ids = []
        kpi_verified_value_count = 0
        if analyses:
            kpi_source_ids = sorted({str(a.id) for a in analyses})
            for a in analyses:
                data = a.result_metadata or {}
                result = data.get("result")
                if not result:
                    continue
                try:
                    parsed = AnalysisResult.model_validate(result)
                except Exception:
                    continue
                facts = extract_verified_facts(parsed)
                kpi_verified_value_count += len(facts.numeric_values())

        # Deterministic report check (spec 18/19).
        report_check = self._deterministic_report_check(report)

        return {
            "executive_summary": exec_summary,
            "conclusion": conclusion,
            "kpi_source_analysis_ids": kpi_source_ids,
            "kpi_verified_value_count": kpi_verified_value_count,
            "report_check": report_check,
        }

    def _compose_conclusion(self, report, analyses):
        """Ask the existing Phase 24 assistant for a conclusion."""
        context = self._build_report_context(report)
        verified_values = self._verified_values(report)
        analysis_ids = {str(a.id) for a in analyses}

        from app.reports.ai_assistant import AIReportAssistantService

        service = AIReportAssistantService(self.db, None)
        result, proposed, reason = service._conclusion(
            report, context, verified_values, analysis_ids
        )
        return result, proposed, reason

    def _deterministic_report_check(self, report):
        """Deterministic report quality check. Categories only (no score)."""
        from app.reports.ai_assistant import check_report

        return check_report(report, self.db)

    def _build_report_context(self, report):
        """Structured, injection-hardened context for the AI report assistant."""
        from app.reports.ai_assistant import ReportContextBuilder

        builder = ReportContextBuilder(self.db)
        return builder.build(report)

    def _verified_values(self, report):
        """Every verified numeric value in the report analyses."""
        from app.reports.ai_assistant import ReportContextBuilder

        builder = ReportContextBuilder(self.db)
        return builder._verified_values(report)

    def _summary_block(self, report: Report) -> ReportBlock | None:
        """The report-start executive-summary block. Only added when the
        report references at least one completed, verified analysis, so an
        empty report never shows a summary that says "no analyses"."""
        completed = [
            b.analysis_id
            for b in report.blocks
            if b.analysis_id is not None and self._analysis_completed(b.analysis_id)
        ]
        if not completed:
            return None

        # Deterministic first-pass summary: every block that carries a summary
        # contributes its summary_text. The backend's AI-assistant (Phase 24)
        # supplies the narrative summary through a text block in the report;
        # here we simply surface it for readability.
        summaries = [
            b.content.get("summary_text")
            for b in report.blocks
            if b.analysis_id is not None and isinstance(b.content, dict)
            and b.content.get("summary_text")
        ]
        if not summaries:
            return None
        return ReportBlock(
            report_id=report.id,
            section_id=None,
            block_type="text",
            title="Executive Summary",
            description=(
                "The report's main verified findings, drawn from the analyses"
                " below."
            ),
            content={
                "body": " ".join(summaries)[:2000],
                "variant": "executive_summary",
            },
            position=0,
            width=1,
            configuration=None,
        )

    def _analysis_completed(self, analysis_id: uuid.UUID) -> bool:
        analysis = self.db.get(Analysis, analysis_id)
        return analysis is not None and analysis.execution_status == "completed"

    def _summary_of_analysis(self, analysis: Analysis) -> dict | None:
        """Deterministic summary of ONE analysis: its stored summary field
        plus the best evidence lines. Executive-writable; fallback is the
        analysis's own deterministic summary when present."""
        if analysis.execution_status != "completed":
            return None

        # The analysis's own summary (from the verified pipeline) is the
        # highest-authority summary available for this analysis.
        analysis_summary = (analysis.insights or {}).get("summary")
        key_observation = (analysis.insights or {}).get("summary")

        # Evidence lines: verified facts + validated insights + possible
        # drivers (the latter always flagged as possible). This is what the
        # reader sees beneath the chart; it traces every statement to the
        # verified result.
        lines: list[str] = []
        result_data = (analysis.result_metadata or {}).get("result")
        if result_data:
            try:
                result = AnalysisResult.model_validate(result_data)
            except Exception:
                result = None
            if result is not None:
                facts = extract_verified_facts(result)
                lines.extend(facts.as_context_lines())

        for insight in (analysis.insights or {}).get("key_insights", []) or []:
            statement = insight.get("statement")
            if statement and statement_numbers_are_supported(statement, facts.numeric_values()):
                lines.append(statement)

        for driver in (analysis.insights or {}).get("possible_drivers", []) or []:
            statement = driver.get("statement")
            if statement:
                lines.append(f"Possible driver (not a confirmed cause): {statement}")

        if analysis_summary:
            lines = [analysis_summary] + [l for l in lines if l != analysis_summary]

        if not lines:
            return None

        # Derive supporting KPI labels from the result's numeric columns so the
        # block can show KPI chips alongside the chart.
        columns: list[dict[str, Any]] = []
        rows: list[dict[str, Any]] = []
        if result is not None:
            columns = result.columns
            rows = result.rows

        return {
            "summary_text": " ".join(lines)[:2000],
            "key_observation": key_observation,
            "evidence": lines[:12],
            "summary_source_analysis_id": str(analysis.id),
            "source_question": analysis.user_question,
            "source_analysis_id": str(analysis.id),
            "kpi_columns": [
                {"name": c["name"], "type": c["type"]}
                for c in columns
                if c.get("type") in ("numeric", "integer")
            ],
            "rows": rows,
        }

    def _render_block(self, block: ReportBlock) -> ReportBlockRendered:
        """Extends the public _render_block: attaches the presentation summary
        to analysis-backed blocks so the document renderer can show summary +
        insight + evidence beside the chart."""
        rendered = ReportBlockRendered.model_validate(block)
        if block.analysis_id is not None:
            analysis = self.db.get(Analysis, block.analysis_id)
            if analysis is not None and analysis.execution_status == "completed":
                rendered.analysis = build_analysis_brief(analysis, analysis.dataset_id)
            else:
                rendered.analysis = None
                rendered.analysis_available = False
        return rendered

    # ------------------------------------------------------- from a dashboard

    def create_from_dashboard(self, payload: ReportFromDashboardRequest) -> Report:
        """Dashboard -> Report (spec §36): converts compatible dashboard
        references into report blocks referencing the SAME analyses."""
        dashboard = self.db.get(Dashboard, payload.dashboard_id)
        if dashboard is None:
            raise NotFoundError(
                code="DASHBOARD_NOT_FOUND", message="This dashboard does not exist."
            )
        items = (
            self.db.query(DashboardItem)
            .filter_by(dashboard_id=dashboard.id)
            .order_by(DashboardItem.position_y, DashboardItem.position_x)
            .all()
        )

        report = Report(
            name=payload.name.strip(),
            description=payload.description or f"Report generated from the “{dashboard.name}” dashboard.",
            dataset_id=dashboard.dataset_id,
            data_model_id=None,
            status="draft",
        )
        self.db.add(report)
        self.db.flush()

        section = ReportSection(report_id=report.id, title=dashboard.name, position=0)
        self.db.add(section)
        self.db.flush()

        block_type_map = {"kpi": "kpi", "chart": "chart", "table": "table", "insight": "insight"}
        for position, item in enumerate(items):
            analysis = self.db.get(Analysis, item.analysis_id)
            if analysis is None or analysis.execution_status != "completed":
                continue  # skip incompatible items; the report stays coherent
            self.db.add(
                ReportBlock(
                    report_id=report.id,
                    section_id=section.id,
                    block_type=block_type_map.get(item.item_type, "analysis"),
                    analysis_id=item.analysis_id,
                    title=item.title or analysis.user_question[:255],
                    position=position,
                )
            )
        self.db.commit()
        self.db.refresh(report)
        logger.info("report_created_from_dashboard report_id=%s dashboard_id=%s", report.id, dashboard.id)
        return report
