"""Data Models API (Phase 20). Thin router: validation and rules live in
DataModelService and the derived/join-path modules. Protected by the same
API-key dependency as every other business endpoint."""

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.ai.provider import get_ai_provider, get_optional_ai_provider
from app.auth import current_auth
from app.authorization import (
    current_workspace_id,
    is_guest_principal,
    require_account,
    require_workspace_access,
)

from app.data_models.ai_schemas import (
    ApplyModelRequest,
    AppliedModelResponse,
    ModelSuggestionEntry,
    ModelSuggestionListResponse,
    ModelSuggestionsRunResponse,
    SuggestionEditRequest,
    SuggestionPatchResponse,
    SuggestionReviewRequest,
)
from app.data_models.derived import DerivedDatasetService
from app.data_models.detection import RelationshipDetectionService
from app.data_models.schemas import (
    DataModelCreate,
    DataModelDetail,
    DataModelGraph,
    DataModelListResponse,
    DataModelSummary,
    DataModelTableEntry,
    DataModelUpdate,
    DataRelationshipEntry,
    DerivedDatasetCreateResponse,
    DerivedDatasetSummary,
    DerivedDatasetPreviewResponse,
    DerivedDatasetRequest,
    DetectionResponse,
    ModelAnalysisRequest,
    ModelTableCreate,
    RelationshipCreate,
    RelationshipListResponse,
    RelationshipUpdate,
)
from app.data_models.service import DataModelService
from app.dependencies import get_db, require_api_key
from app.models import ModelSuggestion
from app.services.analysis_response_service import AnalysisResponseService
from app.schemas.dataset import DatasetSummary
from app.utils.errors import ValidationFailedError

