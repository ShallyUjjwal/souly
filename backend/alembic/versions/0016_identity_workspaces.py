"""Users, workspaces, membership and root-resource ownership (Phase 4).

Revision ID: 0016_identity_workspaces
Revises: 0015_investigation_workspace
Create Date: 2026-11-10

Additive and data-preserving:
- creates users/workspaces/workspace_members;
- adds nullable workspace_id/created_by_user_id to datasets and data_models;
- creates a legacy owner + workspace and backfills every existing root row;
- verifies that no existing dataset/data_model is left unowned.

The columns remain nullable at the database level for pre-auth/test fixtures;
the application refuses to serve an unowned row when AUTH_REQUIRED is true.
"""

from __future__ import annotations

import os
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0016_identity_workspaces"
down_revision: Union[str, None] = "0015_investigation_workspace"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_USER_ID = uuid.UUID("b0000000-0000-4000-8000-000000000001")
LEGACY_WORKSPACE_ID = uuid.UUID("b0000000-0000-4000-8000-000000000002")


def _bootstrap_email() -> str:
    value = os.getenv("SOULY_BOOTSTRAP_OWNER_EMAIL", "legacy-owner@souly.local")
    return (value or "legacy-owner@souly.local").strip().lower()


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("auth_subject", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_auth_subject", "users", ["auth_subject"])

    op.create_table(
        "workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("slug", name="uq_workspaces_slug"),
    )

    op.create_table(
        "workspace_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="viewer"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_user"),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'editor', 'viewer')",
            name="ck_workspace_members_role",
        ),
    )
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"])
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"])

    for table in ("datasets", "data_models"):
        op.add_column(
            table,
            sa.Column(
                "workspace_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=True,
            ),
        )
        op.add_column(
            table,
            sa.Column(
                "created_by_user_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )
        op.create_index(f"ix_{table}_workspace_id", table, ["workspace_id"])

    # Data-preserving backfill: one legacy owner/workspace receives all
    # pre-Phase-4 roots. Set SOULY_BOOTSTRAP_OWNER_EMAIL before this migration
    # to bind the owner row to a real Supabase account on first login.
    email = _bootstrap_email()
    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            INSERT INTO users (id, auth_subject, email, display_name)
            VALUES (:id, NULL, :email, 'Legacy Owner')
            ON CONFLICT (id) DO NOTHING
            """
        ),
        {"id": LEGACY_USER_ID, "email": email},
    )
    connection.execute(
        sa.text(
            """
            INSERT INTO workspaces (id, name, slug, created_by_user_id)
            VALUES (:id, 'Legacy Workspace', 'legacy', :owner_id)
            ON CONFLICT (id) DO NOTHING
            """
        ),
        {"id": LEGACY_WORKSPACE_ID, "owner_id": LEGACY_USER_ID},
    )
    connection.execute(
        sa.text(
            """
            INSERT INTO workspace_members (id, workspace_id, user_id, role)
            VALUES (:id, :workspace_id, :user_id, 'owner')
            ON CONFLICT (workspace_id, user_id) DO NOTHING
            """
        ),
        {
            "id": uuid.uuid4(),
            "workspace_id": LEGACY_WORKSPACE_ID,
            "user_id": LEGACY_USER_ID,
        },
    )

    for table in ("datasets", "data_models"):
        connection.execute(
            sa.text(f"UPDATE {table} SET workspace_id = :workspace_id WHERE workspace_id IS NULL"),
            {"workspace_id": LEGACY_WORKSPACE_ID},
        )
        unowned = connection.execute(
            sa.text(f"SELECT COUNT(*) FROM {table} WHERE workspace_id IS NULL")
        ).scalar_one()
        if unowned:
            raise RuntimeError(f"Backfill left {unowned} unowned rows in {table}")


def downgrade() -> None:
    for table in ("datasets", "data_models"):
        op.drop_index(f"ix_{table}_workspace_id", table_name=table)
        op.drop_column(table, "created_by_user_id")
        op.drop_column(table, "workspace_id")
    op.drop_table("workspace_members")
    op.drop_table("workspaces")
    op.drop_index("ix_users_auth_subject", table_name="users")
    op.drop_table("users")
