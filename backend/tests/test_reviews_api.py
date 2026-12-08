"""Human evaluation: model constraints, isolation, idempotency and summaries.

Real PostgreSQL (``souly_test``), real auth contexts. No AI provider is
involved anywhere in this module.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.auth import AuthContext, get_auth_context
from app.config import get_settings
from app.main import app
from app.models import Analysis, Dataset, GuestSession, HumanEvaluation, User, WorkspaceMember
from tests.test_auth_workspaces import (
    _context,
    _dataset,
    _use,
    _user_workspace,
    auth_enabled,  # noqa: F401 - pytest fixture
)


def _analysis(db, dataset, *, status="completed", question="What was total revenue?"):
    analysis = Analysis(
        dataset_id=dataset.id,
        user_question=question,
        execution_status=status,
        analysis_type="kpi",
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis


def _payload(token=None, **overrides):
    payload = {
        "correctness": "correct",
        "quality_rating": 4,
        "feedback": "Matches the result.",
        "rubric_version": "1.0",
        "submission_token": str(token or uuid.uuid4()),
    }
    payload.update(overrides)
    return payload


def _member(db, workspace, user, role="editor"):
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=role))
    db.commit()


# ------------------------------------------------------------ model constraints


def test_model_rejects_unknown_correctness(auth_enabled, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    dataset = _dataset(db_session, user, ws)
    analysis = _analysis(db_session, dataset)
    db_session.add(
        HumanEvaluation(
            analysis_id=analysis.id,
            workspace_id=ws.id,
            reviewer_user_id=user.id,
            correctness="excellent",
            quality_rating=5,
            submission_token=uuid.uuid4(),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_model_rejects_out_of_range_quality(auth_enabled, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    dataset = _dataset(db_session, user, ws)
    analysis = _analysis(db_session, dataset)
    db_session.add(
        HumanEvaluation(
            analysis_id=analysis.id,
            workspace_id=ws.id,
            reviewer_user_id=user.id,
            correctness="correct",
            quality_rating=6,
            submission_token=uuid.uuid4(),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_model_enforces_one_evaluation_per_reviewer_and_replays_tokens(auth_enabled, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    dataset = _dataset(db_session, user, ws)
    first = _analysis(db_session, dataset)
    second = _analysis(db_session, dataset, question="Second question")
    token = uuid.uuid4()
    db_session.add(
        HumanEvaluation(
            analysis_id=first.id,
            workspace_id=ws.id,
            reviewer_user_id=user.id,
            correctness="correct",
            quality_rating=4,
            submission_token=token,
        )
    )
    db_session.commit()

    db_session.add(
        HumanEvaluation(
            analysis_id=first.id,
            workspace_id=ws.id,
            reviewer_user_id=user.id,
            correctness="incorrect",
            quality_rating=1,
            submission_token=uuid.uuid4(),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add(
        HumanEvaluation(
            analysis_id=second.id,
            workspace_id=ws.id,
            reviewer_user_id=user.id,
            correctness="incorrect",
            quality_rating=1,
            submission_token=token,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


# ------------------------------------------------------------------- submission


def test_submission_uses_server_identity_and_workspace(auth_enabled, client, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    dataset = _dataset(db_session, user, ws)
    analysis = _analysis(db_session, dataset)
    _use(client, _context(user, ws))

    other_user, other_ws = _user_workspace(db_session, "mallory")
    response = client.post(
        f"/analysis/{analysis.id}/evaluations",
        json=_payload(
            # These must be ignored: identity and workspace come from the server.
            reviewer_user_id=str(other_user.id),
            workspace_id=str(other_ws.id),
            analysis_id=str(uuid.uuid4()),
        ),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["reviewer"]["user_id"] == str(user.id)
    assert body["reviewer"]["role"] == "owner"
    assert body["analysis_id"] == str(analysis.id)
    assert body["correctness"] == "correct"
    assert body["quality_rating"] == 4
    assert body["feedback"] == "Matches the result."
    assert body["rubric_version"] == "1.0"
    assert body["created_at"] and body["updated_at"]

    stored = db_session.query(HumanEvaluation).one()
    assert stored.workspace_id == ws.id
    assert stored.reviewer_user_id == user.id


def test_blank_feedback_is_stored_as_null(auth_enabled, client, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    analysis = _analysis(db_session, _dataset(db_session, user, ws))
    _use(client, _context(user, ws))
    response = client.post(
        f"/analysis/{analysis.id}/evaluations", json=_payload(feedback="   ")
    )
    assert response.status_code == 201, response.text
    assert response.json()["feedback"] is None


def test_feedback_length_is_capped(auth_enabled, client, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    analysis = _analysis(db_session, _dataset(db_session, user, ws))
    _use(client, _context(user, ws))
    response = client.post(
        f"/analysis/{analysis.id}/evaluations", json=_payload(feedback="x" * 4001)
    )
    assert response.status_code == 422


def test_idempotent_replay_returns_the_existing_row(auth_enabled, client, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    analysis = _analysis(db_session, _dataset(db_session, user, ws))
    _use(client, _context(user, ws))
    token = uuid.uuid4()

    first = client.post(f"/analysis/{analysis.id}/evaluations", json=_payload(token))
    second = client.post(f"/analysis/{analysis.id}/evaluations", json=_payload(token))

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert db_session.query(HumanEvaluation).count() == 1


def test_duplicate_with_a_new_token_is_rejected(auth_enabled, client, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    analysis = _analysis(db_session, _dataset(db_session, user, ws))
    _use(client, _context(user, ws))

    created = client.post(f"/analysis/{analysis.id}/evaluations", json=_payload())
    duplicate = client.post(
        f"/analysis/{analysis.id}/evaluations", json=_payload(correctness="incorrect")
    )
    assert created.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "ALREADY_REVIEWED"
    assert duplicate.json()["error"]["details"]["evaluation_id"] == created.json()["id"]
    assert db_session.query(HumanEvaluation).count() == 1


def test_incomplete_analysis_is_not_reviewable(auth_enabled, client, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    analysis = _analysis(db_session, _dataset(db_session, user, ws), status="pending")
    _use(client, _context(user, ws))
    response = client.post(f"/analysis/{analysis.id}/evaluations", json=_payload())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ANALYSIS_NOT_REVIEWABLE"


# ----------------------------------------------------------------- isolation


def test_foreign_workspace_cannot_read_or_write(auth_enabled, client, db_session):  # noqa: F811
    alice, ws_a = _user_workspace(db_session, "alice")
    bob, ws_b = _user_workspace(db_session, "bob")
    analysis = _analysis(db_session, _dataset(db_session, alice, ws_a))

    _use(client, _context(alice, ws_a))
    created = client.post(f"/analysis/{analysis.id}/evaluations", json=_payload())
    assert created.status_code == 201
    evaluation_id = created.json()["id"]

    _use(client, _context(bob, ws_b))
    assert client.get(f"/analysis/{analysis.id}/evaluations").status_code == 404
    assert (
        client.get(f"/analysis/{analysis.id}/evaluations/{evaluation_id}").status_code == 404
    )
    assert client.post(f"/analysis/{analysis.id}/evaluations", json=_payload()).status_code == 404
    # Bob's library never shows Alice's workspace row.
    assert client.get("/evaluations").json()["evaluations"] == []
    assert client.get("/evaluations/summary").json()["total"] == 0


def test_unauthenticated_requests_are_rejected(auth_enabled, client):  # noqa: F811
    assert client.get("/evaluations").status_code == 401


def test_guest_cannot_submit_or_see_workspace_evaluations(auth_enabled, client, db_session):  # noqa: F811
    now = datetime.now(timezone.utc)
    guest = GuestSession(
        token_hash=f"hash-{uuid.uuid4().hex}",
        state="active",
        idle_expires_at=now + timedelta(hours=1),
        expires_at=now + timedelta(hours=12),
    )
    db_session.add(guest)
    db_session.commit()
    db_session.refresh(guest)

    dataset = Dataset(
        workspace_id=None,
        guest_session_id=guest.id,
        created_by_user_id=None,
        name="Guest data",
        original_filename="guest.csv",
        source_type="csv",
        table_name=f"souly_dataset_{uuid.uuid4().hex[:20]}",
        row_count=3,
        column_count=2,
        status="ready",
    )
    db_session.add(dataset)
    db_session.commit()
    db_session.refresh(dataset)
    analysis = _analysis(db_session, dataset)

    app.dependency_overrides[get_auth_context] = lambda: AuthContext.for_guest(guest)
    try:
        response = client.post(f"/analysis/{analysis.id}/evaluations", json=_payload())
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "ACCOUNT_REQUIRED"
        assert client.get("/evaluations").json()["evaluations"] == []
        assert client.get("/evaluations/summary").json()["total"] == 0
    finally:
        app.dependency_overrides.pop(get_auth_context, None)


# -------------------------------------------------------------------- library


def test_listing_is_workspace_scoped_and_mine_filters(auth_enabled, client, db_session):  # noqa: F811
    alice, ws = _user_workspace(db_session, "alice")
    bob = User(
        auth_subject=f"sub-bob-{uuid.uuid4().hex[:8]}",
        email=f"bob-{uuid.uuid4().hex[:8]}@example.com",
        display_name="Bob",
    )
    db_session.add(bob)
    db_session.commit()
    db_session.refresh(bob)
    _member(db_session, ws, bob)

    dataset = _dataset(db_session, alice, ws)
    first = _analysis(db_session, dataset)
    second = _analysis(db_session, dataset, question="Another question")

    _use(client, _context(alice, ws))
    assert client.post(f"/analysis/{first.id}/evaluations", json=_payload()).status_code == 201
    _use(client, _context(bob, ws, role="editor"))
    assert (
        client.post(
            f"/analysis/{second.id}/evaluations",
            json=_payload(correctness="partially_correct", quality_rating=3),
        ).status_code
        == 201
    )

    _use(client, _context(alice, ws))
    everything = client.get("/evaluations").json()["evaluations"]
    assert len(everything) == 2
    mine = client.get("/evaluations", params={"mine": "true"}).json()["evaluations"]
    assert len(mine) == 1
    assert all(row["reviewer"]["user_id"] == str(alice.id) for row in mine)
    filtered = client.get("/evaluations", params={"correctness": "partially_correct"}).json()
    assert len(filtered["evaluations"]) == 1


def test_pending_queue_and_summary(auth_enabled, client, db_session):  # noqa: F811
    alice, ws = _user_workspace(db_session, "alice")
    bob, ws_b = _user_workspace(db_session, "bob")
    dataset = _dataset(db_session, alice, ws)
    first = _analysis(db_session, dataset)
    second = _analysis(db_session, dataset, question="Second")
    _analysis(db_session, dataset, status="pending", question="Not finished")

    _use(client, _context(alice, ws))
    client.post(f"/analysis/{first.id}/evaluations", json=_payload(quality_rating=4))
    _use(client, _context(bob, ws_b))
    # Bob is not a member: he cannot even see the analysis.
    assert client.post(f"/analysis/{second.id}/evaluations", json=_payload()).status_code == 404

    _member(db_session, ws, bob)
    _use(client, _context(bob, ws, role="editor"))
    client.post(
        f"/analysis/{second.id}/evaluations",
        json=_payload(correctness="incorrect", quality_rating=2),
    )

    _use(client, _context(alice, ws))
    summary = client.get("/evaluations/summary").json()
    assert summary["total"] == 2
    assert summary["correctness"] == {
        "correct": 1,
        "partially_correct": 0,
        "incorrect": 1,
        "cannot_determine": 0,
    }
    assert summary["mean_quality_rating"] == 3.0
    assert summary["reviewers"] == 2
    assert summary["reviewed_analyses"] == 2
    assert summary["completed_analyses"] == 2
    assert summary["coverage"] == 1.0
    # Coverage is workspace-wide, but "pending" is per reviewer: Alice has not
    # evaluated Bob's analysis yet.
    assert summary["pending_for_reviewer"] == 1

    pending = client.get("/evaluations/pending").json()["analyses"]
    assert [row["analysis_id"] for row in pending] == [str(second.id)]


def test_pending_queue_lists_unreviewed_completed_analyses(auth_enabled, client, db_session):  # noqa: F811
    user, ws = _user_workspace(db_session, "alice")
    dataset = _dataset(db_session, user, ws)
    reviewed = _analysis(db_session, dataset)
    unreviewed = _analysis(db_session, dataset, question="Still open")
    _analysis(db_session, dataset, status="pending", question="Not reviewable")

    _use(client, _context(user, ws))
    client.post(f"/analysis/{reviewed.id}/evaluations", json=_payload())
    pending = client.get("/evaluations/pending").json()["analyses"]
    assert [row["analysis_id"] for row in pending] == [str(unreviewed.id)]
    assert pending[0]["question"] == "Still open"
    assert pending[0]["dataset_id"] == str(dataset.id)


def test_open_mode_requires_a_signed_in_reviewer(db_session, client, monkeypatch):  # noqa: F811
    """AUTH_REQUIRED=false has no principal, so nothing can be attributed."""
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    try:
        user, ws = _user_workspace(db_session, "alice")
        analysis = _analysis(db_session, _dataset(db_session, user, ws))
        response = client.post(f"/analysis/{analysis.id}/evaluations", json=_payload())
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"
    finally:
        get_settings.cache_clear()
