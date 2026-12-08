"""Conversation API contracts (Step 13).

Key principle encoded here: a conversation provides CONTEXT, never EVIDENCE.
Every analytical claim in an assistant message is backed by a NEW verified
Analysis (linked via `analysis_id`); the conversation layer only helps the
planner understand WHAT the user means in context.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# Client-authoritative roles: only the server creates "system" messages.
ClientMessageRole = Literal["user"]
MessageRole = Literal["user", "assistant", "system"]


# ------------------------------------------------------------------ requests


class ConversationCreateRequest(BaseModel):
    dataset_id: uuid.UUID
    title: str | None = Field(default=None, max_length=255)


class ConversationUpdateRequest(BaseModel):
    """Rename. Whitespace-only titles are rejected rather than stored."""

    title: str = Field(min_length=1, max_length=255)

    @field_validator("title")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title cannot be blank.")
        return value


class ConversationMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=500)


# ----------------------------------------------------------------- responses


class MessageResponse(BaseModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    analysis_id: uuid.UUID | None = None
    created_at: datetime


class ConversationResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime
    messages: list[MessageResponse] = []


class ConversationSummaryResponse(BaseModel):
    """List view: metadata only -- messages stay available via the detail route."""

    id: uuid.UUID
    dataset_id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime
    message_count: int


class AnalysisBrief(BaseModel):
    """The new verified Analysis behind an assistant reply, shaped like the
    /analysis/query response's analytical core (minus request-level fields)."""

    analysis_id: uuid.UUID
    dataset_name: str | None = None
    status: str
    question: str
    analysis_type: str | None = None
    sql: dict | None = None
    result: dict | None = None
    visualization: dict | None = None
    insights: dict | None = None
    summary: str | None = None


class InvestigationRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class ConversationMessageTurnResponse(BaseModel):
    """Response to POST /conversations/{id}/messages: the stored user message,
    Souly's stored assistant reply, and (when an analysis actually ran) the
    verified analysis it is backed by."""

    message: MessageResponse
    assistant_message: MessageResponse
    analysis: AnalysisBrief | None = None
    needs_clarification: bool = False


# ------------------------------------------------- reference resolution model


class ConversationReference(BaseModel):
    """An explicitly-structured resolution of a contextual reference ("there",
    "that region", "compare it"). Built by backend rules from the PREVIOUS
    analysis's verified result -- never guessed, and never constructed from raw
    conversational text alone. It becomes part of the plan's context for the
    NEXT analysis; it is never SQL and never executed directly."""

    reference_type: Literal[
        "previous_result_value",  # e.g. region='West' from the prior ranking
        "previous_metric",
        "previous_dimension",
        "previous_time_period",
        "ambiguous",
    ]
    source_analysis_id: uuid.UUID | None = None
    source_column: str | None = None
    source_value: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    needs_clarification: bool = False


class ResolvedConversationContext(BaseModel):
    """The structured, bounded context handed to the planner/SQL generator for
    a follow-up question. `resolved_filters` are column=value pairs derived
    ONLY from verified previous results (never free text) and are injected into
    the plan as explicit filters -- the SQL itself is still generated fresh by
    the SQL generator and re-validated from scratch."""

    recent_messages: list[str] = []
    previous_analyses: list[str] = []
    resolved_filters: dict[str, str] = {}
    resolved_metric: str | None = None
    resolved_group_by: str | None = None
    references: list[ConversationReference] = []
    context_chars: int = 0
