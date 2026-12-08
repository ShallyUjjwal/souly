"""Dashboard Builder integration tests.

These run against the real test PostgreSQL database and the real ingestion,
SQL validation and execution services. The AI provider is scripted so the
tests verify the specification contract without spending provider quota.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import AIProvider, get_ai_provider
from app.dashboards.schemas import (
    AIDashboardDraft,
    AIDashboardEditDraft,
    AIDashboardWidgetDraft,
    DashboardEditOperation,
)
from app.dependencies import get_db
from app.main import app
from app.models import Analysis
from app.services.ingestion_service import DatasetIngestionService


class ScriptedDashboardAI(AIProvider):
    def __init__(self, draft=None, edit_draft=None):
        self.draft = draft
        self.edit_draft = edit_draft

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        if response_model is AIDashboardDraft:
            assert self.draft is not None
            return self.draft
        if response_model is AIDashboardEditDraft:
            assert self.edit_draft is not None
            return self.edit_draft
        raise AssertionError(f"unexpected response_model {response_model}")


@pytest.fixture()
def api(db_session):
    holder = {"ai": ScriptedDashboardAI()}

    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_ai_provider] = lambda: holder["ai"]
    yield TestClient(app, raise_server_exceptions=False), holder
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_ai_provider, None)


@pytest.fixture()
def sales_dataset(db_session, api):
    client, _ = api
    dataset = DatasetIngestionService(db_session).ingest(
        "builder.csv",
        b"region,revenue,cost,order_date\n"
        b"North,100,60,2024-01-01\n"
        b"South,200,120,2024-02-01\n"
        b"North,300,150,2024-03-01\n",
    )
    board = client.post(
        "/dashboards",
        json={"dataset_id": str(dataset.id), "name": "Builder test"},
    )
    assert board.status_code == 201, board.text
    return dataset, board.json(), client


def _widget(body, **overrides):
    payload = {
        "widget_type": "kpi",
        "title": "Total revenue",
        "metric": "revenue",
        "aggregation": "sum",
        "filters": [],
        "chart_configuration": {"limit": 20, "sort": "desc"},
    }
    payload.update(overrides)
    return {**body, "widget": payload}


def test_create_widget_executes_and_persists_verified_analysis(sales_dataset):
    dataset, board, client = sales_dataset
    res = client.post(
        f"/dashboards/{board['id']}/widgets",
        json=_widget({"width": 3, "height": 2}),
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["item_type"] == "kpi"
    assert body["configuration"]["widget"]["widget_type"] == "kpi"
    assert body["configuration"]["widget"]["dataset_id"] == str(dataset.id)
    assert body["configuration"]["widget"]["query_reference"] == body["analysis_id"]
    assert body["analysis"]["status"] == "completed"
    assert body["analysis"]["result"]["rows"][0]["revenue"] == "600"


def test_bar_widget_groups_by_dimension(sales_dataset):
    dataset, board, client = sales_dataset
    res = client.post(
        f"/dashboards/{board['id']}/widgets",
        json=_widget(
            {"width": 6, "height": 4},
            widget_type="bar",
            title="Revenue by region",
            dimension="region",
        ),
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["item_type"] == "chart"
    assert body["analysis"]["visualization"]["primary"]["type"] == "bar"
    assert {row["region"] for row in body["analysis"]["result"]["rows"]} == {"North", "South"}


def test_invalid_metric_and_unsupported_derived_metric(sales_dataset, db_session):
    dataset, board, client = sales_dataset
    invalid = client.post(
        f"/dashboards/{board['id']}/widgets",
        json=_widget({}, metric="not_a_column"),
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_WIDGET_METRIC"

    # A dataset without cost cannot calculate margin, even though the metric
    # name is recognized as a derived metric.
    plain = DatasetIngestionService(db_session).ingest(
        "plain-builder.csv", b"region,revenue\nNorth,100\n"
    )
    plain_board = client.post(
        "/dashboards", json={"dataset_id": str(plain.id), "name": "No cost"}
    )
    assert plain_board.status_code == 201, plain_board.text
    unsupported = client.post(
        f"/dashboards/{plain_board.json()['id']}/widgets",
        json=_widget({}, metric="margin"),
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["error"]["code"] == "UNSUPPORTED_WIDGET_METRIC"


def test_profit_and_margin_work_when_revenue_and_cost_exist(sales_dataset):
    dataset, board, client = sales_dataset
    for metric in ("profit", "margin"):
        res = client.post(
            f"/dashboards/{board['id']}/widgets",
            json=_widget({"width": 3, "height": 2}, metric=metric),
        )
        assert res.status_code == 201, res.text
        assert res.json()["analysis"]["result"]["row_count"] == 1


def test_widget_rejects_dataset_from_another_dataset(sales_dataset, db_session):
    dataset, board, client = sales_dataset
    other = DatasetIngestionService(db_session).ingest("other-builder.csv", b"x\n1\n")
    res = client.post(
        f"/dashboards/{board['id']}/widgets",
        json=_widget({}, dataset_id=str(other.id)),
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INVALID_WIDGET_DATASET"


def test_global_filter_is_validated_applied_and_refreshed(sales_dataset):
    dataset, board, client = sales_dataset
    created = client.post(
        f"/dashboards/{board['id']}/widgets",
        json=_widget({"width": 3, "height": 2}),
    )
    assert created.status_code == 201, created.text
    assert created.json()["analysis"]["result"]["rows"][0]["revenue"] == "600"

    patched = client.patch(
        f"/dashboards/{board['id']}",
        json={"filters": [{"column": "region", "operator": "eq", "value": "North"}]},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["filters"][0]["column"] == "region"

    refreshed = client.post(f"/dashboards/{board['id']}/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["items"][0]["analysis"]["result"]["rows"][0]["revenue"] == "400"


def test_filter_value_cannot_escape_literal(sales_dataset):
    dataset, board, client = sales_dataset
    res = client.post(
        f"/dashboards/{board['id']}/widgets",
        json=_widget(
            {"width": 3, "height": 2},
            filters=[
                {
                    "column": "region",
                    "operator": "eq",
                    "value": "North'; DROP TABLE souly_dataset_x; --",
                }
            ],
        ),
    )
    assert res.status_code == 201, res.text
    # An aggregate over zero matching rows still returns one row with NULL;
    # the important property is that the value stayed a literal and did not
    # turn into executable SQL.
    assert res.json()["analysis"]["result"]["rows"][0]["revenue"] is None


def test_templates_adapt_and_apply(sales_dataset):
    dataset, board, client = sales_dataset
    listed = client.get(f"/dashboards/templates?dataset_id={dataset.id}")
    assert listed.status_code == 200, listed.text
    by_id = {template["id"]: template for template in listed.json()}
    assert by_id["sales"]["supported_widget_count"] >= 3
    assert "profit margin" not in " ".join(by_id["sales"]["warnings"]).lower()

    created = client.post(
        "/dashboards/from-template",
        json={
            "dataset_id": str(dataset.id),
            "template_id": "sales",
            "name": "Sales template",
        },
    )
    assert created.status_code == 201, created.text
    detail = created.json()
    assert detail["name"] == "Sales template"
    assert len(detail["items"]) >= 3
    assert all(item["analysis"]["status"] == "completed" for item in detail["items"])
    assert all("widget" in (item["configuration"] or {}) for item in detail["items"])


def test_ai_generation_uses_only_supported_widgets_and_explains_omissions(sales_dataset, api):
    dataset, board, client = sales_dataset
    _, holder = api
    holder["ai"] = ScriptedDashboardAI(
        draft=AIDashboardDraft(
            name="AI sales board",
            description="Generated from the dataset",
            widgets=[
                AIDashboardWidgetDraft(
                    widget_type="kpi", title="Revenue", metric="revenue", aggregation="sum"
                ),
                AIDashboardWidgetDraft(
                    widget_type="bar",
                    title="Revenue by region",
                    metric="revenue",
                    aggregation="sum",
                    dimension="region",
                ),
                AIDashboardWidgetDraft(
                    widget_type="kpi", title="Imaginary margin", metric="does_not_exist"
                ),
            ],
            unsupported_requests=["A customer lifetime value metric is not present."],
        )
    )
    res = client.post(
        f"/dashboards/{board['id']}/ai/generate",
        json={"prompt": "Create a revenue dashboard"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["name"] == "AI sales board"
    assert len(body["items"]) == 2
    assert any("does_not_exist" in warning for warning in body["warnings"])
    assert any("customer lifetime" in warning for warning in body["warnings"])
    assert all(item["analysis"]["status"] == "completed" for item in body["items"])


def test_ai_edit_is_proposed_then_applied(sales_dataset, api):
    dataset, board, client = sales_dataset
    _, holder = api
    holder["ai"] = ScriptedDashboardAI(
        edit_draft=AIDashboardEditDraft(
            assistant_message="I'll add a regional revenue chart.",
            operations=[
                DashboardEditOperation(
                    op="add_widget",
                    widget=AIDashboardWidgetDraft(
                        widget_type="bar",
                        title="Revenue by region",
                        metric="revenue",
                        aggregation="sum",
                        dimension="region",
                    ),
                )
            ],
        )
    )
    proposal = client.post(
        f"/dashboards/{board['id']}/ai/edit",
        json={"prompt": "Add a regional revenue chart"},
    )
    assert proposal.status_code == 200, proposal.text
    proposal_body = proposal.json()
    assert proposal_body["assistant_message"]
    assert len(proposal_body["operations"]) == 1
    assert client.get(f"/dashboards/{board['id']}").json()["items"] == []

    applied = client.post(
        f"/dashboards/{board['id']}/ai/apply",
        json=proposal_body,
    )
    assert applied.status_code == 200, applied.text
    assert len(applied.json()["items"]) == 1
    assert applied.json()["items"][0]["analysis"]["status"] == "completed"


def test_ai_edit_works_on_a_board_with_saved_filters(sales_dataset, api):
    """Regression: dashboard.filters is JSONB (plain dicts); the AI edit prompt
    called .model_dump() on them and crashed for any filtered board."""
    dataset, board, client = sales_dataset
    _, holder = api
    assert client.patch(
        f"/dashboards/{board['id']}",
        json={"filters": [{"column": "region", "operator": "eq", "value": "North"}]},
    ).status_code == 200
    holder["ai"] = ScriptedDashboardAI(
        edit_draft=AIDashboardEditDraft(assistant_message="Nothing to change.", operations=[])
    )
    proposal = client.post(f"/dashboards/{board['id']}/ai/edit", json={"prompt": "Tidy up"})
    assert proposal.status_code == 200, proposal.text


def test_line_widget_without_explicit_limit_keeps_every_period(sales_dataset):
    """Regression: chart_configuration.limit defaulted to 20, so the builder's
    200-bucket time-series default never applied and line charts showed only
    their first 20 periods."""
    from app.dashboards.query_builder import build_widget_query
    from app.dashboards.schemas import DashboardWidgetSpec
    from app.models import DatasetProfile
    from app.schemas.profile import DatasetProfileData

    dataset, _board, client = sales_dataset
    spec = DashboardWidgetSpec(
        widget_type="line", title="Revenue over time", metric="revenue", aggregation="sum",
        time_column="order_date", time_granularity="month",
    )
    assert spec.chart_configuration.limit is None
    from sqlalchemy.orm import object_session

    profile = DatasetProfileData.model_validate(
        object_session(dataset).query(DatasetProfile).filter_by(dataset_id=dataset.id).one().profile_data
    )
    assert "LIMIT 200" in build_widget_query(dataset, profile, spec).sql.upper()
    # An explicit user choice is still honoured.
    capped = spec.model_copy(update={"chart_configuration": spec.chart_configuration.model_copy(update={"limit": 5})})
    assert "LIMIT 5" in build_widget_query(dataset, profile, capped).sql.upper()


def test_export_uses_persisted_results(sales_dataset):
    dataset, board, client = sales_dataset
    created = client.post(
        f"/dashboards/{board['id']}/widgets",
        json=_widget({"width": 3, "height": 2}),
    )
    assert created.status_code == 201, created.text
    csv_response = client.get(f"/dashboards/{board['id']}/export?format=csv")
    assert csv_response.status_code == 200
    assert "widget,item_type,row" not in csv_response.text  # header is widget,widget_type,row,column,value
    assert "widget,widget_type,row,column,value" in csv_response.text
    assert "600" in csv_response.text
    xlsx_response = client.get(f"/dashboards/{board['id']}/export?format=xlsx")
    assert xlsx_response.status_code == 200
    assert xlsx_response.content[:2] == b"PK"


def test_explore_preview_executes_without_persisting_an_analysis(sales_dataset, db_session):
    dataset, _, client = sales_dataset
    before = db_session.query(Analysis).filter_by(dataset_id=dataset.id).count()
    res = client.post(
        "/dashboards/preview-widget",
        json={
            "dataset_id": str(dataset.id),
            "widget": {
                "widget_type": "bar",
                "title": "Revenue by region",
                "metric": "revenue",
                "aggregation": "sum",
                "dimension": "region",
                "filters": [],
                "chart_configuration": {"limit": 20, "sort": "desc"},
            },
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["analysis"]["status"] == "completed"
    assert body["analysis"]["result"]["rows"][0]["revenue"] == "400"
    assert body["analysis"]["sql"]["validated"] is True
    assert db_session.query(Analysis).filter_by(dataset_id=dataset.id).count() == before


def test_explore_preview_rejects_invalid_dimensions_and_missing_metrics(sales_dataset, db_session):
    dataset, _, client = sales_dataset
    invalid = client.post(
        "/dashboards/preview-widget",
        json={
            "dataset_id": str(dataset.id),
            "widget": {
                "widget_type": "bar",
                "metric": "revenue",
                "aggregation": "sum",
                "dimension": "not_a_column",
                "filters": [],
            },
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_WIDGET_DIMENSION"

    other = DatasetIngestionService(db_session).ingest("explore-other.csv", b"x\n1\n")
    cross = client.post(
        "/dashboards/preview-widget",
        json={
            "dataset_id": str(other.id),
            "widget": {
                "widget_type": "kpi",
                "metric": "revenue",
                "aggregation": "sum",
                "filters": [],
            },
        },
    )
    assert cross.status_code == 422
    assert cross.json()["error"]["code"] == "INVALID_WIDGET_METRIC"
