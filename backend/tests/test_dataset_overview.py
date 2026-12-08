"""Schema-adaptive dataset dashboard (/datasets/{id}/overview).

Every expected number below is recomputed independently in Python from the
same synthetic rows, so the tests check the dashboard's evidence, not just its
shape. Real PostgreSQL; no AI involved (insights are deterministic).
"""

import json
from collections import defaultdict

import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_db
from app.main import app
from app.services.dataset_overview_service import clear_overview_cache
from app.services.ingestion_service import DatasetIngestionService
from tests.test_auth_workspaces import _context, _use, _user_workspace, auth_enabled  # noqa: F401

MONTHS = ["2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
REGIONS = ["North", "South", "East", "West"]
PRODUCTS = ["Books", "Toys", "Garden"]


def _rows():
    rows = []
    for m_index, month in enumerate(MONTHS):
        for r_index, region in enumerate(REGIONS):
            for p_index, product in enumerate(PRODUCTS):
                growth = 40 * m_index if region == "North" else 5 * m_index  # North drives growth
                revenue = 100 + 20 * r_index + 10 * p_index + growth
                cost = round(revenue * 0.6 + (p_index - 1) * 3, 2)
                discount = round(0.05 + 0.01 * p_index, 2)
                rows.append({
                    "order_date": f"{month}-1{r_index}",
                    "region": region,
                    "product": product,
                    "revenue": revenue,
                    "cost": cost,
                    "discount_pct": discount,
                    "customer_email": f"c{m_index}{r_index}{p_index}@example.com",
                })
    return rows


ROWS = _rows()


def _csv() -> bytes:
    header = list(ROWS[0])
    lines = [",".join(header)] + [",".join(str(r[h]) for h in header) for r in ROWS]
    return ("\n".join(lines) + "\n").encode()


@pytest.fixture(autouse=True)
def _fresh_cache():
    clear_overview_cache()
    yield
    clear_overview_cache()


@pytest.fixture()
def dataset(db_session):
    return DatasetIngestionService(db_session).ingest("sales_overview.csv", _csv())


@pytest.fixture()
def api(db_session):
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(get_db, None)


def _overview(api, dataset, filters=None):
    params = {"filters": json.dumps(filters)} if filters is not None else None
    response = api.get(f"/datasets/{dataset.id}/overview", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_kpis_and_metric_totals_match_the_data(api, dataset):
    body = _overview(api, dataset)
    assert body["kpis"]["rows"] == len(ROWS)
    assert body["kpis"]["columns"] == 7
    assert body["kpis"]["sensitive_columns"] >= 1
    metrics = {m["column"]: m for m in body["metric_kpis"]}
    assert metrics["*"]["value"] == len(ROWS)
    assert metrics["revenue"]["aggregation"] == "sum"
    assert metrics["revenue"]["value"] == pytest.approx(sum(r["revenue"] for r in ROWS))
    # Percentages are averaged, never summed.
    assert metrics["discount_pct"]["aggregation"] == "avg"
    assert metrics["discount_pct"]["value"] == pytest.approx(sum(r["discount_pct"] for r in ROWS) / len(ROWS))


def test_recommendations_adapt_to_schema_and_skip_meaningless_charts(api, dataset):
    body = _overview(api, dataset)
    recs = {r["id"]: r for r in body["recommendations"]}
    assert recs["trend"]["widget"]["widget_type"] == "line"
    assert recs["trend"]["widget"]["metric"] == "revenue"  # currency measure preferred
    assert recs["trend"]["drill_column"] == "order_date"
    charted = {r["widget"].get("dimension") for r in body["recommendations"]}
    assert "region" in charted
    assert "customer_email" not in charted  # personal data / unique: never a chart axis
    for rec in body["recommendations"]:
        assert rec["rationale"]
    slicers = {s["column"]: s for s in body["slicers"]}
    assert slicers["order_date"]["kind"] == "date_range"
    assert {o["value"] for o in slicers["region"]["options"]} == set(REGIONS)


def test_trend_and_driver_insights_quote_correct_evidence(api, dataset):
    body = _overview(api, dataset)
    insights = {i["id"]: i for i in body["insights"]}
    monthly = defaultdict(float)
    for r in ROWS:
        monthly[r["order_date"][:7]] += r["revenue"]
    first, last = monthly[MONTHS[0]], monthly[MONTHS[-1]]
    trend = insights["trend"]
    assert trend["evidence"]["values"]["first"] == pytest.approx(first)
    assert trend["evidence"]["values"]["last"] == pytest.approx(last)
    expected_pct = (last - first) / first * 100
    assert trend["evidence"]["values"]["change_pct"] == pytest.approx(expected_pct, abs=0.01)
    assert f"{expected_pct:.1f}%" in trend["statement"]
    assert trend["generated_by"] == "deterministic"
    assert trend["evidence"]["sql"].upper().startswith("SELECT")

    # Products share North's growth evenly (no single product explains it), so
    # the driver must be found on region, and must be North.
    driver = insights["driver"]
    assert "region" in driver["evidence"]["source_columns"]
    assert driver["evidence"]["values"]["category"] == "North"
    north_first = sum(r["revenue"] for r in ROWS if r["region"] == "North" and r["order_date"].startswith(MONTHS[0]))
    north_last = sum(r["revenue"] for r in ROWS if r["region"] == "North" and r["order_date"].startswith(MONTHS[-1]))
    assert driver["evidence"]["values"]["category_change"] == pytest.approx(north_last - north_first)
    assert "not a proven cause" in " ".join(driver["caveats"])


def test_concentration_and_correlation_insights(api, dataset):
    insights = {i["id"]: i for i in _overview(api, dataset)["insights"]}
    share = insights["concentration"]
    dimension = share["evidence"]["source_columns"][1]  # whichever grouping the dashboard chose
    totals = defaultdict(float)
    for r in ROWS:
        totals[r[dimension]] += r["revenue"]
    top = max(totals, key=totals.get)
    assert share["evidence"]["values"]["top"] == top
    assert share["evidence"]["values"]["share_pct"] == pytest.approx(totals[top] / sum(totals.values()) * 100, abs=0.01)
    assert share["evidence"]["values"]["total"] == pytest.approx(sum(r["revenue"] for r in ROWS))

    corr = insights["correlation"]
    assert corr["evidence"]["values"]["n"] == len(ROWS)
    assert corr["evidence"]["values"]["r"] > 0.95
    assert "not causation" in " ".join(corr["caveats"])


def test_filters_change_numbers_and_are_quoted_as_context(api, dataset):
    body = _overview(api, dataset, [{"column": "region", "operator": "eq", "value": "South"}])
    metrics = {m["column"]: m for m in body["metric_kpis"]}
    assert metrics["revenue"]["value"] == pytest.approx(sum(r["revenue"] for r in ROWS if r["region"] == "South"))
    assert metrics["*"]["value"] == len([r for r in ROWS if r["region"] == "South"])
    trend = next(i for i in body["insights"] if i["id"] == "trend")
    assert trend["evidence"]["filter_context"] == ["region = South"]


def test_invalid_or_malicious_filters_are_rejected(api, dataset):
    bad_column = api.get(
        f"/datasets/{dataset.id}/overview",
        params={"filters": json.dumps([{"column": "nope", "operator": "eq", "value": "x"}])},
    )
    assert bad_column.status_code == 422
    garbage = api.get(f"/datasets/{dataset.id}/overview", params={"filters": "not json"})
    assert garbage.status_code == 422
    injected = _overview(api, dataset, [{"column": "region", "operator": "eq", "value": "x'; DROP TABLE t; --"}])
    assert {m["column"]: m for m in injected["metric_kpis"]}["*"]["value"] == 0


def test_repeat_requests_are_cached(api, dataset):
    assert _overview(api, dataset)["cached"] is False
    assert _overview(api, dataset)["cached"] is True


def test_semantic_override_changes_the_dashboard(api, dataset):
    semantics = api.get(f"/datasets/{dataset.id}/semantics").json()
    region_id = next(c["id"] for c in semantics["columns"] if c["name"] == "region")
    saved = api.put(
        f"/datasets/{dataset.id}/semantics",
        json={"columns": [{"column_id": region_id, "semantic_type": "text", "role": "attribute"}]},
    )
    assert saved.status_code == 200, saved.text
    body = _overview(api, dataset)
    assert body["cached"] is False  # the profile changed, so the cache key changed
    assert "region" not in {r["widget"].get("dimension") for r in body["recommendations"]}


def test_sparse_dataset_degrades_gracefully(api, db_session):
    tiny = DatasetIngestionService(db_session).ingest("tiny.csv", b"label,score\nA,1\nB,2\n")
    body = _overview(api, tiny)
    assert body["kpis"]["rows"] == 2
    assert not any(i["id"] == "trend" for i in body["insights"])
    assert body["notes"]  # explains what could not be shown


def test_viewer_can_view_and_other_workspace_cannot(auth_enabled, client, db_session):  # noqa: F811
    owner, workspace = _user_workspace(db_session, "ovowner")
    outsider, other = _user_workspace(db_session, "ovoutsider")
    ds = DatasetIngestionService(db_session).ingest("ws.csv", _csv())
    ds.workspace_id = workspace.id
    ds.created_by_user_id = owner.id
    db_session.commit()
    from app.models import User, WorkspaceMember

    viewer = User(auth_subject="sub-ov-viewer", email="ovviewer@example.com", display_name="V")
    db_session.add(viewer)
    db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=workspace.id, user_id=viewer.id, role="viewer"))
    db_session.commit()

    _use(client, _context(viewer, workspace, role="viewer"))
    assert client.get(f"/datasets/{ds.id}/overview").status_code == 200
    _use(client, _context(outsider, other))
    assert client.get(f"/datasets/{ds.id}/overview").status_code == 404
