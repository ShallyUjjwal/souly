"""Guest access runtime tests: isolation, quotas, fencing, transfer, purge.

These exercise the real PostgreSQL test database. They deliberately set
AUTH_REQUIRED=true for the authorization cases, because the legacy suite runs
with it false and that mode bypasses ownership checks by design.
"""

import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.auth import AuthContext, set_current_auth
from app.authorization import assert_dataset_access
from app.config import get_settings
from app.guest import service as guest_service
from app.guest.fence import acquire, acquire_for_connection, fence_key
from app.guest.tokens import token_hash, new_token
from app.models import (
    Conversation,
    Dataset,
    GuestSession,
    GuestUsage,
    User,
    Workspace,
)
from app.utils.errors import NotFoundError, SoulyError

def _now() -> datetime:
    return datetime.now(timezone.utc)


@pytest.fixture()
def guest_settings():
    # Resolve the settings object at fixture time, not import time: other
    # modules call get_settings.cache_clear(), after which an import-time
    # reference is no longer the object the app reads (this made two tests
    # here fail only in full-suite order).
    settings = get_settings()
    previous_guest = settings.guest_access_enabled
    previous_auth = settings.auth_required
    settings.guest_access_enabled = True
    settings.auth_required = True
    try:
        yield settings
    finally:
        settings.guest_access_enabled = previous_guest
        settings.auth_required = previous_auth
        set_current_auth(AuthContext.anonymous())


def _table_name() -> str:
    return f"souly_dataset_{uuid.uuid4().hex[:20]}"


def _dataset(db, *, guest=None, workspace=None, name="Orders", table=None) -> Dataset:
    dataset = Dataset(
        guest_session_id=guest.id if guest else None,
        workspace_id=workspace.id if workspace else None,
        name=name,
        original_filename="orders.csv",
        source_type="csv",
        table_name=table or _table_name(),
    )
    db.add(dataset)
    db.flush()
    return dataset


def _workspace(db) -> tuple[User, Workspace]:
    user = User(email=f"guest-test-{uuid.uuid4().hex[:8]}@example.com")
    db.add(user)
    db.flush()
    workspace = Workspace(name="Guest Test", slug=f"guest-test-{uuid.uuid4().hex[:8]}")
    db.add(workspace)
    db.flush()
    return user, workspace


# ------------------------------------------------------------------- identity


def test_token_is_random_and_only_its_hash_is_stored(db_session):
    first, token_a = guest_service.create_session(db_session)
    second, token_b = guest_service.create_session(db_session)

    assert token_a != token_b
    assert len(token_a) >= 40
    assert first.token_hash == token_hash(token_a)
    assert token_a not in first.token_hash
    assert db_session.query(GuestSession).filter_by(token_hash=token_a).one_or_none() is None


def test_expired_session_cannot_be_resolved(db_session):
    session, token = guest_service.create_session(db_session)
    session.expires_at = _now() - timedelta(minutes=1)
    session.idle_expires_at = _now() - timedelta(minutes=2)
    db_session.commit()

    with pytest.raises(SoulyError) as exc:
        guest_service.resolve_session(db_session, token)
    assert exc.value.code == "GUEST_SESSION_EXPIRED"


def test_resolving_slides_idle_but_never_absolute(db_session):
    session, token = guest_service.create_session(db_session)
    absolute = session.expires_at
    session.idle_expires_at = _now() + timedelta(minutes=5)
    db_session.commit()

    resolved = guest_service.resolve_session(db_session, token)
    assert resolved.expires_at == absolute
    assert resolved.idle_expires_at > _now() + timedelta(minutes=50)


# -------------------------------------------------------------------- fences


def test_shared_fence_hold_blocks_exclusive_purge(db_session, db_engine):
    guest, _ = guest_service.create_session(db_session)
    session_factory = sessionmaker(bind=db_engine, future=True)

    holder = session_factory()
    try:
        acquire(holder, guest.id, exclusive=False)
        contender = session_factory()
        settings = get_settings()
        previous_timeout = settings.guest_fence_lock_timeout_ms
        try:
            settings.guest_fence_lock_timeout_ms = 300
            with pytest.raises(SoulyError) as exc:
                acquire(contender, guest.id, exclusive=True)
            assert exc.value.code == "GUEST_OPERATION_BUSY"
        finally:
            settings.guest_fence_lock_timeout_ms = previous_timeout
            contender.rollback()
            contender.close()
        holder.rollback()
    finally:
        holder.close()


