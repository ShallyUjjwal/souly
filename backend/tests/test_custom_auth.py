"""Application-owned authentication: end-to-end API tests.

Real PostgreSQL (souly_test), real Argon2id hashing, real JWT signing and real
refresh-token rotation. Only outbound email is replaced by an in-memory
capture so tests can read the single-use links a user would receive.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app import auth_admin, auth_service
from app.auth import AuthContext, set_current_auth
from app.auth_rate_limit import reset_auth_rate_limits
from app.auth_tokens import create_email_verification_token
from app.config import get_settings
from app.models import Dataset, Report, User, Workspace, WorkspaceMember
from app.models.auth import AuthPasswordReset, AuthRefreshToken, AuthSession

SECRET = "custom-auth-test-secret-0123456789abcdefghijklmnop"
PASSWORD = "correct horse battery staple"


class CaptureEmail:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send_email(self, *, to, subject, body, attachments=None):
        self.sent.append((to, subject, body))

    def link_token(self, index: int = -1) -> str:
        match = re.search(r"token=(\S+)", self.sent[index][2])
        assert match, "no link in email body"
        return unquote(match.group(1))


@pytest.fixture()
def auth_api(client, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("AUTH_JWT_SECRET", SECRET)
    monkeypatch.setenv("GUEST_ACCESS_ENABLED", "false")
    monkeypatch.setenv("EMAIL_PROVIDER", "")
    monkeypatch.setenv("AUTH_REQUIRE_EMAIL_VERIFICATION", "false")
    get_settings.cache_clear()
    reset_auth_rate_limits()
    yield client
    reset_auth_rate_limits()
    set_current_auth(AuthContext.anonymous())
    get_settings.cache_clear()


@pytest.fixture()
def mailbox(monkeypatch):
    box = CaptureEmail()
    monkeypatch.setenv("EMAIL_PROVIDER", "logging")
    get_settings.cache_clear()
    monkeypatch.setattr(auth_service, "get_email_provider", lambda: box)
    return box


def _email() -> str:
    return f"user-{uuid.uuid4().hex[:10]}@example.com"


def _register(client, email: str | None = None, password: str = PASSWORD, name: str = "Test User"):
    email = email or _email()
    response = client.post(
        "/auth/register",
        json={"email": email, "password": password, "display_name": name},
    )
    return email, response


def _login(client, email: str, password: str = PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def _bearer(token: str, workspace: uuid.UUID | str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if workspace:
        headers["X-Workspace-Id"] = str(workspace)
    return headers


def _claims(**overrides):
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(uuid.uuid4()),
        "sid": str(uuid.uuid4()),
        "typ": "access",
        "iss": "souly",
        "aud": "souly-api",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    claims.update(overrides)
    return {k: v for k, v in claims.items() if v is not None}


# ------------------------------------------------------------- registration


def test_register_creates_user_workspace_and_hashed_session(auth_api, db_session):
    email, response = _register(auth_api, email=f"New.Person-{uuid.uuid4().hex[:6]}@Example.com")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    assert body["refresh_expires_in"] == 30 * 86400
    assert body["user"]["authenticated"] is True
    assert body["user"]["email"] == email.lower()
    assert body["user"]["role"] == "owner"
    assert len(body["user"]["workspaces"]) == 1
    assert body["user"]["email_verified"] is False

    user = db_session.query(User).filter(User.email == email.lower()).one()
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    assert user.auth_subject is None
    tokens = db_session.query(AuthRefreshToken).all()
    assert len(tokens) == 1
    assert tokens[0].token_hash == hashlib.sha256(body["refresh_token"].encode()).hexdigest()
    assert body["refresh_token"] not in {t.token_hash for t in tokens}


def test_duplicate_registration_is_rejected_case_insensitively(auth_api, db_session):
    email, first = _register(auth_api)
    assert first.status_code == 201
    _, second = _register(auth_api, email=email.upper())
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"
    assert db_session.query(User).count() == 1
    assert db_session.query(Workspace).count() == 1


def test_short_password_is_rejected(auth_api, db_session):
    _, response = _register(auth_api, password="short-pw")
    assert response.status_code == 422
    assert db_session.query(User).count() == 0


# -------------------------------------------------------------------- login


def test_login_and_current_user(auth_api):
    email, _ = _register(auth_api)
    response = _login(auth_api, email.upper())
    assert response.status_code == 200, response.text
    access = response.json()["access_token"]
    me = auth_api.get("/auth/me", headers=_bearer(access))
    assert me.status_code == 200
    assert me.json()["authenticated"] is True
    assert me.json()["email"] == email


def test_wrong_password_and_unknown_email_get_the_same_answer(auth_api):
    email, _ = _register(auth_api)
    wrong = _login(auth_api, email, "not the right password")
    unknown = _login(auth_api, _email(), PASSWORD)
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_unauthenticated_protected_api_is_rejected(auth_api):
    for path in ("/datasets", "/reports", "/workspaces", "/auth/me"):
        response = auth_api.get(path)
        assert response.status_code == 401, path


def test_disabled_account_cannot_sign_in(auth_api, db_session):
    email, _ = _register(auth_api)
    user = db_session.query(User).filter(User.email == email).one()
    user.is_active = False
    db_session.commit()
    response = _login(auth_api, email)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ACCOUNT_DISABLED"


# ------------------------------------------------------------- JWT checks


def _session_ids(auth_api):
    email, response = _register(auth_api)
    access = response.json()["access_token"]
    claims = jwt.decode(access, options={"verify_signature": False})
    return claims["sub"], claims["sid"], access


def test_expired_access_token_is_rejected(auth_api):
    sub, sid, _ = _session_ids(auth_api)
    past = datetime.now(timezone.utc) - timedelta(minutes=30)
    token = jwt.encode(
        _claims(sub=sub, sid=sid, iat=past, exp=past + timedelta(minutes=1)), SECRET, algorithm="HS256"
    )
    response = auth_api.get("/auth/me", headers=_bearer(token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_EXPIRED"


@pytest.mark.parametrize(
    "override",
    [
        {"iss": "someone-else"},
        {"aud": "another-api"},
        {"typ": "refresh"},
        {"sid": None},
        {"sub": "not-a-uuid"},
    ],
)
def test_tampered_claims_are_rejected(auth_api, override):
    sub, sid, _ = _session_ids(auth_api)
    claims = _claims(sub=sub, sid=sid)
    claims.update({k: v for k, v in override.items() if v is not None})
    for key, value in override.items():
        if value is None:
            claims.pop(key, None)
    token = jwt.encode(claims, SECRET, algorithm="HS256")
    assert auth_api.get("/auth/me", headers=_bearer(token)).status_code == 401


def test_invalid_signature_and_unsigned_tokens_are_rejected(auth_api):
    sub, sid, access = _session_ids(auth_api)
    forged = jwt.encode(_claims(sub=sub, sid=sid), "a-different-secret-0123456789abcdef", algorithm="HS256")
    assert auth_api.get("/auth/me", headers=_bearer(forged)).status_code == 401
    unsigned = jwt.encode(_claims(sub=sub, sid=sid), None, algorithm="none")
    assert auth_api.get("/auth/me", headers=_bearer(unsigned)).status_code == 401
    header, payload, signature = access.split(".")
    tampered = ".".join([header, payload, signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")])
    assert auth_api.get("/auth/me", headers=_bearer(tampered)).status_code == 401


def test_supabase_style_tokens_are_rejected(auth_api):
    sub, _sid, _ = _session_ids(auth_api)
    now = datetime.now(timezone.utc)
    supabase_claims = {
        "sub": sub,
        "aud": "authenticated",
        "role": "authenticated",
        "iss": "https://example-project.supabase.co/auth/v1",
        "email": "someone@example.com",
        "iat": now,
        "exp": now + timedelta(minutes=30),
        "session_id": str(uuid.uuid4()),
    }
    # Signed with a Supabase-style project secret, and even with Souly's own
    # secret: both are refused (wrong issuer/audience, no sid/typ).
    for key in ("supabase-project-jwt-secret-0123456789abcdef", SECRET):
        token = jwt.encode(supabase_claims, key, algorithm="HS256")
        assert auth_api.get("/auth/me", headers=_bearer(token)).status_code == 401
    # Asymmetric (JWKS-style) tokens are refused: only HS256 is accepted.
    private_key = ec.generate_private_key(ec.SECP256R1())
    es_token = jwt.encode(supabase_claims, private_key, algorithm="ES256", headers={"kid": "supabase-kid"})
    assert auth_api.get("/auth/me", headers=_bearer(es_token)).status_code == 401


def test_email_verification_token_cannot_be_used_as_access_token(auth_api, db_session):
    sub, _sid, _ = _session_ids(auth_api)
    user = db_session.get(User, uuid.UUID(sub))
    token = create_email_verification_token(user_id=user.id, email=user.email)
    assert auth_api.get("/auth/me", headers=_bearer(token)).status_code == 401


# ---------------------------------------------------- refresh and logout


def test_refresh_rotates_and_old_token_cannot_be_reused(auth_api, db_session):
    email, response = _register(auth_api)
    first = response.json()
    rotated = auth_api.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert rotated.status_code == 200, rotated.text
    second = rotated.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert second["access_token"] != first["access_token"]
    assert 0 < second["refresh_expires_in"] <= 30 * 86400
    assert auth_api.get("/auth/me", headers=_bearer(second["access_token"])).status_code == 200

    old = db_session.query(AuthRefreshToken).filter(
        AuthRefreshToken.token_hash == hashlib.sha256(first["refresh_token"].encode()).hexdigest()
    ).one()
    db_session.refresh(old)
    assert old.used_at is not None and old.replaced_by_id is not None


def test_refresh_token_reuse_revokes_the_whole_session_family(auth_api, db_session):
    _, response = _register(auth_api)
    first = response.json()
    second = auth_api.post("/auth/refresh", json={"refresh_token": first["refresh_token"]}).json()

    reused = auth_api.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"

    # The legitimate newer token and its access token are now dead too.
    after = auth_api.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert after.status_code == 401
    assert auth_api.get("/auth/me", headers=_bearer(second["access_token"])).status_code == 401
    session = db_session.query(AuthSession).one()
    db_session.refresh(session)
    assert session.revoked_at is not None


def test_unknown_refresh_token_is_rejected(auth_api):
    response = auth_api.post("/auth/refresh", json={"refresh_token": "x" * 40})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"


def test_logout_revokes_access_and_refresh(auth_api):
    _, response = _register(auth_api)
    tokens = response.json()
    assert auth_api.get("/auth/me", headers=_bearer(tokens["access_token"])).status_code == 200
    out = auth_api.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    assert out.status_code == 204
    assert auth_api.get("/auth/me", headers=_bearer(tokens["access_token"])).status_code == 401
    assert auth_api.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401


def test_logout_only_ends_its_own_session(auth_api):
    email, first = _register(auth_api)
    other = _login(auth_api, email).json()
    auth_api.post("/auth/logout", json={"refresh_token": first.json()["refresh_token"]})
    assert auth_api.get("/auth/me", headers=_bearer(other["access_token"])).status_code == 200


# ----------------------------------------------------------- password reset


def test_password_reset_flow(auth_api, db_session, mailbox):
    email, response = _register(auth_api)
    old_access = response.json()["access_token"]
    mailbox.sent.clear()

    assert auth_api.post("/auth/forgot-password", json={"email": email}).status_code == 202
    assert len(mailbox.sent) == 1 and mailbox.sent[0][0] == email
    token = mailbox.link_token()
    assert db_session.query(AuthPasswordReset).one().token_hash != token

    new_password = "an entirely new passphrase"
    done = auth_api.post("/auth/reset-password", json={"token": token, "new_password": new_password})
    assert done.status_code == 200, done.text

    assert _login(auth_api, email).status_code == 401
    assert _login(auth_api, email, new_password).status_code == 200
    # Existing sessions were revoked by the reset.
    assert auth_api.get("/auth/me", headers=_bearer(old_access)).status_code == 401
    # Single use.
    again = auth_api.post("/auth/reset-password", json={"token": token, "new_password": "yet another passphrase"})
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "INVALID_RESET_TOKEN"
    user = db_session.query(User).filter(User.email == email).one()
    db_session.refresh(user)
    assert user.email_verified_at is not None


def test_forgot_password_does_not_reveal_unknown_accounts(auth_api, mailbox):
    response = auth_api.post("/auth/forgot-password", json={"email": _email()})
    assert response.status_code == 202
    assert response.json() == {"status": "ok"}
    assert mailbox.sent == []


def test_forgot_password_without_email_provider_issues_nothing(auth_api, db_session):
    email, _ = _register(auth_api)
    assert auth_api.post("/auth/forgot-password", json={"email": email}).status_code == 202
    assert db_session.query(AuthPasswordReset).count() == 0


def test_expired_reset_token_is_rejected(auth_api, db_session, mailbox):
    email, _ = _register(auth_api)
    auth_api.post("/auth/forgot-password", json={"email": email})
    token = mailbox.link_token()
    row = db_session.query(AuthPasswordReset).one()
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    response = auth_api.post("/auth/reset-password", json={"token": token, "new_password": "fresh passphrase 123"})
    assert response.status_code == 400


# ------------------------------------------- existing (pre-migration) users


def _legacy_account(db):
    user = User(
        auth_subject=f"external-{uuid.uuid4()}",
        email=_email(),
        display_name="Legacy Owner",
        is_active=True,
    )
    db.add(user)
    db.flush()
    workspace = Workspace(name="Legacy Workspace", slug=f"legacy-{uuid.uuid4().hex[:8]}", created_by_user_id=user.id)
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
    dataset = Dataset(
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        name="Legacy Sales",
        original_filename="sales.csv",
        source_type="csv",
        table_name=f"souly_dataset_{uuid.uuid4().hex[:20]}",
        row_count=10,
        column_count=2,
        status="ready",
    )
    db.add(dataset)
    db.commit()
    return user, workspace, dataset


def test_legacy_account_without_password_cannot_sign_in(auth_api, db_session):
    user, _, _ = _legacy_account(db_session)
    response = _login(auth_api, user.email, "any password at all")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_legacy_account_activates_through_operator_link_and_keeps_its_data(auth_api, db_session):
    user, workspace, dataset = _legacy_account(db_session)
    counts = (db_session.query(User).count(), db_session.query(Workspace).count())

    url = auth_admin.issue_activation_link(db_session, user.email.upper())
    token = unquote(url.split("token=", 1)[1])
    assert "/reset-password?token=" in url
    status = auth_admin.account_status(db_session)
    assert status["awaiting_activation"] == 1

    done = auth_api.post("/auth/reset-password", json={"token": token, "new_password": PASSWORD})
    assert done.status_code == 200, done.text
    signed_in = _login(auth_api, user.email)
    assert signed_in.status_code == 200
    body = signed_in.json()
    assert body["user"]["id"] == str(user.id)
    assert body["user"]["current_workspace_id"] == str(workspace.id)
    assert body["user"]["role"] == "owner"
    assert body["user"]["email_verified"] is True
    detail = auth_api.get(f"/datasets/{dataset.id}", headers=_bearer(body["access_token"]))
    assert detail.status_code == 200
    # No duplicate identity or workspace was created; the external subject is kept.
    assert (db_session.query(User).count(), db_session.query(Workspace).count()) == counts
    db_session.refresh(user)
    assert user.auth_subject is not None
    assert auth_admin.account_status(db_session)["awaiting_activation"] == 0


def test_activation_link_refuses_unknown_and_disabled_accounts(auth_api, db_session):
    with pytest.raises(LookupError):
        auth_admin.issue_activation_link(db_session, _email())
    user, _, _ = _legacy_account(db_session)
    user.is_active = False
    db_session.commit()
    with pytest.raises(PermissionError):
        auth_admin.issue_activation_link(db_session, user.email)


def test_registering_an_existing_legacy_email_does_not_take_it_over(auth_api, db_session):
    user, _, _ = _legacy_account(db_session)
    _, response = _register(auth_api, email=user.email)
    assert response.status_code == 409
    db_session.refresh(user)
    assert user.password_hash is None


# ------------------------------------------------------ email verification


def test_email_verification_flow(auth_api, db_session, mailbox):
    email, response = _register(auth_api)
    assert response.status_code == 201
    assert len(mailbox.sent) == 1 and "Confirm" in mailbox.sent[0][1]
    token = mailbox.link_token()
    access = response.json()["access_token"]
    assert auth_api.get("/auth/me", headers=_bearer(access)).json()["email_verified"] is False

    assert auth_api.post("/auth/verify-email", json={"token": token}).status_code == 200
    assert auth_api.get("/auth/me", headers=_bearer(access)).json()["email_verified"] is True
    # Idempotent.
    assert auth_api.post("/auth/verify-email", json={"token": token}).status_code == 200
    bad = auth_api.post("/auth/verify-email", json={"token": "not-a-real-verification-token"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "INVALID_VERIFICATION_TOKEN"


def test_verification_link_dies_when_the_email_changes(auth_api, db_session, mailbox):
    email, _ = _register(auth_api)
    token = mailbox.link_token()
    user = db_session.query(User).filter(User.email == email).one()
    user.email = _email()
    db_session.commit()
    assert auth_api.post("/auth/verify-email", json={"token": token}).status_code == 400


def test_required_verification_blocks_sign_in_until_verified(auth_api, db_session, mailbox, monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRE_EMAIL_VERIFICATION", "true")
    get_settings.cache_clear()
    email, response = _register(auth_api)
    assert response.status_code == 202
    assert response.json() == {"status": "verification_required", "email": email}
    assert db_session.query(AuthSession).count() == 0

    blocked = _login(auth_api, email)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"
    # Wrong password still gets the generic answer (no verification hint).
    assert _login(auth_api, email, "wrong password here").json()["error"]["code"] == "INVALID_CREDENTIALS"

    mailbox.sent.clear()
    assert auth_api.post("/auth/resend-verification", json={"email": email}).status_code == 202
    assert len(mailbox.sent) == 1
    assert auth_api.post("/auth/verify-email", json={"token": mailbox.link_token()}).status_code == 200
    assert _login(auth_api, email).status_code == 200


def test_resend_verification_is_silent_for_unknown_or_verified(auth_api, mailbox):
    assert auth_api.post("/auth/resend-verification", json={"email": _email()}).status_code == 202
    assert mailbox.sent == []


def test_required_verification_needs_an_email_provider(monkeypatch):
    from app.config import ConfigurationError, Settings

    with pytest.raises(ConfigurationError):
        Settings(
            database_url="postgresql+psycopg2://u:p@localhost:5432/x",
            auth_require_email_verification=True,
            email_provider="",
        )


# ------------------------------------------------------------ rate limits


def test_failed_logins_are_throttled_per_email(auth_api, monkeypatch):
    monkeypatch.setenv("AUTH_LOGIN_MAX_FAILURES", "3")
    get_settings.cache_clear()
    reset_auth_rate_limits()
    email, _ = _register(auth_api)
    for _ in range(3):
        assert _login(auth_api, email, "wrong password!!").status_code == 401
    blocked = _login(auth_api, email)  # even the right password waits
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "AUTH_RATE_LIMITED"
    assert int(blocked.headers["retry-after"]) > 0
    # Another account is unaffected.
    other, _ = _register(auth_api)
    assert _login(auth_api, other).status_code == 200


def test_successful_login_clears_failure_count(auth_api, monkeypatch):
    monkeypatch.setenv("AUTH_LOGIN_MAX_FAILURES", "3")
    get_settings.cache_clear()
    reset_auth_rate_limits()
    email, _ = _register(auth_api)
    for _ in range(2):
        _login(auth_api, email, "wrong password!!")
    assert _login(auth_api, email).status_code == 200
    for _ in range(2):
        _login(auth_api, email, "wrong password!!")
    assert _login(auth_api, email).status_code == 200


def test_sensitive_endpoints_are_rate_limited_per_client(auth_api, monkeypatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_REQUESTS", "3")
    get_settings.cache_clear()
    reset_auth_rate_limits()
    for _ in range(3):
        assert auth_api.post("/auth/forgot-password", json={"email": _email()}).status_code == 202
    limited = auth_api.post("/auth/forgot-password", json={"email": _email()})
    assert limited.status_code == 429
    assert "retry-after" in limited.headers
    # Buckets are per endpoint: login still works from the same client.
    email, _ = _register(auth_api)
    assert _login(auth_api, email).status_code == 200


def test_forwarded_client_address_is_only_trusted_when_configured(auth_api, monkeypatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_REQUESTS", "1")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    get_settings.cache_clear()
    reset_auth_rate_limits()

    # Forwarded headers count only from an allowed proxy peer; TestClient's
    # default "testclient" peer is not an IP, so use loopback (trusted).
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, client=("127.0.0.1", 50000)) as trusted:
        first = trusted.post("/auth/forgot-password", json={"email": _email()}, headers={"X-Forwarded-For": "203.0.113.1"})
        second = trusted.post("/auth/forgot-password", json={"email": _email()}, headers={"X-Forwarded-For": "203.0.113.2"})
        same = trusted.post("/auth/forgot-password", json={"email": _email()}, headers={"X-Forwarded-For": "203.0.113.1"})

    assert (first.status_code, second.status_code, same.status_code) == (202, 202, 429)


# ------------------------------------------------ workspace authorization


def _signed_in(client, db):
    email, response = _register(client)
    body = response.json()
    user = db.query(User).filter(User.email == email).one()
    return user, uuid.UUID(body["user"]["current_workspace_id"]), body["access_token"]


def _seed_dataset(db, user, workspace_id):
    dataset = Dataset(
        workspace_id=workspace_id,
        created_by_user_id=user.id,
        name="Revenue",
        original_filename="revenue.csv",
        source_type="csv",
        table_name=f"souly_dataset_{uuid.uuid4().hex[:20]}",
        row_count=3,
        column_count=2,
        status="ready",
    )
    db.add(dataset)
    db.commit()
    report = Report(dataset_id=dataset.id, name="Quarterly", status="draft")
    db.add(report)
    db.commit()
    return dataset, report


def test_users_cannot_reach_other_workspaces(auth_api, db_session):
    alice, alice_ws, alice_token = _signed_in(auth_api, db_session)
    bob, bob_ws, bob_token = _signed_in(auth_api, db_session)
    dataset, report = _seed_dataset(db_session, alice, alice_ws)

    assert auth_api.get(f"/datasets/{dataset.id}", headers=_bearer(alice_token)).status_code == 200
    assert auth_api.get(f"/reports/{report.id}", headers=_bearer(alice_token)).status_code == 200

    assert auth_api.get("/datasets", headers=_bearer(bob_token)).json()["datasets"] == []
    assert auth_api.get(f"/datasets/{dataset.id}", headers=_bearer(bob_token)).status_code == 404
    assert auth_api.get(f"/reports/{report.id}", headers=_bearer(bob_token)).status_code == 404
    assert auth_api.delete(f"/datasets/{dataset.id}", headers=_bearer(bob_token)).status_code == 404
    selecting = auth_api.get("/datasets", headers=_bearer(bob_token, alice_ws))
    assert selecting.status_code == 403
    assert selecting.json()["error"]["code"] == "WORKSPACE_ACCESS_DENIED"
    members = auth_api.get(f"/workspaces/{alice_ws}/members", headers=_bearer(bob_token))
    assert members.status_code == 403
    assert members.json()["error"]["code"] == "WORKSPACE_ACCESS_DENIED"
    # The owner can list their own members with a real token (regression:
    # this endpoint used to answer 401 for every signed-in user).
    own = auth_api.get(f"/workspaces/{alice_ws}/members", headers=_bearer(alice_token))
    assert own.status_code == 200, own.text
    assert [m["role"] for m in own.json()["members"]] == ["owner"]


def test_viewer_membership_reads_but_cannot_mutate(auth_api, db_session):
    alice, alice_ws, alice_token = _signed_in(auth_api, db_session)
    bob, _bob_ws, bob_token = _signed_in(auth_api, db_session)
    dataset, report = _seed_dataset(db_session, alice, alice_ws)
    db_session.add(WorkspaceMember(workspace_id=alice_ws, user_id=bob.id, role="viewer"))
    db_session.commit()

    headers = _bearer(bob_token, alice_ws)
    assert auth_api.get(f"/datasets/{dataset.id}", headers=headers).status_code == 200
    assert auth_api.get(f"/reports/{report.id}", headers=headers).status_code == 200
    assert auth_api.delete(f"/datasets/{dataset.id}", headers=headers).status_code == 403
    assert auth_api.patch(f"/reports/{report.id}", json={"name": "x"}, headers=headers).status_code == 403
    assert auth_api.get(f"/workspaces/{alice_ws}/members", headers=headers).status_code == 403
    # A viewer cannot promote themself; the owner can promote them.
    self_promote = auth_api.patch(
        f"/workspaces/{alice_ws}/members/{bob.id}", json={"role": "admin"}, headers=headers
    )
    assert self_promote.status_code == 403
    promoted = auth_api.patch(
        f"/workspaces/{alice_ws}/members/{bob.id}",
        json={"role": "editor"},
        headers=_bearer(alice_token, alice_ws),
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "editor"
    renamed = auth_api.patch(f"/reports/{report.id}", json={"name": "Q3"}, headers=headers)
    assert renamed.status_code == 200, renamed.text


# -------------------------------------------------------------------- guests


@pytest.fixture()
def guest_api(auth_api, monkeypatch):
    monkeypatch.setenv("GUEST_ACCESS_ENABLED", "true")
    get_settings.cache_clear()
    return auth_api


def _guest_cookie(client) -> str:
    response = client.post("/guest/session")
    assert response.status_code == 201, response.text
    token = response.cookies.get("souly_guest")
    assert token
    client.cookies.clear()
    return token


def test_guest_is_not_an_account_and_cannot_use_account_routes(guest_api, db_session):
    token = _guest_cookie(guest_api)
    cookies = {"souly_guest": token}
    me = guest_api.get("/auth/me", cookies=cookies)
    assert me.status_code == 200 and me.json()["authenticated"] is False
    assert guest_api.get("/workspaces", cookies=cookies).status_code == 401
    created = guest_api.post("/workspaces", json={"name": "Mine"}, cookies=cookies)
    assert created.status_code == 401
    assert guest_api.get("/datasets", cookies=cookies).status_code == 200


def test_guest_cannot_see_account_data(guest_api, db_session):
    alice, alice_ws, _ = _signed_in(guest_api, db_session)
    dataset, report = _seed_dataset(db_session, alice, alice_ws)
    cookies = {"souly_guest": _guest_cookie(guest_api)}
    assert guest_api.get("/datasets", cookies=cookies).json()["datasets"] == []
    assert guest_api.get(f"/datasets/{dataset.id}", cookies=cookies).status_code == 404
    assert guest_api.get(f"/reports/{report.id}", cookies=cookies).status_code in (403, 404)
    # A guest cannot borrow a workspace by naming it.
    named = guest_api.get("/datasets", cookies=cookies, headers={"X-Workspace-Id": str(alice_ws)})
    assert named.json()["datasets"] == []


def test_invalid_bearer_never_falls_back_to_guest(guest_api):
    cookies = {"souly_guest": _guest_cookie(guest_api)}
    bad = guest_api.get("/datasets", cookies=cookies, headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401
    flagged = guest_api.get("/datasets", cookies=cookies, headers={"x-souly-auth-error": "1"})
    assert flagged.status_code == 401


def test_guest_session_is_reused_on_reload_and_expired_sessions_fail(guest_api, db_session):
    from app.models import GuestSession

    token = _guest_cookie(guest_api)
    again = guest_api.post("/guest/session", cookies={"souly_guest": token})
    assert again.status_code == 201
    assert again.cookies.get("souly_guest") == token
    guest_api.cookies.clear()
    assert db_session.query(GuestSession).count() == 1

    session = db_session.query(GuestSession).one()
    past = datetime.now(timezone.utc) - timedelta(seconds=5)
    session.idle_expires_at = past
    session.expires_at = past
    db_session.commit()
    expired = guest_api.get("/datasets", cookies={"souly_guest": token})
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] in ("GUEST_SESSION_EXPIRED", "GUEST_SESSION_REQUIRED")
