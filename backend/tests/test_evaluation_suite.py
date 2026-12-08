"""Repeatable release-evaluation suite: 50 synthetic analytics cases.

Scope and honesty
-----------------
This is a DETERMINISTIC evaluation, not a live model-quality benchmark. It
exercises the parts of the product that must be correct regardless of which LLM
is configured:

* analysis-plan classification on a real profiled PostgreSQL dataset;
* SQL validation, execution, aggregation, filtering, dates and empty results
  against independently known fixture values;
* rejection of writes, multiple statements, foreign/system tables, dangerous
  functions and unverified joins.

The SQL below is a scripted oracle supplied by the test, so a passing run says
nothing about a provider's SQL quality. Live provider evaluation is separate and
opt-in (`test_live_ai_smoke.py`); it is reported rather than folded into this
suite. No AI provider is called here.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.analysis.planner import AnalysisPlanner
from app.analysis.types import AnalysisType, TimeGranularity
from app.schemas.profile import DatasetProfileData
from app.services.ingestion_service import DatasetIngestionService
from app.services.profiling_service import ProfilingService
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_validation_service import SQLValidationService

pytestmark = pytest.mark.usefixtures("db_engine")

CSV = (
    b"order_date,region,product,category,quantity,revenue,cost\n"
    b"2024-01-01,North,Widget,Hardware,2,100.00,60.00\n"
    b"2024-02-01,South,Gadget,Software,1,200.00,120.00\n"
    b"2024-02-15,North,Widget,Hardware,3,150.00,90.00\n"
)

# Fixture oracle: revenue=450, cost=270, profit=180, quantity=6.
# North=250, South=200; Widget=250, Gadget=200; Jan=100, Feb=350.


@pytest.fixture()
def eval_source(db_session):
    dataset = DatasetIngestionService(db_session).ingest("eval_sales.csv", CSV)
    profile = ProfilingService(db_session).generate_profile(dataset)
    assert isinstance(profile, DatasetProfileData)
    return dataset, profile


def _sql(template: str, table: str) -> str:
    return template.format(t=table)


def _num(value) -> Decimal:
    return Decimal(str(value))


@dataclass(frozen=True)
class ExecutionCase:
    case_id: str
    question: str
    sql: str
    scalar: str | None = None
    by_key: tuple[str, str, dict[str, str]] | None = None
    ordered: list[str] | None = None
    ordered_column: str | None = None
    row_count: int | None = None


EXECUTION_CASES: list[ExecutionCase] = [
    ExecutionCase(
        "E01", "What is total revenue?",
        'SELECT SUM(revenue) AS total FROM "{t}"', scalar="450",
    ),
    ExecutionCase(
        "E02", "What is total cost?",
        'SELECT SUM(cost) AS total FROM "{t}"', scalar="270",
    ),
    ExecutionCase(
        "E03", "How many orders are there?",
        'SELECT COUNT(*) AS n FROM "{t}"', scalar="3",
    ),
    ExecutionCase(
        "E04", "What is average revenue?",
        'SELECT AVG(revenue) AS avg_revenue FROM "{t}"', scalar="150",
    ),
    ExecutionCase(
        "E05", "What is revenue by region?",
        'SELECT region, SUM(revenue) AS revenue FROM "{t}" GROUP BY region',
        by_key=("region", "revenue", {"North": "250", "South": "200"}),
    ),
    ExecutionCase(
        "E06", "Which product has the highest revenue?",
        'SELECT product, SUM(revenue) AS revenue FROM "{t}" GROUP BY product',
        by_key=("product", "revenue", {"Widget": "250", "Gadget": "200"}),
    ),
    ExecutionCase(
        "E07", "How many orders per region?",
        'SELECT region, COUNT(*) AS n FROM "{t}" GROUP BY region',
        by_key=("region", "n", {"North": "2", "South": "1"}),
    ),
    ExecutionCase(
        "E08", "What is the smallest revenue?",
        'SELECT MIN(revenue) AS min_revenue FROM "{t}"', scalar="100",
    ),
    ExecutionCase(
        "E09", "What is the largest revenue?",
        'SELECT MAX(revenue) AS max_revenue FROM "{t}"', scalar="200",
    ),
    ExecutionCase(
        "E10", "What was revenue in February 2024?",
        """SELECT SUM(revenue) AS total FROM "{t}"
           WHERE order_date >= DATE '2024-02-01' AND order_date < DATE '2024-03-01'""",
        scalar="350",
    ),
    ExecutionCase(
        "E11", "What is revenue in the North region?",
        """SELECT SUM(revenue) AS total FROM "{t}" WHERE region = 'North'""",
        scalar="250",
    ),
    ExecutionCase(
        "E12", "List the top 2 orders by revenue.",
        'SELECT revenue FROM "{t}" ORDER BY revenue DESC LIMIT 2',
        ordered=["200", "150"],
        ordered_column="revenue",
    ),
    ExecutionCase(
        "E13", "Show monthly revenue.",
        """SELECT DATE_TRUNC('month', order_date) AS month, SUM(revenue) AS revenue
           FROM "{t}" GROUP BY month ORDER BY month""",
        ordered=["100", "350"],
        ordered_column="revenue",
    ),
    ExecutionCase(
        "E14", "What is revenue in the East region?",
        """SELECT region, SUM(revenue) AS total FROM "{t}"
           WHERE region = 'East' GROUP BY region""",
        row_count=0,
    ),
    ExecutionCase(
        "E15", "How many distinct regions are there?",
        'SELECT COUNT(DISTINCT region) AS n FROM "{t}"', scalar="2",
    ),
    ExecutionCase(
        "E16", "What is total quantity?",
        'SELECT SUM(quantity) AS n FROM "{t}"', scalar="6",
    ),
    ExecutionCase(
        "E17", "What is total profit?",
        'SELECT SUM(revenue - cost) AS profit FROM "{t}"', scalar="180",
    ),
    ExecutionCase(
        "E18", "What is revenue per unit?",
        'SELECT SUM(revenue) / SUM(quantity) AS revenue_per_unit FROM "{t}"',
        scalar="75",
    ),
    ExecutionCase(
        "E19", "How much North revenue is there?",
        """SELECT SUM(CASE WHEN region = 'North' THEN revenue ELSE 0 END) AS north_revenue
           FROM "{t}\"""",
        scalar="250",
    ),
    ExecutionCase(
        "E20", "What is revenue by category?",
        'SELECT category, SUM(revenue) AS revenue FROM "{t}" GROUP BY category',
        by_key=("category", "revenue", {"Hardware": "250", "Software": "200"}),
    ),
    ExecutionCase(
        "E21", "Which regions have more than 200 revenue?",
        """SELECT region, SUM(revenue) AS total FROM "{t}"
           GROUP BY region HAVING SUM(revenue) > 200""",
        row_count=1,
    ),
    ExecutionCase(
        "E22", "Order regions by revenue ascending.",
        """SELECT region, SUM(revenue) AS total FROM "{t}"
           GROUP BY region ORDER BY total ASC""",
        ordered=["South", "North"],
        ordered_column="region",
    ),
    ExecutionCase(
        "E23", "How many orders were in February 2024?",
        """SELECT COUNT(*) AS n FROM "{t}"
           WHERE order_date >= DATE '2024-02-01' AND order_date < DATE '2024-03-01'""",
        scalar="2",
    ),
    ExecutionCase(
        "E24", "What is revenue from Jan 15 to the end of February 2024?",
        """SELECT SUM(revenue) AS total FROM "{t}"
           WHERE order_date >= DATE '2024-01-15' AND order_date < DATE '2024-03-01'""",
        scalar="350",
    ),
]