router = APIRouter(
    prefix="/data-models",
    tags=["data-models"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)

_MIN_PREVIEW_LIMIT = 1
_MAX_PREVIEW_LIMIT = 100


@router.post("", response_model=DataModelDetail, status_code=201)
def create_model(payload: DataModelCreate, db: Session = Depends(get_db)) -> DataModelDetail:
    require_account("Data models")
    service = DataModelService(db)
    model = service.create_model(
        payload,
        workspace_id=current_workspace_id(),
        created_by_user_id=current_auth().user_id,
    )
    return service.get_model_detail(model.id)


@router.get("", response_model=DataModelListResponse)
def list_models(db: Session = Depends(get_db)) -> DataModelListResponse:
    if is_guest_principal():
        return DataModelListResponse(data_models=[])
    return DataModelListResponse(
        data_models=DataModelService(db).list_models(current_workspace_id())
    )


@router.get("/{model_id}", response_model=DataModelDetail)
def get_model(model_id: uuid.UUID, db: Session = Depends(get_db)) -> DataModelDetail:
    return DataModelService(db).get_model_detail(model_id)


@router.patch("/{model_id}", response_model=DataModelDetail)
def update_model(
    model_id: uuid.UUID, payload: DataModelUpdate, db: Session = Depends(get_db)
) -> DataModelDetail:
    service = DataModelService(db)
    service.update_model(model_id, payload)
    return service.get_model_detail(model_id)


@router.delete("/{model_id}", status_code=204)
def delete_model(model_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    DataModelService(db).delete_model(model_id)
    return Response(status_code=204)


# ----------------------------------------------------------------------- tables


@router.post("/{model_id}/tables", response_model=DataModelTableEntry, status_code=201)
def add_table(
    model_id: uuid.UUID, payload: ModelTableCreate, db: Session = Depends(get_db)
) -> DataModelTableEntry:
    """Adds an existing dataset to the model (verified server-side)."""
    service = DataModelService(db)
    model = service.get_model(model_id)
    entry = service.add_table(model, payload)
    db.commit()
    return DataModelTableEntry.model_validate(entry)


@router.get("/{model_id}/tables", response_model=list[DataModelTableEntry])
def list_tables(model_id: uuid.UUID, db: Session = Depends(get_db)) -> list[DataModelTableEntry]:
    model = DataModelService(db).get_model(model_id)
    return [DataModelTableEntry.model_validate(t) for t in model.tables]


@router.delete("/{model_id}/tables/{dataset_id}", status_code=204)
def remove_table(
    model_id: uuid.UUID, dataset_id: uuid.UUID, db: Session = Depends(get_db)
) -> Response:
    DataModelService(db).remove_table(model_id, dataset_id)
    return Response(status_code=204)


# ---------------------------------------------------------------- relationships


@router.post("/{model_id}/relationships", response_model=DataRelationshipEntry, status_code=201)
def create_relationship(
    model_id: uuid.UUID, payload: RelationshipCreate, db: Session = Depends(get_db)
) -> DataRelationshipEntry:
    rel = DataModelService(db).create_relationship(model_id, payload)
    return DataRelationshipEntry.model_validate(rel)


@router.get("/{model_id}/relationships", response_model=RelationshipListResponse)
def list_relationships(
    model_id: uuid.UUID, db: Session = Depends(get_db)
) -> RelationshipListResponse:
    rels = DataModelService(db).list_relationships(model_id)
    return RelationshipListResponse(
        relationships=[DataRelationshipEntry.model_validate(r) for r in rels]
    )


@router.patch("/{model_id}/relationships/{relationship_id}", response_model=DataRelationshipEntry)
def update_relationship(
    model_id: uuid.UUID,
    relationship_id: uuid.UUID,
    payload: RelationshipUpdate,
    db: Session = Depends(get_db),
) -> DataRelationshipEntry:
    rel = DataModelService(db).update_relationship(model_id, relationship_id, payload)
    return DataRelationshipEntry.model_validate(rel)


@router.delete("/{model_id}/relationships/{relationship_id}", status_code=204)
def delete_relationship(
    model_id: uuid.UUID, relationship_id: uuid.UUID, db: Session = Depends(get_db)
) -> Response:
    DataModelService(db).delete_relationship(model_id, relationship_id)
    return Response(status_code=204)


@router.post("/{model_id}/relationships/detect", response_model=DetectionResponse)
def detect_relationships(
    model_id: uuid.UUID, db: Session = Depends(get_db)
) -> DetectionResponse:
    model = DataModelService(db).get_model(model_id)
    return RelationshipDetectionService(db).detect(model)


# ----------------------------------------------------------------------- graph


@router.get("/{model_id}/graph", response_model=DataModelGraph)
def get_graph(model_id: uuid.UUID, db: Session = Depends(get_db)) -> DataModelGraph:
    return DataModelService(db).build_graph(model_id)


# ------------------------------------------------------------- derived datasets


@router.post("/{model_id}/derived-datasets/preview", response_model=DerivedDatasetPreviewResponse)
def preview_derived_dataset(
    model_id: uuid.UUID,
    payload: DerivedDatasetRequest,
    limit: int = Query(50),
    db: Session = Depends(get_db),
) -> DerivedDatasetPreviewResponse:
    if limit < _MIN_PREVIEW_LIMIT or limit > _MAX_PREVIEW_LIMIT:
        raise ValidationFailedError(
            code="INVALID_PAGINATION",
            message=f"Limit must be between {_MIN_PREVIEW_LIMIT} and {_MAX_PREVIEW_LIMIT}.",
        )
    model = DataModelService(db).get_model(model_id)
    return DerivedDatasetService(db).preview(model, payload, limit=limit)


@router.post("/{model_id}/derived-datasets", response_model=DerivedDatasetCreateResponse, status_code=201)
def create_derived_dataset(
    model_id: uuid.UUID, payload: DerivedDatasetRequest, db: Session = Depends(get_db)
) -> DerivedDatasetCreateResponse:
    model = DataModelService(db).get_model(model_id)
    dataset, lineage = DerivedDatasetService(db).materialize(model, payload)
    return DerivedDatasetCreateResponse(
        dataset=DerivedDatasetSummary.model_validate(dataset),
        lineage=lineage.transformation,
    )


# ------------------------------------------------------------- model analysis


# ------------------------------------------------------- AI modeling (Phase 23)


@router.post("/{model_id}/ai/suggest", response_model=ModelSuggestionsRunResponse)
async def ai_suggest_model(
    model_id: uuid.UUID,
    db: Session = Depends(get_db),
    provider=Depends(get_ai_provider),
):
    """One AI modeling pass over the model's metadata. Every returned
    suggestion has been re-verified server-side and carries the BACKEND's
    validation_score; nothing is auto-accepted."""
    from app.data_models.ai_modeling import AIDataModelingService

    model = DataModelService(db).get_model(model_id)
    batch_id, created = await AIDataModelingService(db, provider).suggest(model)
    return ModelSuggestionsRunResponse(
        batch_id=batch_id,
        created=len(created),
        expired=_count_expired(db, model_id, exclude_batch=batch_id),
        suggestions=[ModelSuggestionEntry.model_validate(s) for s in created],
    )


def _count_expired(db: Session, model_id: uuid.UUID, exclude_batch: uuid.UUID | None = None) -> int:
    from app.models import ModelSuggestion

    query = db.query(ModelSuggestion).filter(
        ModelSuggestion.data_model_id == model_id,
        ModelSuggestion.status == "expired",
    )
    if exclude_batch is not None:
        query = query.filter(ModelSuggestion.batch_id != exclude_batch)
    return query.count()


@router.get("/{model_id}/ai/suggestions", response_model=ModelSuggestionListResponse)
def list_ai_suggestions(
    model_id: uuid.UUID,
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ModelSuggestionListResponse:
    from app.data_models.suggestion_service import ModelSuggestionService

    model = DataModelService(db).get_model(model_id)
    rows = ModelSuggestionService(db).list_suggestions(model, status=status)
    return ModelSuggestionListResponse(
        suggestions=[ModelSuggestionEntry.model_validate(s) for s in rows]
    )


@router.post(
    "/{model_id}/ai/suggestions/{suggestion_id}/accept",
    response_model=SuggestionPatchResponse,
)
def accept_ai_suggestion(
    model_id: uuid.UUID,
    suggestion_id: uuid.UUID,
    payload: SuggestionReviewRequest,
    db: Session = Depends(get_db),
) -> SuggestionPatchResponse:
    from app.data_models.suggestion_service import ModelSuggestionService

    model = DataModelService(db).get_model(model_id)
    s = ModelSuggestionService(db).accept(model, suggestion_id, payload)
    return SuggestionPatchResponse(suggestion=ModelSuggestionEntry.model_validate(s))


@router.post(
    "/{model_id}/ai/suggestions/{suggestion_id}/reject",
    response_model=SuggestionPatchResponse,
)
def reject_ai_suggestion(
    model_id: uuid.UUID,
    suggestion_id: uuid.UUID,
    payload: SuggestionReviewRequest,
    db: Session = Depends(get_db),
) -> SuggestionPatchResponse:
    from app.data_models.suggestion_service import ModelSuggestionService

    model = DataModelService(db).get_model(model_id)
    s = ModelSuggestionService(db).reject(model, suggestion_id, payload)
    return SuggestionPatchResponse(suggestion=ModelSuggestionEntry.model_validate(s))


@router.patch(
    "/{model_id}/ai/suggestions/{suggestion_id}",
    response_model=SuggestionPatchResponse,
)
def edit_ai_suggestion(
    model_id: uuid.UUID,
    suggestion_id: uuid.UUID,
    payload: SuggestionEditRequest,
    db: Session = Depends(get_db),
) -> SuggestionPatchResponse:
    from app.data_models.suggestion_service import ModelSuggestionService

    model = DataModelService(db).get_model(model_id)
    s = ModelSuggestionService(db).edit(model, suggestion_id, payload)
    return SuggestionPatchResponse(suggestion=ModelSuggestionEntry.model_validate(s))


@router.post("/{model_id}/ai/apply", response_model=AppliedModelResponse)
def apply_ai_model(
    model_id: uuid.UUID,
    payload: ApplyModelRequest,
    db: Session = Depends(get_db),
) -> AppliedModelResponse:
    """Promotes ACCEPTED suggestions into the trusted model with provenance.
    Rejected/expired/pending suggestions are never applied."""
    from app.data_models.suggestion_service import ModelSuggestionService

    model = DataModelService(db).get_model(model_id)
    summary = ModelSuggestionService(db).apply(
        model, payload.suggestion_ids or None, payload.reviewed_by
    )
    return AppliedModelResponse(**summary)


@router.post("/{model_id}/analysis", status_code=201)
async def analyze_model(
    model_id: uuid.UUID,
    payload: ModelAnalysisRequest,
    db: Session = Depends(get_db),
    provider=Depends(get_ai_provider),
):
    """Cross-table question (Phase 20): scope detection -> accepted-relationship
    join path -> plan -> JOIN SQL -> AST validation -> safe execution -> the
    SAME AnalysisResponse contract as single-table analysis."""
    from app.data_models.multi_table import MultiTableAnalysisService

    model = DataModelService(db).get_model(model_id)
    analysis = await MultiTableAnalysisService(db, provider).analyze_model_question(
        model, payload.question, dataset_id=payload.dataset_id
    )
    return AnalysisResponseService().build(
        analysis,
        analysis.dataset_id,
        dataset_name=analysis.dataset.name if analysis.dataset else None,
    )
