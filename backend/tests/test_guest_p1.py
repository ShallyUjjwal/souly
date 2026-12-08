"""P1 verification for guest access: migration 0019 and the guest models.

Two layers are tested against the project's actual PostgreSQL (not SQLite):

1. Metadata/model invariants (cheap, no Alembic): the tables exist, the dataset
   ownership FK is RESTRICT, and the reviewed constraints are present.
2. Real constraint behaviour on the test database, plus a full Alembic
   upgrade/downgrade cycle - including the downgrade guard - on a scratch
   database, so the migration chain is exercised without touching `souly`.
"""

import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.database import Base
from app.models import Dataset, GuestSession, GuestTransfer, Workspace

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRATCH_DB = "souly_guest_migration_test"


# --------------------------------------------------------------------- helpers


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _guest(db, **overrides) -> GuestSession:
    values = {
        "token_hash": uuid.uuid4().hex + uuid.uuid4().hex,  # 64 hex chars
        "last_seen_at": _now(),
        "idle_expires_at": _now() + timedelta(minutes=60),
        "expires_at": _now() + timedelta(hours=12),
        "state": "active",
    }
    values.update(overrides)
    guest = GuestSession(**values)
    db.add(guest)
    db.flush()
    return guest


def _workspace(db) -> Workspace:
    workspace = Workspace(name="Guest P1", slug=f"guest-p1-{uuid.uuid4().hex[:8]}")
    db.add(workspace)
    db.flush()
    return workspace


def _dataset(db, *, workspace=None, guest=None, suffix: str | None = None) -> Dataset:
    dataset = Dataset(
        workspace_id=workspace.id if workspace is not None else None,
        guest_session_id=guest.id if guest is not None else None,
        name="Orders",
        original_filename="orders.csv",
        source_type="csv",
        table_name=f"souly_dataset_{suffix or uuid.uuid4().hex[:20]}",
    )
    db.add(dataset)
    return dataset


def _transfer(db, guest, *, key: str | None = None, status: str = "claimed") -> GuestTransfer:
    transfer = GuestTransfer(
        guest_session_id=guest.id,
        idempotency_key_hash=key or uuid.uuid4().hex + uuid.uuid4().hex,
        status=status,
        claimed_at=_now(),
        claim_expires_at=_now() + timedelta(minutes=5),
    )
    db.add(transfer)
    return transfer


# ------------------------------------------------------- metadata invariants


def test_guest_tables_are_registered():
    for name in (
        "guest_sessions",
        "guest_transfers",
        "guest_transfer_items",
        "guest_access_audit",
    ):
        assert name in Base.metadata.tables, f"{name} is missing from Base.metadata"


def test_dataset_ownership_fk_restricts_session_deletion():
    foreign_keys = list(Dataset.__table__.c.guest_session_id.foreign_keys)
    assert len(foreign_keys) == 1
    assert foreign_keys[0].column.table.name == "guest_sessions"
    # CASCADE here would destroy the only reference to a physical table.
    assert foreign_keys[0].ondelete == "RESTRICT"


def test_dataset_ownership_constraints_and_index():
    dataset_table = Dataset.__table__
    check_names = {
        constraint.name
        for constraint in dataset_table.constraints
        if constraint.__class__.__name__ == "CheckConstraint"
    }
    assert "ck_datasets_owner_exclusive" in check_names

    guest_index = next(
        index for index in dataset_table.indexes if index.name == "ix_datasets_guest_session_id"
    )
    assert guest_index.unique is False
    assert guest_index.dialect_options["postgresql"]["where"] is not None


def test_no_prefix_sweep_schema_artifact():
    """The corrected design must not carry a sweep marker or ownership-by-name."""
    dataset_columns = set(Dataset.__table__.c.keys())
    assert "purge_sweep_done_at" not in dataset_columns
    session_columns = set(GuestSession.__table__.c.keys())
    assert "purge_sweep_done_at" not in session_columns


# --------------------------------------------------------- constraint behaviour


def test_guest_owned_dataset_is_accepted(db_session):
    guest = _guest(db_session)
    _dataset(db_session, guest=guest)
    db_session.commit()

    stored = db_session.query(Dataset).one()
    assert stored.workspace_id is None
    assert stored.guest_session_id == guest.id


def test_registered_dataset_is_unaffected(db_session):
    workspace = _workspace(db_session)
    _dataset(db_session, workspace=workspace)
    db_session.commit()

    stored = db_session.query(Dataset).one()
    assert stored.guest_session_id is None
    assert stored.workspace_id == workspace.id


def test_dataset_cannot_be_owned_by_workspace_and_guest(db_session):
    workspace = _workspace(db_session)
    guest = _guest(db_session)
    _dataset(db_session, workspace=workspace, guest=guest)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_session_delete_is_restricted_while_dataset_exists(db_session):
    guest = _guest(db_session)
    _dataset(db_session, guest=guest)
    db_session.commit()

    db_session.delete(guest)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Deleting the dataset first (the purge ordering) is accepted.
    db_session.query(Dataset).delete()
    db_session.delete(db_session.get(GuestSession, guest.id))
    db_session.commit()
    assert db_session.get(GuestSession, guest.id) is None