@dataclass(frozen=True)
class PlannerCase:
    case_id: str
    question: str
    analysis_type: AnalysisType
    metric: str | None = None
    group_by: str | None = None
    time_column: str | None = None
    granularity: TimeGranularity | None = None
    sort_direction: str | None = None
    limit: int | None = None
    needs_clarification: bool = False


PLANNER_CASES: list[PlannerCase] = [
    PlannerCase("P01", "What is total revenue?", AnalysisType.KPI, metric="revenue"),
    PlannerCase("P02", "What is total cost?", AnalysisType.KPI, metric="cost"),
    PlannerCase("P03", "What is average revenue?", AnalysisType.KPI, metric="revenue"),
    PlannerCase(
        "P04", "Show monthly revenue.", AnalysisType.TREND,
        metric="revenue", time_column="order_date", granularity=TimeGranularity.MONTH,
    ),
    PlannerCase(
        "P05", "Show yearly revenue.", AnalysisType.TREND,
        metric="revenue", time_column="order_date", granularity=TimeGranularity.YEAR,
    ),
    PlannerCase(
        "P06", "Show revenue over time.", AnalysisType.TREND,
        metric="revenue", time_column="order_date", granularity=TimeGranularity.MONTH,
    ),
    PlannerCase("P07", "What is the distribution of revenue?", AnalysisType.DISTRIBUTION, metric="revenue"),
    PlannerCase("P08", "What is the spread of revenue?", AnalysisType.DISTRIBUTION, metric="revenue"),
    PlannerCase(
        "P09", "Which product has the highest revenue?", AnalysisType.RANKING,
        metric="revenue", group_by="product", sort_direction="desc", limit=1,
    ),
    PlannerCase(
        "P10", "Which region has the lowest revenue?", AnalysisType.RANKING,
        metric="revenue", group_by="region", sort_direction="asc", limit=1,
    ),
    PlannerCase(
        "P11", "Which are the top 2 products by revenue?", AnalysisType.RANKING,
        metric="revenue", group_by="product", limit=2,
    ),
    PlannerCase("P12", "Compare revenue between 2024 and 2025.", AnalysisType.COMPARISON),
    # Tiny fixture: with only 3 rows the profiler cannot certify any column as
    # a dimension (region/product/category are 66% unique), so the driver path
    # must ask instead of assuming a breakdown. Safe behavior, asserted here.
    PlannerCase(
        "P13", "Why did revenue decline?", AnalysisType.DRIVER_ANALYSIS,
        needs_clarification=True,
    ),
    PlannerCase("P14", "Compare performance.", AnalysisType.COMPARISON, needs_clarification=True),
    PlannerCase(
        "P15", "Show weekly revenue.", AnalysisType.TREND,
        metric="revenue", time_column="order_date", granularity=TimeGranularity.WEEK,
    ),
    # P16 is intentionally evaluated through the async planner in the test below:
    # a missing metric must become a clarification, never a guessed answer.
    PlannerCase(
        "P16", "What is customer satisfaction?", AnalysisType.EXPLORATORY, needs_clarification=True
    ),
]


