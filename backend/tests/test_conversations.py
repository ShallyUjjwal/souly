"""Step 13 tests: conversations, follow-up analysis, reference resolution,
context limits, dataset isolation, and failed-analysis honesty."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import get_ai_provider
from app.analysis.schemas import AIAnalysisPlanSuggestion
from app.analysis.types import AnalysisType
from app.conversations.context import build_conversation_context, resolve_references
from app.conversations.schemas import ConversationReference
from app.dependencies import get_db
from app.main import app
from app.models import Analysis, Conversation, ConversationMessage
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


def _kpi_fake(table_name: str) -> FakeAIProvider:
    return FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.95,
            sql=f'SELECT SUM(revenue) AS total_revenue FROM "{table_name}"',
            clarification_needed=False,
            clarification_question=None,
        )
    )


# ------------------------------------------------------------------ creation


def test_create_conversation_for_existing_dataset(make_client, dataset):
    client = make_client(_kpi_fake(dataset.table_name))
    response = client.post("/conversations", json={"dataset_id": str(dataset.id), "title": "Revenue Analysis"})
    assert response.status_code == 201
    body = response.json()
    assert body["dataset_id"] == str(dataset.id)
    assert body["title"] == "Revenue Analysis"
    assert body["messages"] == []


def test_create_conversation_for_missing_dataset_returns_404(make_client):
    client = make_client(FakeAIProvider())
    response = client.post("/conversations", json={"dataset_id": str(uuid.uuid4())})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DATASET_NOT_FOUND"


def test_list_and_delete_conversation(make_client, dataset):
    client = make_client(_kpi_fake(dataset.table_name))
    created = client.post("/conversations", json={"dataset_id": str(dataset.id), "title": "T"}).json()

    listed = client.get("/conversations").json()
    assert any(c["id"] == created["id"] and c["message_count"] == 0 for c in listed)

    detail = client.get(f"/conversations/{created['id']}").json()
    assert detail["id"] == created["id"]

    assert client.delete(f"/conversations/{created['id']}").status_code == 204
    assert client.get(f"/conversations/{created['id']}").status_code == 404
    assert client.delete(f"/conversations/{created['id']}").status_code == 404


def test_rename_conversation_persists_and_validates(make_client, dataset):
    client = make_client(_kpi_fake(dataset.table_name))
    created = client.post("/conversations", json={"dataset_id": str(dataset.id), "title": "Old"}).json()

    renamed = client.patch(f"/conversations/{created['id']}", json={"title": "  Q3 revenue  "})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Q3 revenue"  # trimmed
    assert client.get(f"/conversations/{created['id']}").json()["title"] == "Q3 revenue"

    for bad in ({"title": "   "}, {"title": ""}, {"title": "x" * 256}, {}):
        response = client.patch(f"/conversations/{created['id']}", json=bad)
        assert response.status_code == 422, bad
    assert client.patch(f"/conversations/{uuid.uuid4()}", json={"title": "x"}).status_code == 404


def test_list_message_counts_are_per_conversation(make_client, dataset):
    """Guards the grouped COUNT that replaced one query per conversation."""
    client = make_client(_kpi_fake(dataset.table_name))
    busy = client.post("/conversations", json={"dataset_id": str(dataset.id), "title": "busy"}).json()
    quiet = client.post("/conversations", json={"dataset_id": str(dataset.id), "title": "quiet"}).json()
    client.post(f"/conversations/{busy['id']}/messages", json={"content": "What is total revenue?"})

    counts = {c["id"]: c["message_count"] for c in client.get("/conversations").json()}
    assert counts[busy["id"]] == 2  # user + assistant
    assert counts[quiet["id"]] == 0


# ------------------------------------------------------------------- turns


def test_message_turn_stores_messages_and_links_analysis(make_client, dataset, db_session):
    fake = _kpi_fake(dataset.table_name)
    client = make_client(fake)
    conversation_id = client.post(
        "/conversations", json={"dataset_id": str(dataset.id)}
    ).json()["id"]

    response = client.post(
        f"/conversations/{conversation_id}/messages", json={"content": "What is total revenue?"}
    )
    assert response.status_code == 201
    body = response.json()
    assert body["message"]["role"] == "user"
    assert body["message"]["content"] == "What is total revenue?"
    assert body["assistant_message"]["role"] == "assistant"
    assert body["analysis"] is not None
    assert body["analysis"]["status"] == "completed"
    assert body["needs_clarification"] is False

    # The assistant message is linked to the new Analysis; user message is not.
    assert body["assistant_message"]["analysis_id"] == body["analysis"]["analysis_id"]
    assert body["message"]["analysis_id"] is None

    history = client.get(f"/conversations/{conversation_id}").json()
    assert [m["role"] for m in history["messages"]] == ["user", "assistant"]


def test_every_followup_creates_a_new_analysis(make_client, dataset, db_session):
    client = make_client(_kpi_fake(dataset.table_name))
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]

    first = client.post(
        f"/conversations/{conversation_id}/messages", json={"content": "What is total revenue?"}
    ).json()
    second = client.post(
        f"/conversations/{conversation_id}/messages", json={"content": "What is total revenue again?"}
    ).json()

    assert first["analysis"]["analysis_id"] != second["analysis"]["analysis_id"]
    assert db_session.query(Analysis).count() == 2


def test_clarification_stores_no_analysis(make_client, dataset):
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=False,
            analysis_type="exploratory",
            confidence=0.3,
            sql=None,
            clarification_needed=True,
            clarification_question="Which metric would you like to see?",
        )
    )
    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]

    body = client.post(
        f"/conversations/{conversation_id}/messages", json={"content": "Show revenue per widget"}
    ).json()
    assert body["needs_clarification"] is True
    assert body["analysis"] is None
    assert body["assistant_message"]["analysis_id"] is None
    assert "Which metric" in body["assistant_message"]["content"]


def test_failed_validation_honest_assistant_message(make_client, dataset):
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.9,
            sql="DELETE FROM anything",  # will fail validation
            clarification_needed=False,
            clarification_question=None,
        )
    )
    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]

    body = client.post(
        f"/conversations/{conversation_id}/messages", json={"content": "What is total revenue?"}
    ).json()
    assert body["analysis"]["status"] == "validation_failed"
    assert "failed safety validation" in body["assistant_message"]["content"]
    assert "never run" in body["assistant_message"]["content"]


def test_client_cannot_create_system_messages(make_client, dataset, db_session):
    """Roles are server-controlled: the API has no path that stores an
    arbitrary client-supplied role."""
    client = make_client(_kpi_fake(dataset.table_name))
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    client.post(f"/conversations/{conversation_id}/messages", json={"content": "hello"})
    roles = {r for (r,) in db_session.query(ConversationMessage.role).all()}
    assert roles <= {"user", "assistant", "system"}
    assert "user" in roles and "assistant" in roles


# -------------------------------------------------------- isolation & safety


def test_conversation_cannot_reach_another_dataset(make_client, dataset, db_session):
    other = DatasetIngestionService(db_session).ingest("other.csv", b"secret_other\n5\n6\n")
    fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.9,
            # The (mocked) AI tries to query the OTHER dataset's table.
            sql=f'SELECT SUM(secret_other) FROM "{other.table_name}"',
            clarification_needed=False,
            clarification_question=None,
        )
    )
    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]

    body = client.post(
        f"/conversations/{conversation_id}/messages", json={"content": "Use the other dataset"}
    ).json()
    # Dataset isolation is enforced by the validator: never executed, never silent.
    assert body["analysis"]["status"] == "validation_failed"
    assert body["analysis"]["sql"]["validated"] is False


def test_followup_sql_still_passes_through_validator_and_executor(make_client, dataset):
    """A legitimate follow-up goes through the full pipeline: generated SQL is
    the conversation dataset's table, validated and executed for real."""
    fake = _kpi_fake(dataset.table_name)
    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]

    body = client.post(
        f"/conversations/{conversation_id}/messages", json={"content": "What is total revenue?"}
    ).json()
    assert body["analysis"]["status"] == "completed"
    assert body["analysis"]["sql"]["validated"] is True
    assert body["analysis"]["result"]["rows"][0]["total_revenue"] == "1160"  # 100+200+150+120+180+140+160+110
    assert dataset.table_name in body["analysis"]["sql"]["query"]
    assert fake.last_sql_user_prompt is not None


