"""AI modeling schemas (Phase 23).

Two families live here:

1. AI OUTPUT contracts (AIModelAnalysis & children): the STRICT shape the LLM
   must return. Everything the AI says is a proposal -- names, not ids, and
   never trusted until re-validated server-side. `model_config =
   ConfigDict(extra="forbid")` rejects malformed/extra keys outright.

2. API contracts for the suggestion lifecycle (ModelSuggestionEntry and the
   create/patch/apply payloads). Provenance (source/approved_by/approved_at)
   is always attached server-side; the client never supplies it.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.data_models.schemas import ModelStructureType, SemanticType

SuggestionType = Literal[
    "table_role", "relationship", "measure", "dimension", "semantic_type", "date_field", "model_type"
]
SuggestionStatus = Literal["pending", "accepted", "rejected", "modified", "expired"]

Confidence01 = Field(ge=0.0, le=1.0)

_MAX_AI_SUGGESTIONS_PER_TYPE = 25


# --------------------------------------------------------------------------- #
# AI structured output (strict)
# --------------------------------------------------------------------------- #


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AISuggestedRole(_StrictModel):
    table_name: str = Field(min_length=1, max_length=255)
    suggested_role: Literal["fact", "dimension", "bridge", "lookup", "unknown"]
    confidence: float = Confidence01


class AISuggestedRelationship(_StrictModel):
    from_table: str = Field(min_length=1, max_length=255)
    from_column: str = Field(min_length=1, max_length=255)
    to_table: str = Field(min_length=1, max_length=255)
    to_column: str = Field(min_length=1, max_length=255)
    cardinality: Literal["one_to_one", "one_to_many", "many_to_one", "many_to_many"]
    confidence: float = Confidence01
    reason: str = Field(default="", max_length=1000)


class AISuggestedMeasure(_StrictModel):
    name: str = Field(min_length=1, max_length=255)
    expression: str = Field(min_length=1, max_length=1000)
    table: str = Field(min_length=1, max_length=255)
    confidence: float = Confidence01


class AISuggestedDimension(_StrictModel):
    name: str = Field(min_length=1, max_length=255)
    # A dimension is a plain column reference (table.column) or an allowed
    # expression over one table's columns; validated by the same restricted
    # expression checker as measures.
    expression: str = Field(min_length=1, max_length=1000)
    table: str = Field(min_length=1, max_length=255)
    confidence: float = Confidence01


class AISuggestedSemanticType(_StrictModel):
    table: str = Field(min_length=1, max_length=255)
    column: str = Field(min_length=1, max_length=255)
    semantic_type: SemanticType
    confidence: float = Confidence01


class AISuggestedDateField(_StrictModel):
    table: str = Field(min_length=1, max_length=255)
    column: str = Field(min_length=1, max_length=255)
    confidence: float = Confidence01


class AISuggestedModelType(_StrictModel):
    suggested: ModelStructureType
    confidence: float = Confidence01


class AIModelAnalysis(_StrictModel):
    """The complete structured output of one AI modeling run. Every element
    references tables/columns BY NAME; the service resolves names to real
    model members and drops anything unresolvable."""

    tables: list[AISuggestedRole] = Field(default_factory=list, max_length=_MAX_AI_SUGGESTIONS_PER_TYPE)
    relationships: list[AISuggestedRelationship] = Field(default_factory=list, max_length=_MAX_AI_SUGGESTIONS_PER_TYPE)
    measures: list[AISuggestedMeasure] = Field(default_factory=list, max_length=_MAX_AI_SUGGESTIONS_PER_TYPE)
    dimensions: list[AISuggestedDimension] = Field(default_factory=list, max_length=_MAX_AI_SUGGESTIONS_PER_TYPE)
    semantic_types: list[AISuggestedSemanticType] = Field(default_factory=list, max_length=_MAX_AI_SUGGESTIONS_PER_TYPE)
    date_fields: list[AISuggestedDateField] = Field(default_factory=list, max_length=_MAX_AI_SUGGESTIONS_PER_TYPE)
    model_type: AISuggestedModelType | None = None


# --------------------------------------------------------------------------- #
# Suggestion lifecycle API
# --------------------------------------------------------------------------- #


class ModelSuggestionEntry(BaseModel):
    """One stored suggestion as the review UI needs it. `payload` is the
    service-normalized proposal (verified dataset ids, evidence, editable
    fields); `validation_score` is the BACKEND's score -- the AI's own
    confidence is exposed separately and never alone."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    data_model_id: uuid.UUID
    suggestion_type: SuggestionType
    payload: dict[str, Any]
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    validation_score: float | None = Field(default=None, ge=0.0, le=1.0)
    status: SuggestionStatus
    explanation: str | None = None
    batch_id: uuid.UUID | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ModelSuggestionListResponse(BaseModel):
    suggestions: list[ModelSuggestionEntry]


class SuggestionReviewRequest(BaseModel):
    """Body for accept/reject. Kept minimal; provenance is filled server-side."""

    reviewed_by: str | None = Field(default=None, max_length=255)


class SuggestionEditRequest(BaseModel):
    """PATCH a pending suggestion: the user edits it before accepting.
    Edited suggestions keep their validation evidence but get re-validated
    before they can ever be applied."""

    reviewed_by: str | None = Field(default=None, max_length=255)
    payload: dict[str, Any] = Field(min_length=1)


class SuggestionPatchResponse(BaseModel):
    suggestion: ModelSuggestionEntry


class ModelSuggestionsRunResponse(BaseModel):
    """Result of POST .../ai/suggest."""

    batch_id: uuid.UUID
    created: int
    expired: int
    suggestions: list[ModelSuggestionEntry]


class ApplyModelRequest(BaseModel):
    """Applies ACCEPTED suggestions to the trusted model. Optional filters let
    the UI's "Apply" button send exactly what was reviewed."""

    reviewed_by: str | None = Field(default=None, max_length=255)
    suggestion_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)


class AppliedModelResponse(BaseModel):
    applied_relationships: int
    applied_table_roles: int
    applied_measures: int
    applied_dimensions: int
    applied_semantic_types: int
    skipped: list[str] = []
    warnings: list[str] = []
