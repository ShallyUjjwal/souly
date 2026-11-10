"""Authenticated profile and workspace endpoints.

These routes never accept a user id from the client. The current identity is
always the verified token subject; workspace membership is checked against the
application database.
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context
from app.dependencies import get_db, require_api_key
from app.schemas.identity import (
    MeResponse,
    ProfileUpdate,
    WorkspaceCreate,
    WorkspaceEntry,
    WorkspaceListResponse,
    WorkspaceMemberEntry,
    WorkspaceMemberListResponse,
    WorkspaceMemberUpdate,
)
from app.services import identity_service
from app.utils.errors import SoulyError

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    dependencies=[Depends(require_api_key)],
)
workspaces_router = APIRouter(
    prefix="/workspaces",
    tags=["workspaces"],
    dependencies=[Depends(require_api_key)],
)


def _require_user(context: AuthContext):
    if not context.authenticated or context.user is None:
        raise SoulyError(
            code="UNAUTHORIZED",
            message="A valid sign-in is required.",
            status_code=401,
        )
    return context.user


def _workspace_entries(db: Session, context: AuthContext) -> list[WorkspaceEntry]:
    user = _require_user(context)
    return [
        WorkspaceEntry(
            id=workspace.id,
            name=workspace.name,
            slug=workspace.slug,
            role=role,
            created_at=workspace.created_at,
        )
        for workspace, role in identity_service.list_workspaces(db, user)
    ]


@router.get("/me", response_model=MeResponse)
def me(
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MeResponse:
    if not context.authenticated or context.user is None:
        return MeResponse(authenticated=False)
    return MeResponse(
        authenticated=True,
        id=context.user.id,
        email=context.user.email,
        display_name=context.user.display_name,
        current_workspace_id=context.workspace_id,
        role=context.role,
        workspaces=_workspace_entries(db, context),
    )


@router.patch("/me", response_model=MeResponse)
def update_me(
    payload: ProfileUpdate,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MeResponse:
    user = _require_user(context)
    user.display_name = payload.display_name.strip()
    db.commit()
    db.refresh(user)
    return MeResponse(
        authenticated=True,
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        current_workspace_id=context.workspace_id,
        role=context.role,
        workspaces=_workspace_entries(db, context),
    )


@workspaces_router.get("", response_model=WorkspaceListResponse)
def list_workspaces(
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceListResponse:
    return WorkspaceListResponse(workspaces=_workspace_entries(db, context))


@workspaces_router.post("", response_model=WorkspaceEntry, status_code=201)
def create_workspace(
    payload: WorkspaceCreate,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceEntry:
    user = _require_user(context)
    workspace, role = identity_service.create_workspace(db, user, payload.name)
    return WorkspaceEntry(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        role=role,
        created_at=workspace.created_at,
    )


@workspaces_router.get("/{workspace_id}/members", response_model=WorkspaceMemberListResponse)
def list_members(
    workspace_id: uuid.UUID,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceMemberListResponse:
    from app.authorization import assert_workspace_access

    _require_user(context)
    assert_workspace_access(db, workspace_id, "admin")
    return WorkspaceMemberListResponse(
        members=[
            WorkspaceMemberEntry(
                user_id=member.user_id,
                email=member.user.email,
                display_name=member.user.display_name,
                role=member.role,
            )
            for member in identity_service.list_members(db, workspace_id)
        ]
    )


@workspaces_router.patch(
    "/{workspace_id}/members/{member_user_id}",
    response_model=WorkspaceMemberEntry,
)
def update_member(
    workspace_id: uuid.UUID,
    member_user_id: uuid.UUID,
    payload: WorkspaceMemberUpdate,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceMemberEntry:
    from app.authorization import assert_workspace_access

    _require_user(context)
    assert_workspace_access(db, workspace_id, "admin")
    member = identity_service.update_member_role(db, workspace_id, member_user_id, payload.role)
    return WorkspaceMemberEntry(
        user_id=member.user_id,
        email=member.user.email,
        display_name=member.user.display_name,
        role=member.role,
    )
