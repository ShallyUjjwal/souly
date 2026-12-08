"""AnalysisPlan: the intermediate contract between "what is the user asking"
and "what SQL answers it". The SQL generator receives a plan, not just a raw
question -- this is what keeps SQL generation from being the first reasoning
step (see app/analysis/planner.py for why that matters).
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.analysis.types import AnalysisType, TimeGranularity


class ColumnRequirement(BaseModel):
    """Distinguishes a column that already exists in the dataset from a metric
    that would need to be derived (e.g. profit = revenue - cost). The planner
    must never silently treat a derived metric as though it were a real column.
    """

    name: str
    exists: bool
    derived: bool = False
    derivation: str | None = None  # e.g. "revenue - cost"; only set when derived


class PlanConstraint(BaseModel):
    """A requirement the plan makes of the SQL that answers it, expressed in a
    form backend code can verify against the generated statement.

    These never become SQL on their own: the SQL generator is told about them,
    and ``app/analysis/conformance.py`` checks the generated SQL actually
    satisfies each one before it is executed. A missing constraint is a refused
    analysis, not a silently broader answer.
    """

    kind: Literal["time_period", "comparison", "filter", "grouping"]
    description: str
    column: str | None = None
    # Multi-table plans only: the PHYSICAL table the column must come from, so
    # a same-named column of another table cannot satisfy the requirement.
    table: str | None = None
    values: list[str] = []


class AIAnalysisPlanSuggestion(BaseModel):
    """What the AI is asked to propose when deterministic planning can't
    confidently classify a question. Deliberately narrower than AnalysisPlan:
    it never includes `question`, `supported`, or `required_columns` -- those
    are always computed by backend code (see AnalysisPlanner._reconcile), never
    trusted from the AI directly. Backend rules remain authoritative.
    """

    analysis_type: AnalysisType
    confidence: float = Field(ge=0.0, le=1.0)
    metric_columns: list[str] = []
    group_by_columns: list[str] = []
    time_column: str | None = None
    time_granularity: TimeGranularity | None = None
    filters: list[str] = []
    comparison_period: str | None = None
    sort_direction: Literal["asc", "desc"] | None = None
    limit: int | None = None
    candidate_dimensions: list[str] = []
    candidate_metrics: list[str] = []
    needs_clarification: bool = False
    clarification_question: str | None = None


class AnalysisPlan(BaseModel):
    analysis_type: AnalysisType
    # Whether this plan is actually executable against the real dataset --
    # always set by backend consistency checks (see AnalysisPlanner), never
    # taken as-is from the AI. A plan can be needs_clarification=False and
    # still supported=False if it references data the dataset doesn't have.
    supported: bool = True
    # 0.0-1.0: how confident the planner is in this classification. NOT a
    # probability that the analysis itself is correct -- see the confidence
    # policy note in planner.py.
    confidence: float = Field(ge=0.0, le=1.0)
    question: str

    required_columns: list[ColumnRequirement] = []
    group_by_columns: list[str] = []
    metric_columns: list[str] = []
    time_column: str | None = None
    time_granularity: TimeGranularity | None = None
    filters: list[str] = []
    comparison_period: str | None = None
    sort_direction: Literal["asc", "desc"] | None = None
    limit: int | None = None

    # Mandatory, verifiable requirements (explicit time periods, comparisons,
    # conversation-resolved filters). Checked against the generated SQL by
    # app/analysis/conformance.py before anything executes.
    constraints: list[PlanConstraint] = []

    # Populated mainly for DRIVER_ANALYSIS/EXPLORATORY: dimensions/metrics that
    # *could* be investigated, from the dataset's own profile -- never a claim
    # about which one actually explains anything.
    candidate_dimensions: list[str] = []
    candidate_metrics: list[str] = []

    needs_clarification: bool = False
    clarification_question: str | None = None


class PlanSummary(BaseModel):
    """The concise, public-facing slice of an AnalysisPlan returned by the API
    -- internal detail like required_columns/candidate_* is not exposed."""

    analysis_type: AnalysisType
    metric_columns: list[str] = []
    group_by_columns: list[str] = []
    time_column: str | None = None
    time_granularity: TimeGranularity | None = None
    sort_direction: Literal["asc", "desc"] | None = None
    limit: int | None = None
    comparison_period: str | None = None
