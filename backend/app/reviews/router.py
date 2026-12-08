"""Human evaluation API. Thin router; rules live in ``ReviewService``.

Every route reuses the same API-key and workspace-access dependencies as the
rest of Souly. The nested routes carry ``analysis_id``, which
``require_workspace_access`` already resolves to the analysis' dataset workspace
before the body runs, so a foreign analysis is a 404 and never a 403 oracle.

There is no AI provider dependency anywhere in this module.
"""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.auth import current_auth
from app.authorization import (
    assert_analysis_access,
    current_workspace_id,
    is_guest_principal,
    require_account,
    require_workspace_access,
)
from app.dependencies import get_db, require_api_key
from app.reviews.schemas import (
    CorrectnessBreakdown,
    HumanEvaluationCreate,
    HumanEvaluationDetail,
    HumanEvaluationListResponse,
    HumanEvaluationSummary,
    PendingReviewListResponse,
)
from app.reviews.service import ReviewService, evaluation_detail
from app.utils.errors import SoulyError

router = APIRouter(
    prefix="/analysis",
    tags=["evaluations"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)

library_router = APIRouter(
    prefix="/evaluations",
    tags=["evaluations"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)


def _reviewer() -> tuple[uuid.UUID, str | None]:
    """The verified reviewer id and role. Never taken from the request body."""
    context = current_auth()
    if context.user is None or context.workspace_id is None:
        raise SoulyError(
            code="UNAUTHORIZED",
            message="Sign in to a workspace to review analyses.",
            status_code=401,
        )
    return context.user.id, context.role


@router.post(
    "/{analysis_id}/evaluations",
    response_model=HumanEvaluationDetail,
    status_code=201,
)
def submit_evaluation(
    analysis_id: uuid.UUID,
    payload: HumanEvaluationCreate,
    response: Response,
    db: Session = Depends(get_db),
) -> HumanEvaluationDetail:
    """Submit one review. A replayed submission token returns the stored row."""
    require_account("Reviews")
    reviewer_id, role = _reviewer()
    analysis = assert_analysis_access(db, analysis_id, "editor")
    reviewer = current_auth().user
    assert reviewer is not None  # _reviewer() guarantees it

    service = ReviewService(db)
    row, created = service.submit(
        analysis=analysis,
        reviewer=reviewer,
        reviewer_role=role,
        payload=payload,
    )
    if not created:
        # Idempotent replay: same token, same reviewer, same analysis.
        response.status_code = 200
    return evaluation_detail(row)


@router.get("/{analysis_id}/evaluations", response_model=HumanEvaluationListResponse)
def list_analysis_evaluations(
    analysis_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> HumanEvaluationListResponse:
    assert_analysis_access(db, analysis_id, "viewer")
    rows = ReviewService(db).list_for_analysis(analysis_id)
    return HumanEvaluationListResponse(evaluations=[evaluation_detail(row) for row in rows])


@router.get(
    "/{analysis_id}/evaluations/{evaluation_id}",
    response_model=HumanEvaluationDetail,
)
def get_analysis_evaluation(
    analysis_id: uuid.UUID,
    evaluation_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> HumanEvaluationDetail:
    assert_analysis_access(db, analysis_id, "viewer")
    return evaluation_detail(ReviewService(db).get(analysis_id, evaluation_id))


@library_router.get("", response_model=HumanEvaluationListResponse)
def list_evaluations(
    mine: bool = False,
    correctness: Literal["correct", "partially_correct", "incorrect", "cannot_determine"]
    | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> HumanEvaluationListResponse:
    """Workspace review library. A guest has no workspace, so it sees nothing."""
    if is_guest_principal():
        return HumanEvaluationListResponse(evaluations=[])
    workspace_id = current_workspace_id()
    if workspace_id is None:
        return HumanEvaluationListResponse(evaluations=[])
    context = current_auth()
    rows = ReviewService(db).list_workspace(
        workspace_id=workspace_id,
        reviewer_id=context.user_id,
        mine=mine,
        correctness=correctness,
        limit=limit,
        offset=offset,
    )
    return HumanEvaluationListResponse(evaluations=[evaluation_detail(row) for row in rows])


@library_router.get("/pending", response_model=PendingReviewListResponse)
def list_pending_reviews(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PendingReviewListResponse:
    """Completed workspace analyses the caller has not reviewed yet."""
    if is_guest_principal():
        return PendingReviewListResponse(analyses=[])
    workspace_id = current_workspace_id()
    if workspace_id is None:
        return PendingReviewListResponse(analyses=[])
    return PendingReviewListResponse(
        analyses=ReviewService(db).pending(
            workspace_id=workspace_id,
            reviewer_id=current_auth().user_id,
            limit=limit,
        )
    )


@library_router.get("/summary", response_model=HumanEvaluationSummary)
def evaluation_summary(db: Session = Depends(get_db)) -> HumanEvaluationSummary:
    if is_guest_principal():
        workspace_id = None
    else:
        workspace_id = current_workspace_id()
    if workspace_id is None:
        return HumanEvaluationSummary(
            total=0,
            correctness=CorrectnessBreakdown(),
            mean_quality_rating=None,
            reviewers=0,
            reviewed_analyses=0,
            completed_analyses=0,
            coverage=0.0,
            pending_for_reviewer=0,
        )
    return ReviewService(db).summary(
        workspace_id=workspace_id,
        reviewer_id=current_auth().user_id,
    )


__all__ = ["library_router", "router"]
