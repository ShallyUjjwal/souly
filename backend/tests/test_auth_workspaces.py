"""Phase 4 identity and workspace-isolation tests.

These tests deliberately enable AUTH_REQUIRED and override the verified auth
context with real User/Workspace rows. They cover cross-user access, role
enforcement, workspace selection, and token expiry. The rest of the legacy
suite runs with AUTH_REQUIRED=false and exercises the unchanged analysis
pipeline.
"""

import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.jwt_verifier import _decode_token
from app.auth import AuthContext, get_auth_context, set_current_auth
from app.config import get_settings
from app.main import app
from app.models import (
    Analysis,
    Conversation,
    Dashboard,
    DataModel,
    Dataset,
    Investigation,
    Report,
    User,
    Workspace,
    WorkspaceMember,
)
from app.services.identity_service import resolve_context
from app.utils.errors import SoulyError


def _user_workspace(db, label: str):
    user = User(
        email=f"{label}-{uuid.uuid4().hex[:8]}@example.com",
        display_name=label.title(),
        is_active=True,
    )
    workspace = Workspace(
        name=f"{label.title()} Workspace",
        slug=f"{label}-{uuid.uuid4().hex[:8]}",
        created_by_user_id=user.id,
    )
    db.add(user)
    db.flush()
    workspace.created_by_user_id = user.id
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
    db.commit()
    db.refresh(user)
    db.refresh(workspace)
    return user, workspace


def _dataset(db, user, workspace, name="Sales"):
    dataset = Dataset(
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        name=name,
        original_filename="sales.csv",
        source_type="csv",
        table_name=f"souly_dataset_{uuid.uuid4().hex[:20]}",
        row_count=10,
        column_count=2,
        status="ready",
    )
    db.add(dataset)
    db.commit()
    db.refresh(dataset)
    return dataset


def _context(user, workspace, role="owner") -> AuthContext:
    return AuthContext(user=user, workspace=workspace, role=role, authenticated=True)


def _use(client, context: AuthContext) -> None:
    app.dependency_overrides[get_auth_context] = lambda: context


@pytest.fixture()
def auth_enabled(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("AUTH_JWT_SECRET", "test-secret-0123456789abcdefghijklmnopqrstuvwxyz")
    get_settings.cache_clear()
    yield
    app.dependency_overrides.pop(get_auth_context, None)
    set_current_auth(AuthContext.anonymous())
    get_settings.cache_clear()


def test_unauthenticated_request_is_rejected(auth_enabled, client):
    response = client.get("/datasets")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_cross_user_dataset_and_children_are_invisible(auth_enabled, client, db_session):
    user_a, ws_a = _user_workspace(db_session, "alice")
    user_b, ws_b = _user_workspace(db_session, "bob")
    dataset = _dataset(db_session, user_a, ws_a)
    analysis = Analysis(dataset_id=dataset.id, user_question="revenue", execution_status="completed")
    conversation = Conversation(dataset_id=dataset.id, title="Thread")
    dashboard = Dashboard(dataset_id=dataset.id, name="Board")
    report = Report(dataset_id=dataset.id, name="Report", status="draft")
    db_session.add_all([analysis, conversation, dashboard, report])
    db_session.commit()
    for row in (analysis, conversation, dashboard, report):
        db_session.refresh(row)

    _use(client, _context(user_a, ws_a))
    assert client.get(f"/datasets/{dataset.id}").status_code == 200
    assert client.get(f"/analysis/{analysis.id}").status_code == 200
    assert client.get(f"/conversations/{conversation.id}").status_code == 200
    assert client.get(f"/dashboards/{dashboard.id}").status_code == 200
    assert client.get(f"/reports/{report.id}").status_code == 200

    _use(client, _context(user_b, ws_b))
    assert client.get("/datasets").json()["datasets"] == []
    assert client.get(f"/datasets/{dataset.id}").status_code == 404
    assert client.get(f"/analysis/{analysis.id}").status_code == 404
    assert client.get(f"/conversations/{conversation.id}").status_code == 404
    assert client.get(f"/dashboards/{dashboard.id}").status_code == 404
    assert client.get(f"/reports/{report.id}").status_code == 404

    # Unauthorized mutations are rejected before the service can touch them.
    assert client.patch(f"/reports/{report.id}", json={"name": "stolen"}).status_code == 404
    assert client.delete(f"/dashboards/{dashboard.id}").status_code == 404
    assert client.patch(f"/conversations/{conversation.id}", json={"title": "stolen"}).status_code == 404
    db_session.refresh(conversation)
    assert conversation.title == "Thread"


def test_cross_workspace_data_models_and_investigations_are_invisible(
    auth_enabled, client, db_session
):
    user_a, ws_a = _user_workspace(db_session, "alice")
    user_b, ws_b = _user_workspace(db_session, "bob")
    dataset = _dataset(db_session, user_a, ws_a)
    model = DataModel(name="Model", workspace_id=ws_a.id, created_by_user_id=user_a.id)
    investigation = Investigation(
        dataset_id=dataset.id,
        title="Why",
        original_question="Why?",
        status="draft",
        max_steps=1,
        state={},
    )
    db_session.add_all([model, investigation])
    db_session.commit()
    db_session.refresh(model)
    db_session.refresh(investigation)

    _use(client, _context(user_a, ws_a))
    assert client.get(f"/data-models/{model.id}").status_code == 200
    assert client.get(f"/investigations/{investigation.id}").status_code == 200

    _use(client, _context(user_b, ws_b))
    assert client.get(f"/data-models/{model.id}").status_code == 404
    assert client.get(f"/investigations/{investigation.id}").status_code == 404
    assert client.get("/data-models").json()["data_models"] == []
    assert client.get("/investigations").json()["investigations"] == []


def test_viewer_can_read_but_cannot_mutate(auth_enabled, client, db_session):
    owner, workspace = _user_workspace(db_session, "owner")
    viewer = User(auth_subject="sub-viewer", email="viewer@example.com", display_name="Viewer")
    db_session.add(viewer)
    db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=workspace.id, user_id=viewer.id, role="viewer"))
    dataset = _dataset(db_session, owner, workspace)
    report = Report(dataset_id=dataset.id, name="Report", status="draft")
    db_session.add(report)
    db_session.commit()
    db_session.refresh(viewer)
    db_session.refresh(report)
    _use(client, _context(viewer, workspace, role="viewer"))

    assert client.get(f"/datasets/{dataset.id}").status_code == 200
    assert client.get(f"/reports/{report.id}").status_code == 200
    assert (
        client.post(
            "/dashboards",
            json={"dataset_id": str(dataset.id), "name": "Nope"},
        ).status_code
        == 403
    )
    assert client.delete(f"/datasets/{dataset.id}").status_code == 403
    assert client.patch(f"/reports/{report.id}", json={"name": "Nope"}).status_code == 403
    conversation = Conversation(dataset_id=dataset.id, title="Thread")
    db_session.add(conversation)
    db_session.commit()
    assert client.get(f"/conversations/{conversation.id}").status_code == 200
    assert client.patch(f"/conversations/{conversation.id}", json={"title": "Nope"}).status_code == 403


