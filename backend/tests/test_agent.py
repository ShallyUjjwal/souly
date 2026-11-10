"""Step 14 tests: bounded agentic investigations.

Covers: simple/complex routing, multi-step runs with dynamic grounding,
MAX_AGENT_STEPS enforcement, loop prevention (repeated question detection),
dataset isolation (agent can never switch), clarification stops, retry limits,
no fabricated findings on failure, evidence linkage (every finding ->
analysis_id), and the deterministic policy layer.
"""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import get_ai_provider
from app.agent.policies import (
    PolicyViolation,
    check_action_allowed,
    check_dataset_pin,
    check_not_repeated,
    check_retry_budget,
    check_step_budget,
)
from app.agent.schemas import AgentActionSuggestion, AgentState
from app.analysis.types import AnalysisType
from app.dependencies import get_db
from app.main import app
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService
from tests.test_analysis import FakeAIProvider

pytestmark = pytest.mark.usefixtures("db_engine")


CSV = (
    b"order_date,region,revenue\n"
    b"2024-01-01,North,100\n2024-01-02,South,200\n2024-01-03,North,150\n2024-01-04,South,120\n"
    b"2024-01-05,North,180\n2024-01-06,South,140\n2024-01-07,North,160\n2024-01-08,South,110\n"
)


@pytest.fixture()
def dataset(db_session):
    return DatasetIngestionService(db_session).ingest("sales.csv", CSV)


@pytest.fixture()
def make_client(db_session):
    def _make(fake: FakeAIProvider) -> TestClient:
        app.dependency_overrides[get_db] = lambda: db_session
        app.dependency_overrides[get_ai_provider] = lambda: fake
        return TestClient(app, raise_server_exceptions=False)

    yield _make
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_ai_provider, None)


def _sql_gen(table_name: str) -> SQLGenerationResult:
    from app.schemas.analysis import SQLGenerationResult

    return SQLGenerationResult(
        supported=True,
        analysis_type="kpi",
        confidence=0.95,
        sql=f'SELECT SUM(revenue) AS total_revenue FROM "{table_name}"',
        clarification_needed=False,
        clarification_question=None,
    )


# ------------------------------------------------------------------- routing


def test_simple_question_is_not_routed_to_agent():
    from app.agent.analyst import looks_like_complex_question

    assert looks_like_complex_question("What is total revenue?") is False
    assert looks_like_complex_question("Which region has the highest revenue?") is False
    assert looks_like_complex_question("Show the monthly revenue trend") is False


def test_complex_question_is_routed_to_agent():
    from app.agent.analyst import looks_like_complex_question

    assert looks_like_complex_question("Why did revenue fall in Q3?") is True
    assert looks_like_complex_question("What caused the decline?") is True


# ------------------------------------------------------------------- policies


def test_unknown_action_is_rejected():
    with pytest.raises(PolicyViolation):
        check_action_allowed("drop_table")  # type: ignore[arg-type]


def test_step_budget_enforced():
    state = AgentState(dataset_id=uuid.uuid4(), original_question="q", investigation_goal="g")
    for _ in range(5):  # default MAX_AGENT_STEPS
        state.steps.append(
            type("S", (), {"status": "completed"})()  # minimal duck-typed step
        )
    with pytest.raises(PolicyViolation):
        check_step_budget(state)


def test_dataset_pin_blocks_switching():
    state = AgentState(dataset_id=uuid.uuid4(), original_question="q", investigation_goal="g")
    with pytest.raises(PolicyViolation):
        check_dataset_pin(state, uuid.uuid4())  # a different dataset
    check_dataset_pin(state, state.dataset_id)  # same dataset: fine


def test_repeated_question_detected_once():
    state = AgentState(dataset_id=uuid.uuid4(), original_question="q", investigation_goal="g")
    assert check_not_repeated(state, "Which region declined the most?") is False
    assert check_not_repeated(state, "which region declined the   most?") is True  # normalized match


def test_retry_budget_is_bounded():
    state = AgentState(dataset_id=uuid.uuid4(), original_question="q", investigation_goal="g")
    assert check_retry_budget(state) is True   # first retry allowed
    assert check_retry_budget(state) is False  # second denied (MAX_AGENT_RETRIES=1)


# ------------------------------------------------------------ investigations


