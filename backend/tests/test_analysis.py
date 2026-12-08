import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import AIProvider, AIProviderError, AIResponseError, AITimeoutError
from app.analysis.schemas import AIAnalysisPlanSuggestion
from app.analysis.types import AnalysisType
from app.dependencies import get_db
from app.ai.provider import get_ai_provider
from app.insights.schemas import AIInsightResponse, AIInsightSuggestion
from app.main import app
from app.models import Analysis, Dataset
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService


class FakeAIProvider(AIProvider):
    """Test double for all THREE calls the pipeline can make to the AI
    provider: analysis planning (AIAnalysisPlanSuggestion), SQL generation
    (SQLGenerationResult), and -- after a successful execution -- business
    insight generation (AIInsightResponse). Dispatched by the requested
    response_model. Records the prompts it was called with (the LAST call) so
    tests can assert the right dataset's context/table name was actually sent.

    Most existing tests use simple, deterministically-classifiable questions
    (e.g. "What is total revenue?"), so the planner never calls this at all for
    them -- only tests with a genuinely ambiguous/ungrouped question exercise
    the plan_suggestion path. When no explicit plan_suggestion/insight_response
    is given, a permissive default is used so existing tests don't need to
    care about planning-stage or insight-stage behavior at all.
    """

    def __init__(
        self,
        response: SQLGenerationResult | None = None,
        exception: Exception | None = None,
        plan_suggestion: AIAnalysisPlanSuggestion | None = None,
        insight_response: AIInsightResponse | None = None,
    ):
        self._response = response
        self._exception = exception
        self._plan_suggestion = plan_suggestion
        self._insight_response = insight_response
        self.last_system_prompt: str | None = None
        self.last_user_prompt: str | None = None
        # Per-call-type prompt capture so tests can assert on exactly the
        # planning / SQL-generation / insight prompts independently.
        self.last_plan_user_prompt: str | None = None
        self.last_sql_user_prompt: str | None = None
        self.last_insight_user_prompt: str | None = None
        self.call_count = 0
        self.plan_call_count = 0
        self.sql_call_count = 0
        self.insight_call_count = 0

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        self.call_count += 1
        self.last_system_prompt = system_prompt
        self.last_user_prompt = user_prompt
        if response_model is AIAnalysisPlanSuggestion:
            self.last_plan_user_prompt = user_prompt
        elif response_model is AIInsightResponse:
            self.last_insight_user_prompt = user_prompt
        else:
            self.last_sql_user_prompt = user_prompt
        if self._exception is not None:
            raise self._exception

        if response_model is AIAnalysisPlanSuggestion:
            self.plan_call_count += 1
            if self._plan_suggestion is not None:
                return self._plan_suggestion
            if self._response is not None:
                return AIAnalysisPlanSuggestion(
                    analysis_type=self._response.analysis_type,
                    confidence=self._response.confidence,
                    needs_clarification=self._response.clarification_needed,
                    clarification_question=self._response.clarification_question,
                )
            return AIAnalysisPlanSuggestion(
                analysis_type=AnalysisType.EXPLORATORY,
                confidence=0.3,
                needs_clarification=True,
                clarification_question="Could you clarify what you'd like to analyze?",
            )

        if response_model is AIInsightResponse:
            self.insight_call_count += 1
            if self._insight_response is not None:
                return self._insight_response
            # Permissive default: no claims at all, so evidence validation
            # trivially passes regardless of what the underlying result is.
            return AIInsightResponse(summary="", insights=[], possible_drivers=[], limitations=[])

        assert response_model is SQLGenerationResult
        self.sql_call_count += 1
        return self._response


@pytest.fixture()
def make_client(db_session):
    def _override_get_db():
        yield db_session

    def _make(fake_provider: FakeAIProvider) -> TestClient:
        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_ai_provider] = lambda: fake_provider
        return TestClient(app, raise_server_exceptions=False)

    yield _make

    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_ai_provider, None)


@pytest.fixture()
def ready_dataset(db_session) -> Dataset:
    return DatasetIngestionService(db_session).ingest(
        "sales.csv",
        b"order_date,region,revenue\n2024-01-01,North,100\n2024-01-02,South,200\n2024-01-03,North,150\n",
    )


pytestmark_db = pytest.mark.usefixtures("db_engine")


