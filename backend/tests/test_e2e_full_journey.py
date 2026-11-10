"""Full-journey end-to-end verification (roadmap E2E checklist).

Exercises the complete product surface through the real HTTP stack against a
real PostgreSQL: upload -> ready -> list/detail/profile/preview -> KPI /
aggregation / trend / comparison questions -> ambiguous and unsupported
questions -> validation failure -> conversation with follow-up context ->
failed analysis -> dataset delete with dependent cleanup -> cross-dataset
isolation.

The only component replaced is the LLM (a scripted FakeAIProvider, dispatched
by response model, exactly like the rest of the suite). SQL itself is real:
it is validated by the AST validator and executed by Postgres. No live AI
credentials are needed.
"""

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import AIProvider, AITimeoutError, get_ai_provider
from app.analysis.schemas import AIAnalysisPlanSuggestion
from app.analysis.types import AnalysisType
from app.dependencies import get_db
from app.insights.schemas import AIInsightResponse, AIInsightSuggestion
from app.main import app
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService

CSV = (
    b"order_date,region,revenue,units\n"
    b"2024-01-05,North,100,2\n"
    b"2024-01-20,South,200,1\n"
    b"2024-02-10,North,150,3\n"
    b"2024-02-25,East,180,4\n"
    b"2024-03-08,South,120,2\n"
)


class ScriptedAI(AIProvider):
    """Minimal stand-in for the three AI calls, dispatched by response model.
    Unscripted call types get the same permissive defaults the rest of the
    suite uses (backend reconciliation stays authoritative either way)."""

    def __init__(self, *, sql=None, plan=None, insights=None, exception=None):
        self._sql = sql
        self._plan = plan
        self._insights = insights
        self._exception = exception
        self.last_sql_prompt = ""
        self.last_plan_prompt = ""

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        if self._exception is not None:
            raise self._exception
        if response_model is AIAnalysisPlanSuggestion:
            self.last_plan_prompt = user_prompt
            if self._plan is not None:
                return self._plan
            if self._sql is not None:
                return AIAnalysisPlanSuggestion(
                    analysis_type=self._sql.analysis_type,
                    confidence=self._sql.confidence,
                    needs_clarification=self._sql.clarification_needed,
                    clarification_question=self._sql.clarification_question,
                )
            return AIAnalysisPlanSuggestion(
                analysis_type=AnalysisType.EXPLORATORY,
                confidence=0.3,
                needs_clarification=True,
                clarification_question="Could you clarify what you'd like to analyze?",
            )
        if response_model is AIInsightResponse:
            if self._insights is not None:
                return self._insights
            return AIInsightResponse(summary="", insights=[], possible_drivers=[], limitations=[])
        self.last_sql_prompt = user_prompt
        assert self._sql is not None, "SQL generation was called without a scripted SQL result"
        return self._sql


@pytest.fixture()
def api(db_session):
    def _override_get_db():
        yield db_session

    holder: dict[str, ScriptedAI] = {"ai": None}

    def _make(ai: ScriptedAI) -> TestClient:
        holder["ai"] = ai
        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_ai_provider] = lambda: ai
        return TestClient(app, raise_server_exceptions=False)

    yield _make
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_ai_provider, None)


@pytest.fixture()
def dataset_id(db_session):
    dataset = DatasetIngestionService(db_session).ingest("journey.csv", CSV)
    return str(dataset.id), dataset.table_name


def _sql_for(sql: str, analysis_type: AnalysisType = AnalysisType.KPI, confidence: float = 0.95):
    return SQLGenerationResult(
        supported=True,
        analysis_type=analysis_type,
        confidence=confidence,
        sql=sql,
        clarification_needed=False,
        clarification_question=None,
    )


def _table(dataset):
    return dataset[1]


# --------------------------------------------------------------- 4,5,6,7,8


def test_upload_becomes_ready_and_is_listed_profiled_previewable(api, db_session):
    client = api(ScriptedAI())
    res = client.post(
        "/datasets/upload", files={"file": ("journey.csv", CSV, "text/csv")}
    )
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "ready"
    assert body["row_count"] == 5
    assert [c["name"] for c in body["columns"]] == [
        "order_date", "region", "revenue", "units",
    ]

    listed = client.get("/datasets").json()["datasets"]
    assert any(d["id"] == body["id"] and d["status"] == "ready" for d in listed)

    detail = client.get(f"/datasets/{body['id']}").json()
    assert detail["column_count"] == 4

    profile = client.get(f"/datasets/{body['id']}/profile").json()
    assert profile["profile"]["dataset"]["rows"] == 5
    assert "revenue" in profile["profile"]["dataset"]["likely_measures"]

    preview = client.get(f"/datasets/{body['id']}/preview?limit=2&offset=0").json()
    assert preview["pagination"] == {
        "limit": 2, "offset": 0, "returned": 2, "total_rows": 5, "has_more": True,
    }
    assert preview["rows"][0][0] == "2024-01-05"
    # Second page continues where the first stopped.
    page2 = client.get(f"/datasets/{body['id']}/preview?limit=2&offset=2").json()
    assert page2["rows"][0][0] == "2024-02-10"


