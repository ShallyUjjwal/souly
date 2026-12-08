"""Contracts for deterministic schema detection, validation and manual review.

Three representations are intentionally distinct:

* detected_type / detected_schema -- deterministic profiling output.
* ai_suggested_type / ai_schema    -- an optional interpretation proposal.
* final_type / final_schema        -- only written by the user-facing save path;
  the physical table and every downstream analytical path use this.

AI output is never accepted as a final schema automatically.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

SchemaType = Literal[
    "string",
    "text",
    "integer",
    "bigint",
    "float",
    "decimal",
    "boolean",
    "date",
    "timestamp",
]
InvalidValueStrategy = Literal["reject", "null"]
SchemaStatus = Literal["processing", "detected", "reviewed", "failed"]

SCHEMA_TYPES: tuple[str, ...] = (
    "string",
    "text",
    "integer",
    "bigint",
    "float",
    "decimal",
    "boolean",
    "date",
    "timestamp",
)


class TypeCandidate(BaseModel):
    type: str
    confidence: float = Field(ge=0, le=1)
    valid_count: int = 0
    invalid_count: int = 0
    reason: str | None = None


class SchemaColumnState(BaseModel):
    id: str
    name: str
    original_name: str
    detected_type: str
    ai_type: str | None = None
    final_type: str
    nullable: bool
    is_primary_key: bool = False
    is_unique: bool = False
    excluded: bool = False
    confidence: float | None = Field(default=None, ge=0, le=1)
    role: str | None = None

    null_count: int = 0
    null_percentage: float = 0
    distinct_count: int = 0
    unique_percentage: float = 0
    sample_values: list[Any] = []
    min_value: Any | None = None
    max_value: Any | None = None
    date_patterns: list[str] = []
    primary_key_candidate: bool = False
    invalid_count: int = 0
    invalid_samples: list[Any] = []
    candidates: list[TypeCandidate] = []
    issues: list[str] = []


class DatasetSchemaResponse(BaseModel):
    dataset_id: str
    name: str
    status: str
    schema_status: str
    schema_version: int
    processing_stage: str | None = None
    processing_progress: int = 0
    processing_error: str | None = None
    raw_available: bool = False
    columns: list[SchemaColumnState]
    detected_at: str | None = None
    ai_generated_at: str | None = None


class SchemaColumnInput(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=63)
    final_type: SchemaType
    nullable: bool = True
    is_primary_key: bool = False
    is_unique: bool = False
    excluded: bool = False

    @field_validator("name")
    @classmethod
    def _valid_identifier(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("Column name cannot be blank.")
        if not cleaned[0].isalpha() and cleaned[0] != "_":
            raise ValueError("Column name must start with a letter or underscore.")
        if not all(ch.isalnum() or ch == "_" for ch in cleaned):
            raise ValueError("Use only letters, numbers and underscores in column names.")
        if len(cleaned) > 63:
            raise ValueError("Column names cannot exceed 63 characters.")
        if cleaned == "_row_id":
            raise ValueError("'_row_id' is reserved by Souly.")
        return cleaned


class SchemaValidationRequest(BaseModel):
    columns: list[SchemaColumnInput] = Field(min_length=1)
    invalid_value_strategy: InvalidValueStrategy = "reject"


class SchemaSaveRequest(SchemaValidationRequest):
    # Optimistic concurrency: a stale browser tab cannot silently overwrite a
    # newer approved schema.
    expected_version: int = Field(ge=1)


class SchemaValidationColumn(BaseModel):
    name: str
    final_type: str
    invalid_count: int = 0
    invalid_samples: list[Any] = []
    null_count: int = 0
    nullable_conflict_count: int = 0
    duplicate_count: int = 0
    issues: list[str] = []


class SchemaValidationResponse(BaseModel):
    valid: bool
    can_save: bool
    strategy: InvalidValueStrategy
    columns: list[SchemaValidationColumn]
    errors: list[str] = []
    warnings: list[str] = []


class SchemaAIResponse(BaseModel):
    dataset_id: str
    columns: list[SchemaColumnState]
    ai_generated_at: str | None = None
    notice: str | None = None