# --------------------------------------------------------------------- supported


@pytestmark_db
def test_supported_question_returns_completed_result(make_client, ready_dataset):
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.95,
            sql=f'SELECT SUM(revenue) AS total_revenue FROM "{ready_dataset.table_name}"',
            clarification_needed=False,
            clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "What is total revenue?"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "completed"
    assert body["analysis_type"] == "kpi"
    assert body["confidence"] == 0.95
    assert body["sql"]["query"] is not None
    assert ready_dataset.table_name in body["sql"]["query"]
    assert body["sql"]["validated"] is True
    assert body["clarification_question"] is None


def test_generated_and_executed_sql_are_consistent(make_client, ready_dataset):
    raw = f'SELECT   SUM(revenue) AS total_revenue\nFROM "{ready_dataset.table_name}";'
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.95,
            sql=raw,
            clarification_needed=False,
            clarification_question=None,
        )
    )
    client = make_client(fake)
    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "What is total revenue?"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "completed"
    assert body["evidence"]["executed"] is True
    # The proposal is preserved verbatim; execution uses the validator's
    # normalized form of that exact statement (no independent rewrite).
    assert body["sql"]["query"] == raw
    executed = body["sql"]["executed_query"]
    assert executed and executed.strip() == executed and not executed.endswith(";")
    assert ready_dataset.table_name in executed
    assert body["result"]["rows"][0]["total_revenue"] == "450"

    detail = client.get(f"/analysis/{body['analysis_id']}").json()
    assert detail["sql"]["executed_query"] == executed
    assert body["error"] is None

    assert body["result"]["row_count"] == 1
    assert body["result"]["rows"][0]["total_revenue"] == "450"

    # The planner classified this deterministically (KPI, single measure)
    # before any SQL was generated -- the plan summary is exposed in the response.
    assert body["plan"]["analysis_type"] == "kpi"
    assert body["plan"]["metric_columns"] == ["revenue"]

    assert body["summary"] == "Total revenue is 450."

    assert body["evidence"]["dataset_id"] == str(ready_dataset.id)
    assert body["evidence"]["validated_sql"] is True
    assert body["evidence"]["executed"] is True

    assert body["metadata"]["row_count"] == 1
    assert body["metadata"]["quality"] == "complete"
    assert body["metadata"]["warnings"] == []
    assert body["metadata"]["execution_time_ms"] is not None

    # A single numeric value in a single row -> deterministic KPI recommendation.
    assert body["visualization"]["primary"]["type"] == "kpi"
    assert body["visualization"]["primary"]["y_axis"] == "total_revenue"


@pytestmark_db
def test_supported_question_group_by_returns_ranking_summary(make_client, ready_dataset):
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="aggregation",
            confidence=0.9,
            sql=(
                f'SELECT region, SUM(revenue) AS revenue FROM "{ready_dataset.table_name}" '
                f"GROUP BY region ORDER BY region"
            ),
            clarification_needed=False,
            clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Revenue by region?"},
    )
    body = response.json()
    assert body["status"] == "completed"
    assert body["result"]["row_count"] == 2
    regions = {row["region"] for row in body["result"]["rows"]}
    assert regions == {"North", "South"}
    # North (250) outranks South (200) -- every value in the summary must come
    # straight from the result, never be invented.
    assert body["summary"] == "North has the highest reported revenue at 250."

    # category + numeric result -> deterministic bar recommendation, with
    # table (and, since only 2 categories, pie) offered as alternatives.
    assert body["visualization"]["primary"]["type"] == "bar"
    assert body["visualization"]["primary"]["x_axis"] == "region"
    assert body["visualization"]["primary"]["y_axis"] == "revenue"
    alt_types = {a["type"] for a in body["visualization"]["alternatives"]}
    assert "table" in alt_types


# ---------------------------------------------------------------- visualization


@pytestmark_db
def test_visualization_never_alters_the_result(make_client, ready_dataset):
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="ranking", confidence=0.9,
            sql=(
                f'SELECT region, SUM(revenue) AS revenue FROM "{ready_dataset.table_name}" '
                f"GROUP BY region ORDER BY region"
            ),
            clarification_needed=False, clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Revenue by region?"},
    )
    body = response.json()
    # The visualization's limit (if any) must never have discarded rows from
    # the authoritative result -- the raw result stays complete regardless of
    # what the visualization layer recommends showing. With only 2 categories
    # (well under the chart-category threshold), no limit is even suggested.
    assert body["result"]["row_count"] == len(body["result"]["rows"]) == 2
    assert body["visualization"]["primary"]["limit"] is None


