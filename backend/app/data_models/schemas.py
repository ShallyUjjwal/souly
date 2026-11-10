"""Data Model API contracts (Phase 20). Field names are snake_case and mirror
the database/API exactly; there is no adapter layer. Like the dashboard
contracts, these are plain data -- never SQL, credentials, or executable
content. Relationship semantics are validated server-side; the frontend
proposal is always untrusted input.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.dataset import DatasetSummary

RelationshipStatus = Literal["suggested", "accepted", "rejected", "manual"]
RelationshipCardinality = Literal["one_to_one", "one_to_many", "many_to_one", "many_to_many"]
JoinType = Literal["inner", "left", "right", "full"]
TableRole = Literal["fact", "dimension", "bridge", "lookup", "unknown"]
# Phase 23 alias: semantic types and model structure live in the AI schema
# module; this alias keeps the extended role set explicit for readers.
ExtendedTableRole = TableRole
SemanticType = Literal[
    "identifier", "measure", "dimension", "date", "datetime", "currency",
    "percentage", "geography", "category", "boolean", "text", "email", "unknown",
]
ModelStructureType = Literal["star", "snowflake", "galaxy", "single_table", "unknown"]

_MAX_REASON_LENGTH = 500


class DataModelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    # Optional convenience: create the model already holding these datasets.
    dataset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class DataModelUpdate(BaseModel):
    """PATCH semantics: every field optional; absent fields stay unchanged."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)


class DataModelTableEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    alias: str | None = None
    role: TableRole | None = None
    created_at: datetime


class DataRelationshipEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_dataset_id: uuid.UUID
    source_column_name: str
    target_dataset_id: uuid.UUID
    target_column_name: str
    status: RelationshipStatus
    relationship_type: RelationshipCardinality | None = None
    join_type: JoinType
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    reasons: list[str] | None = None
    provenance: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class DataModelSummary(BaseModel):
    """List view: metadata only -- no tables/relationships (avoids N+1)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None = None
    table_count: int = 0
    relationship_count: int = 0
    created_at: datetime
    updated_at: datetime


class ModelColumnSummary(BaseModel):
    """A member column as the model UI needs it: profiling-derived type and the
    stats the relationship builder / graph key indicators show."""

    column_name: str
    detected_type: str
    nullable: bool
    unique_count: int
    null_count: int


class ModelDatasetSummary(BaseModel):
    """A member dataset as the model UI needs it: label plus columns for the
    relationship builder and graph nodes."""

    dataset_id: uuid.UUID
    name: str
    table_name: str
    row_count: int
    status: str
    columns: list[ModelColumnSummary] = []


class DataModelDetail(BaseModel):
    """One request renders the whole model workspace: metadata, member tables
    (with their dataset labels and columns for the relationship builder), and
    relationships."""

    id: uuid.UUID
    name: str
    description: str | None = None
    tables: list[DataModelTableEntry] = []
    relationships: list[DataRelationshipEntry] = []
    dataset_summaries: list[ModelDatasetSummary] = []
    created_at: datetime
    updated_at: datetime


class DataModelListResponse(BaseModel):
    data_models: list[DataModelSummary]


class ModelTableCreate(BaseModel):
    dataset_id: uuid.UUID
    alias: str | None = Field(default=None, max_length=63)
    role: TableRole | None = None


class ModelTableUpdate(BaseModel):
    alias: str | None = Field(default=None, max_length=63)
    role: TableRole | None = None


class RelationshipCreate(BaseModel):
    """Manual relationship proposal. All semantics are re-validated
    server-side (membership, column existence, type compatibility) -- the
    frontend is untrusted."""

    source_dataset_id: uuid.UUID
    source_column_name: str = Field(min_length=1, max_length=255)
    target_dataset_id: uuid.UUID
    target_column_name: str = Field(min_length=1, max_length=255)
    relationship_type: RelationshipCardinality | None = None
    join_type: JoinType = "left"
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RelationshipUpdate(BaseModel):
    """PATCH semantics. `status` transitions are the Accept/Reject actions;
    accepting a suggestion (or updating a manual rel) may also set cardinality."""

    status: RelationshipStatus | None = None
    relationship_type: RelationshipCardinality | None = None
    join_type: JoinType | None = None


class RelationshipListResponse(BaseModel):
    relationships: list[DataRelationshipEntry]


class DetectionSuggestion(BaseModel):
    """One detector proposal. `reasons` explains every signal that produced the
    confidence so the UI can show a human-readable "Why?" panel; confidence is
    support, never a guarantee."""

    source_dataset_id: uuid.UUID
    source_table: str
    source_column: str
    target_dataset_id: uuid.UUID
    target_table: str
    target_column: str
    relationship_type: RelationshipCardinality
    join_type: JoinType = "left"
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: list[str]


class DetectionResponse(BaseModel):
    suggestions: list[DetectionSuggestion]


class GraphTableNode(BaseModel):
    dataset_id: uuid.UUID
    name: str
    table_name: str
    role: TableRole | None = None
    row_count: int
    columns: list[ModelColumnSummary] = []


class GraphRelationshipEdge(BaseModel):
    relationship_id: uuid.UUID
    source_dataset_id: uuid.UUID
    source_table: str
    source_column: str
    target_dataset_id: uuid.UUID
    target_table: str
    target_column: str
    relationship_type: RelationshipCardinality | None = None
    join_type: JoinType
    status: RelationshipStatus


class DataModelGraph(BaseModel):
    """Graph representation backing the interactive model view (star, snowflake
    and galaxy layouts are all just this generic edges+nodes structure)."""

    data_model_id: uuid.UUID
    tables: list[GraphTableNode]
    relationships: list[GraphRelationshipEdge]


class DerivedDatasetColumn(BaseModel):
    source_dataset_id: uuid.UUID
    source_table: str
    column_name: str
    output_name: str | None = Field(default=None, max_length=255)


class DerivedDatasetRequest(BaseModel):
    """Explicit physical materialization request (Phase 20: preview + create).
    The JOIN plan (tables + relationships) is resolved and re-verified
    server-side from accepted relationships only."""

    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    tables: list[uuid.UUID] = Field(min_length=1, max_length=25)
    # Explicit relationship edges to join on (must be accepted relationships of
    # this model). Absent => auto-resolve a spanning path server-side.
    relationship_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    # Optional explicit column selection per table; absent => all columns.
    columns: list[DerivedDatasetColumn] = Field(default_factory=list, max_length=200)


class DerivedDatasetPreviewResponse(BaseModel):
    data_model_id: uuid.UUID
    join_plan: list[str]
    warnings: list[str] = []
    columns: list[str]
    rows: list[list[Any]] = []
    row_count: int


class DerivedDatasetSummary(BaseModel):
    """The materialized derived dataset as the model UI needs it: the standard
    summary plus the internal physical table name (safe, system-generated).
    Like every dataset summary, never exposes rows."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    original_filename: str
    source_type: str
    table_name: str
    row_count: int
    column_count: int
    status: str
    created_at: datetime
    updated_at: datetime


class DerivedDatasetCreateResponse(BaseModel):
    dataset: DerivedDatasetSummary
    lineage: dict[str, Any]


class ModelAnalysisRequest(BaseModel):
    """Cross-table question against a data model. Reuses the existing analysis
    pipeline and Analysis entity -- the model is context, not a new result type."""

    question: str = Field(min_length=1, max_length=500)
    # Optional anchor member dataset (e.g. from a model table's detail page).
    # Scope detection still decides which tables the question actually needs.
    dataset_id: uuid.UUID | None = None
