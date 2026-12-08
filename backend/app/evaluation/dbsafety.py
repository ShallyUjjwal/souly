"""Database safety guards for evaluation runs.

Evaluation ingests fixture datasets into real PostgreSQL tables (ingestion
materializes physical ``souly_dataset_*`` tables and the executor reads through
its own connection), so an evaluation run must never be pointed at the
application database by accident.

Rules enforced here, in order:

1. The application database (``souly``) and PostgreSQL maintenance databases
   (``postgres``, ``template0``, ``template1``) are always refused.
2. A standalone evaluation run (CLI) may only use a database whose name ends in
   ``_eval`` -- an explicitly-created, disposable evaluation database.
3. A pytest run of the evaluation gate may additionally use the repository's
   pre-existing isolated test database (``*_test``), which is created and
   dropped by ``backend/tests/conftest.py``. Production-style names are still
   refused, and ``mode="standalone"`` never accepts ``*_test``.
4. Non-local hosts are refused unless ``allow_remote_eval=True`` was passed
   explicitly on the command line.

This module only inspects the configured URL: it never creates, drops,
truncates or migrates a database. Schema creation for a fresh ``_eval``
database is a separate, explicit CLI action.
"""

from __future__ import annotations

from typing import Literal

from sqlalchemy.engine import make_url

RunMode = Literal["standalone", "pytest"]

_LOCAL_HOSTS = {"", "localhost", "127.0.0.1", "::1"}
_FORBIDDEN_NAMES = {"souly", "postgres", "template0", "template1"}


class UnsafeEvaluationDatabase(RuntimeError):
    """Raised when an evaluation run targets a database it must not touch."""


def database_name(url: str) -> str:
    """The database (not schema) component of a SQLAlchemy URL."""
    return (make_url(url).database or "").strip()


def database_host(url: str) -> str:
    return (make_url(url).host or "").strip().lower()


def guard_database_url(
    url: str,
    *,
    mode: RunMode = "standalone",
    allow_remote: bool = False,
) -> str:
    """Validate an evaluation database URL and return its database name.

    Raises ``UnsafeEvaluationDatabase`` with an actionable message. Called by
    the CLI before any engine is created and by the pytest gate before the
    first fixture is ingested.
    """
    if not url:
        raise UnsafeEvaluationDatabase(
            "No evaluation database URL was provided. Set DATABASE_URL or pass "
            "--db-url to an explicitly created evaluation database."
        )

    name = database_name(url)
    host = database_host(url)

    if name.lower() in _FORBIDDEN_NAMES:
        raise UnsafeEvaluationDatabase(
            f"Refusing to run evaluation against the application database '{name}'. "
            "Use a dedicated database whose name ends in '_eval'."
        )

    if not name:
        raise UnsafeEvaluationDatabase(
            "The evaluation database URL has no database name; refusing to guess."
        )

    if mode == "standalone" and not name.endswith("_eval"):
        raise UnsafeEvaluationDatabase(
            f"Evaluation database '{name}' must end in '_eval' (for example "
            "'souly_eval'). Create a disposable evaluation database instead of "
            "pointing evaluation at the application or test database."
        )

    if mode == "pytest" and not (name.endswith("_eval") or name.endswith("_test")):
        raise UnsafeEvaluationDatabase(
            f"Evaluation database '{name}' must end in '_eval' (standalone) or "
            "'_test' (the isolated database created by tests/conftest.py)."
        )

    if host not in _LOCAL_HOSTS and not allow_remote:
        raise UnsafeEvaluationDatabase(
            f"Refusing a non-local evaluation database host '{host}'. "
            "Pass --allow-remote-eval if this remote database is dedicated to evaluation."
        )

    return name


def guard_or_raise(url: str, **kwargs) -> str:
    """Alias kept explicit at call sites where the guard is a precondition."""
    return guard_database_url(url, **kwargs)