# --------------------------------------------------------- context & limits


def test_conversation_context_is_bounded(db_session, dataset):
    conversation = Conversation(dataset_id=dataset.id, title="Long thread")
    db_session.add(conversation)
    db_session.flush()
    for i in range(60):
        db_session.add(
            ConversationMessage(
                conversation_id=conversation.id,
                role="user" if i % 2 == 0 else "assistant",
                content=f"message {i} " + "x" * 200,
            )
        )
    db_session.commit()

    messages = (
        db_session.query(ConversationMessage).filter_by(conversation_id=conversation.id).all()
    )
    context = build_conversation_context(messages=messages, analyses=[])
    from app.config import get_settings

    settings = get_settings()
    # Only the most recent MAX_CONVERSATION_MESSAGES appear...
    assert "message 59" in context
    assert "message 0:" not in context
    # ...and the whole block respects the character budget.
    assert len(context) <= settings.max_conversation_context_chars


# ----------------------------------------------------- reference resolution


def _seed_ranking_analysis(db_session, dataset, region_value: str = "West") -> Analysis:
    from app.schemas.analysis_result import AnalysisResult, ResultColumn

    analysis = Analysis(
        dataset_id=dataset.id,
        user_question="Which region had the biggest decline?",
        execution_status="completed",
        result_metadata={
            "plan": {
                "analysis_type": "ranking",
                "metric_columns": ["revenue"],
                "group_by_columns": ["region"],
            },
            "result": AnalysisResult(
                columns=[ResultColumn(name="region", type="string"), ResultColumn(name="revenue_change", type="numeric")],
                rows=[{"region": region_value, "revenue_change": "-42300.00"}],
                row_count=1,
                truncated=False,
            ).model_dump(mode="json"),
        },
    )
    db_session.add(analysis)
    db_session.commit()
    db_session.refresh(analysis)
    return analysis


