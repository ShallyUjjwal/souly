import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.ai.analyst import AnalystService
from app.ai.provider import AIProvider, get_ai_provider
from app.authorization import assert_dataset_access, current_workspace_id, require_workspace_access
from app.dependencies import get_db, require_api_key
from app.models import Analysis, Dataset
from app.schemas.analysis import AnalysisQueryRequest
from app.schemas.analysis_response import AnalysisResponse, RecentAnalysisEntry
from app.services.analysis_response_service import AnalysisResponseService
from app.utils.errors import NotFoundError

router = APIRouter(
    prefix="/analysis",
    tags=["analysis"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)


@router.post("/query", response_model=AnalysisResponse, status_code=201)
async def create_analysis_query(
    payload: AnalysisQueryRequest,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> AnalysisResponse:
    """Generates, validates, and (if valid) safely executes read-only SQL for a
    business question, then builds the final structured, evidence-backed
    response -- all in one request. The router stays thin: orchestration lives
    in AnalystService, response shaping lives in AnalysisResponseService."""
    assert_dataset_access(db, payload.dataset_id, "editor")
    service = AnalystService(db, provider)
    analysis = await service.generate_analysis(payload.dataset_id, payload.question)
    return AnalysisResponseService().build(analysis, payload.dataset_id)


@router.get("/{analysis_id}", response_model=AnalysisResponse)
def get_analysis(
    analysis_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> AnalysisResponse:
    """Returns a previously persisted analysis, reconstructed from its stored
    row and metadata -- the original SQL is never executed again.

    All execution states (completed, failed, running, needs_clarification, ...)
    are retrievable: `status` and the optional `error`/`clarification_question`
    fields tell the client how to render the record.
    """
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise NotFoundError(
            code="ANALYSIS_NOT_FOUND",
            message="The requested analysis does not exist.",
        )
    return AnalysisResponseService().build(analysis, analysis.dataset_id)


recent_router = APIRouter(
    tags=["analysis"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)


@recent_router.get("/analyses", response_model=list[RecentAnalysisEntry])
def list_recent_analyses(
    limit: int = Query(default=5, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[RecentAnalysisEntry]:
    """Newest-first navigation entries, newest analysis first. Only the fields
    needed to render a recent-analysis link are returned."""
    query = (
        db.query(Analysis.id, Analysis.user_question, Analysis.created_at)
        .join(Dataset, Dataset.id == Analysis.dataset_id)
    )
    workspace_id = current_workspace_id()
    if workspace_id is not None:
        query = query.filter(Dataset.workspace_id == workspace_id)
    rows = query.order_by(Analysis.created_at.desc()).limit(limit).all()
    return [
        RecentAnalysisEntry(
            analysis_id=row.id,
            question=row.user_question,
            created_at=row.created_at,
        )
        for row in rows
    ]
