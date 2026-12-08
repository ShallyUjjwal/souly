"""Deny-by-default resource authorization.

Every private resource resolves to a workspace root:
- Dataset and DataModel carry workspace_id directly.
- Analysis, Conversation, Dashboard, and Investigation derive from their
  dataset/data model.
- Report derives from its dataset or data model; exports, shares, schedules
  and deliveries derive from their report.

The helpers return the resource only when the request's verified workspace
matches. Cross-workspace requests get the same not-found response as a missing
resource, so ids cannot be probed.
"""

from __future__ import annotations

import uuid

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.auth import AuthContext, current_auth, get_auth_context, set_current_auth
from app.database import get_db
from app.config import get_settings
from app.models import (
    Analysis,
    Conversation,
    Dashboard,
    DataModel,
    Dataset,
    Investigation,
    Report,
)
from app.utils.errors import NotFoundError, SoulyError

ROLE_RANK = {"viewer": 0, "editor": 1, "admin": 2, "owner": 3}


async def require_workspace_access(
    request: Request,
    db: Session = Depends(get_db),
    context: AuthContext = Depends(get_auth_context),
) -> None:
    """Authenticate the request and authorize every resource id in its path.

    This is installed as a router-level dependency, so a new endpoint that uses
    the normal path-parameter names cannot accidentally skip the ownership
    check. Create/list endpoints additionally pass their body ids/workspace to
    the service layer.
    """
    set_current_auth(context)
    if not get_settings().auth_required:
        return

    method = request.method.upper()
    minimum = "viewer" if method in ("GET", "HEAD", "OPTIONS") else "editor"
    params = request.path_params

    # Check the roots first. Nested ids are checked too where present, so an
    # analysis attached to a foreign report is rejected even if the report is
    # owned by the caller.
    if "dataset_id" in params:
        assert_dataset_access(db, params["dataset_id"], minimum)
    if "model_id" in params:
        assert_model_access(db, params["model_id"], minimum)
    if "report_id" in params:
        assert_report_access(db, params["report_id"], minimum)
    if "conversation_id" in params:
        assert_conversation_access(db, params["conversation_id"], minimum)
    if "dashboard_id" in params:
        assert_dashboard_access(db, params["dashboard_id"], minimum)
    if "analysis_id" in params:
        assert_analysis_access(db, params["analysis_id"], minimum)
    if "investigation_id" in params:
        assert_investigation_access(db, params["investigation_id"], minimum)


def _context() -> AuthContext:
    context = current_auth()
    # A guest is a valid principal: it owns datasets directly and has no
    # workspace. Demanding `authenticated` here would either reject every guest
    # request or force guest mode to disable authorization entirely.
    if context.guest_session is not None:
        return context
    if get_settings().auth_required and not context.authenticated:
        raise SoulyError(
            code="UNAUTHORIZED",
            message="A valid sign-in is required.",
            status_code=401,
        )
    return context


def current_workspace_id() -> uuid.UUID | None:
    context = _context()
    if context.guest_session is not None:
        return None
    if get_settings().auth_required and context.workspace_id is None:
        raise SoulyError(
            code="WORKSPACE_ACCESS_DENIED",
            message="No workspace is selected for this request.",
            status_code=403,
        )
    return context.workspace_id


def current_guest_session_id() -> uuid.UUID | None:
    """The guest owner for this request, from the verified cookie only."""
    return _context().guest_session_id


def is_guest_principal() -> bool:
    return _context().guest_session is not None


def require_account(feature: str = "This feature") -> None:
    """Registered-only surfaces fail honestly for a guest, with an actionable code.

    Used for workspace-level features (dashboards, reports, data models,
    investigations) whose list endpoints have no guest owner to filter by.
    """
    if is_guest_principal():
        raise SoulyError(
            code="ACCOUNT_REQUIRED",
            message=f"{feature} needs a Souly account. Create one to keep your work.",
            status_code=403,
        )


def require_role(minimum: str) -> None:
    """Enforce the role on the current workspace (no-op when auth is disabled).

    A guest acts as editor inside its own session only. Workspace administration
    (admin/owner) is never available to a guest.
    """
    context = _context()
    if context.guest_session is not None:
        if minimum in ("viewer", "editor"):
            return
        raise SoulyError(
            code="FORBIDDEN",
            message="That action needs a Souly account.",
            status_code=403,
        )
    if not get_settings().auth_required:
        return
    if context.role is None or ROLE_RANK.get(context.role, -1) < ROLE_RANK[minimum]:
        raise SoulyError(
            code="FORBIDDEN",
            message="Your workspace role does not allow this action.",
            status_code=403,
        )


def _workspace_matches(context: AuthContext, workspace_id: uuid.UUID | None) -> bool:
    # Guest data is never workspace data, regardless of the AUTH_REQUIRED mode.
    if context.guest_session is not None:
        return False
    if not get_settings().auth_required:
        return True
    return workspace_id is not None and workspace_id == context.workspace_id


def _guest_owns(context: AuthContext, dataset) -> bool:
    return (
        context.guest_session_id is not None
        and dataset.guest_session_id == context.guest_session_id
    )


