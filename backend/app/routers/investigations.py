"""AI Analyst investigations API (Phase 25, §39). Thin router over
AnalystService + InvestigationRunner; the same API-key dependency and error
envelope as every other business endpoint.

Lifecycle endpoints mirror the agent state machine (§28):
create(draft) → plan(awaiting_approval) → approve+run(running → completed) —
with pause/resume/cancel as first-class, persisted transitions. Every analysis
a step produces is the existing verified pipeline; nothing here executes SQL
directly.
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai.provider import AIProvider, get_ai_provider
from app.analyst.schemas import (
    CreateDashboardFromInvestigationRequest,
    CreateDashboardFromInvestigationResponse,
    CreateReportFromInvestigationRequest,
    CreateReportFromInvestigationResponse,
    FollowUpRequest,
    InvestigationCreate,
    InvestigationDetail,
    InvestigationListResponse,
    InvestigationSummary,
    PlanPreview,
)
from app.analyst.service import AnalystService
from app.authorization import (
    assert_dataset_access,
    assert_model_access,
    current_workspace_id,
    is_guest_principal,
    require_account,
    require_workspace_access,
)
from app.dependencies import get_db, require_api_key
from app.utils.errors import ValidationFailedError

router = APIRouter(
    prefix="/investigations",
    tags=["investigations"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)


@router.post("", response_model=InvestigationSummary, status_code=201)
def create_investigation(payload: InvestigationCreate, db: Session = Depends(get_db)) -> InvestigationSummary:
    require_account("Investigations")
    if payload.dataset_id is not None:
        assert_dataset_access(db, payload.dataset_id, "editor")
    if payload.data_model_id is not None:
        assert_model_access(db, payload.data_model_id, "editor")
    service = AnalystService(db)
    return service.to_summary(service.create(payload))


@router.get("", response_model=InvestigationListResponse)
def list_investigations(db: Session = Depends(get_db)) -> InvestigationListResponse:
    if is_guest_principal():
        return InvestigationListResponse(investigations=[])
    service = AnalystService(db)
    return InvestigationListResponse(
        investigations=[
            service.to_summary(i) for i in service.list(current_workspace_id())
        ]
    )


@router.get("/{investigation_id}", response_model=InvestigationDetail)
def get_investigation(investigation_id: uuid.UUID, db: Session = Depends(get_db)) -> InvestigationDetail:
    from app.analyst.runner import InvestigationRunner

    service = AnalystService(db)
    investigation = service.get(investigation_id)
    return InvestigationRunner(db, None).build_detail(investigation)


@router.post("/{investigation_id}/plan", response_model=PlanPreview)
async def plan_investigation(
    investigation_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> PlanPreview:
    """AI generates + the backend validates the plan; the result is stored as
    steps and parked in awaiting_approval. Nothing executes yet (§9)."""
    from app.analyst.runner import InvestigationRunner

    service = AnalystService(db)
    investigation = service.get(investigation_id)
    investigation = await InvestigationRunner(db, provider).generate_plan(investigation)
    steps = sorted(investigation.steps, key=lambda s: s.position)
    from app.analyst.schemas import InvestigationStepEntry

    state = investigation.state or {}
    plan_goal = state.get("goal") or investigation.original_question
    return PlanPreview(
        investigation_id=investigation.id,
        goal=plan_goal,
        steps=[InvestigationStepEntry.model_validate(s) for s in steps],
        estimated_analyses=sum(1 for s in steps if s.step_type != "synthesis"),
    )


@router.post("/{investigation_id}/approve", response_model=InvestigationSummary)
def approve_investigation(
    investigation_id: uuid.UUID, db: Session = Depends(get_db)
) -> InvestigationSummary:
    """The user gate (§9): approval only validates the state transition; run
    happens via /run so the client controls request lifetime."""
    service = AnalystService(db)
    investigation = service.get(investigation_id)
    if investigation.status != "awaiting_approval":
        raise ValidationFailedError(
            code="INVESTIGATION_INVALID_STATE",
            message="Plan the investigation first; only an awaiting_approval investigation can be approved.",
        )
    return service.to_summary(investigation)


@router.post("/{investigation_id}/run", response_model=InvestigationDetail)
async def run_investigation(
    investigation_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> InvestigationDetail:
    """Executes pending steps + bounded adaptive follow-ups + synthesis
    through the existing verified pipeline. Synchronous by design: bounded by
    MAX_INVESTIGATION_RUNTIME_SECONDS, never free-running (§40/§48)."""
    from app.analyst.runner import InvestigationRunner

    service = AnalystService(db)
    investigation = service.get(investigation_id)
    if investigation.status not in ("awaiting_approval", "paused"):
        raise ValidationFailedError(
            code="INVESTIGATION_INVALID_STATE",
            message="Approve the plan (or resume) before running this investigation.",
        )
    if investigation.status == "awaiting_approval":
        steps = [s for s in investigation.steps if s.status == "pending"]
        if not steps:
            raise ValidationFailedError(
                code="INVESTIGATION_INVALID_STATE",
                message="This investigation has no planned steps to run.",
            )
    investigation = await InvestigationRunner(db, provider).run(investigation)
    return InvestigationRunner(db, provider).build_detail(investigation)


@router.post("/{investigation_id}/pause", response_model=InvestigationSummary)
def pause_investigation(investigation_id: uuid.UUID, db: Session = Depends(get_db)) -> InvestigationSummary:
    service = AnalystService(db)
    return service.to_summary(service.pause(service.get(investigation_id)))


@router.post("/{investigation_id}/resume", response_model=InvestigationDetail)
async def resume_investigation(
    investigation_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> InvestigationDetail:
    """Resumes from persisted state (§37): pending steps continue; completed
    analyses are never re-run."""
    from app.analyst.runner import InvestigationRunner

    service = AnalystService(db)
    investigation = service.resume(service.get(investigation_id))
    investigation = await InvestigationRunner(db, provider).run(investigation)
    return InvestigationRunner(db, provider).build_detail(investigation)


@router.post("/{investigation_id}/cancel", response_model=InvestigationSummary)
def cancel_investigation(investigation_id: uuid.UUID, db: Session = Depends(get_db)) -> InvestigationSummary:
    service = AnalystService(db)
    return service.to_summary(service.cancel(service.get(investigation_id)))


@router.get("/{investigation_id}/steps", response_model=list)
def list_steps(investigation_id: uuid.UUID, db: Session = Depends(get_db)):
    from app.analyst.schemas import InvestigationStepEntry

    service = AnalystService(db)
    investigation = service.get(investigation_id)
    return [
        InvestigationStepEntry.model_validate(s)
        for s in sorted(investigation.steps, key=lambda s: s.position)
    ]


@router.get("/{investigation_id}/findings", response_model=list)
def list_findings(investigation_id: uuid.UUID, db: Session = Depends(get_db)):
    from app.analyst.schemas import FindingEntry

    service = AnalystService(db)
    investigation = service.get(investigation_id)
    return [FindingEntry.model_validate(f) for f in (investigation.state or {}).get("findings", [])]


@router.post("/{investigation_id}/follow-up", response_model=InvestigationDetail)
async def follow_up(
    investigation_id: uuid.UUID,
    payload: FollowUpRequest,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> InvestigationDetail:
    """§20: a follow-up question becomes one more investigation step (origin
    follow_up) executed through the existing pipeline, retaining the full
    investigation context. Bounded by the same budgets."""
    service = AnalystService(db)
    investigation = service.get(investigation_id)
    if investigation.status not in ("completed", "paused", "failed"):
        raise ValidationFailedError(
            code="INVESTIGATION_INVALID_STATE",
            message="Wait for the investigation to finish before asking a follow-up.",
        )
    from app.analyst.schemas import AIPlanStep
    from app.analyst.runner import InvestigationRunner

    runner = InvestigationRunner(db, provider)
    plan_step = AIPlanStep(
        title=payload.question[:255],
        objective="User follow-up question.",
        step_type="analysis",
        question=payload.question,
        required_fields=[],
        depends_on=[],
    )
    await runner._reuse_or_enqueue(investigation, plan_step, origin="follow_up")
    detail = runner.build_detail(service.get(investigation_id))
    return detail


@router.post(
    "/{investigation_id}/create-report",
    response_model=CreateReportFromInvestigationResponse,
    status_code=201,
)
def create_report(
    investigation_id: uuid.UUID,
    payload: CreateReportFromInvestigationRequest,
    db: Session = Depends(get_db),
) -> CreateReportFromInvestigationResponse:
    service = AnalystService(db)
    investigation = service.get(investigation_id)
    result = service.create_report(investigation, payload.title)
    return CreateReportFromInvestigationResponse(**result)


@router.post(
    "/{investigation_id}/create-dashboard",
    response_model=CreateDashboardFromInvestigationResponse,
    status_code=201,
)
def create_dashboard(
    investigation_id: uuid.UUID,
    payload: CreateDashboardFromInvestigationRequest,
    db: Session = Depends(get_db),
) -> CreateDashboardFromInvestigationResponse:
    service = AnalystService(db)
    investigation = service.get(investigation_id)
    result = service.create_dashboard(investigation, payload.title)
    return CreateDashboardFromInvestigationResponse(**result)
