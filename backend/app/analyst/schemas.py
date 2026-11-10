"""AI Analyst contracts (Phase 25).

The planner's entire output space is these strict schemas (`extra="forbid"`):
it can propose steps and reference fields it saw in the metadata context, but
it can never invent ids, switch datasets, or describe SQL. Everything is
re-validated by deterministic backend code (analyst.validation) before any
step exists.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

StepType = Literal[
    "analysis", "comparison", "trend", "segmentation", "anomaly_check", "driver_analysis", "synthesis"
]
StepStatus = Literal["pending", "running", "completed", "failed", "skipped", "cancelled"]
FindingStatus = Literal["verified", "supported", "inconclusive"]


# --------------------------------------------------------------------------- #
# AI-facing plan contract (strict)
# --------------------------------------------------------------------------- #


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AIPlanStep(_Strict):

    title: str = Field(min_length=1, max_length=255)
    objective: str = Field(default="", max_length=1000)
    step_type: StepType = "analysis"
    # The concrete analysis question this step should run.
    question: str = Field(min_length=1, max_length=500)
    # Human-readable field names the step needs (e.g. ["revenue", "region"]);
    # validated against the source's real columns by the backend.
    required_fields: list[str] = Field(default_factory=list, max_length=15)
    depends_on: list[str] = Field(default_factory=list, max_length=10)


class AIPlanOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    investigation_goal: str = Field(min_length=1, max_length=500)
    # Parse guard only: a hostile/hallucinating model cannot force unbounded
    # parsing. The REAL budget (MAX_INVESTIGATION_STEPS) is enforced
    # deterministically by analyst.validation, which classifies an oversized
    # plan as PLAN_TOO_LARGE instead of a parse failure.
    steps: list[AIPlanStep] = Field(min_length=1, max_length=50)
    requires_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=500)


class AdaptiveProposal(_Strict):
    """The adaptive phase's contract (§15): at most ONE further analysis, or
    an empty steps list when the evidence is already sufficient. Deliberately
    separate from AIPlanOutput, whose steps require >= 1: "no follow-up" is
    only a meaningful answer here, and a plan can never be empty."""

    steps: list[AIPlanStep] = Field(default_factory=list, max_length=1)


# --------------------------------------------------------------------------- #
# API contracts
# --------------------------------------------------------------------------- #


class InvestigationCreate(BaseModel):
    """Create (not run) an investigation. Exactly one source; goal is data,
    never instructions."""

    title: str = Field(min_length=1, max_length=255)
    goal: str = Field(min_length=1, max_length=2000)
    dataset_id: uuid.UUID | None = None
    data_model_id: uuid.UUID | None = None


class InvestigationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None = None
    goal: str
    status: str
    source_label: str
    dataset_id: uuid.UUID | None = None
    data_model_id: uuid.UUID | None = None
    step_count: int = 0
    completed_steps: int = 0
    finding_count: int = 0
    created_at: datetime
    updated_at: datetime


class InvestigationListResponse(BaseModel):
    investigations: list[InvestigationSummary]


class InvestigationStepEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    investigation_id: uuid.UUID
    step_type: str
    title: str
    objective: str | None = None
    question: str
    analysis_id: uuid.UUID | None = None
    depends_on: list[str] = []
    position: int
    status: StepStatus
    result_summary: str | None = None
    error: str | None = None
    origin: str
    completed_at: datetime | None = None
    created_at: datetime


class AnalysisStepResult(BaseModel):
    """The verified analysis behind a step, shaped like the /analysis/query
    response's analytical core so the workspace renders it with the existing
    AnalysisResultView."""

    analysis_id: uuid.UUID
    status: str
    question: str
    analysis_type: str | None = None
    result: dict | None = None
    visualization: dict | None = None
    insights: dict | None = None
    summary: str | None = None


class InvestigationStepDetail(InvestigationStepEntry):
    analysis: AnalysisStepResult | None = None


class FindingEvidenceItem(BaseModel):
    metric: str
    value: str


class FindingEntry(BaseModel):
    """One finding. `status` is the evidence classification (spec §17/§31):
    `verified` = the statement's numbers trace to the referenced analysis's
    executed result; `supported` = backed by an evidence-validated insight;
    `inconclusive` = the data does not establish it."""

    id: str
    title: str
    statement: str
    status: FindingStatus
    source_analysis_ids: list[uuid.UUID] = []
    evidence: list[FindingEvidenceItem] = []
    step_id: str | None = None


class InvestigationDetail(BaseModel):
    """The whole workspace in one request: plan, steps, findings, summary."""

    id: uuid.UUID
    title: str | None = None
    goal: str
    status: str
    source_label: str
    dataset_id: uuid.UUID | None = None
    data_model_id: uuid.UUID | None = None
    max_steps: int
    steps: list[InvestigationStepDetail] = []
    findings: list[FindingEntry] = []
    summary: str | None = None
    limitations: list[str] = []
    stop_reason: str | None = None
    adaptive_steps_used: int = 0
    runtime_seconds: float | None = None
    budget_exhausted: bool = False
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class PlanPreview(BaseModel):
    """The validated plan awaiting user approval (spec §9)."""

    investigation_id: uuid.UUID
    goal: str
    steps: list[InvestigationStepEntry]
    estimated_analyses: int
    requires_clarification: bool = False
    clarification_question: str | None = None


class InvestigationActionResponse(BaseModel):
    investigation: InvestigationSummary
    detail: InvestigationDetail | None = None


class FollowUpRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class CreateReportFromInvestigationRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)


class CreateReportFromInvestigationResponse(BaseModel):
    report_id: uuid.UUID
    sections: int
    blocks: int


class CreateDashboardFromInvestigationRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)


class CreateDashboardFromInvestigationResponse(BaseModel):
    dashboard_id: uuid.UUID
    items: int