def test_token_hash_is_unique(db_session):
    shared = uuid.uuid4().hex + uuid.uuid4().hex
    _guest(db_session, token_hash=shared)
    db_session.commit()

    # The helper flushes, so the unique violation surfaces inside it.
    with pytest.raises(IntegrityError):
        _guest(db_session, token_hash=shared)
    db_session.rollback()


def test_idle_deadline_cannot_exceed_absolute_deadline(db_session):
    with pytest.raises(IntegrityError):
        _guest(
            db_session,
            idle_expires_at=_now() + timedelta(hours=13),
            expires_at=_now() + timedelta(hours=12),
        )
    db_session.rollback()


def test_transferring_state_requires_claim_expiry(db_session):
    with pytest.raises(IntegrityError):
        _guest(db_session, state="transferring", transfer_claim_expires_at=None)
    db_session.rollback()

    _guest(
        db_session,
        state="transferring",
        transfer_claim_expires_at=_now() + timedelta(minutes=5),
    )
    db_session.commit()


def test_only_one_live_transfer_per_session(db_session):
    guest = _guest(db_session)
    _transfer(db_session, guest)
    db_session.commit()

    _transfer(db_session, guest)  # different idempotency key
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_failed_transfer_does_not_block_a_new_claim(db_session):
    guest = _guest(db_session)
    _transfer(db_session, guest, status="failed")
    db_session.commit()

    _transfer(db_session, guest)
    db_session.commit()


# ------------------------------------------------------------- migration cycle


def _scratch_url() -> str:
    base = os.environ["DATABASE_URL"].rsplit("/", 1)[0]
    return f"{base}/{SCRATCH_DB}"


@pytest.fixture(scope="module")
def scratch_database():
    base = os.environ["DATABASE_URL"].rsplit("/", 1)[0]
    admin = create_engine(f"{base}/postgres", isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{SCRATCH_DB}"'))

    url = _scratch_url()
    yield url

    # Drop only after every connection from this test is closed.
    probe = create_engine(url, future=True)
    probe.dispose()
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
    admin.dispose()


def _alembic(verb: str, url: str, revision: str) -> None:
    """Run one Alembic command against `url`.

    `alembic/env.py` resolves the URL from application settings, so the settings
    environment and cache are pointed at the scratch database for the duration
    of the command and restored afterwards.
    """
    config = Config()
    config.config_file_name = None
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

    previous = os.environ["DATABASE_URL"]
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    try:
        getattr(command, verb)(config, revision)
    finally:
        os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()


def test_migration_upgrade_and_clean_downgrade(scratch_database):
    url = scratch_database
    _alembic("upgrade", url, "0018_schema_configuration")

    engine = create_engine(url, future=True)
    try:
        before = set(inspect(engine).get_table_names())
        assert "guest_sessions" not in before

        _alembic("upgrade", url, "0019_guest_sessions")

        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert {
            "guest_sessions",
            "guest_transfers",
            "guest_transfer_items",
            "guest_access_audit",
        } <= tables
        dataset_columns = {column["name"] for column in inspector.get_columns("datasets")}
        assert "guest_session_id" in dataset_columns

        with engine.connect() as connection:
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == "0019_guest_sessions"

        _alembic("downgrade", url, "0018_schema_configuration")

        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert "guest_sessions" not in tables
        assert "guest_transfers" not in tables
        assert "guest_transfer_items" not in tables
        assert "guest_access_audit" not in tables
        dataset_columns = {column["name"] for column in inspector.get_columns("datasets")}
        assert "guest_session_id" not in dataset_columns
    finally:
        engine.dispose()


def test_downgrade_refuses_while_guest_data_exists(scratch_database):
    url = scratch_database
    _alembic("upgrade", url, "0019_guest_sessions")

    session_id = uuid.uuid4()
    dataset_id = uuid.uuid4()
    engine = create_engine(url, future=True)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO guest_sessions "
                    "(id, token_hash, last_seen_at, idle_expires_at, expires_at) "
                    "VALUES (:id, :token_hash, now(), now() + interval '60 minutes', "
                    "now() + interval '12 hours')"
                ),
                {"id": session_id, "token_hash": uuid.uuid4().hex + uuid.uuid4().hex},
            )
            connection.execute(
                text(
                    "INSERT INTO datasets "
                    "(id, name, original_filename, source_type, table_name, row_count, "
                    " column_count, status, schema_version, schema_status, "
                    " processing_progress, guest_session_id) "
                    "VALUES (:id, 'Orders', 'orders.csv', 'csv', :table_name, 0, 0, "
                    "        'ready', 1, 'detected', 0, :guest_session_id)"
                ),
                {
                    "id": dataset_id,
                    "table_name": f"souly_dataset_{uuid.uuid4().hex[:20]}",
                    "guest_session_id": session_id,
                },
            )

        with pytest.raises(Exception, match="Refusing to downgrade"):
            _alembic("downgrade", url, "0018_schema_configuration")

        # Nothing was dropped: the guard runs before any DDL.
        inspector = inspect(engine)
        assert "guest_sessions" in inspector.get_table_names()
        assert "guest_session_id" in {column["name"] for column in inspector.get_columns("datasets")}

        # Remove the guest data, then the downgrade is allowed.
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM datasets WHERE id = :id"), {"id": dataset_id})
            connection.execute(text("DELETE FROM guest_sessions WHERE id = :id"), {"id": session_id})

        _alembic("downgrade", url, "0018_schema_configuration")
        assert "guest_sessions" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()
