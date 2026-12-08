"""Semantic column detection through the real HTTP stack and PostgreSQL.

The AI is always a scripted fake here (MOCKED); rules run for real.
"""

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import AIProvider, AIProviderError, get_optional_ai_provider
from app.analysis.context import build_dataset_context
from app.dependencies import get_db
from app.main import app
from app.models import DataColumn, DatasetProfile
from app.schemas.profile import DatasetProfileData
from app.services.ingestion_service import DatasetIngestionService
from tests.test_auth_workspaces import _context, _use, _user_workspace, auth_enabled  # noqa: F401

PEOPLE = ["Asha Rao", "John Smith", "Mei Lin", "Carlos Diaz", "Fatima Khan"]
REGIONS = ["North", "South", "East", "West"]


def _csv(rows: int = 40) -> bytes:
    lines = ["customer_id,customer_name,contact,region,revenue,order_date"]
    for i in range(rows):
        lines.append(
            f"{i + 1},{PEOPLE[i % 5]},user{i}@example.com,{REGIONS[i % 4]},{(i * 37) % 900 + 0.5:.2f},2024-0{1 + i % 9}-1{i % 9}"
        )
    return ("\n".join(lines) + "\n").encode()


@pytest.fixture()
def dataset(db_session):
    return DatasetIngestionService(db_session).ingest("customers.csv", _csv())


@pytest.fixture()
def api(db_session):
    holder: dict = {}

    def _override_db():
        yield db_session

    def _make(provider=None) -> TestClient:
        holder["provider"] = provider
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_optional_ai_provider] = lambda: holder["provider"]
        return TestClient(app, raise_server_exceptions=False)

    yield _make
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_optional_ai_provider, None)


def _by_name(body):
    return {c["name"]: c for c in body["columns"]}


class ScriptedAI(AIProvider):
    def __init__(self, answers=None, exception=None):
        self.answers = answers or {}
        self.exception = exception
        self.prompts: list[str] = []

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        self.prompts.append(user_prompt)
        if self.exception:
            raise self.exception
        return response_model.model_validate(
            {"columns": [{"name": k, **v} for k, v in self.answers.items()]}
        )


# ------------------------------------------------------------- detection


def test_upload_stores_rule_based_semantics(api, dataset, db_session):
    stored = {c.column_name: c for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id)}
    assert stored["contact"].semantic_type == "email"
    assert stored["customer_id"].semantic_type == "id"
    assert stored["revenue"].semantic_type == "currency"
    assert stored["contact"].semantic_source == "rules"

    body = api().get(f"/datasets/{dataset.id}/semantics").json()
    cols = _by_name(body)
    assert cols["customer_name"]["detection"]["semantic_type"] == "name"
    assert cols["order_date"]["detection"]["semantic_type"] == "date"
    assert cols["contact"]["sensitive"] is True
    assert "revenue" in body["summary"]["measures"]
    assert set(body["summary"]["sensitive_columns"]) >= {"contact", "customer_name"}
    assert body["ai_status"] == "not_run"
    # Every detection explains itself and stays within calibrated bounds.
    for col in body["columns"]:
        assert col["detection"]["reason"]
        assert 0 <= col["detection"]["confidence"] <= 0.98


def test_get_on_legacy_dataset_computes_without_writing(api, dataset, db_session):
    for column in db_session.query(DataColumn).filter_by(dataset_id=dataset.id):
        column.semantic_type = column.semantic_confidence = column.semantic_source = None
        column.semantic_details = None
    db_session.commit()

    body = api().get(f"/datasets/{dataset.id}/semantics").json()
    assert _by_name(body)["contact"]["detection"]["semantic_type"] == "email"
    db_session.expire_all()
    assert all(c.semantic_type is None for c in db_session.query(DataColumn).filter_by(dataset_id=dataset.id))


def test_personal_data_values_are_redacted_from_llm_context_by_meaning(dataset, db_session):
    profile = DatasetProfileData.model_validate(
        db_session.query(DatasetProfile).filter_by(dataset_id=dataset.id).one().profile_data
    )
    context = build_dataset_context(dataset, profile)
    assert "@example.com" not in context
    assert "meaning=email" in context


# -------------------------------------------------------------- overrides


def test_override_is_saved_and_drives_profile_role(api, dataset, db_session):
    client = api()
    cols = _by_name(client.get(f"/datasets/{dataset.id}/semantics").json())
    response = client.put(
        f"/datasets/{dataset.id}/semantics",
        json={"columns": [{"column_id": cols["customer_id"]["id"], "semantic_type": "category", "role": "dimension"}]},
    )
    assert response.status_code == 200, response.text
    updated = _by_name(response.json())["customer_id"]
    assert updated["override_semantic_type"] == "category"
    assert updated["effective_role"] == "dimension"
    assert updated["profile_role"] == "likely_dimension"

    profile = db_session.query(DatasetProfile).filter_by(dataset_id=dataset.id).one().profile_data
    assert "customer_id" in profile["dataset"]["likely_dimensions"]
    assert "customer_id" not in profile["dataset"]["likely_identifiers"]

    # Clearing the override falls back to detection.
    cleared = client.put(
        f"/datasets/{dataset.id}/semantics",
        json={"columns": [{"column_id": cols["customer_id"]["id"], "semantic_type": None, "role": None}]},
    ).json()
    assert _by_name(cleared)["customer_id"]["override_semantic_type"] is None
    assert _by_name(cleared)["customer_id"]["profile_role"] == "likely_identifier"