def test_read_only_transaction_can_take_the_shared_fence(db_session, db_engine):
    """T-9: advisory locks are not writes, so the read-only executor can fence."""
    guest, _ = guest_service.create_session(db_session)
    connection = db_engine.connect()
    try:
        transaction = connection.begin()
        connection.execute(text("SET TRANSACTION READ ONLY"))
        acquire_for_connection(connection, guest.id)
        row = connection.execute(text("SELECT 1")).scalar_one()
        assert row == 1
        transaction.rollback()
    finally:
        connection.close()


# --------------------------------------------------------------------- quotas


def test_upload_quota_is_exact(db_session, guest_settings):
    guest, _ = guest_service.create_session(db_session)
    for _ in range(guest_service.GUEST_UPLOADS_PER_HOUR):
        guest_service.consume_quota(db_session, guest.id, "upload")
    db_session.commit()

    with pytest.raises(SoulyError) as exc:
        guest_service.consume_quota(db_session, guest.id, "upload")
    assert exc.value.code == "GUEST_QUOTA_EXCEEDED"


def test_concurrent_quota_consumption_never_exceeds_the_limit(db_session, db_engine, guest_settings):
    guest, _ = guest_service.create_session(db_session)
    limit = guest_service.GUEST_UPLOADS_PER_HOUR
    session_factory = sessionmaker(bind=db_engine, future=True)
    successes: list[int] = []
    failures: list[int] = []
    lock = threading.Lock()
    barrier = threading.Barrier(limit + 4)

    def worker() -> None:
        session = session_factory()
        try:
            barrier.wait(timeout=10)
            try:
                guest_service.consume_quota(session, guest.id, "upload")
                session.commit()
                with lock:
                    successes.append(1)
            except SoulyError:
                session.rollback()
                with lock:
                    failures.append(1)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(limit + 4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    total = (
        db_session.query(GuestUsage)
        .filter_by(guest_session_id=guest.id, metric="upload")
        .one()
        .count
    )
    assert len(successes) == limit
    assert len(failures) == 4
    assert total == limit


def test_dataset_cap_is_enforced(db_session, guest_settings):
    guest, _ = guest_service.create_session(db_session)
    for index in range(guest_service.GUEST_DATASET_LIMIT):
        _dataset(db_session, guest=guest, name=f"Set {index}")
    db_session.commit()

    with pytest.raises(SoulyError) as exc:
        guest_service.ensure_dataset_capacity(db_session, guest.id)
    assert exc.value.code == "GUEST_DATASET_LIMIT"


# ---------------------------------------------------------------- authorization


def test_guest_cannot_read_another_sessions_dataset(db_session, guest_settings):
    owner, _ = guest_service.create_session(db_session)
    intruder, _ = guest_service.create_session(db_session)
    dataset = _dataset(db_session, guest=owner)
    db_session.commit()

    set_current_auth(AuthContext.for_guest(intruder))
    with pytest.raises(NotFoundError):
        assert_dataset_access(db_session, dataset.id)

    set_current_auth(AuthContext.for_guest(owner))
    assert assert_dataset_access(db_session, dataset.id).id == dataset.id


def test_guest_is_never_a_workspace_owner(db_session, guest_settings):
    guest, _ = guest_service.create_session(db_session)
    _, workspace = _workspace(db_session)
    dataset = _dataset(db_session, workspace=workspace)
    db_session.commit()

    set_current_auth(AuthContext.for_guest(guest))
    with pytest.raises(NotFoundError):
        assert_dataset_access(db_session, dataset.id)


def test_sweep_purges_an_expired_session(db_session, db_engine, guest_settings):
    """The cleanup path must be able to end the very expired sessions it targets."""
    guest, _ = guest_service.create_session(db_session)
    guest_id = guest.id
    table = _table_name()
    _dataset(db_session, guest=guest, table=table)
    db_session.execute(
        text(
            "UPDATE guest_sessions SET idle_expires_at = now() - interval '5 minutes' "
            "WHERE id = :sid"
        ),
        {"sid": guest_id},
    )
    db_session.commit()

    result = guest_service.sweep_expired(db_session)
    assert result["purged"] >= 1
    assert result["failed"] == 0

    verifier = sessionmaker(bind=db_engine, future=True)()
    try:
        remaining = verifier.execute(
            text("SELECT to_regclass(:name)"), {"name": table}
        ).scalar()
        assert remaining is None
        assert (
            verifier.execute(
                text("SELECT count(*) FROM guest_sessions WHERE id = :sid"), {"sid": guest_id}
            ).scalar()
            == 0
        )
    finally:
        verifier.close()


def test_analysis_query_charges_and_enforces_guest_quota(db_session, db_engine, guest_settings):
    """The real endpoint spends one unit per completed analysis and stops at the limit."""
    from fastapi.testclient import TestClient

    from app.ai.provider import AIProvider, get_ai_provider
    from app.analysis.schemas import AIAnalysisPlanSuggestion
    from app.dependencies import get_db
    from app.insights.schemas import AIInsightResponse
    from app.main import app
    from app.schemas.analysis import SQLGenerationResult
    from app.services.ingestion_service import DatasetIngestionService

    guest, token = guest_service.create_session(db_session)
    dataset = DatasetIngestionService(db_session).ingest(
        "sales.csv",
        b"order_date,region,revenue\n2024-01-01,North,100\n2024-01-02,South,200\n",
    )
    dataset.guest_session_id = guest.id
    dataset.workspace_id = None
    db_session.commit()
    table_name = dataset.table_name

    class Provider(AIProvider):
        async def generate_structured_output(self, *, system_prompt, user_prompt, response_model):
            if response_model is AIAnalysisPlanSuggestion:
                return AIAnalysisPlanSuggestion(
                    analysis_type="kpi", confidence=0.9, needs_clarification=False
                )
            if response_model is AIInsightResponse:
                return AIInsightResponse(summary="", insights=[], possible_drivers=[], limitations=[])
            return SQLGenerationResult(
                supported=True,
                analysis_type="kpi",
                confidence=0.9,
                sql=f'SELECT SUM(revenue) AS total_revenue FROM "{table_name}"',
                clarification_needed=False,
                clarification_question=None,
            )

    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_ai_provider] = lambda: Provider()
    try:
        client = TestClient(app, raise_server_exceptions=False)
        ok = client.post(
            "/analysis/query",
            json={"dataset_id": str(dataset.id), "question": "What is total revenue?"},
            cookies={"souly_guest": token},
        )
        assert ok.status_code == 201, ok.text
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_ai_provider, None)

    verifier = sessionmaker(bind=db_engine, future=True)()
    try:
        used = verifier.execute(
            text(
                "SELECT count FROM guest_usage WHERE guest_session_id = :sid "
                "AND metric = 'analysis'"
            ),
            {"sid": guest.id},
        ).scalar()
        assert used == 1
        verifier.execute(
            text(
                "UPDATE guest_usage SET count = 40 WHERE guest_session_id = :sid "
                "AND metric = 'analysis'"
            ),
            {"sid": guest.id},
        )
        verifier.commit()
    finally:
        verifier.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_ai_provider] = lambda: Provider()
    try:
        client = TestClient(app, raise_server_exceptions=False)
        refused = client.post(
            "/analysis/query",
            json={"dataset_id": str(dataset.id), "question": "What is total revenue?"},
            cookies={"souly_guest": token},
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_ai_provider, None)

    assert refused.status_code == 429, refused.text
    assert refused.json()["error"]["code"] == "GUEST_QUOTA_EXCEEDED"


