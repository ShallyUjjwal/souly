"""Human-evaluation rules.

The service owns everything the router must not trust: reviewer identity,
workspace derivation, completed-only eligibility, duplicate prevention and the
token-replay path. It never writes to ``analyses`` and never touches judge
artifacts.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Analysis, Dataset, HumanEvaluation, User
from app.models.review import HUMAN_RUBRIC_VERSION
from app.reviews.schemas import (
    CorrectnessBreakdown,
    HumanEvaluationCreate,
    HumanEvaluationDetail,
    HumanEvaluationSummary,
    PendingReviewEntry,
    ReviewerSummary,
)
from app.utils.errors import NotFoundError, SoulyError


def _conflict(code: str, message: str, *, details: dict | None = None) -> SoulyError:
    return SoulyError(code=code, message=message, status_code=409, details=details)


class ReviewService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ write

    def submit(
        self,
        *,
        analysis: Analysis,
        reviewer: User,
        reviewer_role: str | None,
        payload: HumanEvaluationCreate,
    ) -> tuple[HumanEvaluation, bool]:
        """Create one evaluation. Returns ``(row, created)``.

        A repeated ``submission_token`` replays the stored row; a different
        token for the same reviewer/analysis is a conflict, never an update.
        """
        if analysis.execution_status != "completed":
            raise _conflict(
                "ANALYSIS_NOT_REVIEWABLE",
                "Only a completed analysis can be evaluated.",
            )

        replay = (
            self.db.query(HumanEvaluation)
            .filter(HumanEvaluation.submission_token == payload.submission_token)
            .one_or_none()
        )
        if replay is not None:
            if replay.analysis_id != analysis.id or replay.reviewer_user_id != reviewer.id:
                raise _conflict(
                    "SUBMISSION_TOKEN_CONFLICT",
                    "That submission token was already used for another evaluation.",
                )
            return replay, False

        duplicate = (
            self.db.query(HumanEvaluation)
            .filter(
                HumanEvaluation.analysis_id == analysis.id,
                HumanEvaluation.reviewer_user_id == reviewer.id,
            )
            .one_or_none()
        )
        if duplicate is not None:
            raise _conflict(
                "ALREADY_REVIEWED",
                "You have already evaluated this analysis.",
                details={"evaluation_id": str(duplicate.id)},
            )

        workspace_id = self.workspace_id_for(analysis)
        row = HumanEvaluation(
            analysis_id=analysis.id,
            workspace_id=workspace_id,
            reviewer_user_id=reviewer.id,
            reviewer_role=reviewer_role,
            correctness=payload.correctness,
            quality_rating=payload.quality_rating,
            feedback=payload.feedback,
            rubric_version=payload.rubric_version or HUMAN_RUBRIC_VERSION,
            submission_token=payload.submission_token,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row, True

    def workspace_id_for(self, analysis: Analysis) -> uuid.UUID:
        """The workspace root of an analysis: always via its dataset."""
        dataset = self.db.get(Dataset, analysis.dataset_id)
        workspace_id = dataset.workspace_id if dataset is not None else None
        if workspace_id is None:
            raise _conflict(
                "WORKSPACE_REQUIRED",
                "Reviews are stored per workspace. Sign in to a workspace to review this analysis.",
            )
        return workspace_id

    # ------------------------------------------------------------------- read

    def list_for_analysis(self, analysis_id: uuid.UUID) -> list[HumanEvaluation]:
        return (
            self.db.query(HumanEvaluation)
            .filter(HumanEvaluation.analysis_id == analysis_id)
            .order_by(HumanEvaluation.created_at.desc())
            .all()
        )

    def get(self, analysis_id: uuid.UUID, evaluation_id: uuid.UUID) -> HumanEvaluation:
        row = (
            self.db.query(HumanEvaluation)
            .filter(
                HumanEvaluation.id == evaluation_id,
                HumanEvaluation.analysis_id == analysis_id,
            )
            .one_or_none()
        )
        if row is None:
            raise NotFoundError(
                code="EVALUATION_NOT_FOUND",
                message="The requested evaluation does not exist.",
            )
        return row

    def list_workspace(
        self,
        *,
        workspace_id: uuid.UUID,
        reviewer_id: uuid.UUID | None = None,
        mine: bool = False,
        correctness: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[HumanEvaluation]:
        query = self.db.query(HumanEvaluation).filter(
            HumanEvaluation.workspace_id == workspace_id
        )
        if mine and reviewer_id is not None:
            query = query.filter(HumanEvaluation.reviewer_user_id == reviewer_id)
        if correctness is not None:
            query = query.filter(HumanEvaluation.correctness == correctness)
        return (
            query.order_by(HumanEvaluation.created_at.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )

    def pending(
        self,
        *,
        workspace_id: uuid.UUID,
        reviewer_id: uuid.UUID | None,
        limit: int = 20,
    ) -> list[PendingReviewEntry]:
        """Completed analyses in the workspace this reviewer has not evaluated."""
        query = (
            self.db.query(Analysis, Dataset.name)
            .join(Dataset, Dataset.id == Analysis.dataset_id)
            .filter(
                Dataset.workspace_id == workspace_id,
                Analysis.execution_status == "completed",
            )
        )
        if reviewer_id is not None:
            reviewed = select(HumanEvaluation.analysis_id).where(
                HumanEvaluation.reviewer_user_id == reviewer_id
            )
            query = query.filter(~Analysis.id.in_(reviewed))
        rows = query.order_by(Analysis.created_at.desc()).limit(limit).all()
        return [
            PendingReviewEntry(
                analysis_id=analysis.id,
                dataset_id=analysis.dataset_id,
                dataset_name=dataset_name,
                question=analysis.user_question,
                analysis_type=analysis.analysis_type,
                created_at=analysis.created_at,
            )
            for analysis, dataset_name in rows
        ]

    def summary(
        self,
        *,
        workspace_id: uuid.UUID,
        reviewer_id: uuid.UUID | None,
    ) -> HumanEvaluationSummary:
        base = self.db.query(HumanEvaluation).filter(
            HumanEvaluation.workspace_id == workspace_id
        )
        total = base.count()
        counts = dict(
            self.db.query(HumanEvaluation.correctness, func.count())
            .filter(HumanEvaluation.workspace_id == workspace_id)
            .group_by(HumanEvaluation.correctness)
            .all()
        )
        mean_rating = (
            self.db.query(func.avg(HumanEvaluation.quality_rating))
            .filter(HumanEvaluation.workspace_id == workspace_id)
            .scalar()
        )
        reviewers = (
            self.db.query(func.count(func.distinct(HumanEvaluation.reviewer_user_id)))
            .filter(HumanEvaluation.workspace_id == workspace_id)
            .scalar()
        ) or 0
        reviewed_analyses = (
            self.db.query(func.count(func.distinct(HumanEvaluation.analysis_id)))
            .filter(HumanEvaluation.workspace_id == workspace_id)
            .scalar()
        ) or 0
        completed_analyses = (
            self.db.query(func.count(Analysis.id))
            .join(Dataset, Dataset.id == Analysis.dataset_id)
            .filter(
                Dataset.workspace_id == workspace_id,
                Analysis.execution_status == "completed",
            )
            .scalar()
        ) or 0

        pending_query = (
            self.db.query(func.count(Analysis.id))
            .join(Dataset, Dataset.id == Analysis.dataset_id)
            .filter(
                Dataset.workspace_id == workspace_id,
                Analysis.execution_status == "completed",
            )
        )
        if reviewer_id is not None:
            reviewed = select(HumanEvaluation.analysis_id).where(
                HumanEvaluation.reviewer_user_id == reviewer_id
            )
            pending_query = pending_query.filter(~Analysis.id.in_(reviewed))
        pending_for_reviewer = pending_query.scalar() or 0

        coverage = (
            round(reviewed_analyses / completed_analyses, 4) if completed_analyses else 0.0
        )
        return HumanEvaluationSummary(
            total=total,
            correctness=CorrectnessBreakdown(
                correct=counts.get("correct", 0),
                partially_correct=counts.get("partially_correct", 0),
                incorrect=counts.get("incorrect", 0),
                cannot_determine=counts.get("cannot_determine", 0),
            ),
            mean_quality_rating=round(float(mean_rating), 2) if mean_rating is not None else None,
            reviewers=int(reviewers),
            reviewed_analyses=int(reviewed_analyses),
            completed_analyses=int(completed_analyses),
            coverage=coverage,
            pending_for_reviewer=int(pending_for_reviewer),
        )


def evaluation_detail(row: HumanEvaluation) -> HumanEvaluationDetail:
    """Shape one row for the API, including a compact reviewer identity."""
    reviewer = row.reviewer
    return HumanEvaluationDetail(
        id=row.id,
        analysis_id=row.analysis_id,
        correctness=row.correctness,  # type: ignore[arg-type]
        quality_rating=row.quality_rating,
        feedback=row.feedback,
        rubric_version=row.rubric_version,
        reviewer=ReviewerSummary(
            user_id=row.reviewer_user_id,
            display_name=reviewer.display_name if reviewer is not None else None,
            role=row.reviewer_role,
        ),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


__all__ = ["ReviewService", "evaluation_detail"]