# --------------------------------------------------------- 9 (KPI), 16, 17


def test_kpi_question_end_to_end(api, dataset_id):
    ds_id, table = dataset_id
    ai = ScriptedAI(sql=_sql_for(f'SELECT SUM(revenue) AS total_revenue FROM "{table}"'))
    client = api(ai)
    res = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "What is total revenue?"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "completed"
    assert body["analysis_type"] == "kpi"
    assert body["result"]["rows"][0]["total_revenue"] == "750"
    assert body["summary"] == "Total revenue is 750."
    assert body["sql"]["validated"] is True
    assert body["evidence"]["executed"] is True
    assert body["visualization"]["primary"]["type"] == "kpi"
    assert body["metadata"]["quality"] == "complete"
    # SQL executed against the dataset's physical table; the real Postgres did
    # the arithmetic (100+200+150+180+120), not the AI.


# ------------------------------------------------------- 10 (aggregation)


def test_aggregation_group_by_question(api, dataset_id):
    ds_id, table = dataset_id
    ai = ScriptedAI(
        sql=_sql_for(
            f'SELECT region, SUM(revenue) AS revenue FROM "{table}" GROUP BY region ORDER BY revenue DESC, region ASC',
            AnalysisType.AGGREGATION,
            0.93,
        )
    )
    client = api(ai)
    resp = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "Show revenue by region"},
    )
    body = resp.json()
    assert body["status"] == "completed", body
    # South (320) > North (250) > East (180).
    assert [r["region"] for r in body["result"]["rows"]] == ["South", "North", "East"]
    assert body["result"]["rows"][0]["revenue"] == "320"
    assert body["visualization"]["primary"]["type"] == "bar"


# ------------------------------------------------------------- 11 (trend)


def test_trend_question_monthly(api, dataset_id):
    ds_id, table = dataset_id
    ai = ScriptedAI(
        sql=_sql_for(
            (
                f"SELECT DATE_TRUNC('month', order_date) AS month, SUM(revenue) AS revenue "
                f'FROM "{table}" GROUP BY 1 ORDER BY 1'
            ),
            AnalysisType.TREND,
            0.92,
        )
    )
    client = api(ai)
    body = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "Show the monthly revenue trend"},
    ).json()
    assert body["status"] == "completed"
    months = [r["month"].split("T")[0][:7] for r in body["result"]["rows"]]
    assert months == ["2024-01", "2024-02", "2024-03"]
    assert body["visualization"]["primary"]["type"] == "line"


# -------------------------------------------------------- 12 (comparison)


def test_comparison_question_two_periods(api, dataset_id):
    ds_id, table = dataset_id
    sql = (
        f"SELECT 'january' AS period, SUM(revenue) AS revenue FROM \"{table}\" "
        f"WHERE order_date < DATE '2024-02-01' "
        f"UNION ALL "
        f"SELECT 'later', SUM(revenue) FROM \"{table}\" "
        f"WHERE order_date >= DATE '2024-02-01'"
    )
    # Two explicit years -> the planner classifies the comparison axis
    # deterministically (no AI planning call needed).
    ai = ScriptedAI(sql=_sql_for(sql, AnalysisType.COMPARISON, 0.88))
    client = api(ai)
    body = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "Compare revenue between 2023 and 2024"},
    ).json()
    assert body["status"] == "completed", body
    assert body["analysis_type"] == "comparison"
    by_period = {r["period"]: r["revenue"] for r in body["result"]["rows"]}
    assert by_period == {"january": "300", "later": "450"}


# --------------------------------------------------- 13 (ambiguous), 14


