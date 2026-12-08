"""Deterministic tests for standalone anomaly detection.

Fixtures are hard-coded so a result never depends on a live AI provider. The
detector aggregates a real uploaded PostgreSQL table through the same read-only
SQL executor used by analysis.
"""

import uuid

import pytest

pytestmark = pytest.mark.usefixtures("db_engine")

ROWS = "\n".join(
    [
        "month,revenue",
        "2024-01-01,100",
        "2024-02-01,104",
        "2024-03-01,98",
        "2024-04-01,102",
        "2024-05-01,500",
        "2024-06-01,101",
        "2024-07-01,97",
        "2024-08-01,103",
    ]
)


def _upload(client):
    response = client.post(
        "/datasets/upload",
        files={"file": ("monthly.csv", ROWS.encode(), "text/csv")},
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_robust_zscore_finds_spike(client):
    dataset_id = _upload(client)
    response = client.post(
        f"/datasets/{dataset_id}/anomalies",
        json={"metric": "revenue", "time_column": "month", "granularity": "month"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["metric"] == "revenue"
    assert body["method"] == "robust_zscore"
    assert body["points_analyzed"] == 8
    assert len(body["anomalies"]) == 1
    anomaly = body["anomalies"][0]
    assert anomaly["period"] == "2024-05-01"
    assert anomaly["observed_value"] == 500.0
    assert anomaly["baseline_value"] == 101.5
    assert anomaly["direction"] == "above"
    assert "not a confirmed business problem" in anomaly["explanation"]
    assert any("cause" in limitation for limitation in body["limitations"])


def test_iqr_method_finds_spike(client):
    dataset_id = _upload(client)
    response = client.post(
        f"/datasets/{dataset_id}/anomalies",
        json={
            "metric": "revenue",
            "time_column": "month",
            "granularity": "month",
            "method": "iqr",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["method"] == "iqr"
    assert [a["period"] for a in body["anomalies"]] == ["2024-05-01"]


def test_rejects_non_numeric_metric(client):
    dataset_id = _upload(client)
    response = client.post(
        f"/datasets/{dataset_id}/anomalies",
        json={"metric": "month", "time_column": "month"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANOMALY_METRIC"


def test_rejects_non_date_time_column(client):
    dataset_id = _upload(client)
    response = client.post(
        f"/datasets/{dataset_id}/anomalies",
        json={"metric": "revenue", "time_column": "revenue"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANOMALY_TIME_COLUMN"


def test_rejects_unknown_columns(client):
    dataset_id = _upload(client)
    response = client.post(
        f"/datasets/{dataset_id}/anomalies",
        json={"metric": "profit", "time_column": "month"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANOMALY_METRIC"


def test_requires_enough_periods(client):
    content = b"month,revenue\n2024-01-01,100\n2024-02-01,105\n2024-03-01,99\n"
    upload = client.post(
        "/datasets/upload", files={"file": ("short.csv", content, "text/csv")}
    )
    response = client.post(
        f"/datasets/{upload.json()['id']}/anomalies",
        json={"metric": "revenue", "time_column": "month"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INSUFFICIENT_ANOMALY_HISTORY"


def test_missing_dataset_returns_404(client):
    response = client.post(
        f"/datasets/{uuid.uuid4()}/anomalies",
        json={"metric": "revenue", "time_column": "month"},
    )
    assert response.status_code == 404


def test_analysis_is_not_created_and_source_rows_are_unchanged(client):
    dataset_id = _upload(client)
    before = client.get(f"/datasets/{dataset_id}/preview").json()["rows"]
    response = client.post(
        f"/datasets/{dataset_id}/anomalies",
        json={"metric": "revenue", "time_column": "month"},
    )
    assert response.status_code == 200
    after = client.get(f"/datasets/{dataset_id}/preview").json()["rows"]
    assert before == after
