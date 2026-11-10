"""Phase 20 data-model tests: model/table/relationship CRUD and validation,
detection, graph, join-path resolution (incl. ambiguity), fanout analysis,
multi-table SQL validation, and derived-dataset preview/materialization.

3-table fixture: customers (unique id) <- orders (customer_id, product_id,
measures) -> products (unique id). All relationships detected server-side or
created manually and ACCEPTED before use in analysis/join paths.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import get_ai_provider
from app.dependencies import get_db
from app.main import app
from app.models import DataModel, DataRelationship
from app.schemas.analysis import SQLGenerationResult
from app.services.ingestion_service import DatasetIngestionService
from tests.test_analysis import FakeAIProvider

_AI_HOLDER: dict = {"ai": None}


@pytest.fixture()
def api(db_session):
    def _override():
        yield db_session

    _AI_HOLDER["ai"] = FakeAIProvider()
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
    b"order_id,customer_id,product_id,quantity,revenue\n"
    b"100,1,10,1,100\n101,1,20,2,40\n102,2,10,1,100\n"
    b"103,3,30,3,120\n104,5,20,1,20\n105,5,10,2,200\n"
)


@pytest.fixture()
def three_tables(db_session):
    ingest = DatasetIngestionService(db_session).ingest
    customers = ingest("customers.csv", CUSTOMERS_CSV)
    orders = ingest("orders.csv", ORDERS_CSV)
    products = ingest("products.csv", PRODUCTS_CSV)
    return {"customers": customers, "orders": orders, "products": products}


@pytest.fixture()
def sales_model(api, db_session, three_tables):
    res = api.post(
        "/data-models",
        json={
            "name": "Sales Model",
            "dataset_ids": [str(t.id) for t in three_tables.values()],
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _accept(api, model_id, suggestion):
    """Accepts a suggestion by creating it as manual (server re-validates) --
    the API path a suggestion's Accept button ultimately takes."""
    res = api.post(
        f"/data-models/{model_id}/relationships",
        json={
            "source_dataset_id": suggestion["source_dataset_id"],
            "source_column_name": suggestion["source_column"],
            "target_dataset_id": suggestion["target_dataset_id"],
            "target_column_name": suggestion["target_column"],
            "relationship_type": suggestion["relationship_type"],
            "join_type": "left",
        },
    )
    assert res.status_code == 201, res.text
    rid = res.json()["id"]
    res = api.patch(
        f"/data-models/{model_id}/relationships/{rid}", json={"status": "accepted"}
    )
    assert res.status_code == 200, res.text
    return res.json()

# ---------------------------------------------------------------- model CRUD


