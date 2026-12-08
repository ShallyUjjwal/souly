"""Application identity/workspace sync and membership resolution."""

from __future__ import annotations

import uuid

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import AuthContext
from app.models.identity import User, Workspace, WorkspaceMember
from app.utils.errors import SoulyError, ValidationFailedError

_DEFAULT_BOOTSTRAP_EMAIL = "legacy-owner@souly.local"
_ROLE_RANK = {"viewer": 0, "editor": 1, "admin": 2, "owner": 3}


def _normalise_email(email: str) -> str:
    return email.strip().lower()


def _workspace_slug(name: str) -> str:
    base = "".join(ch.lower() if ch.isalnum() else "-" for ch in name).strip("-")
    base = base[:60] or "workspace"
    return f"{base}-{uuid.uuid4().hex[:8]}"


def normalise_email(email: str) -> str:
    return _normalise_email(email)


def find_user_by_email(db: Session, email: str) -> User | None:
    """Case-insensitive lookup; existing account IDs and ownership are untouched."""
    normalised = _normalise_email(email)
    if not normalised:
        return None
    return (
        db.query(User)
        .filter(func.lower(User.email) == normalised)
        .one_or_none()
    )


def ensure_personal_workspace(db: Session, user: User) -> Workspace:
    membership = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.user_id == user.id)
        .order_by(WorkspaceMember.created_at)
        .first()
    )
    if membership is not None:
        return membership.workspace

    name = (
        f"{user.display_name}'s Workspace"
        if user.display_name
        else f"{user.email.split('@', 1)[0]}'s Workspace"
    )
    workspace = Workspace(
        name=name[:255],
        slug=_workspace_slug(name),
        created_by_user_id=user.id,
    )
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
    db.flush()
    return workspace


def resolve_context(
    db: Session,
    *,
    user_id: uuid.UUID,
    workspace_header: str | None,
) -> AuthContext:
    """Load an already-authenticated application user and their membership.

    Authentication never provisions identity here: registration is the only
    place that creates a user/workspace, so a token cannot silently create a
    second account or claim an existing one by email.
    """
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise SoulyError(
            code="UNAUTHORIZED",
            message="This account is not available.",
            status_code=401,
        )

    memberships = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.user_id == user.id)
        .order_by(WorkspaceMember.created_at)
        .all()
    )
    if not memberships:  # defensive: ensure_personal_workspace always creates one
        raise SoulyError(
            code="WORKSPACE_ACCESS_DENIED",
            message="No workspace is available for this account.",
            status_code=403,
        )

    selected = None
    if workspace_header:
        try:
            requested = uuid.UUID(workspace_header)
        except ValueError as exc:
            raise ValidationFailedError(
                code="INVALID_WORKSPACE",
                message="The selected workspace is invalid.",
            ) from exc
        selected = next((m for m in memberships if m.workspace_id == requested), None)
        if selected is None:
            # Do not reveal whether the workspace exists.
            raise SoulyError(
                code="WORKSPACE_ACCESS_DENIED",
                message="You do not have access to that workspace.",
                status_code=403,
            )
    else:
        selected = memberships[0]

    workspace = db.get(Workspace, selected.workspace_id)
    if workspace is None:
        raise SoulyError(
            code="WORKSPACE_ACCESS_DENIED",
            message="The selected workspace is not available.",
            status_code=403,
        )
    return AuthContext(
        user=user,
        workspace=workspace,
        role=selected.role,
        authenticated=True,
    )


def list_workspaces(db: Session, user: User) -> list[tuple[Workspace, str]]:
    rows = (
        db.query(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .filter(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at)
        .all()
    )
    return [(workspace, role) for workspace, role in rows]


def create_workspace(db: Session, user: User, name: str) -> tuple[Workspace, str]:
    name = name.strip()
    if not name:
        raise ValidationFailedError(
            code="INVALID_WORKSPACE",
            message="A workspace name is required.",
        )
    workspace = Workspace(
        name=name[:255],
        slug=_workspace_slug(name),
        created_by_user_id=user.id,
    )
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
    db.commit()
    db.refresh(workspace)
    return workspace, "owner"


def get_membership(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> WorkspaceMember | None:
    return (
        db.query(WorkspaceMember)
        .filter(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
        .one_or_none()
    )


def list_members(db: Session, workspace_id: uuid.UUID) -> list[WorkspaceMember]:
    return (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.created_at)
        .all()
    )


def update_member_role(
    db: Session,
    workspace_id: uuid.UUID,
    member_user_id: uuid.UUID,
    role: str,
    *,
    actor_role: str,
) -> WorkspaceMember:
    if role not in ("owner", "admin", "editor", "viewer"):
        raise ValidationFailedError(code="INVALID_ROLE", message="That workspace role is not valid.")
    member = get_membership(db, workspace_id, member_user_id)
    if member is None:
        raise SoulyError(
            code="MEMBER_NOT_FOUND",
            message="That user is not a member of this workspace.",
            status_code=404,
        )
    if member.role == role:
        return member

    # Role management is not a flat "admin can do anything" capability.
    # Only an owner may grant/revoke owner or admin, and only an owner may
    # modify an existing owner/admin. Without this, an admin could promote
    # themselves to owner and bypass the final ownership boundary.
    actor_rank = _ROLE_RANK.get(actor_role, -1)
    if member.role in ("owner", "admin") and actor_rank < _ROLE_RANK["owner"]:
        raise SoulyError(
            code="FORBIDDEN",
            message="Only a workspace owner can change an owner or admin role.",
            status_code=403,
        )
    if role in ("owner", "admin") and actor_rank < _ROLE_RANK["owner"]:
        raise SoulyError(
            code="FORBIDDEN",
            message="Only a workspace owner can grant owner or admin access.",
            status_code=403,
        )
    if member.role == "owner" and role != "owner":
        owners = (
            db.query(WorkspaceMember)
            .filter(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.role == "owner")
            .count()
        )
        if owners <= 1:
            raise ValidationFailedError(
                code="LAST_OWNER",
                message="A workspace must keep at least one owner.",
            )
    member.role = role
    db.commit()
    db.refresh(member)
    return member


def bootstrap_email() -> str:
    """Email used by migration 0016 when no explicit bootstrap owner is set."""
    from app.config import get_settings

    return _normalise_email(get_settings().bootstrap_owner_email) or _DEFAULT_BOOTSTRAP_EMAIL
