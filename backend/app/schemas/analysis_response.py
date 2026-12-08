"""The final, stable contract POST /analysis/query returns. Everything else in
the analysis pipeline (generation, validation, execution, result processing)
feeds into this -- later consumers (tables, charts, KPI cards, an eventual
business-insight layer) should only ever need to read an AnalysisResponse, not
reach back into Analysis.result_metadata.

Deliberately separates:
  - `result`   -- the DATA FACT: exactly what the validated, executed SQL returned.
  - `summary`  -- a deterministic, calculated-from-`result` sentence. Never an
                  LLM's arithmetic, never a causal/interpretive claim.
  - `evidence` -- what was actually verified (SQL validated? executed?), so
                  "verified" always means "validated + executed + result
                  returned", never just "an LLM said so".
"""

import datetime
import uuid
from typing import Literal

from pydantic import BaseModel

from app.analysis.schemas import PlanSummary
from app.insights.schemas import BusinessInsightResponse
from app.schemas.analysis import AnalysisErrorDetail, AnalysisType
from app.schemas.analysis_result import AnalysisResult
from app.visualization.schemas import VisualizationResponse

ResultQuality = Literal["complete", "truncated", "empty"]


class SQLEvidence(BaseModel):
    """`query` is the AI's PROPOSAL. `executed_query` is what the backend's
    validator normalized and the read-only executor actually ran -- set only
    when validation passed. They are kept apart so the UI never presents an
    unvalidated proposal as the executed query."""

    query: str | None = None
    validated: bool = False
    executed_query: str | None = None
    # Validator error codes (e.g. NON_READ_ONLY, INVALID_TABLE) when rejected.
    rejection_reasons: list[str] = []


class AnalysisEvidence(BaseModel):
    """States what was actually verified -- never just "an AI said so"."""

    source: Literal["dataset"] = "dataset"
    dataset_id: uuid.UUID
    # Display name captured with the response, so the evidence rail can show
    # the human-readable source without a second client lookup. Optional for
    # older callers/tests; the UI keeps its em-dash fallback when absent.
    dataset_name: str | None = None
    analysis_id: uuid.UUID
    validated_sql: bool = False
    executed: bool = False


class AnalysisMetadata(BaseModel):
    row_count: int | None = None
    column_count: int | None = None
    execution_time_ms: int | None = None
    truncated: bool | None = None
    quality: ResultQuality | None = None
    warnings: list[str] = []


class AnalysisResponse(BaseModel):
    analysis_id: uuid.UUID
    status: str
    question: str
    analysis_type: AnalysisType | None = None
    confidence: float | None = None

    # A concise, public-facing summary of what the planner decided this
    # analysis needs (see app/analysis/planner.py) -- not the full internal
    # plan (candidate_dimensions/required_columns/etc are not exposed here).
    plan: PlanSummary | None = None

    sql: SQLEvidence | None = None
    result: AnalysisResult | None = None
    summary: str | None = None

    # Presentation metadata only -- describes how a UI *could* render `result`.
    # Never changes result.rows/result.columns; only present when there's a
    # result to visualize (i.e. status == "completed").
    visualization: VisualizationResponse | None = None

    # Evidence-grounded explanation of `result` -- every numeric claim in here
    # has been independently re-verified against deterministic calculations
    # (see app/insights/evidence.py). `insights.generated: false` means the
    # analysis itself is still fully valid; only the optional explanation
    # layer didn't produce anything (low confidence, AI error, ...).
    insights: BusinessInsightResponse | None = None

    evidence: AnalysisEvidence
    metadata: AnalysisMetadata

    # Carried over from the generation/validation stages -- still useful to the
    # client even though they aren't part of the spec's suggested core shape.
    clarification_question: str | None = None
    error: AnalysisErrorDetail | None = None


class RecentAnalysisEntry(BaseModel):
    """Minimal, navigation-only projection of an analysis for the sidebar.

    Deliberately carries no question/result payload beyond what a "recent
    analyses" link needs -- the full record is fetched from
    GET /analysis/{analysis_id} when the user opens it.
    """

    analysis_id: uuid.UUID
    question: str
    created_at: datetime.datetime
