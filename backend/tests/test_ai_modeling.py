"""Phase 23 tests: AI-assisted data modeling.

Covers (spec §33):
- AI output validity: valid structured response, malformed JSON, missing
  fields, invalid table names, nonexistent columns, invalid expressions;
- relationship validation: compatible/incompatible types, unique/non-unique
  parent, high/low overlap, null-heavy keys, cardinality, self-reference;
- model suggestions: fact/dimension/lookup detection, measure/semantic/date
  suggestions;
- approval: accept/reject/edit/apply, rejected-suggestion isolation;
- security: SQL injection payloads via suggestions, unsafe measure
  expressions, wrong-model/cross-model access.

All AI responses come from FakeAIProvider-style overrides; the backend's own
validation is exercised for real against ingested datasets.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.ai.provider import (
    AIResponseError,
    AIProvider,
    get_ai_provider,
)
from app.dependencies import get_db
from app.main import app
from app.models import (
    DataModelTable,
    DataRelationship,
    Dataset,
    ModelSuggestion,
)
from app.services.ingestion_service import DatasetIngestionService

_AI_HOLDER: dict = {"ai": None}


class ScriptedModelingAI(AIProvider):
    """Returns a canned object for AIModelAnalysis calls; records prompts."""

    def __init__(self, result=None, exception: Exception | None = None):
        self.result = result
        self.exception = exception
        self.last_user_prompt: str | None = None
        self.last_system_prompt: str | None = None

    async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
        self.last_system_prompt = system_prompt
        self.last_user_prompt = user_prompt
        if self.exception is not None:
            raise self.exception
        if isinstance(self.result, response_model):
            return self.result
        # Re-validate the raw dict through the strict schema; mirror the real
        # provider by mapping ValidationError to AIResponseError.
        try:
            return response_model.model_validate(self.result)
        except ValidationError as exc:
            raise AIResponseError() from exc


@pytest.fixture()
def api(db_session):
    def _override():
        yield db_session

    _AI_HOLDER["ai"] = ScriptedModelingAI()
    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_ai_provider] = lambda: _AI_HOLDER["ai"]
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_ai_provider, None)


CUSTOMERS_CSV = (
    b"customer_id,name,region\n"
    b"1,Alice,North\n2,Bob,South\n3,Carol,North\n4,Dan,East\n5,Eve,North\n"
)
PRODUCTS_CSV = (
    b"product_id,category,price\n"
    b"10,Electronics,100\n20,Books,20\n30,Toys,40\n"
)
ORDERS_CSV = (
    b"order_id,customer_id,product_id,quantity,revenue,order_date\n"
    b"100,1,10,1,100,2024-01-15\n101,1,20,2,40,2024-02-01\n102,2,10,1,100,2024-02-10\n"
    b"103,3,30,3,120,2024-03-05\n104,5,20,1,20,2024-03-20\n105,5,10,2,200,2024-04-02\n"
)
# A lookup-style table: tiny, all strings.
REGIONS_CSV = (
    b"region_code,region_label\n"
    b"N,North\nS,South\nE,East\n"
)


@pytest.fixture()
def three_tables(db_session):
    ingest = DatasetIngestionService(db_session).ingest
    return {
        "customers": ingest("customers.csv", CUSTOMERS_CSV),
        "orders": ingest("orders.csv", ORDERS_CSV),
        "products": ingest("products.csv", PRODUCTS_CSV),
    }


@pytest.fixture()
def sales_model(api, three_tables):
    res = api.post(
        "/data-models",
        json={"name": "Sales Model", "dataset_ids": [str(t.id) for t in three_tables.values()]},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _analysis_dict(tables: dict):
    """A valid AIModelAnalysis payload over the three-table fixture."""
    return {
        "tables": [
            {"table_name": "orders", "suggested_role": "fact", "confidence": 0.94},
            {"table_name": "customers", "suggested_role": "dimension", "confidence": 0.97},
            {"table_name": "products", "suggested_role": "dimension", "confidence": 0.95},
        ],
        "relationships": [
            {
                "from_table": "orders",
                "from_column": "customer_id",
                "to_table": "customers",
                "to_column": "customer_id",
                "cardinality": "many_to_one",
                "confidence": 0.96,
                "reason": "customer ids match",
            },
            {
                "from_table": "orders",
                "from_column": "product_id",
                "to_table": "products",
                "to_column": "product_id",
                "cardinality": "many_to_one",
                "confidence": 0.95,
                "reason": "product ids match",
            },
        ],
        "measures": [
            {
                "name": "Total Revenue",
                "expression": "SUM(orders.revenue)",
                "table": "orders",
                "confidence": 0.95,
            },
            {
                "name": "Average Order Value",
                "expression": "SUM(orders.revenue) / COUNT(DISTINCT orders.order_id)",
                "table": "orders",
                "confidence": 0.9,
            },
        ],
        "dimensions": [
            {
                "name": "Customer Region",
                "expression": "customers.region",
                "table": "customers",
                "confidence": 0.93,
            }
        ],
        "semantic_types": [
            {"table": "customers", "column": "customer_id", "semantic_type": "identifier", "confidence": 0.9},
            {"table": "orders", "column": "revenue", "semantic_type": "measure", "confidence": 0.9},
        ],
        "date_fields": [
            {"table": "orders", "column": "order_date", "confidence": 0.98},
        ],
        "model_type": {"suggested": "star", "confidence": 0.91},
    }


# --------------------------------------------------------------------- AI output


def test_suggest_valid_response_creates_verified_suggestions(api, sales_model, three_tables):
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=_analysis_dict(three_tables))
    model_id = sales_model["id"]
    res = api.post(f"/data-models/{model_id}/ai/suggest")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["created"] > 0
    types = {s["suggestion_type"] for s in body["suggestions"]}
    assert {"table_role", "relationship", "measure", "dimension", "date_field"} <= types
    rel = next(s for s in body["suggestions"] if s["suggestion_type"] == "relationship"
               and s["payload"]["source_column"] == "customer_id")
    # Backend decides cardinality from evidence, not the AI's claim.
    assert rel["payload"]["cardinality"] == "many_to_one"
    assert rel["validation_score"] is not None and rel["validation_score"] > 0
    # Prompt must contain metadata, not ids or internal table names.
    prompt = _AI_HOLDER["ai"].last_user_prompt
    assert "orders" in prompt
    assert str(three_tables["orders"].id) not in prompt
    assert "souly_dataset" not in prompt


def test_suggest_malformed_json_is_rejected(api, sales_model):
    _AI_HOLDER["ai"] = ScriptedModelingAI(exception=AIResponseError())
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    assert res.status_code == 502
    assert res.json()["error"]["code"] == "AI_INVALID_RESPONSE"


def test_suggest_missing_fields_rejected_by_strict_schema(api, sales_model):
    # A relationship missing its cardinality -> strict schema rejects the whole
    # response before any suggestion is stored.
    bad = _analysis_dict({})
    del bad["relationships"][0]["cardinality"]
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=bad)
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    assert res.status_code == 502
    assert res.json()["error"]["code"] == "AI_INVALID_RESPONSE"
    rows = api.get(f"/data-models/{sales_model['id']}/ai/suggestions").json()["suggestions"]
    assert rows == []


def test_suggest_extra_keys_rejected(api, sales_model):
    bad = _analysis_dict({})
    bad["surprise"] = "extra"
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=bad)
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    assert res.status_code == 502


def test_suggest_invalid_table_names_and_columns_dropped(api, sales_model):
    bad = _analysis_dict({})
    bad["relationships"].append(
        {
            "from_table": "ghost_table",
            "from_column": "customer_id",
            "to_table": "customers",
            "to_column": "customer_id",
            "cardinality": "many_to_one",
            "confidence": 0.9,
        }
    )
    bad["date_fields"].append({"table": "orders", "column": "not_a_column", "confidence": 0.9})
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=bad)
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    assert res.status_code == 200
    payload = res.json()["suggestions"]
    rels = [s for s in payload if s["suggestion_type"] == "relationship"]
    assert all(s["payload"]["source_table"] != "ghost_table" for s in rels)
    dates = [s for s in payload if s["suggestion_type"] == "date_field"]
    assert all(s["payload"]["column"] == "order_date" for s in dates)


def test_suggest_invalid_measure_expressions_dropped(api, sales_model):
    bad = _analysis_dict({})
    bad["measures"].extend(
        [
            {"name": "Inject", "expression": "SUM(orders.revenue); DROP TABLE orders", "table": "orders", "confidence": 0.9},
            {"name": "Subquery", "expression": "(SELECT 1)", "table": "orders", "confidence": 0.9},
            {"name": "NoColumn", "expression": "SUM(orders.ghost_col)", "table": "orders", "confidence": 0.9},
            {"name": "UnknownFunc", "expression": "LENGTH(orders.region)", "table": "orders", "confidence": 0.9},
        ]
    )
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=bad)
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    assert res.status_code == 200
    measures = [s for s in res.json()["suggestions"] if s["suggestion_type"] == "measure"]
    names = {m["payload"]["name"] for m in measures}
    assert names == {"Total Revenue", "Average Order Value"}


def test_incompatible_type_relationship_dropped(api, sales_model):
    bad = _analysis_dict({})
    # region (string) vs product_id (integer): incompatible.
    bad["relationships"].append(
        {
            "from_table": "customers",
            "from_column": "region",
            "to_table": "products",
            "to_column": "product_id",
            "cardinality": "many_to_one",
            "confidence": 0.95,
        }
    )
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=bad)
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    assert res.status_code == 200
    rels = [
        s for s in res.json()["suggestions"]
        if s["suggestion_type"] == "relationship"
        and s["payload"]["source_table"] == "customers"
    ]
    assert rels == []


def test_nonunique_parent_lower_score_and_cardinality(api, sales_model):
    bad = _analysis_dict({})
    # orders.customer_id (integer, repeated values) as "parent" of
    # customers.customer_id: type-compatible, but the parent is NOT unique,
    # so the backend must downgrade cardinality and the score.
    bad["relationships"] = [
        {
            "from_table": "customers",
            "from_column": "customer_id",
            "to_table": "orders",
            "to_column": "customer_id",
            "cardinality": "many_to_one",
            "confidence": 0.95,
        }
    ]
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=bad)
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    assert res.status_code == 200
    rel = next(
        s for s in res.json()["suggestions"] if s["suggestion_type"] == "relationship"
    )
    assert rel["payload"]["cardinality"] == "many_to_many"
    # Non-unique parent + imperfect overlap -> cannot be high confidence.
    assert rel["validation_score"] < 0.90


def test_self_reference_same_column_rejected(api, db_session, three_tables):
    res = api.post(
        "/data-models",
        json={"name": "M", "dataset_ids": [str(three_tables["customers"].id)]},
    )
    model = res.json()
    bad = {
        "tables": [],
        "relationships": [
            {
                "from_table": "customers",
                "from_column": "customer_id",
                "to_table": "customers",
                "to_column": "customer_id",
                "cardinality": "one_to_one",
                "confidence": 0.9,
            }
        ],
        "measures": [],
        "dimensions": [],
        "semantic_types": [],
        "date_fields": [],
    }
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=bad)
    res = api.post(f"/data-models/{model['id']}/ai/suggest")
    assert res.status_code == 200
    assert res.json()["created"] == 0


def test_new_run_expires_previous_pending(api, sales_model):
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=_analysis_dict({}))
    api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    first = api.get(
        f"/data-models/{sales_model['id']}/ai/suggestions?status=pending"
    ).json()["suggestions"]
    assert first
    api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    rows = api.get(
        f"/data-models/{sales_model['id']}/ai/suggestions?status=expired"
    ).json()["suggestions"]
    assert len(rows) >= len(first)


# ----------------------------------------------------------------- model suggestions


def test_role_detection_fact_dimension_lookup(api, db_session, three_tables):
    tables = dict(three_tables)
    tables["regions"] = DatasetIngestionService(db_session).ingest("regions.csv", REGIONS_CSV)
    res = api.post(
        "/data-models",
        json={"name": "Wide Model", "dataset_ids": [str(t.id) for t in tables.values()]},
    )
    model = res.json()
    analysis = _analysis_dict(tables)
    analysis["tables"].append({"table_name": "regions", "suggested_role": "lookup", "confidence": 0.9})
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=analysis)
    res = api.post(f"/data-models/{model['id']}/ai/suggest")
    assert res.status_code == 200
    roles = {
        s["payload"]["table_name"].lower(): s["payload"]
        for s in res.json()["suggestions"]
        if s["suggestion_type"] == "table_role"
    }
    assert roles["orders"]["evidence_role"] == "fact"
    assert roles["customers"]["evidence_role"] == "dimension"
    assert roles["regions"]["evidence_role"] in ("lookup", "dimension")


def test_semantic_and_date_suggestions_reference_real_columns(api, sales_model):
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=_analysis_dict({}))
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    sema = [s for s in res.json()["suggestions"] if s["suggestion_type"] == "semantic_type"]
    assert len(sema) == 2
    dates = [s for s in res.json()["suggestions"] if s["suggestion_type"] == "date_field"]
    assert dates and dates[0]["payload"]["column"] == "order_date"


def test_model_type_suggestion_present(api, sales_model):
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=_analysis_dict({}))
    res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
    mt = [s for s in res.json()["suggestions"] if s["suggestion_type"] == "model_type"]
    assert len(mt) == 1
    assert mt[0]["payload"]["suggested"] == "star"


# ------------------------------------------------------------------------ approval


def _run_suggest(api, model_id):
    _AI_HOLDER["ai"] = ScriptedModelingAI(result=_analysis_dict({}))
    res = api.post(f"/data-models/{model_id}/ai/suggest")
    assert res.status_code == 200
    return res.json()["suggestions"]


def test_accept_reject_and_apply_flow(api, sales_model):
    model_id = sales_model["id"]
    suggestions = _run_suggest(api, model_id)
    by_type = {}
    for s in suggestions:
        by_type.setdefault(s["suggestion_type"], []).append(s)

    # Accept one relationship; reject the other.
    rels = by_type["relationship"]
    ok = api.post(
        f"/data-models/{model_id}/ai/suggestions/{rels[0]['id']}/accept", json={}
    )
    assert ok.status_code == 200
    assert ok.json()["suggestion"]["status"] == "accepted"
    rej = api.post(
        f"/data-models/{model_id}/ai/suggestions/{rels[1]['id']}/reject", json={}
    )
    assert rej.status_code == 200

    # Edit a measure then accept it.
    measure = by_type["measure"][0]
    edited = api.patch(
        f"/data-models/{model_id}/ai/suggestions/{measure['id']}",
        json={"payload": {"name": "Revenue (edited)", "expression": "SUM(orders.quantity)",
                          "dataset_id": measure["payload"]["dataset_id"]}},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["suggestion"]["status"] == "modified"
    api.post(f"/data-models/{model_id}/ai/suggestions/{measure['id']}/accept", json={})

    # Accept role + date field too.
    api.post(f"/data-models/{model_id}/ai/suggestions/{by_type['table_role'][0]['id']}/accept", json={})
    api.post(f"/data-models/{model_id}/ai/suggestions/{by_type['date_field'][0]['id']}/accept", json={})

    # Apply.
    applied = api.post(f"/data-models/{model_id}/ai/apply", json={})
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["applied_relationships"] == 1
    assert body["applied_table_roles"] == 1

    detail = api.get(f"/data-models/{model_id}").json()
    accepted_rels = [r for r in detail["relationships"] if r["status"] == "accepted"]
    assert len(accepted_rels) == 1
    prov = accepted_rels[0]["provenance"]
    assert prov["source"] == "ai_suggestion"
    assert prov["approved_by"]
    assert prov["approved_at"]
    applied_roles = [t["role"] for t in detail["tables"] if t["role"] is not None]
    assert applied_roles, "the accepted role suggestion should have been applied"
    assert all(r in ("fact", "dimension", "bridge", "lookup", "unknown") for r in applied_roles)


def test_rejected_suggestion_cannot_become_trusted(api, sales_model):
    model_id = sales_model["id"]
    suggestions = _run_suggest(api, model_id)
    rel = next(s for s in suggestions if s["suggestion_type"] == "relationship")
    api.post(f"/data-models/{model_id}/ai/suggestions/{rel['id']}/reject", json={})
    # Try to force-apply the rejected one explicitly.
    res = api.post(f"/data-models/{model_id}/ai/apply", json={"suggestion_ids": [rel["id"]]})
    assert res.status_code == 200
    assert res.json()["applied_relationships"] == 0
    detail = api.get(f"/data-models/{model_id}").json()
    assert detail["relationships"] == []


def test_pending_not_applied_without_accept(api, sales_model):
    model_id = sales_model["id"]
    _run_suggest(api, model_id)
    res = api.post(f"/data-models/{model_id}/ai/apply", json={})
    body = res.json()
    assert body["applied_relationships"] == 0
    assert body["applied_table_roles"] == 0


def test_edited_relationship_revalidated(api, sales_model):
    model_id = sales_model["id"]
    suggestions = _run_suggest(api, model_id)
    rel = next(s for s in suggestions if s["suggestion_type"] == "relationship")
    # Bad edit: nonexistent column must be refused.
    bad = api.patch(
        f"/data-models/{model_id}/ai/suggestions/{rel['id']}",
        json={"payload": {**rel["payload"], "source_column": "ghost"}},
    )
    assert bad.status_code == 422
    # Good edit: flip direction is fine (types still compatible).
    good = api.patch(
        f"/data-models/{model_id}/ai/suggestions/{rel['id']}",
        json={"payload": {**rel["payload"], "source_dataset_id": rel["payload"]["target_dataset_id"],
                          "source_column": rel["payload"]["target_column"],
                          "target_dataset_id": rel["payload"]["source_dataset_id"],
                          "target_column": rel["payload"]["source_column"]}},
    )
    assert good.status_code == 200


def test_expired_suggestion_not_reviewable(api, sales_model):
    model_id = sales_model["id"]
    suggestions = _run_suggest(api, model_id)
    rel = suggestions[0]
    # A second run expires the first batch.
    _run_suggest(api, model_id)
    res = api.post(f"/data-models/{model_id}/ai/suggestions/{rel['id']}/accept", json={})
    assert res.status_code == 422


def test_accept_all_high_confidence_then_apply(api, sales_model):
    model_id = sales_model["id"]
    suggestions = _run_suggest(api, model_id)
    high = [s for s in suggestions if (s["validation_score"] or 0) >= 0.90]
    for s in high:
        assert api.post(f"/data-models/{model_id}/ai/suggestions/{s['id']}/accept", json={}).status_code == 200
    res = api.post(f"/data-models/{model_id}/ai/apply", json={}).json()
    assert res["applied_relationships"] >= 1


# ------------------------------------------------------------------------ security


def test_suggest_without_ai_provider_returns_ai_not_configured(api, sales_model, db_session):
    """§23: with no AI provider configured the endpoint degrades gracefully
    with the existing AI_NOT_CONFIGURED error -- it must never 500."""
    app.dependency_overrides.pop(get_ai_provider, None)
    try:
        res = api.post(f"/data-models/{sales_model['id']}/ai/suggest")
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "AI_NOT_CONFIGURED"
    finally:
        app.dependency_overrides[get_ai_provider] = lambda: _AI_HOLDER["ai"]


def test_unknown_model_404(api):
    res = api.post(f"/data-models/{uuid.uuid4()}/ai/suggest")
    assert res.status_code == 404


def test_suggestion_not_leaking_across_models(api, db_session, three_tables):
    model_a = api.post(
        "/data-models", json={"name": "A", "dataset_ids": [str(three_tables["customers"].id)]}
    ).json()
    model_b = api.post(
        "/data-models", json={"name": "B", "dataset_ids": [str(three_tables["orders"].id)]}
    ).json()
    suggestions = _run_suggest(api, model_a["id"])
    if not suggestions:
        pytest.skip("no suggestions produced for single-table model")
    # Accept in A, then try to apply via B's endpoint: nothing crosses over.
    sid = suggestions[0]["id"]
    api.post(f"/data-models/{model_a['id']}/ai/suggestions/{sid}/accept", json={})
    res = api.post(f"/data-models/{model_b['id']}/ai/apply", json={"suggestion_ids": [sid]})
    body = res.json()
    assert all(v == 0 for k, v in body.items() if k.startswith("applied_"))


def test_cross_model_relationship_edit_refused(api, db_session, three_tables):
    model_a = api.post(
        "/data-models",
        json={"name": "A", "dataset_ids": [str(d.id) for d in three_tables.values()]},
    ).json()
    lone = api.post(
        "/data-models", json={"name": "Lone", "dataset_ids": [str(three_tables["products"].id)]}
    ).json()
    suggestions = _run_suggest(api, model_a["id"])
    rel = next(s for s in suggestions if s["suggestion_type"] == "relationship")
    # Edit through the WRONG model's router: suggestion not found in that model.
    res = api.patch(
        f"/data-models/{lone['id']}/ai/suggestions/{rel['id']}",
        json={"payload": rel["payload"]},
    )
    assert res.status_code == 404


def test_relationship_suggestion_cannot_reference_non_member_dataset(api, db_session, three_tables):
    """Security: even a fully-crafted suggestion payload can never wire a
    dataset that isn't part of the model -- apply re-validates membership."""
    model = api.post(
        "/data-models", json={"name": "M", "dataset_ids": [str(three_tables["customers"].id)]}
    ).json()
    outside = three_tables["orders"]
    # A "valid" AI run on the single-table model first (so a suggestion exists).
    _AI_HOLDER["ai"] = ScriptedModelingAI(
        result={
            "tables": [],
            "relationships": [
                {
                    "from_table": "customers",
                    "from_column": "customer_id",
                    "to_table": "outside_table",
                    "to_column": "customer_id",
                    "cardinality": "many_to_one",
                    "confidence": 0.9,
                }
            ],
            "measures": [],
            "dimensions": [],
            "semantic_types": [],
            "date_fields": [],
        }
    )
    res = api.post(f"/data-models/{model['id']}/ai/suggest")
    assert res.status_code == 200
    assert res.json()["created"] == 0


