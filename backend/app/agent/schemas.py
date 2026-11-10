"""Agent contracts (Step 14).

The agent ORCHESTRATES investigations; it never touches SQL, the database, or
validation. Its entire decision space is the closed set of actions in
AgentAction below -- anything else is rejected by the policy layer (policies.py)
before it can do anything at all.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.analysis.types import AnalysisType

InvestigationStatus = Literal[
    "planning",
    "running",
    "waiting_for_clarification",
    "completed",
    "failed",
    "cancelled",
]

StepStatus = Literal["pending", "running", "completed", "failed", "skipped"]


class InvestigationStep(BaseModel):
    step_id: str
    question: str
    purpose: str
    analysis_type: AnalysisType
    dependencies: list[str] = []
    status: StepStatus = "pending"
    analysis_id: uuid.UUID | None = None
    result_summary: str | None = None
    error: str | None = None


class VerifiedFinding(BaseModel):
    """A fact the agent may state -- always pointing at the verified Analysis
    that establishes it. The agent cannot create findings without one."""

    fact: str
    analysis_id: uuid.UUID
    step_id: str | None = None


class AgentState(BaseModel):
    conversation_id: uuid.UUID | None = None
    dataset_id: uuid.UUID
    original_question: str
    investigation_goal: str
    steps: list[InvestigationStep] = []
    findings: list[VerifiedFinding] = []
    pending_question: str | None = None
    status: InvestigationStatus = "planning"
    final_response: dict[str, Any] | None = None
    # Loop prevention: normalized questions already submitted this run.
    asked_questions: list[str] = []
    retries_used: int = 0


# ------------------------------------------------------------- AI-facing contract


class AgentPlanStepSuggestion(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    purpose: str = Field(default="", max_length=280)
    analysis_type: AnalysisType
    depends_on_step: int | None = None


class AgentPlanSuggestion(BaseModel):
    """What the LLM proposes for the investigation plan. The policy layer
    clamps step count and validates analysis types afterward."""

    investigation_goal: str = Field(min_length=1, max_length=500)
    steps: list[AgentPlanStepSuggestion] = []
    requires_clarification: bool = False
    clarification_question: str | None = None


class AgentActionSuggestion(BaseModel):
    """One structured decision from the LLM per loop iteration. Unknown
    actions are rejected at validation time; everything is re-checked by
    deterministic policy before execution."""

    action: Literal[
        "create_analysis",
        "inspect_result",
        "compare_results",
        "request_clarification",
        "finish",
    ]
    question: str | None = Field(default=None, max_length=500)
    analysis_type: AnalysisType | None = None
    reason: str = Field(default="", max_length=280)
    answer: str | None = Field(default=None, max_length=4000)
    limitations: list[str] = []
    suggested_next_questions: list[str] = []


# ------------------------------------------------------------- final response


class AgentResponse(BaseModel):
    """The final structured answer. Every key finding references the Analysis
    that verified it -- an evidence graph, not a narrative."""

    investigation_id: uuid.UUID
    status: InvestigationStatus
    question: str
    answer: str
    key_findings: list[VerifiedFinding] = []
    analyses: list[dict[str, Any]] = []
    limitations: list[str] = []
    suggested_next_questions: list[str] = []
    steps_used: int = 0
    max_steps: int
    created_at: datetime | None = None
