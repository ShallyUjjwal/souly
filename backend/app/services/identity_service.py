"""Application identity/workspace sync and membership resolution."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.auth import AuthContext
from app.models.identity import User, Workspace, WorkspaceMember
from app.utils.errors import SoulyError, ValidationFailedError

_DEFAULT_BOOTSTRAP_EMAIL = "legacy-owner@souly.local"


def _normalise_email(email: str) -> str:
    return email.strip().lower()


def _workspace_slug(name: str) -> str:
    base = "".join(ch.lower() if ch.isalnum() else "-" for ch in name).strip("-")
    base = base[:60] or "workspace"
    return f"{base}-{uuid.uuid4().hex[:8]}"


def get_or_create_user(
    db: Session,
    *,
    subject: str,
    email: str,
    display_name: str | None,
) -> User:
    """Find the user by provider subject, or claim a matching legacy row.

    The legacy row created by migration 0016 has auth_subject=NULL and is
    matched by email exactly once. This is what preserves existing data for
    the bootstrap owner without allowing arbitrary email matching later.
    """
    email = _normalise_email(email) or f"{subject}@users.local"
    user = db.query(User).filter(User.auth_subject == subject).one_or_none()
    if user is None:
        user = (
            db.query(User)
            .filter(User.auth_subject.is_(None), User.email == email)
            .one_or_none()
        )
    if user is None:
        user = User(
            auth_subject=subject,
            email=email,
            display_name=display_name,
        )
        db.add(user)
    else:
        user.auth_subject = subject
        if display_name:
            user.display_name = display_name
        if user.email != email:
            user.email = email
    db.flush()
    return user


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
    subject: str,
    email: str,
    display_name: str | None,
    workspace_header: str | None,
) -> AuthContext:
    user = get_or_create_user(db, subject=subject, email=email, display_name=display_name)
    ensure_personal_workspace(db, user)
    db.commit()
    db.refresh(user)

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