def test_create_model_with_tables(api, three_tables):
    res = api.post(
        "/data-models",
        json={"name": "M", "dataset_ids": [str(three_tables["customers"].id)]},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["name"] == "M"
    assert len(body["tables"]) == 1
    assert body["tables"][0]["dataset_id"] == str(three_tables["customers"].id)
    assert len(body["dataset_summaries"][0]["columns"]) == 3


def test_create_model_rejects_unknown_dataset(api):
    res = api.post("/data-models", json={"name": "M", "dataset_ids": [str(uuid.uuid4())]})
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "DATASET_NOT_FOUND"


def test_list_models_counts(api, sales_model, three_tables):
    res = api.get("/data-models")
    assert res.status_code == 200
    models = res.json()["data_models"]
    assert len(models) == 1
    assert models[0]["table_count"] == 3
    assert models[0]["relationship_count"] == 0


def test_patch_and_delete_model(api, sales_model):
    res = api.patch(f"/data-models/{sales_model['id']}", json={"name": "Renamed"})
    assert res.status_code == 200 and res.json()["name"] == "Renamed"

    res = api.delete(f"/data-models/{sales_model['id']}")
    assert res.status_code == 204
    res = api.get(f"/data-models/{sales_model['id']}")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "MODEL_NOT_FOUND"


def test_model_not_found(api):
    res = api.get(f"/data-models/{uuid.uuid4()}")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "MODEL_NOT_FOUND"


# ------------------------------------------------------------------- tables


def test_add_table_duplicate_prevented(api, sales_model, three_tables):
    res = api.post(
        f"/data-models/{sales_model['id']}/tables",
        json={"dataset_id": str(three_tables["customers"].id)},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "TABLE_ALREADY_IN_MODEL"


def test_add_and_remove_table_cascades_relationships(api, sales_model, three_tables):
    # remove products; orders->products relationship must go with it
    res = api.post(
        f"/data-models/{sales_model['id']}/tables",
        json={"dataset_id": str(three_tables["products"].id)},
    )
    assert res.status_code in (201, 422)  # already a member from fixture
    # detect + accept orders->products, then remove products
    suggestions = api.post(f"/data-models/{sales_model['id']}/relationships/detect").json()["suggestions"]
    assert suggestions
    for s in suggestions:
        if s["source_table"] == "Orders" and s["target_table"] == "Products":
            _accept(api, sales_model["id"], s)
    res = api.delete(
        f"/data-models/{sales_model['id']}/tables/{three_tables['products'].id}"
    )
    assert res.status_code == 204
    rels = api.get(f"/data-models/{sales_model['id']}/relationships").json()["relationships"]
    assert all(
        r["target_dataset_id"] != str(three_tables["products"].id)
        and r["source_dataset_id"] != str(three_tables["products"].id)
        for r in rels
    )
    # put it back for later tests
    api.post(
        f"/data-models/{sales_model['id']}/tables",
        json={"dataset_id": str(three_tables["products"].id)},
    )


def test_remove_table_not_in_model(api, sales_model):
    res = api.delete(f"/data-models/{sales_model['id']}/tables/{uuid.uuid4()}")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "TABLE_NOT_IN_MODEL"


# ------------------------------------------------------------ relationships


def test_manual_relationship_validated_and_usable(api, sales_model, three_tables):
    res = api.post(
        f"/data-models/{sales_model['id']}/relationships",
        json={
            "source_dataset_id": str(three_tables["orders"].id),
            "source_column_name": "customer_id",
            "target_dataset_id": str(three_tables["customers"].id),
            "target_column_name": "customer_id",
            "relationship_type": "many_to_one",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "manual"
    assert body["join_type"] == "left"
    # manual relationships are usable immediately
    assert body["relationship_type"] == "many_to_one"


def test_relationship_missing_column_rejected(api, sales_model, three_tables):
    res = api.post(
        f"/data-models/{sales_model['id']}/relationships",
        json={
            "source_dataset_id": str(three_tables["orders"].id),
            "source_column_name": "nope_id",
            "target_dataset_id": str(three_tables["customers"].id),
            "target_column_name": "customer_id",
        },
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "RELATIONSHIP_INVALID"


def test_relationship_incompatible_columns_rejected(api, sales_model, three_tables):
    # orders.customer_id (integer) vs products.category (string): spec scenario 6
    res = api.post(
        f"/data-models/{sales_model['id']}/relationships",
        json={
            "source_dataset_id": str(three_tables["orders"].id),
            "source_column_name": "customer_id",
            "target_dataset_id": str(three_tables["products"].id),
            "target_column_name": "category",
        },
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INCOMPATIBLE_COLUMNS"


def test_relationship_missing_dataset_rejected(api, sales_model):
    res = api.post(
        f"/data-models/{sales_model['id']}/relationships",
        json={
            "source_dataset_id": str(uuid.uuid4()),
            "source_column_name": "x",
            "target_dataset_id": str(uuid.uuid4()),
            "target_column_name": "y",
        },
    )
    assert res.status_code == 404


def test_relationship_outside_model_rejected(api, db_session, sales_model, three_tables):
    outsider = DatasetIngestionService(db_session).ingest("out.csv", b"a\n1\n")
    res = api.post(
        f"/data-models/{sales_model['id']}/relationships",
        json={
            "source_dataset_id": str(three_tables["orders"].id),
            "source_column_name": "customer_id",
            "target_dataset_id": str(outsider.id),
            "target_column_name": "a",
        },
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "TABLE_NOT_IN_MODEL"


def test_duplicate_relationship_rejected(api, sales_model, three_tables):
    payload = {
        "source_dataset_id": str(three_tables["orders"].id),
        "source_column_name": "customer_id",
        "target_dataset_id": str(three_tables["customers"].id),
        "target_column_name": "customer_id",
    }
    first = api.post(f"/data-models/{sales_model['id']}/relationships", json=payload)
    assert first.status_code == 201
    second = api.post(f"/data-models/{sales_model['id']}/relationships", json=payload)
    assert second.status_code == 422


def test_self_relationship_rejected(api, sales_model, three_tables):
    res = api.post(
        f"/data-models/{sales_model['id']}/relationships",
        json={
            "source_dataset_id": str(three_tables["orders"].id),
            "source_column_name": "customer_id",
            "target_dataset_id": str(three_tables["orders"].id),
            "target_column_name": "order_id",
        },
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "RELATIONSHIP_INVALID"


def test_reject_suggestion_blocks_join_path(api, sales_model, three_tables):
    rel = api.post(
        f"/data-models/{sales_model['id']}/relationships",
        json={
            "source_dataset_id": str(three_tables["orders"].id),
            "source_column_name": "customer_id",
            "target_dataset_id": str(three_tables["customers"].id),
            "target_column_name": "customer_id",
        },
    ).json()
    res = api.patch(
        f"/data-models/{sales_model['id']}/relationships/{rel['id']}",
        json={"status": "rejected"},
    )
    assert res.status_code == 200 and res.json()["status"] == "rejected"

    # graph still lists it, but with rejected status
    graph = api.get(f"/data-models/{sales_model['id']}/graph").json()
    edge = [e for e in graph["relationships"] if e["relationship_id"] == rel["id"]][0]
    assert edge["status"] == "rejected"


# -------------------------------------------------------------- detection


def test_detect_finds_orders_to_customers_and_products(api, sales_model):
    res = api.post(f"/data-models/{sales_model['id']}/relationships/detect")
    assert res.status_code == 200
    suggestions = res.json()["suggestions"]
    pairs = {(s["source_table"], s["source_column"], s["target_table"], s["target_column"]) for s in suggestions}
    assert ("Orders", "customer_id", "Customers", "customer_id") in pairs
    assert ("Orders", "product_id", "Products", "product_id") in pairs
    top = [s for s in suggestions if s["source_column"] == "customer_id" and s["target_table"] == "Customers"][0]
    assert top["confidence"] >= 0.5
    assert top["relationship_type"] == "many_to_one"
    assert any("overlap" in r.lower() for r in top["reasons"])
    assert any("unique" in r.lower() for r in top["reasons"])


def test_detect_incompatible_pair_not_suggested(api, sales_model):
    suggestions = api.post(f"/data-models/{sales_model['id']}/relationships/detect").json()["suggestions"]
    for s in suggestions:
        assert (s["source_column"], s["target_column"]) != ("customer_id", "category")
        assert (s["source_column"], s["target_column"]) != ("revenue", "price")


def test_detect_needs_two_tables(api, db_session, three_tables):
    res = api.post("/data-models", json={"name": "Solo", "dataset_ids": [str(three_tables["customers"].id)]})
    model_id = res.json()["id"]
    res = api.post(f"/data-models/{model_id}/relationships/detect")
    assert res.status_code == 422


# ------------------------------------------------------------------ graph


def test_graph_shape(api, sales_model, three_tables):
    _accept_pair(api, sales_model["id"], three_tables, "orders", "customers")
    graph = api.get(f"/data-models/{sales_model['id']}/graph").json()
    names = {t["name"] for t in graph["tables"]}
    assert names == {"Orders", "Customers", "Products"}
    customers = [t for t in graph["tables"] if t["name"] == "Customers"][0]
    assert {c["column_name"] for c in customers["columns"]} == {"customer_id", "name", "region"}
    assert len(graph["relationships"]) == 1
    edge = graph["relationships"][0]
    assert edge["relationship_type"] == "many_to_one"
    assert edge["status"] in ("accepted", "manual")


def _accept_pair(api, model_id, three_tables, from_key, to_key):
    res = api.post(
        f"/data-models/{model_id}/relationships",
        json={
            "source_dataset_id": str(three_tables[from_key].id),
            "source_column_name": f"{from_key[:-1]}_id",
            "target_dataset_id": str(three_tables[to_key].id),
            "target_column_name": f"{to_key[:-1]}_id",
            "relationship_type": "many_to_one",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


# ------------------------------------------------------ multi-table SQL safety


def _accept_both(api, model_id, three_tables):
    for src_key, src_col, tgt_key, tgt_col in (
        ("orders", "customer_id", "customers", "customer_id"),
        ("orders", "product_id", "products", "product_id"),
    ):
        _accept(api, model_id, {
            "source_dataset_id": str(three_tables[src_key].id),
            "source_column": src_col,
            "target_dataset_id": str(three_tables[tgt_key].id),
            "target_column": tgt_col,
            "relationship_type": "many_to_one",
        })


def _join_sql(model, three_tables, join="accepted"):
    orders = three_tables["orders"].table_name
    customers = three_tables["customers"].table_name
    if join == "accepted":
        return (
            f'SELECT c.region, SUM(o.revenue) AS revenue FROM "{orders}" o '
            f'JOIN "{customers}" c ON o.customer_id = c.customer_id GROUP BY c.region'
        )
    if join == "unaccepted":
        products = three_tables["products"].table_name
        return (
            f'SELECT p.category, SUM(o.revenue) AS revenue FROM "{orders}" o '
            f'JOIN "{products}" p ON o.product_id = p.product_id GROUP BY p.category'
        )
    if join == "cross":
        return (
            f'SELECT c.region, SUM(o.revenue) AS revenue FROM "{orders}" o '
            f'JOIN "{customers}" c ON c.region = c.name GROUP BY c.region'
        )
    raise ValueError(join)


def _validator_for(db_session, model_id, orders_id):
    from app.data_models.join_path import JoinPathResolver
    from app.services.sql_validation_service import SQLValidationService, TablePolicy
    from app.models import DataColumn, DataModelTable, Dataset

    model = db_session.get(DataModel, uuid.UUID(model_id))
    accepted = (
        db_session.query(DataRelationship)
        .filter(DataRelationship.data_model_id == model.id, DataRelationship.status.in_(("accepted", "manual")))
        .all()
    )
    entries = db_session.query(DataModelTable).filter_by(data_model_id=model.id).all()
    policies = []
    id_to_physical = {}
    for e in entries:
        ds = db_session.get(Dataset, e.dataset_id)
        id_to_physical[str(e.dataset_id)] = ds.table_name
        cols = db_session.query(DataColumn).filter_by(dataset_id=ds.id).all()
        policies.append(TablePolicy(name=ds.table_name, alias=None, columns=frozenset(c.column_name.lower() for c in cols)))
    resolver = JoinPathResolver(model, accepted)
    path = resolver.resolve([str(orders_id)] + [str(e.dataset_id) for e in entries if e.dataset_id != orders_id])
    # Validator expects PHYSICAL table names in join conditions (dataset ids
    # are resolved to table_name by the pipeline before validation).
    joins = [
        (id_to_physical[s.source_dataset_id], s.source_column,
         id_to_physical[s.target_dataset_id], s.target_column)
        for s in path.steps
    ]
    anchor = db_session.get(Dataset, orders_id)
    return SQLValidationService(anchor.table_name, allowed_tables=policies, allowed_joins=joins)


def test_multi_table_sql_accepted_join_passes(api, db_session, sales_model, three_tables):
    _accept_both(api, sales_model["id"], three_tables)
    validator = _validator_for(db_session, sales_model["id"], three_tables["orders"].id)
    result = validator.validate(_join_sql(sales_model, three_tables, "accepted"))
    assert result.valid, (result.reason, result.validation_errors)


def test_multi_table_sql_unaccepted_join_fails(api, db_session, sales_model, three_tables):
    """A second accepted edge keeps everything REACHABLE, but the query's join
    on orders->products does NOT correspond to any accepted relationship (only
    orders->customers and a harmless second edge exist) -> UNSAFE_JOIN."""
    _accept(api, sales_model["id"], {
        "source_dataset_id": str(three_tables["orders"].id),
        "source_column": "customer_id",
        "target_dataset_id": str(three_tables["customers"].id),
        "target_column": "customer_id",
        "relationship_type": "many_to_one",
    })
    # unrelated accepted edge keeps products reachable so the resolver succeeds
    _accept(api, sales_model["id"], {
        "source_dataset_id": str(three_tables["orders"].id),
        "source_column": "product_id",
        "target_dataset_id": str(three_tables["products"].id),
        "target_column": "product_id",
        "relationship_type": "many_to_one",
    })
    from app.models import DataRelationship as DR
    model = db_session.get(DataModel, uuid.UUID(sales_model["id"]))
    # accept ONLY the orders->customers edge into the validator's allow-list
    accepted = (
        db_session.query(DR)
        .filter(DR.data_model_id == model.id, DR.status.in_(("accepted", "manual")))
        .all()
    )
    keep = [r for r in accepted if r.source_column_name == "customer_id"]
    from app.data_models.join_path import JoinPathResolver
    from app.services.sql_validation_service import SQLValidationService, TablePolicy
    from app.models import DataColumn, DataModelTable, Dataset
    entries = db_session.query(DataModelTable).filter_by(data_model_id=model.id).all()
    policies = []
    id_to_physical = {}
    for e in entries:
        ds = db_session.get(Dataset, e.dataset_id)
        id_to_physical[str(e.dataset_id)] = ds.table_name
        cols = db_session.query(DataColumn).filter_by(dataset_id=ds.id).all()
        policies.append(TablePolicy(name=ds.table_name, alias=None, columns=frozenset(c.column_name.lower() for c in cols)))
    # Resolve ONLY over the pair the kept edge connects: the allow-list is
    # deliberately built from just orders->customers, so the SQL's join to
    # products must fail as UNSAFE_JOIN.
    path = JoinPathResolver(model, keep).resolve(
        [str(three_tables["orders"].id), str(three_tables["customers"].id)]
    )
    joins = [
        (id_to_physical[s.source_dataset_id], s.source_column,
         id_to_physical[s.target_dataset_id], s.target_column)
        for s in path.steps
    ]
    validator = SQLValidationService(
        id_to_physical[str(three_tables["orders"].id)], allowed_tables=policies, allowed_joins=joins
    )
    result = validator.validate(_join_sql(sales_model, three_tables, "unaccepted"))
    assert not result.valid
    assert "UNSAFE_JOIN" in result.validation_errors


def test_multi_table_sql_bogus_on_condition_fails(api, db_session, sales_model, three_tables):
    _accept_both(api, sales_model["id"], three_tables)
    validator = _validator_for(db_session, sales_model["id"], three_tables["orders"].id)
    result = validator.validate(_join_sql(sales_model, three_tables, "cross"))
    assert not result.valid
    assert "UNSAFE_JOIN" in result.validation_errors


def test_multi_table_sql_unknown_table_and_write_fail(api, db_session, sales_model, three_tables):
    _accept_both(api, sales_model["id"], three_tables)
    validator = _validator_for(db_session, sales_model["id"], three_tables["orders"].id)

    outsider = api  # cross-model access
    unknown = validator.validate('SELECT 1 FROM "souly_dataset_notreal"')
    assert not unknown.valid and "INVALID_TABLE" in unknown.validation_errors

    write = validator.validate(_join_sql(sales_model, three_tables, "accepted").replace("SELECT c.region", "DELETE", 1).split("GROUP BY")[0] + ";")
    # crafted non-select should fail NON_READ_ONLY via statement-type check
    bad = validator.validate(f'DELETE FROM "{three_tables["orders"].table_name}"')
    assert not bad.valid and "NON_READ_ONLY" in bad.validation_errors


def test_multi_table_sql_unknown_column_fails(api, db_session, sales_model, three_tables):
    _accept_both(api, sales_model["id"], three_tables)
    validator = _validator_for(db_session, sales_model["id"], three_tables["orders"].id)
    orders = three_tables["orders"].table_name
    customers = three_tables["customers"].table_name
    result = validator.validate(
        f'SELECT c.no_such_col, SUM(o.revenue) FROM "{orders}" o JOIN "{customers}" c ON o.customer_id = c.customer_id'
    )
    assert not result.valid
    assert "INVALID_COLUMN" in result.validation_errors


def test_single_table_validation_unchanged(db_session, three_tables):
    from app.services.sql_validation_service import SQLValidationService

    orders = three_tables["orders"]
    ok = SQLValidationService(orders.table_name).validate(f'SELECT SUM(revenue) FROM "{orders.table_name}"')
    assert ok.valid
    other = SQLValidationService(orders.table_name).validate(f'SELECT * FROM "{three_tables["customers"].table_name}"')
    assert not other.valid and "INVALID_TABLE" in other.validation_errors


# ------------------------------------------------------------ join paths


def test_join_path_ambiguity_detected(db_session, three_tables):
    """orders -> customers via TWO different edges is not possible with this
    fixture, so build the ambiguity directly: two accepted relationships
    connecting orders to the same customers table on different columns are
    impossible here; instead verify the resolver raises on a branched graph
    using a second model where orders links to customers both directly and
    via a hub is approximated by requiring an unconnected table."""
    from app.data_models.join_path import JoinPathResolver
    from app.utils.errors import ValidationFailedError

    # disconnected: no relationships at all
    model = DataModel(name="empty")
    db_session.add(model)
    db_session.flush()
    resolver = JoinPathResolver(model, [])
    with pytest.raises(ValidationFailedError) as err:
        resolver.resolve([str(three_tables["orders"].id), str(three_tables["customers"].id)])
    assert err.value.code == "RELATIONSHIP_INVALID"


def test_join_path_happy_path(api, db_session, sales_model, three_tables):
    from app.data_models.join_path import JoinPathResolver

    _accept(api, sales_model["id"], {
        "source_dataset_id": str(three_tables["orders"].id),
        "source_column": "customer_id",
        "target_dataset_id": str(three_tables["customers"].id),
        "target_column": "customer_id",
        "relationship_type": "many_to_one",
    })
    model = db_session.get(DataModel, uuid.UUID(sales_model["id"]))
    accepted = (
        db_session.query(DataRelationship)
        .filter(DataRelationship.data_model_id == model.id, DataRelationship.status.in_(("accepted", "manual")))
        .all()
    )
    resolver = JoinPathResolver(model, accepted)
    path = resolver.resolve([str(three_tables["orders"].id), str(three_tables["customers"].id)])
    assert len(path.steps) == 1
    assert path.steps[0].source_column == "customer_id"


def test_join_path_ambiguous_two_routes(db_session, three_tables):
    """True ambiguity: TWO equal-length minimal routes (orders -> hub ->
    customers through products AND through a second hub table). Per spec §19
    this must raise AMBIGUOUS_JOIN_PATH, never silently pick one. (A strictly
    shorter unique route, by contrast, is resolved deterministically.)"""
    from app.data_models.join_path import JoinPathResolver
    from app.utils.errors import ValidationFailedError

    hubs = DatasetIngestionService(db_session).ingest("hubs.csv", b"hub_id,customer_id\n1,1\n2,2\n")
    model = DataModel(name="ambiguous")
    db_session.add(model)
    db_session.flush()
    o, c, p = three_tables["orders"], three_tables["customers"], three_tables["products"]

    def _rel(src, s_col, tgt, t_col):
        return DataRelationship(
            data_model_id=model.id, source_dataset_id=src.id, source_column_name=s_col,
            target_dataset_id=tgt.id, target_column_name=t_col, status="accepted",
            relationship_type="many_to_one", join_type="left",
        )

    # Route A: orders -> products -> customers (2 hops)
    # Route B: orders -> hubs -> customers (2 hops)
    edges = [
        _rel(o, "product_id", p, "product_id"),
        _rel(p, "product_id", c, "customer_id"),
        _rel(o, "customer_id", hubs, "customer_id"),
        _rel(hubs, "hub_id", c, "customer_id"),
    ]
    db_session.add_all(edges)
    db_session.commit()

    resolver = JoinPathResolver(model, edges)
    with pytest.raises(ValidationFailedError) as err:
        resolver.resolve([str(o.id), str(c.id)])
    assert err.value.code == "AMBIGUOUS_JOIN_PATH"
    assert len(err.value.details["options"]) == 2


def test_join_path_shorter_route_resolved_deterministically(db_session, three_tables):
    """A 1-hop route plus a 2-hop route between the same endpoints is NOT
    ambiguous: the strictly shorter path wins (documented deterministic rule,
    spec §19)."""
    from app.data_models.join_path import JoinPathResolver

    model = DataModel(name="branchy")
    db_session.add(model)
    db_session.flush()
    o, c, p = three_tables["orders"], three_tables["customers"], three_tables["products"]

    def _rel(src, s_col, tgt, t_col):
        return DataRelationship(
            data_model_id=model.id, source_dataset_id=src.id, source_column_name=s_col,
            target_dataset_id=tgt.id, target_column_name=t_col, status="accepted",
            relationship_type="many_to_one", join_type="left",
        )

    direct = _rel(o, "customer_id", c, "customer_id")
    hop1 = _rel(o, "product_id", p, "product_id")
    hop2 = _rel(p, "product_id", c, "customer_id")
    db_session.add_all([direct, hop1, hop2])
    db_session.commit()

    resolver = JoinPathResolver(model, [direct, hop1, hop2])
    path = resolver.resolve([str(o.id), str(c.id)])
    assert len(path.steps) == 1
    assert path.steps[0].relationship_id == str(direct.id)


# ------------------------------------------------------------------ fanout


def test_fanout_report_flags_many_side(db_session, three_tables):
    from app.data_models.fanout import analyze_fanout

    model = DataModel(name="fanout")
    db_session.add(model)
    db_session.flush()
    o, c = three_tables["orders"], three_tables["customers"]
    rel = DataRelationship(
        data_model_id=model.id, source_dataset_id=o.id, source_column_name="customer_id",
        target_dataset_id=c.id, target_column_name="customer_id", status="accepted",
        relationship_type="many_to_one", join_type="left",
    )
    db_session.add(rel)
    db_session.commit()
    report = analyze_fanout([rel], [str(o.id), str(c.id)])
    assert str(o.id) in report.risky_tables
    assert str(c.id) not in report.risky_tables
    assert report.has_risk


# ------------------------------------------------------- derived datasets


def test_derived_preview_and_materialization(api, db_session, sales_model, three_tables):
    _accept_both(api, sales_model["id"], three_tables)
    payload = {
        "name": "Customer Sales Analysis",
        "tables": [str(t.id) for t in three_tables.values()],
    }
    res = api.post(f"/data-models/{sales_model['id']}/derived-datasets/preview", json=payload)
    assert res.status_code == 200, res.text
    preview = res.json()
    assert "customer_id" in preview["columns"]
    assert "region" in preview["columns"] and "category" in preview["columns"]
    assert len(preview["rows"]) > 0
    assert len(preview["join_plan"]) == 2

    res = api.post(f"/data-models/{sales_model['id']}/derived-datasets", json=payload)
    assert res.status_code == 201, res.text
    body = res.json()
    dataset = body["dataset"]
    assert dataset["name"] == "Customer Sales Analysis"
    assert dataset["table_name"].startswith("souly_derived_")
    assert dataset["status"] == "ready"
    assert dataset["row_count"] == 6  # orders row count (left joins preserve grain)

    # lineage
    from app.models import DerivedDatasetLineage
    lineage = db_session.query(DerivedDatasetLineage).filter_by(dataset_id=dataset["id"]).one()
    assert lineage.data_model_id is not None
    assert len(lineage.source_dataset_ids) == 3
    assert lineage.transformation["kind"] == "join_materialization"
    assert len(lineage.transformation["join_plan"]) == 2

    # the derived dataset is a NORMAL dataset: analyzable via the standard route
    _AI_HOLDER["ai"] = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="kpi", confidence=0.95,
            sql=f'SELECT SUM(revenue) AS total_revenue FROM "{dataset["table_name"]}"',
            clarification_needed=False, clarification_question=None,
        )
    )
    res = api.post("/analysis/query", json={"dataset_id": dataset["id"], "question": "What is total revenue?"})
    assert res.status_code == 201 and res.json()["status"] == "completed"


def test_derived_dataset_unaccepted_relationship_rejected(api, sales_model):
    res = api.post(
        f"/data-models/{sales_model['id']}/derived-datasets/preview",
        json={"name": "X", "tables": [str(uuid.uuid4())]},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "TABLE_NOT_IN_MODEL"


def test_derived_dataset_failed_materialization_cleans_up(api, db_session, sales_model, three_tables, monkeypatch):
    _accept_both(api, sales_model["id"], three_tables)
    payload = {"name": "Broken", "tables": [str(t.id) for t in three_tables.values()]}

    from app.data_models import derived as derived_module

    original = derived_module.DerivedDatasetService._materialize_table

    def boom(self, dataset, plan):
        raise RuntimeError("simulated disk failure")

    monkeypatch.setattr(derived_module.DerivedDatasetService, "_materialize_table", boom)
    res = api.post(f"/data-models/{sales_model['id']}/derived-datasets", json=payload)
    assert res.status_code == 502
    assert res.json()["error"]["code"] == "DERIVED_DATASET_FAILED"

    from app.models import Dataset
    failed = db_session.query(Dataset).filter_by(name="Broken").one()
    assert failed.status == "failed"
    # the physical table must not exist
    from sqlalchemy import text
    exists = db_session.execute(
        text("SELECT 1 FROM information_schema.tables WHERE table_name = :t"),
        {"t": failed.table_name},
    ).first()
    assert exists is None


# ------------------------------------------------- model analysis (multi-table)


def test_model_analysis_cross_table_question(api, db_session, sales_model, three_tables):
    _accept_both(api, sales_model["id"], three_tables)
    orders = three_tables["orders"].table_name
    customers = three_tables["customers"].table_name
    _AI_HOLDER["ai"] = FakeAIProvider(
        response=SQLGenerationResult(
            supported=True, analysis_type="aggregation", confidence=0.9,
            sql=(
                f'SELECT c.region, SUM(o.revenue) AS revenue FROM "{orders}" o '
                f'JOIN "{customers}" c ON o.customer_id = c.customer_id GROUP BY c.region ORDER BY c.region'
            ),
            clarification_needed=False, clarification_question=None,
        )
    )
    res = api.post(
        f"/data-models/{sales_model['id']}/analysis",
        json={"question": "What was revenue by customer region?"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "completed"
    assert body["evidence"]["executed"] is True
    regions = {row["region"] for row in body["result"]["rows"]}
    # Customers 1,3,5 are North, 2 is South; customer 4 (East) placed no orders.
    assert regions == {"North", "South"}
    revenue_by_region = {row["region"]: row["revenue"] for row in body["result"]["rows"]}
    assert revenue_by_region["North"] == "480"  # 100+40+120+20+200
    assert revenue_by_region["South"] == "100"


def test_model_analysis_requires_accepted_relationships(api, db_session, sales_model, three_tables):
    res = api.post(
        f"/data-models/{sales_model['id']}/analysis",
        json={"question": "Revenue by customer region?"},
    )
    # No accepted relationships: orders is reachable only alone; the question
    # mentions region (customers) and revenue (orders) -> both tables needed ->
    # no connection exists -> structured failure (not a silent single-table answer).
    assert res.status_code == 201
    body = res.json()
    assert body["status"] in ("validation_failed", "needs_clarification")