def _not_found(code: str, message: str) -> NotFoundError:
    return NotFoundError(code=code, message=message)


def assert_workspace_access(
    db: Session,
    workspace_id: uuid.UUID,
    minimum: str = "viewer",
) -> None:
    """Check a requested workspace id against the current user's membership."""
    context = _context()
    if context.guest_session is not None:
        raise SoulyError(
            code="WORKSPACE_ACCESS_DENIED",
            message="Workspace features need a Souly account.",
            status_code=403,
        )
    if not get_settings().auth_required:
        return
    from app.services.identity_service import get_membership

    if context.user_id is None:
        raise SoulyError(code="UNAUTHORIZED", message="A valid sign-in is required.", status_code=401)
    member = get_membership(db, workspace_id, context.user_id)
    if member is None:
        raise SoulyError(
            code="WORKSPACE_ACCESS_DENIED",
            message="You do not have access to that workspace.",
            status_code=403,
        )
    if ROLE_RANK.get(member.role, -1) < ROLE_RANK[minimum]:
        raise SoulyError(
            code="FORBIDDEN",
            message="Your workspace role does not allow this action.",
            status_code=403,
        )


def assert_dataset_access(
    db: Session,
    dataset_id: uuid.UUID,
    minimum: str = "viewer",
) -> Dataset:
    context = _context()
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise _not_found("DATASET_NOT_FOUND", "The requested dataset does not exist.")
    if context.guest_session is not None:
        # Guest ownership is by session, and a foreign dataset is indistinguishable
        # from a missing one (404), exactly as for a foreign workspace.
        if not _guest_owns(context, dataset):
            raise _not_found("DATASET_NOT_FOUND", "The requested dataset does not exist.")
        require_role(minimum)
        return dataset
    if not _workspace_matches(context, dataset.workspace_id):
        raise _not_found("DATASET_NOT_FOUND", "The requested dataset does not exist.")
    require_role(minimum)
    return dataset


def assert_model_access(
    db: Session,
    model_id: uuid.UUID,
    minimum: str = "viewer",
) -> DataModel:
    context = _context()
    model = db.get(DataModel, model_id)
    if model is None or not _workspace_matches(context, model.workspace_id):
        raise _not_found("MODEL_NOT_FOUND", "This data model does not exist.")
    require_role(minimum)
    return model


def assert_analysis_access(
    db: Session,
    analysis_id: uuid.UUID,
    minimum: str = "viewer",
) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise _not_found("ANALYSIS_NOT_FOUND", "The requested analysis does not exist.")
    assert_dataset_access(db, analysis.dataset_id, minimum)
    return analysis


def assert_conversation_access(
    db: Session,
    conversation_id: uuid.UUID,
    minimum: str = "viewer",
) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise _not_found("CONVERSATION_NOT_FOUND", "Conversation not found.")
    assert_dataset_access(db, conversation.dataset_id, minimum)
    return conversation


def assert_dashboard_access(
    db: Session,
    dashboard_id: uuid.UUID,
    minimum: str = "viewer",
) -> Dashboard:
    dashboard = db.get(Dashboard, dashboard_id)
    if dashboard is None:
        raise _not_found("DASHBOARD_NOT_FOUND", "This dashboard does not exist.")
    assert_dataset_access(db, dashboard.dataset_id, minimum)
    return dashboard


def report_workspace_id(db: Session, report: Report) -> uuid.UUID | None:
    if report.dataset_id is not None:
        dataset = db.get(Dataset, report.dataset_id)
        return dataset.workspace_id if dataset is not None else None
    if report.data_model_id is not None:
        model = db.get(DataModel, report.data_model_id)
        return model.workspace_id if model is not None else None
    return None


def assert_report_access(
    db: Session,
    report_id: uuid.UUID,
    minimum: str = "viewer",
) -> Report:
    context = _context()
    report = db.get(Report, report_id)
    if report is None:
        raise _not_found("REPORT_NOT_FOUND", "This report does not exist.")
    workspace_id = report_workspace_id(db, report)
    if not _workspace_matches(context, workspace_id):
        raise _not_found("REPORT_NOT_FOUND", "This report does not exist.")
    require_role(minimum)
    return report


def assert_investigation_access(
    db: Session,
    investigation_id: uuid.UUID,
    minimum: str = "viewer",
) -> Investigation:
    context = _context()
    investigation = db.get(Investigation, investigation_id)
    if investigation is None:
        raise _not_found(
            "INVESTIGATION_NOT_FOUND",
            "This investigation does not exist.",
        )
    if investigation.dataset_id is not None:
        dataset = db.get(Dataset, investigation.dataset_id)
        workspace_id = dataset.workspace_id if dataset is not None else None
    elif investigation.data_model_id is not None:
        model = db.get(DataModel, investigation.data_model_id)
        workspace_id = model.workspace_id if model is not None else None
    else:
        workspace_id = None
    if not _workspace_matches(context, workspace_id):
        raise _not_found(
            "INVESTIGATION_NOT_FOUND",
            "This investigation does not exist.",
        )
    require_role(minimum)
    return investigation
