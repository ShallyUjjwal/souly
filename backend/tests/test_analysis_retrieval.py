"""GET /analysis/{id} and GET /analyses -- durable retrieval tests.

The retrieval route must be a pure read: it rebuilds the public AnalysisResponse
from the persisted Analysis row (including the result stored in result_metadata)
and never re-executes SQL. These tests cover every execution state the record
can hold, the error contract, authentication, and the minimal recent list.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app import security
from app.config import get_settings
from app.models import Analysis, Dataset
from app.services.ingestion_service import DatasetIngestionService
from app.services.sql_execution_service import SQLExecutionService

TEST_KEY = "phase2-test-key"


@pytest.fixture()
def dataset(db_session) -> Dataset:
    return DatasetIngestionService(db_session).ingest(
        "sales.csv",
        b"region,revenue\nNorth,100\nSouth,200\n",
    )


def _result_metadata(*, rows, columns, truncated=False, row_count=None):
    return {
        "confidence": 0.9,
        "clarification_question": None,
        "validation": {"valid": True, "reason": None, "validation_errors": []},
        "result": {
            "columns": columns,
            "rows": rows,
            "row_count": row_count if row_count is not None else len(rows),
            "truncated": truncated,
        },
        "execution": {"execution_time_ms": 12},
    }


def _analysis(
    db_session,
    dataset,
    *,
    status="completed",
    metadata=None,
    sql='SELECT region, revenue FROM "sales"',
    analysis_type="aggregation",
    question="Revenue by region?",
    created_at=None,
) -> Analysis:
    analysis = Analysis(
        dataset_id=dataset.id,
        user_question=question,
        generated_sql=sql,
        analysis_type=analysis_type,
        execution_status=status,
        result_metadata=metadata,
        created_at=created_at,
    )
    db_session.add(analysis)
    db_session.commit()
    db_session.refresh(analysis)
    return analysis


@pytest.fixture()
def completed_analysis(db_session, dataset) -> Analysis:
    return _analysis(
        db_session,
        dataset,
        metadata=_result_metadata(
            rows=[
                {"region": "North", "revenue": "100"},
                {"region": "South", "revenue": "200"},
            ],
            columns=[
                {"name": "region", "type": "string"},
                {"name": "revenue", "type": "numeric"},
            ],
        ),
    )


# ------------------------------------------------------------------ retrieval


def test_get_completed_analysis(client, completed_analysis):
    response = client.get(f"/analysis/{completed_analysis.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["analysis_id"] == str(completed_analysis.id)
    assert body["status"] == "completed"
    assert body["question"] == "Revenue by region?"
    assert body["result"]["row_count"] == 2
    assert body["result"]["rows"] == [
        {"region": "North", "revenue": "100"},
        {"region": "South", "revenue": "200"},
    ]
    assert body["sql"]["query"] == completed_analysis.generated_sql
    assert body["sql"]["validated"] is True
    assert body["evidence"]["dataset_id"] == str(completed_analysis.dataset_id)
    assert body["evidence"]["executed"] is True
    assert body["metadata"]["execution_time_ms"] == 12
    assert body["metadata"]["quality"] == "complete"


def test_get_truncated_analysis_preserves_truncation(client, db_session, dataset):
    analysis = _analysis(
        db_session,
        dataset,
        metadata=_result_metadata(
            rows=[{"id": str(i)} for i in range(3)],
            columns=[{"name": "id", "type": "string"}],
            truncated=True,
        ),
    )

    body = client.get(f"/analysis/{analysis.id}").json()

    assert body["result"]["truncated"] is True
    assert body["metadata"]["truncated"] is True
    assert body["metadata"]["quality"] == "truncated"
    assert any("limited" in warning.lower() for warning in body["metadata"]["warnings"])


def test_get_failed_analysis_returns_error_detail(client, db_session, dataset):
    analysis = _analysis(
        db_session,
        dataset,
        status="execution_failed",
        metadata={
            "confidence": 0.9,
            "clarification_question": None,
            "validation": {"valid": True, "reason": None, "validation_errors": []},
            "error": {
                "code": "QUERY_TIMEOUT",
                "message": "The analysis took too long to complete.",
            },
        },
    )

    response = client.get(f"/analysis/{analysis.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "execution_failed"
    assert body["result"] is None
    assert body["error"]["code"] == "QUERY_TIMEOUT"
    # Validated but never successfully executed.
    assert body["sql"]["validated"] is True
    assert body["evidence"]["executed"] is False


def test_get_running_analysis(client, db_session, dataset):
    analysis = _analysis(
        db_session,
        dataset,
        status="executing",
        metadata=None,
        sql=None,
    )

    response = client.get(f"/analysis/{analysis.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "executing"
    assert body["result"] is None
    assert body["sql"] is None
    assert body["evidence"]["executed"] is False


def test_get_clarification_analysis(client, db_session, dataset):
    analysis = _analysis(
        db_session,
        dataset,
        status="needs_clarification",
        metadata={
            "confidence": 0.3,
            "clarification_question": "Which metric should I use?",
            "validation": {"valid": False, "reason": None, "validation_errors": []},
        },
        sql=None,
    )

    response = client.get(f"/analysis/{analysis.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "needs_clarification"
    assert body["clarification_question"] == "Which metric should I use?"
    assert body["result"] is None


# --------------------------------------------------------------------- errors


def test_unknown_analysis_returns_structured_404(client):
    response = client.get(f"/analysis/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ANALYSIS_NOT_FOUND"
    assert response.json()["error"]["message"]


def test_invalid_uuid_is_a_validation_error(client):
    response = client.get("/analysis/not-a-uuid")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"


# ----------------------------------------------------------------------- auth


@pytest.fixture()
def keyed_client(client, monkeypatch):
    patched = get_settings().model_copy(update={"souly_api_key": TEST_KEY})
    monkeypatch.setattr(security, "get_settings", lambda: patched)
    return client


def test_get_analysis_requires_a_valid_api_key(keyed_client, db_session, completed_analysis):
    url = f"/analysis/{completed_analysis.id}"

    missing = keyed_client.get(url)
    wrong = keyed_client.get(url, headers={"X-API-Key": "wrong-key"})
    accepted = keyed_client.get(url, headers={"X-API-Key": TEST_KEY})

    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "UNAUTHORIZED"
    assert wrong.status_code == 401
    assert accepted.status_code == 200


# ------------------------------------------------------------- no re-execution


def test_retrieval_never_executes_sql(monkeypatch, client, completed_analysis):
    def _fail(*args, **kwargs):
        raise AssertionError("GET /analysis/{id} must not execute SQL")

    monkeypatch.setattr(SQLExecutionService, "execute", _fail)
    monkeypatch.setattr(SQLExecutionService, "execute_multi_table", _fail)

    response = client.get(f"/analysis/{completed_analysis.id}")

    assert response.status_code == 200
    assert response.json()["result"]["row_count"] == 2


# --------------------------------------------------------------- recent list


def test_recent_analyses_returns_only_navigation_fields(client, db_session, dataset):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(6):
        _analysis(
            db_session,
            dataset,
            question=f"Question {i}",
            metadata=None,
            sql=None,
            created_at=base + timedelta(minutes=i),
        )

    response = client.get("/analyses?limit=5")

    assert response.status_code == 200
    body = response.json()
    assert [row["question"] for row in body] == [
        "Question 5",
        "Question 4",
        "Question 3",
        "Question 2",
        "Question 1",
    ]
    assert set(body[0]) == {"analysis_id", "question", "created_at"}


def test_recent_analyses_rejects_out_of_range_limit(client):
    assert client.get("/analyses?limit=0").status_code == 422
    assert client.get("/analyses?limit=51").status_code == 422


def test_recent_analyses_requires_api_key(keyed_client):
    assert keyed_client.get("/analyses").status_code == 401
