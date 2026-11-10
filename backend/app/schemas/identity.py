"""Authentication, profile and workspace API contracts."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

WorkspaceRole = Literal["owner", "admin", "editor", "viewer"]


class WorkspaceEntry(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    role: WorkspaceRole
    created_at: datetime


class MeResponse(BaseModel):
    authenticated: bool
    id: uuid.UUID | None = None
    email: str | None = None
    display_name: str | None = None
    current_workspace_id: uuid.UUID | None = None
    role: WorkspaceRole | None = None
    workspaces: list[WorkspaceEntry] = []


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=255)


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class WorkspaceListResponse(BaseModel):
    workspaces: list[WorkspaceEntry]


class WorkspaceMemberEntry(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str | None = None
    role: WorkspaceRole


class WorkspaceMemberListResponse(BaseModel):
    members: list[WorkspaceMemberEntry]


class WorkspaceMemberUpdate(BaseModel):
    role: WorkspaceRole