def test_ambiguous_question_needs_clarification_without_sql(api, dataset_id):
    ds_id, _table = dataset_id
    ai = ScriptedAI(
        sql=_sql_for("SELECT 1"),  # must never be reached
        plan=AIAnalysisPlanSuggestion(
            analysis_type=AnalysisType.EXPLORATORY,
            confidence=0.25,
            needs_clarification=True,
            clarification_question="Which metric should I analyze?",
        ),
    )
    client = api(ai)
    body = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "What about it?"},
    ).json()
    assert body["status"] == "needs_clarification"
    assert body["clarification_question"] == "Which metric should I analyze?"
    assert body["sql"] is None and body["result"] is None
    # The planned SQL was never generated: no SQL-generation call happened.
    assert ai.last_sql_prompt == ""


def test_unsupported_question_never_runs_sql(api, dataset_id):
    """A question outside the supported vocabulary comes back as a polite
    clarification request -- SQL generation is never attempted for it."""
    ds_id, _table = dataset_id
    ai = ScriptedAI(
        sql=SQLGenerationResult(
            supported=False,
            analysis_type=AnalysisType.EXPLORATORY,
            confidence=0.2,
            sql=None,
            clarification_needed=True,
            clarification_question="Souly can't forecast; which historical view would you like instead?",
        ),
        plan=AIAnalysisPlanSuggestion(
            analysis_type=AnalysisType.EXPLORATORY,
            confidence=0.2,
            needs_clarification=True,
            clarification_question="Souly can't forecast; which historical view would you like instead?",
        ),
    )
    client = api(ai)
    body = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "Predict next year's stock price"},
    ).json()
    assert body["status"] == "needs_clarification"
    assert body["clarification_question"]
    assert body["sql"] is None and body["result"] is None
    assert body["evidence"]["executed"] is False


# -------------------------------------------- 15 (validation), 27 (isolation)


def test_generated_sql_that_writes_is_blocked_before_execution(api, dataset_id):
    ds_id, table = dataset_id
    ai = ScriptedAI(
        sql=_sql_for(f'DELETE FROM "{table}"', AnalysisType.EXPLORATORY, 0.4)
    )
    client = api(ai)
    body = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "Clear out the data"},
    ).json()
    assert body["status"] == "validation_failed"
    assert body["sql"]["validated"] is False
    assert body["result"] is None
    assert body["evidence"]["executed"] is False
    # Phase 7B: the user is told WHY, from the validator's own record, and the
    # rejected proposal is never presented as an executed query.
    assert body["sql"]["executed_query"] is None
    assert body["sql"]["rejection_reasons"] == ["NON_READ_ONLY"]
    assert body["error"]["code"] == "SQL_VALIDATION_FAILED"
    assert "read-only" in body["error"]["message"]
    assert "nothing was run" in body["error"]["message"]


def test_completed_analysis_separates_proposal_from_executed_sql(api, dataset_id):
    ds_id, table = dataset_id
    proposal = f'select sum(revenue) as total_revenue from "{table}"'
    client = api(ScriptedAI(sql=_sql_for(proposal)))
    body = client.post(
        "/analysis/query", json={"dataset_id": ds_id, "question": "What is total revenue?"}
    ).json()
    assert body["status"] == "completed"
    assert body["sql"]["query"] == proposal  # the AI's text, verbatim
    executed = body["sql"]["executed_query"]
    assert executed and executed != proposal and "SUM(revenue)" in executed  # validator-normalized
    assert body["sql"]["rejection_reasons"] == []
    assert body["error"] is None
    # Durable read returns the same split without re-running anything.
    again = client.get(f"/analysis/{body['analysis_id']}").json()
    assert again["sql"]["executed_query"] == executed


def test_sql_referencing_another_dataset_is_blocked(api, db_session, dataset_id):
    ds_id, _table = dataset_id
    other = DatasetIngestionService(db_session).ingest(
        "other.csv", b"secret\nA1\nA2\n"
    )
    ai = ScriptedAI(
        sql=_sql_for(f'SELECT secret FROM "{other.table_name}"', AnalysisType.EXPLORATORY, 0.5)
    )
    client = api(ai)
    body = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "Show the secret values"},
    ).json()
    # The generated SQL names another dataset's table -> validator rejects it.
    assert body["status"] == "validation_failed"
    assert body["sql"]["validated"] is False


# --------------------------------------------------------------- 18 (insights)


