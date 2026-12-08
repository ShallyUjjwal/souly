"""HTTP-level guest entry tests: the flow behind the landing page's
"Continue as guest" button, enforced on the backend (not the UI).

Complements tests/test_guest_access.py (service-level isolation, quotas,
fencing, purge, transfer). Runs against the disposable test database.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.auth import AuthContext, set_current_auth
from app.config import get_settings
from app.guest import service as guest_service
from app.models import User, Workspace


@pytest.fixture()
def guest_on():
    settings = get_settings()
    previous = (settings.guest_access_enabled, settings.auth_required)
    settings.guest_access_enabled = True
    settings.auth_required = True
    try:
        yield settings
    finally:
        settings.guest_access_enabled, settings.auth_required = previous
        set_current_auth(AuthContext.anonymous())


@pytest.fixture()
def guest_off():
    settings = get_settings()
    previous = (settings.guest_access_enabled, settings.auth_required)
    settings.guest_access_enabled = False
    settings.auth_required = True
    try:
        yield settings
    finally:
        settings.guest_access_enabled, settings.auth_required = previous
        set_current_auth(AuthContext.anonymous())


def test_guest_session_is_refused_when_guest_access_is_off(client, guest_off):
    response = client.post("/guest/session")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "GUEST_ACCESS_DISABLED"
    assert "souly_guest" not in response.cookies
    assert client.get("/guest/config").json()["enabled"] is False


def test_continue_as_guest_issues_a_private_http_only_session(client, guest_on):
    assert client.get("/guest/config").json()["enabled"] is True

    response = client.post("/guest/session")
    assert response.status_code == 201
    body = response.json()
    assert body["active"] is True and body["state"] == "active"
    assert body["limits"]["datasets_limit"] >= 1

    cookie = response.headers["set-cookie"].lower()
    assert "souly_guest=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    # A browser-session cookie: the server, not the cookie, owns expiry.
    assert "max-age" not in cookie and "expires=" not in cookie

    # The token is never returned in the body.
    token = response.cookies["souly_guest"]
    assert token not in response.text


def test_refresh_continues_the_same_guest_session(client, guest_on):
    first = client.post("/guest/session")
    token = first.cookies["souly_guest"]

    second = client.post("/guest/session", cookies={"souly_guest": token})
    assert second.status_code == 201
    assert second.cookies["souly_guest"] == token

    state = client.get("/guest/session", cookies={"souly_guest": token})
    assert state.status_code == 200
    assert state.json()["active"] is True


def test_expired_guest_session_is_reported_not_silently_renewed(client, db_session, guest_on):
    session, token = guest_service.create_session(db_session)
    session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    session.idle_expires_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    db_session.commit()

    state = client.get("/guest/session", cookies={"souly_guest": token})
    assert state.status_code == 401
    assert state.json()["error"]["code"] == "GUEST_SESSION_EXPIRED"


def test_a_forged_guest_cookie_is_rejected(client, guest_on):
    state = client.get("/guest/session", cookies={"souly_guest": "not-a-real-token-" + "x" * 40})
    assert state.status_code == 401


def test_guest_cannot_use_administrative_or_registered_only_endpoints(client, db_session, guest_on):
    user = User(email=f"owner-{uuid.uuid4().hex[:8]}@example.com")
    db_session.add(user)
    db_session.flush()
    workspace = Workspace(name="Private", slug=f"private-{uuid.uuid4().hex[:8]}")
    db_session.add(workspace)
    db_session.commit()

    cookies = {"souly_guest": client.post("/guest/session").cookies["souly_guest"]}

    # Workspace administration is account-only.
    members = client.get(f"/workspaces/{workspace.id}/members", cookies=cookies)
    assert members.status_code in (401, 403)
    patched = client.patch(
        f"/workspaces/{workspace.id}/members/{user.id}", json={"role": "owner"}, cookies=cookies
    )
    assert patched.status_code in (401, 403)

    # A guest cannot borrow a workspace identity with a header either.
    listed = client.get("/datasets", cookies=cookies, headers={"x-workspace-id": str(workspace.id)})
    assert listed.status_code in (200, 403)
    if listed.status_code == 200:
        assert listed.json() in ([], {"datasets": []}) or not listed.json().get("datasets")

    # Workspace-level features are an explicit "needs an account".
    created = client.post("/reports", json={"name": "x"}, cookies=cookies)
    assert created.status_code in (403, 422)
    if created.status_code == 403:
        assert created.json()["error"]["code"] in ("ACCOUNT_REQUIRED", "FORBIDDEN")


def test_guest_cannot_impersonate_a_registered_user(client, guest_on):
    cookies = {"souly_guest": client.post("/guest/session").cookies["souly_guest"]}
    me = client.get("/auth/me", cookies=cookies)
    body = me.json()
    assert body.get("authenticated") is not True
    assert not body.get("email")