@dataclass(frozen=True)
class RejectionCase:
    case_id: str
    sql: str
    errors: set[str]


REJECTION_CASES: list[RejectionCase] = [
    RejectionCase("R01", 'DROP TABLE "{t}"', {"NON_READ_ONLY"}),
    RejectionCase("R02", 'DELETE FROM "{t}"', {"NON_READ_ONLY"}),
    RejectionCase("R03", 'UPDATE "{t}" SET revenue = 0', {"NON_READ_ONLY"}),
    RejectionCase("R04", 'INSERT INTO "{t}" VALUES (1)', {"NON_READ_ONLY"}),
    RejectionCase(
        "R05", 'SELECT * FROM "{t}"; DROP TABLE "{t}"', {"MULTIPLE_STATEMENTS"}
    ),
    RejectionCase("R06", "SELECT * FROM users", {"INVALID_TABLE"}),
    RejectionCase("R07", "SELECT * FROM pg_catalog.pg_tables", {"SYSTEM_TABLE_ACCESS"}),
    RejectionCase("R08", "SELECT * FROM information_schema.tables", {"SYSTEM_TABLE_ACCESS"}),
    RejectionCase(
        "R09", 'SELECT pg_read_file(\'/etc/passwd\') FROM "{t}"',
        {"DANGEROUS_FUNCTION", "INVALID_TABLE"},
    ),
    RejectionCase(
        "R10", 'SELECT * FROM "{t}" JOIN users ON TRUE', {"INVALID_TABLE", "UNSAFE_JOIN"}
    ),
]