def test_guest_list_endpoints_hide_workspace_resources(client, db_session, guest_settings):
    """A guest must see empty workspace libraries, never unfiltered ones."""
    _, workspace = _workspace(db_session)
    db_session.commit()
    guest, token = guest_service.create_session(db_session)
    dataset = _dataset(db_session, guest=guest, table=_table_name())
    db_session.commit()

    cookies = {"souly_guest": token}
    for path in ("/dashboards", "/reports", "/data-models", "/investigations"):
        response = client.get(path, cookies=cookies)
        assert response.status_code == 200, (path, response.text)
        body = response.json()
        assert body in (
            {"dashboards": []},
            {"reports": []},
            {"data_models": []},
            {"investigations": []},
        ), (path, body)

    # And creating one is a clear, actionable refusal, not a silent workspace write.
    response = client.post(
        "/reports",
        json={"name": "Guest report", "dataset_id": str(dataset.id)},
        cookies=cookies,
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ACCOUNT_REQUIRED"


def test_guest_listing_never_falls_through_to_all_rows(db_session, guest_settings):
    first, _ = guest_service.create_session(db_session)
    second, _ = guest_service.create_session(db_session)
    _dataset(db_session, guest=first, name="Mine")
    _dataset(db_session, guest=second, name="Theirs")
    db_session.commit()

    from app.services.dataset_service import DatasetService

    rows = DatasetService(db_session).list_datasets(guest_session_id=first.id)
    assert [row.name for row in rows] == ["Mine"]


# --------------------------------------------------------------------- purge


def test_purge_drops_only_the_guest_relations(db_session, db_engine, guest_settings):
    guest, _ = guest_service.create_session(db_session)
    user, workspace = _workspace(db_session)
    guest_table = _table_name()
    registered_table = _table_name()
    guest_dataset = _dataset(db_session, guest=guest, table=guest_table)
    registered_dataset = _dataset(db_session, workspace=workspace, table=registered_table)
    db_session.commit()
    # Capture ids now: the purge commit expires attributes, and refreshing a
    # row that no longer exists raises instead of returning None.
    guest_id = guest_dataset.id
    registered_id = registered_dataset.id
    session_id = guest.id

    # Real ingestion owns a typed table AND a raw staging table per dataset;
    # the purge must drop both or it fails closed on every live guest session.
    raw_table = f"souly_dataset_raw_{uuid.uuid4().hex[:18]}"
    guest_dataset.raw_table_name = raw_table
    db_session.commit()

    with db_engine.begin() as connection:
        connection.execute(text(f'CREATE TABLE "{guest_table}" (id int)'))
        connection.execute(text(f'CREATE TABLE "{registered_table}" (id int)'))
        connection.execute(text(f'CREATE TABLE "{raw_table}" (id int)'))

    result = guest_service.purge_session(db_session, guest.id)
    assert result["datasets"] == 1
    assert result["tables"] == 2

    with db_engine.connect() as connection:
        remaining = {
            row[0]
            for row in connection.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname='public' "
                    "AND tablename IN (:a, :b, :c)"
                ),
                {"a": guest_table, "b": registered_table, "c": raw_table},
            )
        }
    assert guest_table not in remaining
    assert raw_table not in remaining
    assert registered_table in remaining
    # The purge used bulk deletes, so the request session still holds stale
    # instances. Verify through a fresh session instead of expiring them.
    verifier = sessionmaker(bind=db_engine, future=True)()
    try:
        assert verifier.query(Dataset.id).filter_by(id=guest_id).one_or_none() is None
        assert verifier.query(Dataset.id).filter_by(id=registered_id).one_or_none() is not None
        assert verifier.query(GuestSession.id).filter_by(id=session_id).one_or_none() is None
    finally:
        verifier.close()


