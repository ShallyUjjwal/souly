from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "souly-ai"


def test_health_db_never_leaks_internals_on_failure():
    """Whether or not Postgres is reachable, the response must never expose a stack
    trace, file paths, or connection details -- only our sanitized error envelope.

    Uses raise_server_exceptions=False so this exercises the real HTTP response
    (as a live server would return) instead of TestClient re-raising the exception.
    """
    no_raise_client = TestClient(app, raise_server_exceptions=False)
    response = no_raise_client.get("/health/db")
    if response.status_code == 200:
        assert response.json()["status"] == "ok"
    else:
        assert response.status_code == 500
        body = response.json()
        assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert "psycopg2" not in body["error"]["message"]
        assert "Traceback" not in body["error"]["message"]