@pytestmark_db
def test_visualization_present_for_trend_question(make_client, db_session):
    dataset = DatasetIngestionService(db_session).ingest(
        "sales.csv",
        b"order_date,revenue\n2024-01-01,100\n2024-02-01,120\n2024-03-01,150\n",
    )
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="trend", confidence=0.9,
            sql=f'SELECT order_date, revenue FROM "{dataset.table_name}" ORDER BY order_date',
            clarification_needed=False, clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(dataset.id), "question": "Show revenue over time."},
    )
    body = response.json()
    assert body["status"] == "completed"
    assert body["visualization"]["primary"]["type"] == "line"
    assert body["visualization"]["primary"]["sort"] == "chronological"


@pytestmark_db
def test_no_visualization_when_no_result(make_client, ready_dataset):
    """needs_clarification/failed analyses never produce a visualization --
    there is no result to visualize."""
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=False, analysis_type="exploratory", confidence=0.3, sql=None,
            clarification_needed=True, clarification_question="Which metric?",
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Compare things."},
    )
    body = response.json()
    assert body["status"] == "needs_clarification"
    assert body["visualization"] is None


# --------------------------------------------------------------------- insights


@pytestmark_db
def test_completed_analysis_includes_evidence_grounded_insights(make_client, ready_dataset):
    insight_response = AIInsightResponse(
        summary="North has the highest reported revenue at 250.",
        insights=[
            AIInsightSuggestion(
                type="ranking", title="North leads",
                statement="North has the highest reported revenue at 250.",
                evidence_columns=["region", "revenue"], confidence=0.9,
            )
        ],
        possible_drivers=[], limitations=[],
    )
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="ranking", confidence=0.9,
            sql=(
                f'SELECT region, SUM(revenue) AS revenue FROM "{ready_dataset.table_name}" '
                f"GROUP BY region ORDER BY region"
            ),
            clarification_needed=False, clarification_question=None,
        ),
        insight_response=insight_response,
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Revenue by region?"},
    )
    body = response.json()
    assert body["status"] == "completed"
    assert body["insights"]["generated"] is True
    assert body["insights"]["summary"] == "North has the highest reported revenue at 250."
    assert len(body["insights"]["key_insights"]) == 1
    assert body["insights"]["key_insights"][0]["evidence"]["columns"] == ["region", "revenue"]
    assert fake.insight_call_count == 1


@pytestmark_db
def test_fabricated_insight_number_is_rejected_at_api_level(make_client, ready_dataset):
    """North=250, South=200 -- an insight claiming a fabricated number must
    never reach the client, even though the underlying analysis is valid."""
    insight_response = AIInsightResponse(
        summary="Revenue grew by 900% this period.",  # fabricated, unsupported by the result
        insights=[
            AIInsightSuggestion(
                type="ranking", title="x", statement="Revenue grew by 900% this period.",
                evidence_columns=["revenue"], confidence=0.9,
            )
        ],
        possible_drivers=[], limitations=[],
    )
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="ranking", confidence=0.9,
            sql=(
                f'SELECT region, SUM(revenue) AS revenue FROM "{ready_dataset.table_name}" '
                f"GROUP BY region ORDER BY region"
            ),
            clarification_needed=False, clarification_question=None,
        ),
        insight_response=insight_response,
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Revenue by region?"},
    )
    body = response.json()
    assert body["status"] == "completed"  # the analysis itself remains valid
    assert body["insights"]["key_insights"] == []  # the fabricated claim was dropped
    assert "900" not in body["insights"]["summary"]