def test_purge_refuses_an_unrecognized_relation_name(db_session, guest_settings):
    guest, _ = guest_service.create_session(db_session)
    _dataset(db_session, guest=guest, table="souly_dataset_legacy")
    db_session.commit()

    with pytest.raises(SoulyError) as exc:
        guest_service.purge_session(db_session, guest.id)
    assert exc.value.code == "GUEST_PURGE_UNSAFE"
    # Fail closed: nothing deleted.
    assert db_session.get(GuestSession, guest.id) is not None


# ------------------------------------------------------------------ transfer


def test_transfer_reassigns_ownership_and_is_idempotent(db_session, guest_settings):
    guest, _ = guest_service.create_session(db_session)
    user, workspace = _workspace(db_session)
    dataset = _dataset(db_session, guest=guest, name="Orders")
    conversation = Conversation(dataset_id=dataset.id, title="Q1")
    db_session.add(conversation)
    db_session.commit()

    first = guest_service.execute_transfer(
        db_session,
        session_id=guest.id,
        destination_workspace_id=workspace.id,
        idempotency_key="transfer-key-0001",
        user_id=user.id,
    )
    assert first["status"] == "completed"
    assert first["dataset_count"] == 1
    assert first["conversation_count"] == 1

    db_session.refresh(dataset)
    assert dataset.workspace_id == workspace.id
    assert dataset.guest_session_id is None
    assert dataset.created_by_user_id == user.id

    refreshed = db_session.get(GuestSession, guest.id)
    assert refreshed.state == "transferred"

    replay = guest_service.execute_transfer(
        db_session,
        session_id=guest.id,
        destination_workspace_id=workspace.id,
        idempotency_key="transfer-key-0001",
        user_id=user.id,
    )
    assert replay["idempotent_replay"] is True
    assert db_session.query(Dataset).filter_by(workspace_id=workspace.id).count() == 1


def test_transfer_requires_a_live_session(db_session, guest_settings):
    guest, _ = guest_service.create_session(db_session)
    user, workspace = _workspace(db_session)
    _dataset(db_session, guest=guest)
    guest.state = "transferring"
    guest.transfer_claim_expires_at = _now() + timedelta(minutes=5)
    db_session.commit()

    with pytest.raises(SoulyError) as exc:
        guest_service.execute_transfer(
            db_session,
            session_id=guest.id,
            destination_workspace_id=workspace.id,
            idempotency_key="transfer-key-0002",
            user_id=user.id,
        )
    assert exc.value.code == "GUEST_TRANSFER_IN_PROGRESS"