def test_investigation_runs_multi_step_with_evidence_linkage(make_client, dataset, db_session):
    """A complex question runs as a bounded multi-step investigation. The fake
    provider answers: plan -> (step, step, finish). Every finding points at a
    real completed Analysis whose SQL was validated."""
    from app.agent.schemas import AgentPlanSuggestion

    plan = AgentPlanSuggestion(
        investigation_goal="Understand the revenue trend.",
        steps=[
            {"question": "What is total revenue?", "analysis_type": "kpi", "purpose": "baseline"},
            {"question": "Which region has the highest revenue?", "analysis_type": "ranking", "purpose": "regional"},
        ],
    )
    fake = FakeAIProvider(response=_sql_gen(dataset.table_name))
    fake.plans = [plan]

    # The provider needs to return a plan first, then actions. Extend FakeAIProvider
    # via monkeypatching generate_structured_output dispatch:
    original = fake.generate_structured_output

    async def dispatch(*, system_prompt, user_prompt, response_model):
        from app.agent.schemas import AgentPlanSuggestion as P, AgentActionSuggestion as A

        if response_model is P:
            fake.plan_call_count += 1
            return plan
        if response_model is A:
            fake.action_call_count = getattr(fake, "action_call_count", 0) + 1
            # Each iteration: first request a NEW step (distinct questions to
            # avoid loop detection), then finish once two steps completed.
            from app.models import Analysis

            completed = db_session.query(Analysis).filter_by(execution_status="completed").count()
            if completed >= 2:
                return A(
                    action="finish",
                    reason="goal answered",
                    answer="Revenue totals are verified across two analyses.",
                    limitations=["Findings are observed results, not causes."],
                    suggested_next_questions=["Break the trend down by month"],
                )
            return A(
                action="create_analysis",
                question=f"Analysis question #{fake.action_call_count}",
                analysis_type="kpi",
                reason="next step",
            )
        return await original(system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model)

    fake.generate_structured_output = dispatch  # type: ignore[method-assign]

    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    response = client.post(
        f"/conversations/{conversation_id}/investigations",
        json={"question": "Why did revenue fall in Q3?"},
    )
    assert response.status_code == 201
    body = response.json()

    assert body["status"] == "completed"
    assert body["steps_used"] == 2
    assert body["max_steps"] == 5
    assert len(body["key_findings"]) == 2
    # Evidence linkage: every finding points at an analysis id, and each
    # analysis was really executed with validated SQL.
    for finding in body["key_findings"]:
        assert finding["analysis_id"] is not None
    for analysis in body["analyses"]:
        assert analysis["status"] == "completed"
    assert "verified across two analyses" in body["answer"]
    assert any("not causes" in lim for lim in body["limitations"])


def test_max_steps_enforced(make_client, dataset, db_session):
    """An agent that always proposes another analysis stops at MAX_AGENT_STEPS
    with a limitation -- never an unlimited loop."""
    from app.agent.schemas import AgentPlanSuggestion

    plan = AgentPlanSuggestion(
        investigation_goal="Keep investigating.",
        steps=[{"question": f"Step question {i}", "analysis_type": "kpi", "purpose": "p"} for i in range(10)],
    )
    fake = FakeAIProvider(response=_sql_gen(dataset.table_name))
    original = fake.generate_structured_output

    async def dispatch(*, system_prompt, user_prompt, response_model):
        from app.agent.schemas import AgentPlanSuggestion as P, AgentActionSuggestion as A

        if response_model is P:
            return plan
        if response_model is A:
            return A(action="create_analysis", question=f"Another question {uuid.uuid4()}", analysis_type="kpi")
        return await original(system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model)

    fake.generate_structured_output = dispatch  # type: ignore[method-assign]

    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    body = client.post(
        f"/conversations/{conversation_id}/investigations",
        json={"question": "Why did revenue fall?"},
    ).json()

    from app.config import get_settings

    assert body["steps_used"] == get_settings().max_agent_steps
    assert any("Maximum investigation steps" in lim for lim in body["limitations"])
    assert body["status"] == "completed"


def test_repeated_question_stops_the_loop(make_client, dataset, db_session):
    """Loop-prevention: the agent proposing the SAME question again ends the
    investigation with the documented message."""
    from app.agent.schemas import AgentPlanSuggestion

    plan = AgentPlanSuggestion(
        investigation_goal="g",
        steps=[{"question": "Same question", "analysis_type": "kpi", "purpose": "p"}],
    )
    fake = FakeAIProvider(response=_sql_gen(dataset.table_name))
    original = fake.generate_structured_output

    async def dispatch(*, system_prompt, user_prompt, response_model):
        from app.agent.schemas import AgentPlanSuggestion as P, AgentActionSuggestion as A

        if response_model is P:
            return plan
        if response_model is A:
            return A(action="create_analysis", question="Same question", analysis_type="kpi")
        return await original(system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model)

    fake.generate_structured_output = dispatch  # type: ignore[method-assign]

    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    body = client.post(
        f"/conversations/{conversation_id}/investigations",
        json={"question": "Why?"},
    ).json()

    assert body["status"] == "completed"
    assert body["steps_used"] == 1  # the repeat was rejected before running
    assert any("no new analytical progress" in lim for lim in body["limitations"])