@pytestmark_db
def test_insight_generation_failure_never_flips_completed_analysis_to_failed(make_client, ready_dataset):
    """Insight generation is optional. If the AI provider fails specifically
    on the insight call, the already-successful analysis (SQL executed,
    result returned) must remain status=completed with insights.generated=false
    -- never turned into execution_failed."""

    class FailInsightsOnlyProvider(FakeAIProvider):
        async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
            if response_model is AIInsightResponse:
                self.insight_call_count += 1
                raise AITimeoutError()
            return await super().generate_structured_output(
                system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model
            )

    fake = FailInsightsOnlyProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="kpi", confidence=0.9,
            sql=f'SELECT SUM(revenue) AS total_revenue FROM "{ready_dataset.table_name}"',
            clarification_needed=False, clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "What is total revenue?"},
    )
    body = response.json()
    assert body["status"] == "completed"
    assert body["result"]["row_count"] == 1  # the verified result is untouched
    assert body["insights"]["generated"] is False
    assert body["insights"]["limitations"]


# ------------------------------------------------------------------- planning


@pytestmark_db
def test_planning_failure_skips_sql_generation_entirely(make_client, ready_dataset):
    """A question the planner can't resolve deterministically for lack of a
    comparison axis ("Compare performance.") must stop at needs_clarification
    without ever calling the SQL generator -- planning and generation are
    separate stages, and a planning failure must not fall through to SQL."""
    fake = FakeAIProvider(response=None)  # if this were ever called, the test should fail
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Compare performance."},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "needs_clarification"
    assert body["clarification_question"]
    assert body["sql"] is None
    assert body["result"] is None
    # Deterministic comparison-plan rejection (no 2 years found) never touches
    # the AI provider at all -- not for planning, not for SQL generation.
    assert fake.call_count == 0


@pytestmark_db
def test_plan_exposed_in_response_for_ranking_question(make_client, db_session):
    # A realistically-sized dataset: with only 3 rows, `region` is 100% unique
    # and the profiler correctly declines to call it a dimension, so the
    # planner's deterministic ranking classification (which needs a dimension
    # group-by) would not fill in group_by_columns.
    dataset = DatasetIngestionService(db_session).ingest(
        "regional_sales.csv",
        (
            b"order_date,region,revenue\n"
            b"2024-01-01,North,100\n2024-01-02,South,200\n2024-01-03,North,150\n2024-01-04,South,120\n"
            b"2024-01-05,North,180\n2024-01-06,South,140\n2024-01-07,North,160\n2024-01-08,South,110\n"
        ),
    )
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="ranking", confidence=0.9,
            sql=(
                f'SELECT region, SUM(revenue) AS revenue FROM "{dataset.table_name}" '
                f"GROUP BY region ORDER BY revenue DESC LIMIT 1"
            ),
            clarification_needed=False, clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(dataset.id), "question": "Which region has the highest revenue?"},
    )
    body = response.json()
    assert body["status"] == "completed"
    assert body["plan"]["analysis_type"] == "ranking"
    assert body["plan"]["group_by_columns"] == ["region"]
    assert body["plan"]["metric_columns"] == ["revenue"]
    assert body["plan"]["sort_direction"] == "desc"
    # internal planner detail must not leak into the public response
    assert "candidate_dimensions" not in body["plan"]
    assert "required_columns" not in body["plan"]


# --------------------------------------------------------------------- ambiguous


@pytestmark_db
def test_ambiguous_question_needs_clarification(make_client, ready_dataset):
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=False,
            analysis_type="exploratory",
            confidence=0.3,
            sql=None,
            clarification_needed=True,
            clarification_question="Which time period would you like me to look at?",
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Why is the business struggling?"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "needs_clarification"
    assert body["clarification_question"]
    assert body["sql"] is None
    assert body["result"] is None
    assert body["summary"] is None
    assert body["evidence"]["executed"] is False


# -------------------------------------------------------------------- unsupported


@pytestmark_db
def test_unsupported_question_not_marked_completed(make_client, ready_dataset):
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=False,
            analysis_type="exploratory",
            confidence=0.2,
            sql=None,
            clarification_needed=True,
            clarification_question="This dataset doesn't contain the information needed to answer that.",
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "What should we do next quarter?"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] != "completed"
    assert body["sql"] is None
    assert body["result"] is None


# --------------------------------------------------------------- write query blocked


