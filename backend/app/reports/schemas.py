"""Report API contracts (Phase 21). Field names are snake_case and mirror the
database/API exactly. Like dashboards, reports are plain presentation data --
never SQL, credentials, or executable content. The authoritative analytical
values always come from the referenced Analysis records at render time; block
`content` is presentation-only (text bodies, titles, AI narrative).
"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


# Forward declarations (appear later in this module). ReportAIActionEntry and
# AIActionRequest are regular classes, so their names are not bound when the
# annotations are evaluated; Pydantic resolves these aliases at runtime
# instead of raising NameError.
ReportAIActionEntry = None  # type: ignore[name-defined]
AIActionRequest = None  # type: ignore[name-defined]

BlockType = Literal[
    "title", "text", "kpi", "chart", "table", "insight", "possible_driver", "analysis", "divider"
]
AnalysisBlockType = Literal["kpi", "chart", "table", "insight", "possible_driver", "analysis"]


def _strip_required(value: str) -> str:
    """Names and titles are trimmed; one that is only whitespace is rejected
    here (422) instead of reaching the database's not-blank check (500)."""
    stripped = value.strip()
    if not stripped:
        raise ValueError("must contain at least one non-space character")
    return stripped


RequiredName = Annotated[str, Field(min_length=1, max_length=255), AfterValidator(_strip_required)]

# Optimistic concurrency token: the `updated_at` the client last saw. When
# present and the row has changed since, the edit is refused with 409
# REPORT_EDIT_CONFLICT instead of silently overwriting newer data.
ExpectedUpdatedAt = Annotated[datetime | None, Field(default=None)]


class ReportCreate(BaseModel):
    name: RequiredName
    description: str | None = Field(default=None, max_length=2000)
    # Exactly one source: a dataset OR a data model (a derived dataset is a
    # dataset, flagged by lineage -- see service).
    dataset_id: uuid.UUID | None = None
    data_model_id: uuid.UUID | None = None


class ReportUpdate(BaseModel):
    """PATCH semantics: absent fields stay unchanged."""

    name: RequiredName | None = None
    description: str | None = Field(default=None, max_length=2000)
    status: Literal["draft", "final"] | None = None
    expected_updated_at: ExpectedUpdatedAt = None