def test_clarification_stops_investigation_before_any_step(make_client, dataset, db_session):
    """An ambiguous original question must not launch analyses (spec #18)."""
    from app.agent.schemas import AgentPlanSuggestion

    plan = AgentPlanSuggestion(
        investigation_goal="g",
        steps=[],
        requires_clarification=True,
        clarification_question="What would you like to investigate: revenue, orders, or customers?",
    )
    fake = FakeAIProvider(response=_sql_gen(dataset.table_name))
    original = fake.generate_structured_output

    async def dispatch(*, system_prompt, user_prompt, response_model):
        from app.agent.schemas import AgentPlanSuggestion as P

        if response_model is P:
            return plan
        return await original(system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model)

    fake.generate_structured_output = dispatch  # type: ignore[method-assign]

    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    body = client.post(
        f"/conversations/{conversation_id}/investigations",
        json={"question": "Why are sales bad?"},
    ).json()

    assert body["status"] == "waiting_for_clarification"
    assert body["key_findings"] == []
    assert body["analyses"] == []
    assert body["steps_used"] == 0
    assert "revenue" in body["answer"]


def test_failed_analysis_never_fabricates_findings(make_client, dataset, db_session):
    """A step whose SQL fails validation is recorded as failed; no finding is
    created for it, and the final answer synthesizes only what IS verified."""
    from app.agent.schemas import AgentPlanSuggestion
    from app.schemas.analysis import SQLGenerationResult as S

    plan = AgentPlanSuggestion(
        investigation_goal="g",
        steps=[{"question": "Bad step", "analysis_type": "kpi", "purpose": "p"}],
    )
    fake = FakeAIProvider(response=None)
    original = fake.generate_structured_output
    calls = {"n": 0}

    async def dispatch(*, system_prompt, user_prompt, response_model):
        from app.agent.schemas import AgentPlanSuggestion as P, AgentActionSuggestion as A

        if response_model is P:
            return plan
        if response_model is A:
            calls["n"] += 1
            if calls["n"] == 1:
                return A(action="create_analysis", question="Bad step", analysis_type="kpi")
            return A(action="finish", answer="", reason="nothing more to do")
        fake._response = S(
            supported=True, analysis_type="kpi", confidence=0.9,
            sql="DROP TABLE something",  # always fails validation
            clarification_needed=False, clarification_question=None,
        )
        return await original(system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model)

    fake.generate_structured_output = dispatch  # type: ignore[method-assign]

    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    body = client.post(
        f"/conversations/{conversation_id}/investigations",
        json={"question": "Why did revenue fall?"},
    ).json()

    assert body["status"] == "completed"
    assert body["key_findings"] == []  # nothing fabricated
    # The step ran, failed validation, consumed the one bounded retry (which
    # also failed validation), then the investigation stopped honestly.
    assert body["steps_used"] == 2
    statuses = [a["status"] for a in body["analyses"]]
    assert statuses.count("validation_failed") == 2


def test_agent_sql_goes_through_validator(make_client, dataset, db_session):
    """Even inside an investigation, generated SQL that references another
    dataset's table is rejected by the validator and produces NO finding."""
    from app.agent.schemas import AgentPlanSuggestion
    from app.schemas.analysis import SQLGenerationResult as S

    other = DatasetIngestionService(db_session).ingest("other.csv", b"secret\n5\n6\n")
    calls = {"n": 0}
    plan = AgentPlanSuggestion(
        investigation_goal="g",
        steps=[{"question": "Try the other table", "analysis_type": "kpi", "purpose": "p"}],
    )
    fake = FakeAIProvider(response=None)
    original = fake.generate_structured_output

    async def dispatch(*, system_prompt, user_prompt, response_model):
        from app.agent.schemas import AgentPlanSuggestion as P, AgentActionSuggestion as A

        if response_model is P:
            return plan
        if response_model is A:
            calls["n"] += 1
            if calls["n"] == 1:
                return A(action="create_analysis", question="Try the other table", analysis_type="kpi")
            return A(action="finish", answer="", reason="done")
        fake._response = S(
            supported=True, analysis_type="kpi", confidence=0.9,
            sql=f'SELECT COUNT(*) FROM "{other.table_name}"',
            clarification_needed=False, clarification_question=None,
        )
        return await original(system_prompt=system_prompt, user_prompt=user_prompt, response_model=response_model)

    fake.generate_structured_output = dispatch  # type: ignore[method-assign]

    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    body = client.post(
        f"/conversations/{conversation_id}/investigations",
        json={"question": "Why did revenue fall?"},
    ).json()

    assert body["key_findings"] == []
    statuses = [a["status"] for a in body["analyses"]]
    assert statuses.count("validation_failed") == 2  # step + its one retry
    # And the other dataset's rows are untouched/unused: a failed step's
    # inspect_result shape carries the failure, never a result payload.
    for a in body["analyses"]:
        if a["status"] == "validation_failed":
            assert a.get("result") is None