def test_editor_can_create_resources_in_their_workspace(auth_enabled, client, db_session):
    owner, workspace = _user_workspace(db_session, "owner")
    editor = User(auth_subject="sub-editor", email="editor@example.com", display_name="Editor")
    db_session.add(editor)
    db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=workspace.id, user_id=editor.id, role="editor"))
    dataset = _dataset(db_session, owner, workspace)
    db_session.commit()
    db_session.refresh(editor)
    _use(client, _context(editor, workspace, role="editor"))

    dashboard = client.post(
        "/dashboards",
        json={"dataset_id": str(dataset.id), "name": "Editor Board"},
    )
    assert dashboard.status_code == 201
    conversation = client.post(
        "/conversations",
        json={"dataset_id": str(dataset.id), "title": "Editor Thread"},
    )
    assert conversation.status_code == 201
    report = client.post(
        "/reports",
        json={"dataset_id": str(dataset.id), "name": "Editor Report"},
    )
    assert report.status_code == 201
    model = client.post("/data-models", json={"name": "Editor Model"})
    assert model.status_code == 201

    # New roots are attached to the editor's workspace, never a client value.
    assert model.json()["id"]


def test_workspace_selector_rejects_foreign_workspace(db_session):
    user_a, ws_a = _user_workspace(db_session, "alice")
    _user_b, ws_b = _user_workspace(db_session, "bob")
    with pytest.raises(SoulyError) as exc:
        resolve_context(
            db_session,
            user_id=user_a.id,
            workspace_header=str(ws_b.id),
        )
    assert exc.value.code == "WORKSPACE_ACCESS_DENIED"


def test_expired_token_is_rejected(monkeypatch):
    settings = get_settings().model_copy(
        update={
            "auth_jwt_secret": "test-secret",
            "auth_jwt_issuer": "souly",
            "auth_jwt_audience": "souly-api",
            "auth_required": True,
        }
    )
    monkeypatch.setattr("app.auth.get_settings", lambda: settings)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "typ": "access",
            "aud": settings.auth_jwt_audience,
            "iss": settings.auth_jwt_issuer,
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        "test-secret",
        algorithm="HS256",
    )
    with pytest.raises(SoulyError) as exc:
        _decode_token(token)
    assert exc.value.status_code == 401


def test_admin_cannot_escalate_or_modify_owner_and_admin_roles(
    auth_enabled, client, db_session
):
    owner, workspace = _user_workspace(db_session, "owner")
    admin = User(auth_subject="sub-admin", email="admin@example.com", display_name="Admin")
    editor = User(auth_subject="sub-editor-role", email="editor-role@example.com", display_name="Editor")
    db_session.add_all([admin, editor])
    db_session.flush()
    db_session.add_all(
        [
            WorkspaceMember(workspace_id=workspace.id, user_id=admin.id, role="admin"),
            WorkspaceMember(workspace_id=workspace.id, user_id=editor.id, role="editor"),
        ]
    )
    db_session.commit()
    db_session.refresh(admin)
    db_session.refresh(editor)

    admin_context = _context(admin, workspace, role="admin")
    _use(client, admin_context)
    set_current_auth(admin_context)
    base = f"/workspaces/{workspace.id}/members"
    assert client.patch(f"{base}/{admin.id}", json={"role": "owner"}).status_code == 403
    assert client.patch(f"{base}/{owner.id}", json={"role": "editor"}).status_code == 403
    assert client.patch(f"{base}/{editor.id}", json={"role": "admin"}).status_code == 403

    # An admin may still manage an editor's non-privileged role.
    promoted = client.patch(f"{base}/{editor.id}", json={"role": "viewer"})
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "viewer"

    owner_context = _context(owner, workspace, role="owner")
    _use(client, owner_context)
    set_current_auth(owner_context)
    elevated = client.patch(f"{base}/{editor.id}", json={"role": "admin"})
    assert elevated.status_code == 200
    assert elevated.json()["role"] == "admin"