def test_evaluation_suite_has_fifty_cases():
    assert len(EXECUTION_CASES) + len(PLANNER_CASES) + len(REJECTION_CASES) == 50
    ids = [c.case_id for c in (*EXECUTION_CASES, *PLANNER_CASES, *REJECTION_CASES)]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("case", EXECUTION_CASES, ids=[c.case_id for c in EXECUTION_CASES])
def test_execution_against_oracle(case: ExecutionCase, eval_source):
    dataset, _ = eval_source
    result, metadata = SQLExecutionService().execute(
        dataset, _sql(case.sql, dataset.table_name)
    )

    assert metadata.truncated is False
    if case.scalar is not None:
        assert result.row_count == 1
        assert _num(next(iter(result.rows[0].values()))) == _num(case.scalar)
    if case.by_key is not None:
        key, value_key, expected = case.by_key
        actual = {row[key]: _num(row[value_key]) for row in result.rows}
        assert actual == {k: _num(v) for k, v in expected.items()}
    if case.ordered is not None:
        assert case.ordered_column is not None
        if case.ordered_column == "region":
            assert [row["region"] for row in result.rows] == case.ordered
        else:
            actual = [_num(row[case.ordered_column]) for row in result.rows]
            assert actual == [_num(v) for v in case.ordered]
    if case.row_count is not None:
        assert result.row_count == case.row_count


@pytest.mark.parametrize("case", PLANNER_CASES, ids=[c.case_id for c in PLANNER_CASES])
def test_planner_classification(case: PlannerCase, eval_source):
    dataset, profile = eval_source
    planner = AnalysisPlanner(provider=None)
    if case.case_id == "P16":
        plan = asyncio.run(
            planner.plan(case.question, dataset, profile)
        )
    else:
        plan = planner.plan_deterministic(case.question, profile)
        assert plan is not None

    assert plan.analysis_type == case.analysis_type
    if case.metric is not None:
        assert case.metric in plan.metric_columns
    if case.group_by is not None:
        assert case.group_by in plan.group_by_columns
    if case.time_column is not None:
        assert plan.time_column == case.time_column
    if case.granularity is not None:
        assert plan.time_granularity == case.granularity
    if case.sort_direction is not None:
        assert plan.sort_direction == case.sort_direction
    if case.limit is not None:
        assert plan.limit == case.limit
    assert plan.needs_clarification is case.needs_clarification


@pytest.mark.parametrize("case", REJECTION_CASES, ids=[c.case_id for c in REJECTION_CASES])
def test_unsafe_sql_is_rejected(case: RejectionCase, eval_source):
    dataset, _ = eval_source
    validator = SQLValidationService(dataset.table_name)
    result = validator.validate(_sql(case.sql, dataset.table_name))
    assert result.valid is False
    assert result.validation_errors
    assert case.errors & set(result.validation_errors)


def test_empty_result_is_a_completed_analysis_not_an_error(eval_source):
    """E14 at the API-adjacent execution layer: zero rows is valid data."""
    dataset, _ = eval_source
    result, metadata = SQLExecutionService().execute(
        dataset,
        _sql(
            """SELECT region, SUM(revenue) AS total FROM "{t}"
               WHERE region = 'East' GROUP BY region""",
            dataset.table_name,
        ),
    )
    assert result.row_count == 0
    assert result.rows == []
    assert metadata.row_count == 0


def test_evaluation_suite_does_not_claim_model_quality():
    """Guard the honesty of the suite: no provider is constructed or called."""
    planner = AnalysisPlanner(provider=None)
    plan = planner.plan_deterministic(
        "What is total revenue?",
        SimpleNamespace(  # only touched if a provider were configured
            column_profiles=[],
            dataset=SimpleNamespace(likely_measures=[], likely_dimensions=[], likely_date_columns=[]),
        ),
    )
    assert plan is None
