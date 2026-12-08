"""Multi-table grouping identity (synthetic data, scripted AI).

When two tables both have a `region` column, "revenue by customer region"
means Customers.region. SQL that groups by Orders.region must be refused, a
bare "region" is ambiguous and must be asked about, and SQL table aliases,
qualified references and GROUP BY ordinals must still be understood.
"""

import pytest

from app.analysis.conformance import check_plan_conformance
from app.analysis.schemas import AnalysisPlan, PlanConstraint
from app.analysis.types import AnalysisType
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService
from tests.test_analysis import FakeAIProvider
from tests.test_data_models import _AI_HOLDER, _accept, api  # noqa: F401  (fixtures/helpers)

pytestmark = pytest.mark.usefixtures("db_engine")

CUSTOMERS = b"customer_id,name,region\n1,Alice,North\n2,Bob,South\n3,Carol,North\n"
# Orders carry their OWN region (shipping region) that differs from the customer's.
ORDERS = (
    b"order_id,customer_id,revenue,region\n"
    b"100,1,100,West\n101,1,40,West\n102,2,100,West\n103,3,120,East\n"
)


@pytest.fixture()
def tables(db_session):
    ingest = DatasetIngestionService(db_session).ingest
    return {"customers": ingest("customers.csv", CUSTOMERS), "orders": ingest("orders.csv", ORDERS)}


@pytest.fixture()
def model(api, tables):
    res = api.post("/data-models", json={"name": "M", "dataset_ids": [str(t.id) for t in tables.values()]})
    assert res.status_code == 201, res.text
    model = res.json()
    _accept(api, model["id"], {
        "source_dataset_id": str(tables["orders"].id), "source_column": "customer_id",
        "target_dataset_id": str(tables["customers"].id), "target_column": "customer_id",
        "relationship_type": "many_to_one",
    })
    return model


def _ask(api, model, tables, question, select_group):
    o, c = tables["orders"].table_name, tables["customers"].table_name
    sql = (
        f'SELECT {select_group[0]}, SUM(o.revenue) AS revenue FROM "{o}" o '
        f'JOIN "{c}" c ON o.customer_id = c.customer_id GROUP BY {select_group[1]}'
    )
    _AI_HOLDER["ai"] = FakeAIProvider(
        response=SQLGenerationResult(supported=True, analysis_type="aggregation", confidence=0.9, sql=sql)
    )
    res = api.post(f"/data-models/{model['id']}/analysis", json={"question": question})
    assert res.status_code == 201, res.text
    return res.json()


def test_correct_customers_region_grouping_completes(api, model, tables):
    body = _ask(api, model, tables, "What was revenue by customer region?", ("c.region", "c.region"))
    assert body["status"] == "completed"
    assert {r["region"] for r in body["result"]["rows"]} == {"North", "South"}


def test_orders_region_does_not_satisfy_customers_region(api, model, tables):
    body = _ask(api, model, tables, "What was revenue by customer region?", ("o.region", "o.region"))
    assert body["status"] == "needs_clarification"
    assert "different table" in (body.get("clarification_question") or "")
    assert not (body.get("result") or {}).get("rows")


def test_orders_region_requested_accepts_orders_and_rejects_customers(api, model, tables):
    ok = _ask(api, model, tables, "What was revenue by order region?", ("o.region", "o.region"))
    assert ok["status"] == "completed"
    assert {r["region"] for r in ok["result"]["rows"]} == {"West", "East"}
    bad = _ask(api, model, tables, "What was revenue by order region?", ("c.region", "c.region"))
    assert bad["status"] == "needs_clarification"


def test_bare_region_with_same_named_columns_is_ambiguous(api, model, tables):
    body = _ask(api, model, tables, "What was revenue by region?", ("c.region", "c.region"))
    assert body["status"] == "needs_clarification"
    question = body.get("clarification_question") or ""
    assert "more than one table" in question
    assert "Customers.region" in question and "Orders.region" in question


@pytest.mark.parametrize(
    "select_group",
    [("c.region", "1"), ("c.region AS customer_region", "customer_region"), ("c.region", "c.region")],
)
def test_aliases_qualified_refs_and_ordinals_still_satisfy_customers_region(api, model, tables, select_group):
    body = _ask(api, model, tables, "What was revenue by customer region?", select_group)
    assert body["status"] == "completed", select_group


# ----------------------------------------------------- conformance, unit level


def _plan(column, table):
    return AnalysisPlan(
        analysis_type=AnalysisType.AGGREGATION,
        confidence=0.9,
        question="revenue by customer region",
        constraints=[PlanConstraint(kind="grouping", description="g", column=column, table=table)],
    )


JOIN = (
    "SELECT {sel}, SUM(o.revenue) FROM t_orders o JOIN t_customers c ON o.customer_id = c.customer_id GROUP BY {grp}"
)


def test_conformance_resolves_table_aliases():
    plan = _plan("Customers.region", "t_customers")
    assert check_plan_conformance(plan, JOIN.format(sel="c.region", grp="c.region")) == []
    wrong = check_plan_conformance(plan, JOIN.format(sel="o.region", grp="o.region"))
    assert wrong and "different table" in wrong[0]


def test_conformance_full_table_name_qualifier_and_ordinal():
    plan = _plan("Customers.region", "t_customers")
    sql = "SELECT t_customers.region, SUM(o.revenue) FROM t_orders o JOIN t_customers ON o.customer_id = t_customers.customer_id GROUP BY 1"
    assert check_plan_conformance(plan, sql) == []


def test_conformance_grouping_by_both_tables_regions_satisfies_either():
    plan = _plan("Customers.region", "t_customers")
    assert check_plan_conformance(plan, JOIN.format(sel="c.region, o.region", grp="c.region, o.region")) == []


def test_conformance_single_table_unqualified_unchanged():
    plan = _plan("region", None)
    assert check_plan_conformance(plan, "SELECT region, AVG(r) FROM t GROUP BY region") == []
    assert check_plan_conformance(plan, "SELECT product, AVG(r) FROM t GROUP BY product")


def test_single_table_scope_in_a_model_gets_the_physical_table_name(api, model, tables):
    """A model question needing only ONE table used to hand the SQL generator a
    dataset UUID as the "verified table" (it wrote FROM "<uuid>", which the
    validator blocked). It must receive the real table name and complete."""
    o = tables["orders"].table_name
    # Both tables are in the join scope, so an unqualified `region` would be
    # ambiguous and is (correctly) rejected: the column is qualified.
    sql = f'SELECT o.region, SUM(o.revenue) AS revenue FROM "{o}" o GROUP BY o.region'
    fake = FakeAIProvider(
        response=SQLGenerationResult(supported=True, analysis_type="aggregation", confidence=0.9, sql=sql)
    )
    _AI_HOLDER["ai"] = fake
    res = api.post(f"/data-models/{model['id']}/analysis", json={"question": "What was revenue by order region?"})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "completed", body.get("clarification_question")
    assert {r["region"] for r in body["result"]["rows"]} == {"West", "East"}
    prompt = fake.last_sql_user_prompt or ""
    assert f"Verified table (the ONLY table you may reference in SQL):\n{o}" in prompt
    assert str(tables["orders"].id) not in prompt.split("UNTRUSTED DATASET METADATA")[0]
    # More than one table is in scope: the model is told to qualify columns (live
    # Groq otherwise wrote an unqualified, ambiguous `region`, which is rejected).
    assert "Column qualification" in prompt