class ReportSummary(BaseModel):
    """Library card: metadata + counts, no sections/blocks."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None = None
    status: str
    source_label: str
    dataset_id: uuid.UUID | None = None
    data_model_id: uuid.UUID | None = None
    section_count: int = 0
    block_count: int = 0
    analysis_count: int = 0
    created_at: datetime
    updated_at: datetime


class ReportListResponse(BaseModel):
    reports: list[ReportSummary]


class ReportSectionEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str | None = None
    position: int
    created_at: datetime
    updated_at: datetime


class ReportBlockEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    report_id: uuid.UUID
    section_id: uuid.UUID | None = None
    block_type: BlockType
    analysis_id: uuid.UUID | None = None
    title: str | None = None
    description: str | None = None
    content: dict[str, Any] | None = None
    position: int
    width: int
    configuration: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class ReportBlockRendered(ReportBlockEntry):
    """A block with its referenced analysis's renderable brief embedded, so a
    report renders in ONE request with no per-block fetches (spec §48). Blocks
    whose analysis no longer resolves carry analysis=None + analysis_available
    False and are rendered as "Analysis unavailable" (spec §31).

    Presentation-only fields selected for the document composite:
    - summary: the reader-facing summary provided by the AI (validated
      against verified evidence before it lands).
    - summary_source_analysis_id: the verified analysis whose evidence grounded
      the summary (not an additional source of numbers).
    - key_observation: the single strongest verified finding for this block.
    - evidence: deterministic lines + validated insight statements + possible
      drivers (the "show your work" layer).
    - source_question: what the analysis was asked (presentation context).
    """

    analysis: Any | None = None
    analysis_available: bool = True
    # Presentation-only compound content for this analysis-backed block.
    summary: str | None = None
    summary_source_analysis_id: str | None = None
    key_observation: str | None = None
    evidence: list[str] = Field(default_factory=list)
    source_question: str | None = None


class ReportDetail(BaseModel):
    """Everything needed to render or edit the report in one request.

    Report-level presentation metadata (executive summary, conclusion,
    validated KPIs, report-level verification notes) is stored as ordinary
    presentation blocks plus the report-level summary fields below, so the
    API returns one complete document — not a dashboard of free-form widgets.
    """

    id: uuid.UUID
    name: str
    description: str | None = None
    status: str
    source_label: str
    dataset_id: uuid.UUID | None = None
    data_model_id: uuid.UUID | None = None
    dataset_name: str | None = None
    source_updated_at: datetime | None = None
    # Report-level presentation metadata (document framing only).
    executive_summary: str | None = None
    conclusion: str | None = None
    # Report-level KPI derivation state: which analyses feed the KPIs and how
    # many verified values were used. Purely presentation — the numbers come
    # from the referenced analyses at render time.
    kpi_source_analysis_ids: list[str] = Field(default_factory=list)
    kpi_verified_value_count: int = 0
    # Deterministic report check (spec §18/§19): per-category status, never a
    # single score.
    report_check: dict[str, Any] | None = None
    sections: list[ReportSectionEntry] = []
    blocks: list[ReportBlockRendered] = []
    created_at: datetime
    updated_at: datetime


class ReportSectionCreate(BaseModel):
    title: RequiredName
    description: str | None = Field(default=None, max_length=2000)


class ReportSectionUpdate(BaseModel):
    title: RequiredName | None = None
    description: str | None = Field(default=None, max_length=2000)
    expected_updated_at: ExpectedUpdatedAt = None


class ReportSectionReorder(BaseModel):
    """Complete ordering of the report's sections by id."""

    section_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class ReportBlockCreate(BaseModel):
    block_type: BlockType
    section_id: uuid.UUID | None = None
    analysis_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    # Presentation-only content; validated per block_type in the service.
    content: dict[str, Any] | None = None
    width: int = Field(default=1, ge=1, le=2)
    configuration: dict[str, Any] | None = None


class ReportBlockUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    # For text blocks, keys left out of `content` (variant, provenance) keep
    # their stored values, so editing the words never changes the block's role.
    content: dict[str, Any] | None = None
    width: int | None = Field(default=None, ge=1, le=2)
    configuration: dict[str, Any] | None = None
    section_id: uuid.UUID | None = None
    expected_updated_at: ExpectedUpdatedAt = None


class ReportBlockReorder(BaseModel):
    """Complete ordering of blocks (optionally within one section)."""

    block_ids: list[uuid.UUID] = Field(min_length=1, max_length=400)


class AddAnalysisRequest(BaseModel):
    """Add an existing verified analysis as a block (spec §10/§11)."""

    analysis_id: uuid.UUID
    section_id: uuid.UUID | None = None
    block_type: BlockType = "analysis"
    title: str | None = Field(default=None, max_length=255)


class AddAnalysisResponse(BaseModel):
    block: ReportBlockRendered
    section_id: uuid.UUID | None = None
    # True when the report already held this analysis as this block type: the
    # existing block is returned and nothing new is created (HTTP 200).
    already_present: bool = False


class ApplyStructureSection(BaseModel):
    title: RequiredName
    description: str | None = Field(default=None, max_length=2000)
    analysis_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class ApplyStructureRequest(BaseModel):
    """A reviewed structure (usually an accepted AI proposal) applied in ONE
    transaction: every section and analysis block is created, or none is."""

    sections: list[ApplyStructureSection] = Field(min_length=1, max_length=12)
    block_type: AnalysisBlockType = "analysis"


class ApplyStructureResponse(BaseModel):
    report: "ReportDetail"
    created_sections: int
    added_analyses: int
    # Analyses left out because the report already shows them as this block
    # type. (An id listed twice in the request is placed once, where it first
    # appears, and is not reported here.)
    skipped_analysis_ids: list[uuid.UUID] = []