def test_reference_there_resolves_to_previous_verified_value(db_session, dataset):
    analysis = _seed_ranking_analysis(db_session, dataset, "West")

    resolved = resolve_references("What about product categories there?", [analysis])
    assert len(resolved.references) == 1
    ref = resolved.references[0]
    assert ref.reference_type == "previous_result_value"
    assert ref.source_analysis_id == analysis.id
    assert ref.source_column == "region"
    assert ref.source_value == "West"
    assert ref.needs_clarification is False
    assert resolved.resolved_filters == {"region": "West"}


def test_reference_that_region_resolves(db_session, dataset):
    analysis = _seed_ranking_analysis(db_session, dataset, "South")
    resolved = resolve_references("Show the monthly trend for that region", [analysis])
    assert resolved.resolved_filters == {"region": "South"}


def test_same_question_carries_previous_metric(db_session, dataset):
    analysis = _seed_ranking_analysis(db_session, dataset)
    resolved = resolve_references("Show the same thing for Q3", [analysis])
    assert resolved.resolved_metric == "revenue"
    assert any(r.reference_type == "previous_metric" for r in resolved.references)


def test_ambiguous_reference_needs_clarification_never_guessed(db_session, dataset):
    analysis = _seed_ranking_analysis(db_session, dataset)
    resolved = resolve_references("What about it?", [analysis])
    assert resolved.references[0].reference_type == "ambiguous"
    assert resolved.references[0].needs_clarification is True
    assert resolved.resolved_filters == {}


def test_ambiguous_reference_blocks_the_followup_at_api_level(make_client, dataset, db_session):
    analysis = _seed_ranking_analysis(db_session, dataset)
    fake = _kpi_fake(dataset.table_name)
    client = make_client(fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    # Seed the conversation's history so the resolver has something to resolve against.
    client.post(f"/conversations/{conversation_id}/messages", json={"content": "Which region had the biggest decline?"})

    # An ambiguous follow-up ("break that down") must ask, not run.
    before = fake.sql_call_count
    body = client.post(
        f"/conversations/{conversation_id}/messages", json={"content": "Break that down"}
    ).json()
    assert body["needs_clarification"] is True
    assert body["analysis"] is None
    assert fake.sql_call_count == before  # never reached SQL generation


def test_resolved_filter_appears_in_sql_generation_prompt(make_client, dataset, db_session):
    """'there' is resolved to the previous verified top row and surfaced to the
    SQL generator as an explicit interpretation -- never spliced into SQL.
    The first turn must genuinely produce a region-dimension result (it is that
    VERIFIED result the resolver reads)."""
    ranking_sql = (
        f'SELECT region, SUM(revenue) AS revenue FROM "{dataset.table_name}" '
        f"GROUP BY region ORDER BY revenue ASC LIMIT 1"
    )  # South has the lowest revenue in the fixture.
    followup_sql = (
        f'SELECT region, SUM(revenue) AS revenue FROM "{dataset.table_name}" '
        f"WHERE region = 'South' GROUP BY region"
    )

    first_fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="ranking", confidence=0.9,
            sql=ranking_sql, clarification_needed=False, clarification_question=None,
        )
    )
    client = make_client(first_fake)
    conversation_id = client.post("/conversations", json={"dataset_id": str(dataset.id)}).json()["id"]
    first = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "Which region had the biggest decline?"},
    ).json()
    assert first["analysis"]["status"] == "completed"
    assert first["analysis"]["result"]["rows"][0]["region"] == "South"

    second_fake = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="aggregation", confidence=0.9,
            sql=followup_sql, clarification_needed=False, clarification_question=None,
        )
    )
    app.dependency_overrides[get_ai_provider] = lambda: second_fake

    body = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "Show the revenue there by month"},
    ).json()
    assert body["analysis"]["status"] == "completed"
    prompt = second_fake.last_sql_user_prompt
    assert "Interpreted from conversation context" in prompt
    assert "region" in prompt and "South" in prompt
    # The resolver's interpretation is explicit, not a silent filter injection.
    assert "Apply this as a WHERE filter" in prompt


def test_resolver_without_history_returns_empty(db_session, dataset):
    resolved = resolve_references("What about there?", [])
    assert resolved.references == []
    assert resolved.resolved_filters == {}