@pytestmark_db
def test_hallucinated_write_query_never_executes(make_client, ready_dataset, db_session):
    """If the AI ever hallucinates a DELETE/UPDATE/DROP, the analysis must land on
    validation_failed -- never execution_failed, and never completed -- and the
    dataset's data must remain completely untouched."""
    from sqlalchemy import text

    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="aggregation",
            confidence=0.8,
            sql=f'DELETE FROM "{ready_dataset.table_name}"',
            clarification_needed=False,
            clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Clean up old records"},
    )
    body = response.json()
    assert body["status"] == "validation_failed"
    assert body["result"] is None
    assert body["summary"] is None
    assert body["sql"]["validated"] is False
    assert body["evidence"]["validated_sql"] is False
    assert body["evidence"]["executed"] is False

    # The specific validation error is internal detail (not part of the public
    # response contract) -- confirm it via the stored Analysis record.
    analysis = db_session.query(Analysis).filter_by(dataset_id=ready_dataset.id).one()
    assert "NON_READ_ONLY" in analysis.result_metadata["validation"]["validation_errors"]

    row_count = db_session.execute(text(f'SELECT COUNT(*) FROM "{ready_dataset.table_name}"')).scalar()
    assert row_count == 3  # nothing was deleted


@pytestmark_db
def test_ai_referencing_wrong_table_blocked(make_client, db_session):
    dataset_a = DatasetIngestionService(db_session).ingest("a.csv", b"x\n1\n2\n")
    dataset_b = DatasetIngestionService(db_session).ingest("b.csv", b"y\n3\n4\n")

    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.9,
            sql=f'SELECT * FROM "{dataset_b.table_name}"',  # wrong table for dataset_a's request
            clarification_needed=False,
            clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(dataset_a.id), "question": "Show me everything"},
    )
    body = response.json()
    assert body["status"] == "validation_failed"
    assert body["result"] is None

    analysis = db_session.query(Analysis).filter_by(dataset_id=dataset_a.id).one()
    assert "INVALID_TABLE" in analysis.result_metadata["validation"]["validation_errors"]


# --------------------------------------------------------------------- failures


@pytestmark_db
def test_provider_timeout_marks_generation_failed(make_client, ready_dataset):
    fake = FakeAIProvider(exception=AITimeoutError())
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "What is total revenue?"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "generation_failed"
    assert body["sql"] is None
    assert body["result"] is None
    assert body["summary"] is None


@pytestmark_db
def test_provider_error_marks_generation_failed(make_client, ready_dataset):
    fake = FakeAIProvider(exception=AIProviderError())
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "What is total revenue?"},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "generation_failed"


@pytestmark_db
def test_planning_provider_error_is_generation_failed_not_clarification(make_client, ready_dataset):
    """A planner outage must keep its classified error code and never be
    presented as a request for the user to rephrase the question."""
    fake = FakeAIProvider(exception=AIProviderError())
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Break down revenue across region."},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "generation_failed"
    assert (body.get("error") or {}).get("code") == "AI_PROVIDER_ERROR"
    assert body["sql"] is None
    assert body["result"] is None
    assert body["clarification_question"] is None
    assert fake.call_count == 1  # the planner was attempted, then failed
    assert fake.plan_call_count == 0  # it raised before returning a plan
    assert fake.sql_call_count == 0


@pytestmark_db
def test_invalid_ai_response_fails_gracefully(make_client, ready_dataset):
    fake = FakeAIProvider(exception=AIResponseError())
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "What is total revenue?"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "generation_failed"
    assert body["sql"] is None


def test_missing_ai_key_returns_configuration_error():
    """No db_engine/db_session needed -- AIConfigurationError is raised while
    resolving the get_ai_provider dependency, before the route body (and any DB
    access) ever runs. This must work even with no database available at all."""
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(uuid.uuid4()), "question": "What is total revenue?"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_NOT_CONFIGURED"
    assert "key" not in response.text.lower() or "api_key" not in response.text  # never echoes a key value


# ------------------------------------------------------------------ dataset scope


