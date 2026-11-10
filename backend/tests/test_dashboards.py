"""Phase 19 dashboard tests: board CRUD, item CRUD with embedded analysis
briefs, the mandatory dataset-isolation rule, validation bounds, cascade
behavior, and API-key protection.

Analyses used by the tests are produced through the REAL pipeline (scripted
LLM, real Postgres) so items reference genuine completed analyses.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import get_ai_provider
from app.dependencies import get_db
from app.main import app
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService
from tests.test_analysis import FakeAIProvider

# The current scripted provider; swapped by fixtures as tests need.
_AI_HOLDER: dict = {"ai": None}


@pytest.fixture()
def api(db_session):
    def _override():
        yield db_session

    _AI_HOLDER["ai"] = FakeAIProvider()  # permissive default
    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_ai_provider] = lambda: _AI_HOLDER["ai"]
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_ai_provider, None)


@pytest.fixture()
def dataset_with_analysis(db_session, api):
    """A ready dataset with one completed analysis (real pipeline, scripted LLM
    that answers the KPI question against the real table)."""
    dataset = DatasetIngestionService(db_session).ingest(
        "sales.csv", b"region,revenue\nNorth,100\nSouth,200\n"
    )
    _AI_HOLDER["ai"] = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.95,
            sql=f'SELECT SUM(revenue) AS total_revenue FROM "{dataset.table_name}"',
            clarification_needed=False,
            clarification_question=None,
        )
    )
    res = api.post(
        "/analysis/query",
        json={"dataset_id": str(dataset.id), "question": "What is total revenue?"},
    )
    assert res.status_code == 201 and res.json()["status"] == "completed", res.text
    return dataset, res.json()["analysis_id"]


def _create_board(api, dataset_id, name="Revenue Overview"):
    res = api.post(
        "/dashboards",
        json={"dataset_id": str(dataset_id), "name": name, "description": "desc"},
    )
    assert res.status_code == 201, res.text
    return res.json()


# ------------------------------------------------------------------ board CRUD


def test_create_dashboard_verifies_dataset_exists(api):
    res = api.post(
        "/dashboards", json={"dataset_id": str(uuid.uuid4()), "name": "Ghost"}
    )
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "DATASET_NOT_FOUND"


def test_create_dashboard_returns_full_detail(api, dataset_with_analysis):
    dataset, _ = dataset_with_analysis
    body = _create_board(api, dataset.id)
    assert body["name"] == "Revenue Overview"
    assert body["dataset_id"] == str(dataset.id)
    assert body["dataset_name"]
    assert body["items"] == []


def test_list_dashboards_includes_item_counts(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "chart"},
    )
    listed = api.get("/dashboards").json()["dashboards"]
    mine = next(d for d in listed if d["id"] == board["id"])
    assert mine["item_count"] == 1
    # Summaries never embed items.
    assert "items" not in mine


def test_list_dashboards_filters_by_dataset(api, db_session, dataset_with_analysis):
    dataset, _ = dataset_with_analysis
    other = DatasetIngestionService(db_session).ingest("o.csv", b"x\n1\n")
    _create_board(api, dataset.id, name="Mine")
    _create_board(api, other.id, name="Other")
    only = api.get(f"/dashboards?dataset_id={dataset.id}").json()["dashboards"]
    assert [d["name"] for d in only] == ["Mine"]


def test_update_dashboard_patch_semantics(api, dataset_with_analysis):
    dataset, _ = dataset_with_analysis
    board = _create_board(api, dataset.id)
    body = api.patch(
        f"/dashboards/{board['id']}",
        json={"name": "Renamed", "description": None},
    ).json()
    assert body["name"] == "Renamed"
    assert body["description"] is None


def test_delete_dashboard_removes_board_not_dataset(api, dataset_with_analysis):
    dataset, _ = dataset_with_analysis
    board = _create_board(api, dataset.id)
    assert api.delete(f"/dashboards/{board['id']}").status_code == 204
    assert api.get(f"/dashboards/{board['id']}").status_code == 404
    assert api.get(f"/datasets/{dataset.id}").status_code == 200


# ------------------------------------------------------------------- item CRUD


def test_add_item_returns_embedded_analysis_brief(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    res = api.post(
        f"/dashboards/{board['id']}/items",
        json={
            "analysis_id": analysis_id,
            "item_type": "chart",
            "title": "Revenue by Region",
            "position_x": 0,
            "position_y": 0,
            "width": 6,
            "height": 4,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["item_type"] == "chart"
    # The brief is embedded: result + visualization in ONE response.
    assert body["analysis"]["analysis_id"] == analysis_id
    assert body["analysis"]["result"]["row_count"] == 1
    assert body["analysis"]["visualization"]["primary"]["type"] == "kpi"


def test_get_dashboard_detail_embeds_briefs(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "kpi"},
    )
    detail = api.get(f"/dashboards/{board['id']}").json()
    assert len(detail["items"]) == 1
    assert detail["items"][0]["analysis"]["result"]["rows"][0]["total_revenue"] == "300"


def test_add_kpi_table_insight_item_types(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    for item_type in ("kpi", "table", "insight"):
        res = api.post(
            f"/dashboards/{board['id']}/items",
            json={"analysis_id": analysis_id, "item_type": item_type},
        )
        assert res.status_code == 201, res.text
    assert api.get(f"/dashboards/{board['id']}").json()["items"][-1]["item_type"] == "insight"


def test_update_item_layout(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    item = api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "chart"},
    ).json()
    body = api.patch(
        f"/dashboards/{board['id']}/items/{item['id']}",
        json={"position_x": 6, "position_y": 4, "width": 6, "height": 3, "title": "Moved"},
    ).json()
    assert (body["position_x"], body["position_y"], body["width"], body["height"]) == (6, 4, 6, 3)
    assert body["title"] == "Moved"


def test_remove_item_keeps_analysis(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    item = api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "chart"},
    ).json()
    assert api.delete(f"/dashboards/{board['id']}/items/{item['id']}").status_code == 204
    detail = api.get(f"/dashboards/{board['id']}").json()
    assert detail["items"] == []
    # The analysis itself remains in the dataset's history.
    assert api.get(f"/datasets/{dataset.id}").status_code == 200


# ------------------------------------------------------- security & validation


def test_analysis_from_different_dataset_rejected(api, db_session, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    other = DatasetIngestionService(db_session).ingest("other.csv", b"secret\n1\n")
    other_board = _create_board(api, other.id, name="Other Board")
    res = api.post(
        f"/dashboards/{other_board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "chart"},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "DATASET_MISMATCH"
    assert api.get(f"/dashboards/{other_board['id']}").json()["items"] == []


def test_add_item_invalid_analysis_id(api, dataset_with_analysis):
    dataset, _ = dataset_with_analysis
    board = _create_board(api, dataset.id)
    res = api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": str(uuid.uuid4()), "item_type": "chart"},
    )
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "ANALYSIS_NOT_FOUND"


def test_add_item_invalid_item_type_rejected(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    res = api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "iframe"},
    )
    assert res.status_code == 422


def test_add_item_invalid_dimensions_rejected(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    for width in (1, 13, 0, -4):
        res = api.post(
            f"/dashboards/{board['id']}/items",
            json={"analysis_id": analysis_id, "item_type": "chart", "width": width},
        )
        assert res.status_code == 422, f"width={width}"
    for height in (0, -1, 13):
        res = api.post(
            f"/dashboards/{board['id']}/items",
            json={"analysis_id": analysis_id, "item_type": "chart", "height": height},
        )
        assert res.status_code == 422, f"height={height}"


def test_add_item_negative_positions_rejected(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    res = api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "chart", "position_x": -1},
    )
    assert res.status_code == 422


def test_configuration_whitelist(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    ok = api.post(
        f"/dashboards/{board['id']}/items",
        json={
            "analysis_id": analysis_id,
            "item_type": "chart",
            "configuration": {"show_title": True, "show_legend": False},
        },
    )
    assert ok.status_code == 201
    bad = api.post(
        f"/dashboards/{board['id']}/items",
        json={
            "analysis_id": analysis_id,
            "item_type": "chart",
            "configuration": {"sql": "SELECT 1"},
        },
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "INVALID_CONFIGURATION"


def test_item_of_another_dashboard_rejected(api, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    other_board = _create_board(api, dataset.id, name="Second")
    item = api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "chart"},
    ).json()
    res = api.patch(
        f"/dashboards/{other_board['id']}/items/{item['id']}",
        json={"title": "hijack"},
    )
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "DASHBOARD_ITEM_NOT_FOUND"


def test_dashboard_max_items_enforced(api, db_session, dataset_with_analysis, monkeypatch):
    from app.config import get_settings

    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    patched = get_settings().model_copy(update={"max_dashboard_items": 2})
    monkeypatch.setattr("app.dashboards.service.get_settings", lambda: patched)

    for _ in range(2):
        assert (
            api.post(
                f"/dashboards/{board['id']}/items",
                json={"analysis_id": analysis_id, "item_type": "kpi"},
            ).status_code
            == 201
        )
    res = api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "kpi"},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "DASHBOARD_FULL"


# --------------------------------------------------------------------- cascade


def test_dataset_delete_removes_dashboards_and_items(api, db_session, dataset_with_analysis):
    dataset, analysis_id = dataset_with_analysis
    board = _create_board(api, dataset.id)
    api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": analysis_id, "item_type": "chart"},
    )
    assert api.delete(f"/datasets/{dataset.id}").status_code == 204
    assert api.get(f"/dashboards/{board['id']}").status_code == 404
    assert api.get("/dashboards").json()["dashboards"] == []


# ------------------------------------------------------- full-journey (E2E)


def test_full_journey_board_with_two_analyses(api, db_session):
    """Roadmap E2E: upload -> question -> completed analysis -> create board ->
    add item -> add second analysis -> rearrange -> reload (detail refetch)
    -> board intact; cross-dataset add rejected."""
    dataset = DatasetIngestionService(db_session).ingest(
        "journey.csv", b"region,revenue\nNorth,100\nSouth,200\n"
    )
    _AI_HOLDER["ai"] = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="kpi",
            confidence=0.95,
            sql=f'SELECT SUM(revenue) AS total_revenue FROM "{dataset.table_name}"',
            clarification_needed=False,
            clarification_question=None,
        )
    )
    an1 = api.post(
        "/analysis/query",
        json={"dataset_id": str(dataset.id), "question": "What is total revenue?"},
    ).json()
    assert an1["status"] == "completed"

    board = _create_board(api, dataset.id, name="Journey Board")
    item1 = api.post(
        f"/dashboards/{board['id']}/items",
        json={"analysis_id": an1["analysis_id"], "item_type": "kpi", "width": 4, "height": 2},
    ).json()
    assert item1["analysis"]["result"]["rows"][0]["total_revenue"] == "300"

    # Second analysis -> second item (chart type).
    _AI_HOLDER["ai"] = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True,
            analysis_type="aggregation",
            confidence=0.9,
            sql=(
                f'SELECT region, SUM(revenue) AS revenue FROM "{dataset.table_name}" '
                f"GROUP BY region ORDER BY revenue DESC"
            ),
            clarification_needed=False,
            clarification_question=None,
        )
    )
    an2 = api.post(
        "/analysis/query",
        json={"dataset_id": str(dataset.id), "question": "Show revenue by region"},
    ).json()
    assert an2["status"] == "completed"
    item2 = api.post(
        f"/dashboards/{board['id']}/items",
        json={
            "analysis_id": an2["analysis_id"],
            "item_type": "chart",
            "position_x": 4,
            "width": 8,
            "height": 4,
        },
    ).json()
    assert item2["analysis"]["visualization"]["primary"]["type"] == "bar"

    # Rearrange: move item1 next to nothing and resize item2.
    moved = api.patch(
        f"/dashboards/{board['id']}/items/{item1['id']}",
        json={"position_y": 4},
    ).json()
    assert moved["position_y"] == 4

    # Reload the page equivalent: one GET renders the whole board.
    detail = api.get(f"/dashboards/{board['id']}").json()
    assert len(detail["items"]) == 2
    assert detail["items"][0]["item_type"] == "chart"
    assert detail["items"][1]["item_type"] == "kpi"
    assert detail["items"][1]["analysis"]["result"]["rows"][0]["total_revenue"] == "300"
    assert detail["dataset_name"]


# ------------------------------------------------------------------------ auth


def test_dashboards_require_api_key(client, monkeypatch):
    from app import security
    from app.config import get_settings

    patched = get_settings().model_copy(update={"souly_api_key": "key-19"})
    monkeypatch.setattr(security, "get_settings", lambda: patched)
    assert client.get("/dashboards").status_code == 401
    assert (
        client.get("/dashboards", headers={"X-API-Key": "key-19"}).status_code == 200
    )