def test_incompatible_override_is_rejected_atomically(api, dataset, db_session):
    client = api()
    cols = _by_name(client.get(f"/datasets/{dataset.id}/semantics").json())
    response = client.put(
        f"/datasets/{dataset.id}/semantics",
        json={
            "columns": [
                {"column_id": cols["region"]["id"], "semantic_type": "category"},  # valid
                {"column_id": cols["contact"]["id"], "semantic_type": "currency"},  # emails are not money
                {"column_id": cols["order_date"]["id"], "role": "measure"},  # dates are not summed
            ]
        },
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "SEMANTIC_OVERRIDE_INVALID"
    assert {e["column"] for e in error["details"]["errors"]} == {"contact", "order_date"}
    db_session.expire_all()
    region = db_session.query(DataColumn).filter_by(dataset_id=dataset.id, column_name="region").one()
    assert region.semantic_override is None  # nothing saved


def test_unknown_values_are_rejected_by_schema(api, dataset):
    client = api()
    cols = _by_name(client.get(f"/datasets/{dataset.id}/semantics").json())
    bad = client.put(
        f"/datasets/{dataset.id}/semantics",
        json={"columns": [{"column_id": cols["region"]["id"], "semantic_type": "spaceship"}]},
    )
    assert bad.status_code == 422
    other = client.put(
        f"/datasets/{dataset.id}/semantics",
        json={"columns": [{"column_id": "00000000-0000-0000-0000-000000000000", "role": "dimension"}]},
    )
    assert other.status_code == 422


# ---------------------------------------------------------------------- AI


def test_ai_refinement_is_calibrated_and_minimises_data_sent(api, dataset, db_session):
    fake = ScriptedAI(
        answers={
            "region": {"semantic_type": "geographic", "confidence": 0.99, "reason": "regions"},
            "contact": {"semantic_type": "category", "confidence": 0.99, "reason": "wrong on purpose"},
            "revenue": {"semantic_type": "spaceship", "confidence": 0.9, "reason": "invalid"},
        }
    )
    body = api(fake).post(f"/datasets/{dataset.id}/semantics/ai").json()
    assert body["ai_status"] == "applied"
    cols = _by_name(body)
    assert cols["region"]["detection"]["source"] == "rules+ai"
    assert cols["contact"]["detection"]["semantic_type"] == "email"  # value evidence wins
    assert cols["contact"]["ai"]["accepted"] is False
    assert cols["revenue"]["ai"]["accepted"] is False
    assert all(c["detection"]["confidence"] <= 0.98 for c in body["columns"])

    prompt = "\n".join(fake.prompts)
    assert "@example.com" not in prompt  # personal data never sent
    assert "Asha Rao" not in prompt
    assert "values withheld" in prompt
    assert "customer_id" in prompt  # column evidence is sent
    # AI result persisted; a later GET reports it.
    again = api(fake).get(f"/datasets/{dataset.id}/semantics").json()
    assert again["ai_status"] == "applied" and again["ai_generated_at"]


def test_ai_failure_degrades_to_rules(api, dataset):
    body = api(ScriptedAI(exception=AIProviderError())).post(f"/datasets/{dataset.id}/semantics/ai")
    assert body.status_code == 200
    payload = body.json()
    assert payload["ai_status"] == "unavailable"
    assert "rule-based" in payload["notice"]
    assert _by_name(payload)["contact"]["detection"]["semantic_type"] == "email"


def test_ai_not_configured_is_reported(api, dataset):
    payload = api(None).post(f"/datasets/{dataset.id}/semantics/ai").json()
    assert payload["ai_status"] == "not_configured"


# ------------------------------------------------------------ authorization


def test_viewer_reads_but_cannot_override_and_other_workspace_sees_nothing(
    auth_enabled, client, db_session  # noqa: F811
):
    owner, workspace = _user_workspace(db_session, "semowner")
    outsider, other_ws = _user_workspace(db_session, "semoutsider")
    dataset = DatasetIngestionService(db_session).ingest("c.csv", _csv(25))
    dataset.workspace_id = workspace.id
    dataset.created_by_user_id = owner.id
    db_session.commit()

    from app.models import User, WorkspaceMember

    viewer = User(auth_subject="sub-sem-viewer", email="semviewer@example.com", display_name="V")
    db_session.add(viewer)
    db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=workspace.id, user_id=viewer.id, role="viewer"))
    db_session.commit()

    _use(client, _context(viewer, workspace, role="viewer"))
    cols = _by_name(client.get(f"/datasets/{dataset.id}/semantics").json())
    assert client.put(
        f"/datasets/{dataset.id}/semantics",
        json={"columns": [{"column_id": cols["region"]["id"], "role": "dimension"}]},
    ).status_code == 403
    assert client.post(f"/datasets/{dataset.id}/semantics/ai").status_code == 403

    _use(client, _context(outsider, other_ws))
    assert client.get(f"/datasets/{dataset.id}/semantics").status_code == 404
