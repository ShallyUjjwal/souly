"""Application-owned authentication and workspace endpoints.

These routes never accept a user id from the client. The current identity is
always the verified Souly token subject; workspace membership is checked
against the application database.
"""

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app import auth_service
from app.auth import AuthContext, get_auth_context, set_current_auth
from app.auth_rate_limit import auth_rate_limit
from app.auth_tokens import now, revoke_refresh_token, rotate_refresh_token
from app.config import get_settings
from app.dependencies import get_db, require_api_key
from app.models.identity import User
from app.schemas.identity import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MeResponse,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    SessionResponse,
    StatusResponse,
    TokenPairResponse,
    VerificationPendingResponse,
    VerifyEmailRequest,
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


def _me(db: Session, context: AuthContext) -> MeResponse:
    if not context.authenticated or context.user is None:
        return MeResponse(authenticated=False)
    return MeResponse(
        authenticated=True,
        id=context.user.id,
        email=context.user.email,
        display_name=context.user.display_name,
        email_verified=context.user.email_verified_at is not None,
        current_workspace_id=context.workspace_id,
        role=context.role,
        workspaces=_workspace_entries(db, context),
    )


def _session_response(
    db: Session,
    *,
    user: User,
    access_token: str,
    refresh_token: str,
) -> SessionResponse:
    context = identity_service.resolve_context(
        db,
        user_id=user.id,
        workspace_header=None,
    )
    settings = get_settings()
    return SessionResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.auth_access_token_minutes * 60,
        refresh_expires_in=settings.auth_refresh_token_days * 86400,
        user=_me(db, context),
    )


@router.post(
    "/register",
    response_model=SessionResponse | VerificationPendingResponse,
    status_code=201,
    dependencies=[Depends(auth_rate_limit("register"))],
)
def register(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> SessionResponse | VerificationPendingResponse:
    user, access, refresh = auth_service.register_user(
        db,
        email=str(payload.email),
        password=payload.password,
        display_name=payload.display_name,
    )
    if access is None or refresh is None:
        # AUTH_REQUIRE_EMAIL_VERIFICATION: account created, no session yet.
        response.status_code = 202
        return VerificationPendingResponse(email=user.email)
    return _session_response(db, user=user, access_token=access, refresh_token=refresh)


@router.post(
    "/login",
    response_model=SessionResponse,
    dependencies=[Depends(auth_rate_limit("login"))],
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> SessionResponse:
    user, access, refresh = auth_service.login_user(
        db,
        email=str(payload.email),
        password=payload.password,
    )
    return _session_response(db, user=user, access_token=access, refresh_token=refresh)


@router.post(
    "/refresh",
    response_model=TokenPairResponse,
    dependencies=[Depends(auth_rate_limit("refresh"))],
)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenPairResponse:
    access, refresh_token, session, _user = rotate_refresh_token(db, payload.refresh_token)
    return TokenPairResponse(
        access_token=access,
        refresh_token=refresh_token,
        expires_in=get_settings().auth_access_token_minutes * 60,
        refresh_expires_in=max(0, int((session.expires_at - now()).total_seconds())),
    )


@router.post("/logout", status_code=204)
def logout(payload: LogoutRequest, db: Session = Depends(get_db)) -> Response:
    revoke_refresh_token(db, payload.refresh_token)
    return Response(status_code=204)


@router.post(
    "/forgot-password",
    response_model=StatusResponse,
    status_code=202,
    dependencies=[Depends(auth_rate_limit("forgot-password"))],
)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> StatusResponse:
    auth_service.request_password_reset(db, email=str(payload.email))
    return StatusResponse(status="ok")


@router.post(
    "/reset-password",
    response_model=StatusResponse,
    dependencies=[Depends(auth_rate_limit("reset-password"))],
)
def reset_password(
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
) -> StatusResponse:
    auth_service.reset_password(
        db,
        token=payload.token,
        new_password=payload.new_password,
    )
    return StatusResponse(status="ok")


@router.post(
    "/verify-email",
    response_model=StatusResponse,
    dependencies=[Depends(auth_rate_limit("verify-email"))],
)
def verify_email(
    payload: VerifyEmailRequest,
    db: Session = Depends(get_db),
) -> StatusResponse:
    auth_service.verify_email(db, token=payload.token)
    return StatusResponse(status="ok")


@router.post(
    "/resend-verification",
    response_model=StatusResponse,
    status_code=202,
    dependencies=[Depends(auth_rate_limit("resend-verification"))],
)
def resend_verification(
    payload: ResendVerificationRequest,
    db: Session = Depends(get_db),
) -> StatusResponse:
    auth_service.resend_verification(db, email=str(payload.email))
    return StatusResponse(status="ok")


@router.get("/me", response_model=MeResponse)
def me(
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MeResponse:
    return _me(db, context)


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
    return _me(db, context)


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
    # get_auth_context is a sync dependency, so FastAPI ran it in a worker
    # thread and its contextvar write did not reach this handler's context.
    # assert_workspace_access reads that contextvar: bind it explicitly here.
    set_current_auth(context)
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
    # get_auth_context is a sync dependency, so FastAPI ran it in a worker
    # thread and its contextvar write did not reach this handler's context.
    # assert_workspace_access reads that contextvar: bind it explicitly here.
    set_current_auth(context)
    assert_workspace_access(db, workspace_id, "admin")
    member = identity_service.update_member_role(
        db,
        workspace_id,
        member_user_id,
        payload.role,
        actor_role=context.role or "",
    )
    return WorkspaceMemberEntry(
        user_id=member.user_id,
        email=member.user.email,
        display_name=member.user.display_name,
        role=member.role,
    )
