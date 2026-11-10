"""Reports API (Phase 21). Thin router: validation and rules live in
ReportService / ai_summary. Same API-key dependency as every other business
endpoint; same error envelope."""

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.ai.provider import AIProvider, get_optional_ai_provider
from app.authorization import (
    assert_dashboard_access,
    assert_dataset_access,
    assert_model_access,
    current_workspace_id,
    require_workspace_access,
)
from app.dependencies import get_db, require_api_key
from app.reports.schemas import (
    AddAnalysisRequest,
    GenerateSummaryRequest,
    GenerateSummaryResponse,
    AIActionRequest,
    AITextActionRequest,
    AIRewriteRequest,
    GenerateConclusionRequest,
    GenerateConclusionResponse,
    PrepareSummaryRequest,
    PrepareSummaryResponse,
    RemoveAnalysisResponse,
    AddAnalysisResponse,
    AvailableAnalysesResponse,
    ProposeStructureRequest,
    ProposeStructureResponse,
    ReportAIActionEntry,
    ReportAIActionListResponse,
    ReportAIApplyResponse,
    ReportBlockCreate,
    ReportBlockReorder,
    ReportBlockUpdate,
    ReportCreate,
    ReportDetail,
    AIActionReviewRequest,
    ReportFromDashboardRequest,
    ReportListResponse,
    ReportSectionCreate,
    ReportSectionEntry,
    ReportSectionReorder,
    ReportSectionUpdate,
    ReportSummary,
    ReportUpdate,
)
from app.reports.service import ReportService
from app.utils.errors import ValidationFailedError

