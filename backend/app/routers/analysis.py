import uuid

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.ai.analyst import AnalystService
from app.ai.provider import AIProvider, get_ai_provider
from app.authorization import (
    assert_dataset_access,
    current_guest_session_id,
    current_workspace_id,
    require_workspace_access,
)
from app.dependencies import get_db, require_api_key
from app.models import Analysis, Dataset
from app.schemas.analysis import AnalysisQueryRequest
from app.schemas.analysis_response import AnalysisResponse, RecentAnalysisEntry
from app.services.analysis_export_service import (
    EXPORT_MEDIA_TYPES,
    build_csv,
    build_xlsx,
    result_from_analysis,
)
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
    guest_session_id = current_guest_session_id()
    service = AnalystService(db, provider)
    analysis = await service.generate_analysis(payload.dataset_id, payload.question)
    if guest_session_id is not None:
        # Charged only once the analysis actually ran: a dataset that is not
        # ready, has no profile, or a provider outage must not spend a guest's
        # hourly allowance. The INSERT ... WHERE count < limit below still
        # guarantees the allowance can never be exceeded.
        from app.guest.service import consume_quota

        consume_quota(db, guest_session_id, "analysis")
        db.commit()
    dataset = db.get(Dataset, payload.dataset_id)
    return AnalysisResponseService().build(
        analysis, payload.dataset_id, dataset_name=dataset.name if dataset else None
    )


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
    dataset = db.get(Dataset, analysis.dataset_id)
    return AnalysisResponseService().build(
        analysis, analysis.dataset_id, dataset_name=dataset.name if dataset else None
    )


@router.get("/{analysis_id}/export")
def export_analysis(
    analysis_id: uuid.UUID,
    format: Literal["csv", "xlsx"] = Query(default="csv"),
    db: Session = Depends(get_db),
) -> Response:
    """Download the persisted result. This is a pure read: SQL is never run again."""
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise NotFoundError(
            code="ANALYSIS_NOT_FOUND",
            message="The requested analysis does not exist.",
        )
    result = result_from_analysis(analysis)
    content = build_csv(result) if format == "csv" else build_xlsx(result)
    filename = f"souly-analysis-{analysis.id}.{format}"
    return Response(
        content=content,
        media_type=EXPORT_MEDIA_TYPES[format],
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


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
    guest_session_id = current_guest_session_id()
    workspace_id = current_workspace_id()
    if guest_session_id is not None:
        query = query.filter(Dataset.guest_session_id == guest_session_id)
    elif workspace_id is not None:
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
