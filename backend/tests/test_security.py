"""API-key authentication tests (Phase 17 hardening).

Default state (no SOULY_API_KEY): every endpoint stays open -- this is what
the rest of the suite and local development rely on. Keyed state: every
business endpoint rejects missing/invalid keys with the standard error
envelope, accepts the correct key, and health stays open for liveness checks.
"""

import pytest

from app import security
from app.config import get_settings

TEST_KEY = "test-key-12345"


@pytest.fixture()
def keyed_client(client, monkeypatch):
    """The standard client with a configured SOULY_API_KEY (request-scoped)."""
    patched = get_settings().model_copy(update={"souly_api_key": TEST_KEY})
    monkeypatch.setattr(security, "get_settings", lambda: patched)
    return client


def test_open_when_no_key_configured(client):
    # Suite default: souly_api_key defaults to "" and the API is open.
    assert get_settings().souly_api_key == ""
    assert client.get("/datasets").status_code == 200


def test_health_open_without_key(client):
    assert client.get("/health").status_code == 200


def test_missing_key_rejected(keyed_client):
    res = keyed_client.get("/datasets")
    assert res.status_code == 401
    body = res.json()
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert body["error"]["message"]


def test_wrong_key_rejected(keyed_client):
    res = keyed_client.get(
        "/datasets", headers={"X-API-Key": "not-the-real-key"}
    )
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"


def test_correct_key_accepted(keyed_client):
    assert (
        keyed_client.get("/datasets", headers={"X-API-Key": TEST_KEY}).status_code
        == 200
    )


def test_health_open_with_key(keyed_client):
    # Liveness checks never require the key, even in keyed mode.
    assert keyed_client.get("/health").status_code == 200


def test_upload_requires_key(keyed_client):
    res = keyed_client.post(
        "/datasets/upload",
        files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert res.status_code == 401


def test_analysis_requires_key(keyed_client):
    res = keyed_client.post(
        "/analysis/query",
        json={"dataset_id": "00000000-0000-0000-0000-000000000000", "question": "x"},
    )
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"


def test_conversations_require_key(keyed_client):
    assert keyed_client.get("/conversations").status_code == 401