router = APIRouter(
    prefix="/reports",
    tags=["reports"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)


@router.post("", response_model=ReportDetail, status_code=201)
def create_report(payload: ReportCreate, db: Session = Depends(get_db)) -> ReportDetail:
    if (payload.dataset_id is None) == (payload.data_model_id is None):
        raise ValidationFailedError(
            code="INVALID_REPORT_SOURCE",
            message="A report needs exactly one source: a dataset or a data model.",
        )
    if payload.dataset_id is not None:
        assert_dataset_access(db, payload.dataset_id, "editor")
    if payload.data_model_id is not None:
        assert_model_access(db, payload.data_model_id, "editor")
    service = ReportService(db)
    report = service.create_report(payload)
    return service.get_report_detail(report.id)


@router.get("", response_model=ReportListResponse)
def list_reports(db: Session = Depends(get_db)) -> ReportListResponse:
    return ReportListResponse(
        reports=ReportService(db).list_reports(current_workspace_id())
    )


@router.get("/{report_id}", response_model=ReportDetail)
def get_report(report_id: uuid.UUID, db: Session = Depends(get_db)) -> ReportDetail:
    return ReportService(db).get_report_detail(report_id)


@router.patch("/{report_id}", response_model=ReportDetail)
def update_report(
    report_id: uuid.UUID, payload: ReportUpdate, db: Session = Depends(get_db)
) -> ReportDetail:
    service = ReportService(db)
    service.update_report(report_id, payload)
    return service.get_report_detail(report_id)


@router.delete("/{report_id}", status_code=204)
def delete_report(report_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    ReportService(db).delete_report(report_id)
    return Response(status_code=204)


@router.post("/{report_id}/duplicate", response_model=ReportDetail, status_code=201)
def duplicate_report(report_id: uuid.UUID, db: Session = Depends(get_db)) -> ReportDetail:
    service = ReportService(db)
    copy = service.duplicate_report(report_id)
    return service.get_report_detail(copy.id)


# ------------------------------------------------------------------ sections


@router.post("/{report_id}/sections", response_model=ReportSectionEntry, status_code=201)
def add_section(
    report_id: uuid.UUID, payload: ReportSectionCreate, db: Session = Depends(get_db)
) -> ReportSectionEntry:
    section = ReportService(db).add_section(report_id, payload)
    return ReportSectionEntry.model_validate(section)


@router.patch("/{report_id}/sections/{section_id}", response_model=ReportSectionEntry)
def update_section(
    report_id: uuid.UUID,
    section_id: uuid.UUID,
    payload: ReportSectionUpdate,
    db: Session = Depends(get_db),
) -> ReportSectionEntry:
    section = ReportService(db).update_section(report_id, section_id, payload)
    return ReportSectionEntry.model_validate(section)


@router.delete("/{report_id}/sections/{section_id}", status_code=204)
def delete_section(
    report_id: uuid.UUID, section_id: uuid.UUID, db: Session = Depends(get_db)
) -> Response:
    ReportService(db).delete_section(report_id, section_id)
    return Response(status_code=204)


@router.post("/{report_id}/sections/reorder", response_model=list[ReportSectionEntry])
def reorder_sections(
    report_id: uuid.UUID, payload: ReportSectionReorder, db: Session = Depends(get_db)
) -> list[ReportSectionEntry]:
    sections = ReportService(db).reorder_sections(report_id, payload)
    return [ReportSectionEntry.model_validate(s) for s in sections]


# -------------------------------------------------------------------- blocks


@router.post("/{report_id}/blocks", response_model=ReportDetail, status_code=201)
def add_block(
    report_id: uuid.UUID, payload: ReportBlockCreate, db: Session = Depends(get_db)
) -> ReportDetail:
    """Returns the full detail so the builder canvas can append the block
    (with its analysis brief) without a second request."""
    service = ReportService(db)
    service.add_block(report_id, payload)
    return service.get_report_detail(report_id)


@router.patch("/{report_id}/blocks/{block_id}", response_model=ReportDetail)
def update_block(
    report_id: uuid.UUID,
    block_id: uuid.UUID,
    payload: ReportBlockUpdate,
    db: Session = Depends(get_db),
) -> ReportDetail:
    service = ReportService(db)
    service.update_block(report_id, block_id, payload)
    return service.get_report_detail(report_id)


@router.delete("/{report_id}/blocks/{block_id}", response_model=ReportDetail)
def delete_block(
    report_id: uuid.UUID, block_id: uuid.UUID, db: Session = Depends(get_db)
) -> ReportDetail:
    """Returns the remaining detail so the canvas can drop the block without
    a refetch."""
    service = ReportService(db)
    service.delete_block(report_id, block_id)
    return service.get_report_detail(report_id)


@router.post("/{report_id}/blocks/reorder", response_model=ReportDetail)
def reorder_blocks(
    report_id: uuid.UUID, payload: ReportBlockReorder, db: Session = Depends(get_db)
) -> ReportDetail:
    service = ReportService(db)
    service.reorder_blocks(report_id, payload)
    return service.get_report_detail(report_id)


# ------------------------------------------------------- analysis integration


@router.post("/{report_id}/analyses", response_model=AddAnalysisResponse, status_code=201)
def add_analysis(
    report_id: uuid.UUID, payload: AddAnalysisRequest, db: Session = Depends(get_db)
) -> AddAnalysisResponse:
    return ReportService(db).add_analysis(report_id, payload)    @router.post("/{report_id}/blocks/{block_id}/prepare-summary", response_model=PrepareSummaryResponse)
def prepare_analysis_summary(
    report_id: uuid.UUID,
    payload: PrepareSummaryRequest,
    db: Session = Depends(get_db),
) -> PrepareSummaryResponse:
    return ReportService(db).prepare_analysis_summary(report_id, payload)

@router.post("/{report_id}/conclusion", response_model=GenerateConclusionResponse)
async def generate_conclusion(
    report_id: uuid.UUID,
    payload: GenerateConclusionRequest,
    db: Session = Depends(get_db),
) -> GenerateConclusionResponse:
    service = ReportService(db)
    return service.generate_conclusion(report_id, payload)

@router.delete("/{report_id}/analyses/{analysis_id}", response_model=RemoveAnalysisResponse)
def remove_analysis(
    report_id: uuid.UUID, analysis_id: uuid.UUID, db: Session = Depends(get_db)
) -> RemoveAnalysisResponse:
    return ReportService(db).remove_analysis(report_id, analysis_id)


@router.get("/{report_id}/analyses", response_model=AvailableAnalysesResponse)
def available_analyses(
    report_id: uuid.UUID, db: Session = Depends(get_db)
) -> AvailableAnalysesResponse:
    """The report builder's analysis picker: existing verified records only,
    no SQL executed (spec §11)."""
    return ReportService(db).available_analyses(report_id)


# ------------------------------------------------------------ dashboard → report


@router.post("/from-dashboard", response_model=ReportDetail, status_code=201)
def create_from_dashboard(
    payload: ReportFromDashboardRequest, db: Session = Depends(get_db)
) -> ReportDetail:
    assert_dashboard_access(db, payload.dashboard_id, "editor")
    service = ReportService(db)
    report = service.create_from_dashboard(payload)
    return service.get_report_detail(report.id)


# ------------------------------------------------------------------ AI assist


@router.post("/{report_id}/generate-summary", response_model=GenerateSummaryResponse)
async def generate_summary(
    report_id: uuid.UUID,
    payload: GenerateSummaryRequest,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> GenerateSummaryResponse:
    """Optional AI executive summary. AI output is untrusted: every number is
    checked against deterministic verified facts before the text is stored;
    on failure the deterministic verified-evidence summary is used instead."""
    from app.models import ReportBlock
    from app.reports.ai_summary import generate_executive_summary

    service = ReportService(db)
    report = service._get_report(report_id)
    summary, _, labels = await generate_executive_summary(db, report, provider)

    section_id = payload.section_id
    if section_id is not None:
        service._get_section(report, section_id)
    block = ReportBlock(
        report_id=report.id,
        section_id=section_id,
        block_type="text",
        title="Executive Summary",
        content={"body": summary, "variant": "executive_summary"},
        position=service._next_block_position(report.id, section_id),
    )
    db.add(block)
    db.commit()
    db.refresh(block)
    return GenerateSummaryResponse(
        summary=summary, block_id=block.id, verified_values_used=labels
    )


@router.post("/{report_id}/propose-structure", response_model=ProposeStructureResponse)
async def propose_structure(
    report_id: uuid.UUID,
    payload: ProposeStructureRequest,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ProposeStructureResponse:
    """Optional AI structure proposal over existing verified analyses only.
    Nothing is persisted until the user accepts client-side; ids were already
    re-validated against the report's source."""
    from app.reports.ai_summary import propose_structure as propose

    service = ReportService(db)
    report = service._get_report(report_id)
    proposal, available = await propose(db, report, provider)
    return ProposeStructureResponse(proposal=proposal, available_analysis_count=available)


# ----------------------------------------------------- AI assistant (Phase 24)


@router.post("/{report_id}/ai/analyze", response_model=ReportAIActionEntry)
async def ai_analyze_report(
    report_id: uuid.UUID,
    payload: AIActionRequest,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ReportAIActionEntry:
    """Freeform assistant request. Always lands as a SUGGESTION -- the report
    is never modified by this endpoint."""
    from app.reports.ai_assistant import AIReportAssistantService

    service = ReportService(db)
    report = service._get_report(report_id)
    action = await AIReportAssistantService(db, provider).run_action(
        report, "assistant", request_text=payload.request, audience=payload.audience
    )
    return ReportAIActionEntry.model_validate(action)


@router.post("/{report_id}/ai/executive-summary", response_model=ReportAIActionEntry)
async def ai_executive_summary(
    report_id: uuid.UUID,
    payload: AITextActionRequest,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ReportAIActionEntry:
    from app.reports.ai_assistant import AIReportAssistantService

    service = ReportService(db)
    report = service._get_report(report_id)
    action = await AIReportAssistantService(db, provider).run_action(
        report, "executive_summary", request_text=payload.request
    )
    return ReportAIActionEntry.model_validate(action)


@router.post("/{report_id}/analysis-summary", response_model=ReportAIActionEntry)
async def analysis_summary(
    report_id: uuid.UUID,
    payload: AIActionRequest,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ReportAIActionEntry:
    """Generate a verified summary + insight + evidence for ONE analysis.

    Reuses the existing AI-assistant (Phase 24) so every cited number is
    checked against the analysis's deterministic verified facts before
    anything lands on the page. Without AI configured the deterministic
    verified-evidence summary is used instead. The result is a SUGGESTION
    (reviewed/suggested, never applied until the user approves it).
    """
    from app.insights.evidence import (
        extract_verified_facts,
        statement_numbers_are_supported,
    )
    from app.reports.ai_assistant import AIReportAssistantService
    from app.reports.ai_summary import _evidence_for_analyses

    service = ReportService(db)
    report = service._get_report(report_id)
    analysis = service._get_block(report, payload.request).analysis_id
    if analysis is None:
        raise ValidationFailedError(
            code="INVALID_BLOCK",
            message="Attach this block to an analysis first (use + Add analysis).",
        )
    # If payload.request is a non-empty question, use that as the prompt;
    # otherwise derive the summary from the anchored analysis.
    if payload.request and payload.request.strip():
        # Freeform "Summarize this analysis" request becomes a text action.
        action = await AIReportAssistantService(db, provider).run_action(
            report,
            "assistant",
            request_text=payload.request,
        )
        return ReportAIActionEntry.model_validate(action)

    analyses = {analysis}
    verified_lines, labels = _evidence_for_analyses(list(analyses))
    verified_values = []
    for a in list(analyses):
        result_data = (a.result_metadata or {}).get("result")
        if result_data:
            try:
                result = AnalysisResult.model_validate(result_data)
            except Exception:
                result = None
            if result is not None:
                verified_values.extend(extract_verified_facts(result).numeric_values())

    summary = _fallback_summary_text(analyses)
    # Deterministic gate: a drafted summary that cites an unsupported number
    # is rejected -- we ship the verified-evidence text instead (spec �14).
    if provider is not None:
        try:
            suggestion = await provider.generate_structured_output(
                system_prompt=(
                    "You are Souly's report-writing assistant. Write a short, "
                    "plain-business-sentence summary (2-4 sentences) of ONE "
                    "verified analysis. Use ONLY the numbers in the VERIFIED "
                    "EVIDENCE. Phrase insights as verified facts, and possible "
                    "drivers only as possibilities (never confirmed cause).\n"
                    "Return only: {summary}."
                ),
                user_prompt=f"REPORT: {report.name}\nVERIFIED EVIDENCE:\n" + "\n".join(verified_lines) + "\n\nWrite the summary.",
                response_model=type("S", (), {"summary": str})(),
            )
            if statement_numbers_are_supported(suggestion.summary, verified_values):
                summary = suggestion.summary.strip()
        except (_SUMMARY_FAILURE_TYPES):
            summary = _fallback_summary_text(analyses)

    # Build the evidence list visible to the reader (fact lines, validated
    # insights, possible drivers -- each tagged). The backend's AI assistant
    # has already verified claims server-side; here we surface them as
    # structured evidence.
    return ReportAIActionEntry(
        id=uuid.uuid4(),
        report_id=report_id,
        action_type="assistant",
        input_context_hash="",
        request_text=payload.request,
        proposed_changes={
            "summary": summary,
            "target": f"reports/{report_id}/blocks/analysis/{analysis}",
        },
        result={
            "summary": summary,
            "key_observation": (analyses[0].insights or {}).get("summary"),
            "evidence": verified_lines[:12],
            "source_question": analyses[0].user_question,
            "source_analysis_id": str(analyses[0].id),
        },
        reason=None,
        status="suggested",
        applied_at=None,
        reviewed_by=None,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


@router.post("/{report_id}/ai/conclusion", response_model=ReportAIActionEntry)
async def ai_conclusion(
    report_id: uuid.UUID,
    payload: AITextActionRequest,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ReportAIActionEntry:
    from app.reports.ai_assistant import AIReportAssistantService

    service = ReportService(db)
    report = service._get_report(report_id)
    action = await AIReportAssistantService(db, provider).run_action(
        report, "conclusion", request_text=payload.request
    )
    return ReportAIActionEntry.model_validate(action)


@router.post("/{report_id}/ai/rewrite", response_model=ReportAIActionEntry)
async def ai_rewrite(
    report_id: uuid.UUID,
    payload: AIRewriteRequest,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ReportAIActionEntry:
    from app.reports.ai_assistant import AIReportAssistantService

    service = ReportService(db)
    report = service._get_report(report_id)
    action = await AIReportAssistantService(db, provider).run_action(
        report, "rewrite", request_text=payload.request, audience=payload.audience
    )
    return ReportAIActionEntry.model_validate(action)


@router.post("/{report_id}/ai/restructure", response_model=ReportAIActionEntry)
async def ai_restructure(
    report_id: uuid.UUID,
    payload: AITextActionRequest,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ReportAIActionEntry:
    from app.reports.ai_assistant import AIReportAssistantService

    service = ReportService(db)
    report = service._get_report(report_id)
    action = await AIReportAssistantService(db, provider).run_action(report, "restructure")
    return ReportAIActionEntry.model_validate(action)


@router.post("/{report_id}/ai/missing-analysis", response_model=ReportAIActionEntry)
async def ai_missing_analysis(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ReportAIActionEntry:
    from app.reports.ai_assistant import AIReportAssistantService

    service = ReportService(db)
    report = service._get_report(report_id)
    action = await AIReportAssistantService(db, provider).run_action(report, "missing_analysis")
    return ReportAIActionEntry.model_validate(action)


@router.post("/{report_id}/ai/check", response_model=ReportAIActionEntry)
async def ai_check_report(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_optional_ai_provider),
) -> ReportAIActionEntry:
    """Report quality check. Works WITHOUT AI (deterministic); AI observations
    are additive when a provider is configured."""
    from app.reports.ai_assistant import AIReportAssistantService

    service = ReportService(db)
    report = service._get_report(report_id)
    action = await AIReportAssistantService(db, provider).run_action(report, "check")
    return ReportAIActionEntry.model_validate(action)


@router.get("/{report_id}/ai/actions", response_model=ReportAIActionListResponse)
def list_ai_actions(
    report_id: uuid.UUID,
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ReportAIActionListResponse:
    from app.reports.ai_action_service import AIReportActionService

    service = ReportService(db)
    report = service._get_report(report_id)
    rows = AIReportActionService(db).list_actions(report, status=status)
    return ReportAIActionListResponse(actions=[ReportAIActionEntry.model_validate(a) for a in rows])


@router.post("/{report_id}/ai/actions/{action_id}/apply", response_model=ReportAIApplyResponse)
def apply_ai_action(
    report_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: AIActionReviewRequest,
    db: Session = Depends(get_db),
) -> ReportAIApplyResponse:
    """Applies a suggested action through the EXISTING report services
    (re-validated against the current report state). Rejected/stale proposals
    fail cleanly -- they never half-apply."""
    from app.reports.ai_action_service import AIReportActionService

    service = ReportService(db)
    report = service._get_report(report_id)
    applied = AIReportActionService(db).apply(report, action_id, payload.reviewed_by)
    return ReportAIApplyResponse(applied=applied, report=service.get_report_detail(report_id))


@router.post("/{report_id}/ai/actions/{action_id}/dismiss", response_model=ReportAIActionEntry)
def dismiss_ai_action(
    report_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: AIActionReviewRequest,
    db: Session = Depends(get_db),
) -> ReportAIActionEntry:
    from app.reports.ai_action_service import AIReportActionService

    service = ReportService(db)
    report = service._get_report(report_id)
    action = AIReportActionService(db).dismiss(report, action_id, payload.reviewed_by)
    return ReportAIActionEntry.model_validate(action)
