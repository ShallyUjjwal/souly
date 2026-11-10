"""Users, workspaces, and workspace membership (Phase 4).

Identity is verified by the auth layer from a Supabase access token. These
rows are the application's own authorization source of truth: a user may only
touch resources whose root dataset/data model belongs to a workspace they are
a member of. A client-supplied user id is never trusted.
"""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    pass

WORKSPACE_ROLES = ("owner", "admin", "editor", "viewer")


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An application user, linked to an external identity-provider subject."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        Index("ix_users_auth_subject", "auth_subject"),
    )

    # Supabase `sub` claim. Null only for the legacy/bootstrap owner row created
    # by migration 0016; the first login with the matching email binds it.
    auth_subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    memberships: Mapped[list["WorkspaceMember"]] = relationship(
        "WorkspaceMember",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"User(id={self.id!r}, email={self.email!r})"


class Workspace(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The tenant boundary for every private business resource."""

    __tablename__ = "workspaces"
    __table_args__ = (UniqueConstraint("slug", name="uq_workspaces_slug"),)

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    members: Mapped[list["WorkspaceMember"]] = relationship(
        "WorkspaceMember",
        back_populates="workspace",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"Workspace(id={self.id!r}, name={self.name!r})"


class WorkspaceMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A user's role in one workspace. Exactly one row per user/workspace."""

    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_user"),
        CheckConstraint(f"role IN {WORKSPACE_ROLES}", name="ck_workspace_members_role"),
        Index("ix_workspace_members_user_id", "user_id"),
        Index("ix_workspace_members_workspace_id", "workspace_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="viewer")

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="members")
    user: Mapped["User"] = relationship("User", back_populates="memberships")

    def __repr__(self) -> str:  # pragma: no cover
        return f"WorkspaceMember(workspace_id={self.workspace_id!r}, user_id={self.user_id!r}, role={self.role!r})"