@pytestmark_db
def test_dataset_isolation_uses_correct_table_in_context(make_client, db_session):
    dataset_a = DatasetIngestionService(db_session).ingest("a.csv", b"secret_a\n1\n2\n")
    dataset_b = DatasetIngestionService(db_session).ingest("b.csv", b"secret_b\n3\n4\n")

    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="kpi", confidence=0.9,
            sql=f'SELECT COUNT(*) FROM "{dataset_b.table_name}"',
            clarification_needed=False, clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(dataset_b.id), "question": "How many rows?"},
    )
    assert response.status_code == 201

    # The SQL-GENERATION prompt carries the full schema context and must name
    # only the requested dataset's table/data -- never the other dataset's.
    sql_prompt = fake.last_sql_user_prompt
    assert sql_prompt is not None
    assert dataset_b.table_name in sql_prompt
    assert dataset_a.table_name not in sql_prompt
    assert "secret_b" in sql_prompt
    assert "secret_a" not in sql_prompt

    # The INSIGHT context deliberately stays minimal (dataset name + row count
    # only -- see InsightService.generate_insights) and likewise never mentions
    # the other dataset.
    insight_prompt = fake.last_insight_user_prompt
    assert insight_prompt is not None
    assert "secret_a" not in insight_prompt


@pytestmark_db
def test_missing_dataset_returns_404(make_client):
    fake = FakeAIProvider(response=None)
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(uuid.uuid4()), "question": "What is total revenue?"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DATASET_NOT_FOUND"
    assert fake.call_count == 0  # never even calls the AI provider


@pytestmark_db
def test_dataset_not_ready_returns_409(make_client, db_session):
    dataset = Dataset(
        name="Pending", original_filename="p.csv", source_type="csv",
        table_name="souly_dataset_pending_analysis01", row_count=0, column_count=0, status="processing",
    )
    db_session.add(dataset)
    db_session.commit()

    fake = FakeAIProvider(response=None)
    client = make_client(fake)

    response = client.post("/analysis/query", json={"dataset_id": str(dataset.id), "question": "Anything?"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATASET_NOT_READY"


# ------------------------------------------------------------------ no execution


@pytestmark_db
def test_completed_analysis_read_query_never_mutates_data(make_client, ready_dataset, db_session):
    """A validated read-only SELECT genuinely executes and its result is
    returned -- but the query is read-only, so the source data must be
    completely unchanged afterward, and the response must carry only what the
    query itself returned (an aggregate result), never a raw table dump."""
    from sqlalchemy import text

    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="kpi", confidence=0.9,
            sql=f'SELECT SUM(revenue) AS total_revenue FROM "{ready_dataset.table_name}"',
            clarification_needed=False, clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "What is total revenue?"},
    )
    body = response.json()

    assert body["status"] == "completed"
    assert body["result"]["row_count"] == 1  # the aggregate result, not a row dump

    # The dataset's own table is untouched -- still exactly the ingested rows.
    row_count = db_session.execute(
        text(f'SELECT COUNT(*) FROM "{ready_dataset.table_name}"')
    ).scalar()
    assert row_count == 3


# --------------------------------------------------------------------- empty result


@pytestmark_db
def test_empty_result_is_completed_with_no_matching_records_summary(make_client, ready_dataset):
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="exploratory", confidence=0.85,
            sql=f"SELECT * FROM \"{ready_dataset.table_name}\" WHERE region = 'Nonexistent'",
            clarification_needed=False, clarification_question=None,
        )
    )
    client = make_client(fake)

    response = client.post(
        "/analysis/query",
        json={"dataset_id": str(ready_dataset.id), "question": "Show me the Nonexistent region"},
    )
    body = response.json()
    assert body["status"] == "completed"  # the query succeeded -- it just matched nothing
    assert body["result"]["row_count"] == 0
    assert body["summary"] == "No matching records were found."
    assert body["metadata"]["quality"] == "empty"


# -------------------------------------------------------------------- validation


@pytestmark_db
def test_empty_question_rejected(make_client):
    # Needs a *working* fake provider: an unconfigured AI provider is itself a
    # valid (503) failure reason, and FastAPI resolves Depends() before this
    # body is validated -- so testing body validation in isolation requires AI
    # config to not also be failing at the same time.
    client = make_client(FakeAIProvider(response=None))
    response = client.post(
        "/analysis/query", json={"dataset_id": str(uuid.uuid4()), "question": ""}
    )
    assert response.status_code == 422


@pytestmark_db
def test_excessively_long_question_rejected(make_client):
    client = make_client(FakeAIProvider(response=None))
    response = client.post(
        "/analysis/query", json={"dataset_id": str(uuid.uuid4()), "question": "x" * 5000}
    )
    assert response.status_code == 422