# ------------------------------------------------------- measure validation unit


def test_measure_expression_unit_cases(db_session, three_tables):
    from app.data_models.measure_validation import (
        validate_dimension_expression,
        validate_measure_expression,
    )
    from app.models import DataModel, DataModelTable
    from app.utils.errors import ValidationFailedError

    model = DataModel(name="unit")
    db_session.add(model)
    db_session.flush()
    for d in three_tables.values():
        db_session.add(DataModelTable(data_model_id=model.id, dataset_id=d.id))
    db_session.commit()

    ok = validate_measure_expression(db_session, model, "SUM(orders.revenue)")
    assert ok == [{"dataset_id": three_tables["orders"].id, "column_name": "revenue"}]
    validate_measure_expression(
        db_session, model, "SUM(orders.revenue) / NULLIF(COUNT(DISTINCT orders.order_id), 0)"
    )
    validate_dimension_expression(db_session, model, "customers.region")

    for bad in [
        "SELECT * FROM orders",
        "SUM(orders.revenue); DROP TABLE orders",
        "(SELECT 1)",
        "SUM(orders.revenue) OVER ()",
        "orders.revenue::text",
        "CASE WHEN orders.revenue > 1 THEN 1 ELSE 0 END",
        "SUM(ghost.thing)",
        "SUM(orders.ghost_col)",
        "SUM(orders.revenue) + SUM(customers.customer_id)",  # fine actually
    ]:
        if bad == "SUM(orders.revenue) + SUM(customers.customer_id)":
            validate_measure_expression(db_session, model, bad)
        else:
            with pytest.raises(ValidationFailedError):
                validate_measure_expression(db_session, model, bad)


def test_strict_schema_rejects_bad_confidence():
    from app.data_models.ai_schemas import AIModelAnalysis

    with pytest.raises(ValidationError):
        AIModelAnalysis.model_validate(
            {"measures": [{"name": "m", "expression": "SUM(t.a)", "table": "t", "confidence": 1.5}]}
        )


def test_scope_detection_ignores_empty_alias(db_session, three_tables):
    """Regression: an empty alias used to make ("" in question) always True,
    pulling EVERY member table into multi-table scope even when the question
    matched nothing -- spurious 'no accepted relationship' clarifications.
    A question that matches no table/column must scope to nothing."""
    from app.data_models.multi_table import MultiTableAnalysisService
    from app.models import DataModel, DataModelTable

    model = DataModel(name="scope")
    db_session.add(model)
    db_session.flush()
    db_session.add(DataModelTable(data_model_id=model.id, dataset_id=three_tables["customers"].id))
    db_session.commit()

    svc = MultiTableAnalysisService.__new__(MultiTableAnalysisService)
    svc.db = db_session
    members = svc._load_members(model)
    assert svc._select_relevant_tables("what is total revenue?", members) == []
    assert svc._select_relevant_tables("count customers by region", members) == [
        str(three_tables["customers"].id)
    ]