class RemoveAnalysisResponse(BaseModel):
    removed: bool


# ------------------------------------------------------------- summary help


class PrepareSummaryRequest(BaseModel):
    """Ask the backend to prepare a presentation summary for one analysis.

    The backend verifies every number against the analysis's deterministic
    verified facts, stores the presentation-only fields on the block, and
    returns the enriched block. The summary is a SUGGESTION until applied;
    applying re-validates it through the existing report services."""

    analysis_id: uuid.UUID
    section_id: uuid.UUID | None = None


class PrepareSummaryResponse(BaseModel):
    block: ReportBlockRendered


class GenerateConclusionRequest(BaseModel):
    """Ask the backend to compose a verified conclusion for the whole report.
    The result is a SUGGESTION (reviewed/suggested, never applied until the
    user approves it)."""

    request: str | None = None


class GenerateConclusionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action: ReportAIActionEntry


class ReportFromDashboardRequest(BaseModel):
    dashboard_id: uuid.UUID
    name: RequiredName
    description: str | None = Field(default=None, max_length=2000)


class AvailableAnalysis(BaseModel):
    """One row in the report builder's analysis picker (spec §11): existing
    records only -- populated with zero SQL executions."""

    analysis_id: uuid.UUID
    question: str
    analysis_type: str | None
    status: str
    executed: bool
    created_at: datetime


class AvailableAnalysesResponse(BaseModel):
    analyses: list[AvailableAnalysis]


class GenerateSummaryRequest(BaseModel):
    section_id: uuid.UUID | None = None


class GenerateSummaryResponse(BaseModel):
    summary: str
    block_id: uuid.UUID
    verified_values_used: list[str] = []


class StructureProposalSection(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    analysis_ids: list[uuid.UUID] = []


class StructureProposal(BaseModel):
    """The AI-proposed report skeleton; the backend has re-validated every
    analysis id against the source (unknown ids dropped) before returning."""

    name: str
    description: str | None = None
    sections: list[StructureProposalSection]


class ProposeStructureRequest(BaseModel):
    name: RequiredName


class ProposeStructureResponse(BaseModel):
    proposal: StructureProposal
    available_analysis_count: int


# -------------------------------------------------- AI assistant (Phase 24)


AIActionType = Literal[
    "assistant", "executive_summary", "restructure", "rewrite", "conclusion", "check", "missing_analysis"
]
AIActionStatus = Literal["suggested", "applied", "dismissed"]


class AIActionRequest(BaseModel):
    """Freeform assistant request. Untrusted input: treated as data."""

    request: str = Field(min_length=1, max_length=2000)
    audience: str | None = Field(default=None, max_length=20)


class AITextActionRequest(BaseModel):
    request: str | None = Field(default=None, max_length=2000)


class AIRewriteRequest(BaseModel):
    """Rewrite target audience (spec §11): meaning must be preserved."""

    audience: Literal["executive", "business", "technical", "simple", "concise"] = "business"
    request: str | None = Field(default=None, max_length=2000)


class AIActionReviewRequest(BaseModel):
    reviewed_by: str | None = Field(default=None, max_length=255)


class ReportAIActionEntry(BaseModel):
    """One AI action as the review UI needs it. `result` is the backend-
    normalized payload (verified ids, claim statuses, preview data) -- never
    a raw AI prompt, and never exposed on shared reports."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    report_id: uuid.UUID
    action_type: AIActionType
    input_context_hash: str | None = None
    request_text: str | None = None
    proposed_changes: dict[str, Any]
    result: dict[str, Any]
    reason: str | None = None
    status: AIActionStatus
    applied_at: datetime | None = None
    reviewed_by: str | None = None
    created_at: datetime
    updated_at: datetime


class ReportAIActionListResponse(BaseModel):
    actions: list[ReportAIActionEntry]


class ReportAIApplyResponse(BaseModel):
    applied: dict[str, Any]
    report: ReportDetail
    prepared_summary: dict[str, Any] | None = None
