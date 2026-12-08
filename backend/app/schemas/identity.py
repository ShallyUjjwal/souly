"""Authentication, profile and workspace API contracts."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

WorkspaceRole = Literal["owner", "admin", "editor", "viewer"]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    display_name: str | None = Field(default=None, max_length=255)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=512)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=512)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=512)
    new_password: str = Field(min_length=12, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=20, max_length=2048)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class VerificationPendingResponse(BaseModel):
    """Registration succeeded but no session is issued until the email is verified."""

    status: Literal["verification_required"] = "verification_required"
    email: str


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
    email_verified: bool | None = None
    current_workspace_id: uuid.UUID | None = None
    role: WorkspaceRole | None = None
    workspaces: list[WorkspaceEntry] = []


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    # Seconds until the refresh token (and its session) expires. The BFF uses
    # it as the HttpOnly refresh cookie's Max-Age.
    refresh_expires_in: int | None = None


class SessionResponse(TokenPairResponse):
    user: MeResponse


class StatusResponse(BaseModel):
    status: str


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