def test_insights_generated_with_evidence_check(api, dataset_id):
    ds_id, table = dataset_id
    insights = AIInsightResponse(
        summary="Total revenue is 750.",
        insights=[
            AIInsightSuggestion(
                type="fact",
                title="Total revenue",
                statement="Total revenue is 750.",
                # evidence columns must reference the RESULT's columns.
                evidence_columns=["total_revenue"],
                confidence=0.95,
            ),
            # A hallucinated number the evidence validator must drop.
            AIInsightSuggestion(
                type="fact",
                title="Fake",
                statement="Total revenue is 999999.",
                evidence_columns=["total_revenue"],
                confidence=0.9,
            ),
        ],
        possible_drivers=[],
        limitations=[],
    )
    ai = ScriptedAI(
        sql=_sql_for(f'SELECT SUM(revenue) AS total_revenue FROM "{table}"'),
        insights=insights,
    )
    client = api(ai)
    body = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "What is total revenue?"},
    ).json()
    assert body["status"] == "completed"
    assert body["insights"]["generated"] is True
    statements = [i["statement"] for i in body["insights"]["key_insights"]]
    assert any("750" in s for s in statements), body["insights"]
    assert not any("999999" in s for s in statements)


# --------------------------------------------- 24 (failed analysis), retry


def test_ai_timeout_reports_generation_failed(api, dataset_id):
    ds_id, _table = dataset_id
    ai = ScriptedAI(exception=AITimeoutError())
    client = api(ai)
    body = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "What is total revenue?"},
    ).json()
    assert body["status"] == "generation_failed"
    assert body["sql"] is None and body["result"] is None
    assert body["error"]["code"] == "AI_TIMEOUT"  # sanitized SoulyError, not provider text
    # The dataset itself is unharmed: a retry after the provider recovers works.
    ai._exception = None
    ai._sql = _sql_for(f'SELECT SUM(revenue) AS total_revenue FROM "{_table}"')
    retry = client.post(
        "/analysis/query",
        json={"dataset_id": ds_id, "question": "What is total revenue?"},
    ).json()
    assert retry["status"] == "completed"


# ------------------------------------------------- 21, 22, 23 (conversation)


def test_conversation_follow_up_carries_bounded_context(api, dataset_id):
    ds_id, table = dataset_id
    client = api(ScriptedAI())
    conv = client.post(
        "/conversations", json={"dataset_id": ds_id, "title": "Journey"}
    ).json()
    conv_id = conv["id"]

    first_ai = ScriptedAI(
        sql=_sql_for(f'SELECT SUM(revenue) AS total_revenue FROM "{table}"')
    )
    # Rebind the provider to the first turn's AI.
    app.dependency_overrides[get_ai_provider] = lambda: first_ai
    turn1 = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "What is total revenue?"},
    ).json()
    assert turn1["analysis"]["status"] == "completed"
    assert turn1["assistant_message"]["analysis_id"] == turn1["analysis"]["analysis_id"]

    second_ai = ScriptedAI(
        sql=_sql_for(
            f'SELECT region, SUM(revenue) AS revenue FROM "{table}" WHERE region = \'South\' GROUP BY region',
            AnalysisType.AGGREGATION,
        )
    )
    app.dependency_overrides[get_ai_provider] = lambda: second_ai
    # A concrete follow-up (no ambiguous references -- those are politely
    # refused, never guessed).
    turn2 = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "Show revenue for the South region"},
    ).json()
    assert turn2["analysis"]["status"] == "completed", turn2
    assert turn2["analysis"]["result"]["rows"][0]["revenue"] == "320"

    history = client.get(f"/conversations/{conv_id}").json()
    assert [m["role"] for m in history["messages"]] == [
        "user", "assistant", "user", "assistant",
    ]
    assert history["messages"][1]["analysis_id"] is not None

    # Conversation delete works and is gone afterwards.
    assert client.delete(f"/conversations/{conv_id}").status_code == 204
    assert client.get(f"/conversations/{conv_id}").status_code == 404


# ----------------------------------------- 25, 26 (delete + dependent cleanup)


def test_dataset_delete_cascades_dependents(api, db_session):
    client = api(ScriptedAI())
    up = client.post(
        "/datasets/upload", files={"file": ("doomed.csv", CSV, "text/csv")}
    ).json()
    ds_id, table = up["id"], up["table_name"]

    conv = client.post("/conversations", json={"dataset_id": ds_id}).json()
    conv_id = conv["id"]

    assert client.delete(f"/datasets/{ds_id}").status_code == 204
    assert client.get(f"/datasets/{ds_id}").status_code == 404
    assert client.get(f"/datasets/{ds_id}/profile").status_code == 404
    assert client.get(f"/datasets/{ds_id}/preview").status_code == 404
    # Dependent conversation records are gone with the dataset.
    assert client.get(f"/conversations/{conv_id}").status_code == 404
    # The physical table was dropped.
    with db_session.connection() as conn:
        row = conn.exec_driver_sql(
            "SELECT to_regclass(%s)", (f'public."{table}"',)
        ).scalar()
    assert row is None
