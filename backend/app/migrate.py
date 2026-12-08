"""Apply pending migrations behind a PostgreSQL advisory lock (M5).

The production image applies migrations at container startup. That is correct
for the single-replica v1 design — one container, one migration run — but a
rolling restart, a manual `docker compose up`, or an accidental second replica
could otherwise start DDL against the same database twice. Alembic itself has
no cross-process lock, so this entry point serializes the run:

1. Open one autocommit connection and wait for an application-wide advisory
   lock, bounded by `MIGRATION_LOCK_TIMEOUT_SECONDS`.
2. Run `alembic upgrade head` while holding it.
3. Release the lock (and close the connection).

A second container waits for the first to finish and then finds the schema at
head, so it applies nothing. If the wait exceeds the timeout, the process exits
non-zero instead of racing. Nothing here talks to a new service: the lock lives
in the database the migrations already target.

The plain path still works for operators and manual release jobs:
`alembic upgrade head` (documented in docs/deployment/DEPLOYMENT.md).
"""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.config import get_settings
from app.database import engine

logger = logging.getLogger("souly.migrate")

# Stable application-wide advisory lock key ("SOUL"). Never reuse it for
# anything else: another job taking the same key would block migrations.
LOCK_KEY = 0x534F554C


def alembic_config() -> Config:
    """The project's alembic.ini, resolved from the image or the backend dir."""
    for candidate in (
        Path("alembic.ini"),
        Path(__file__).resolve().parents[1] / "alembic.ini",
    ):
        if candidate.is_file():
            config = Config(str(candidate))
            # script_location is relative to the ini; make it absolute so the
            # command works from any working directory.
            location = config.get_main_option("script_location") or "alembic"
            if not Path(location).is_dir():
                config.set_main_option("script_location", str(candidate.parent / location))
            return config
    raise RuntimeError("alembic.ini was not found next to the application package.")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    settings = get_settings()
    timeout_seconds = max(1, int(settings.migration_lock_timeout_seconds))

    try:
        config = alembic_config()
    except RuntimeError as exc:
        logger.error("migration_config_missing error=%s", exc)
        return 1

    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        # lock_timeout bounds the advisory-lock wait as well as relation locks.
        connection.execute(text(f"SET lock_timeout = {timeout_seconds * 1000}"))
        try:
            connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": LOCK_KEY})
        except Exception as exc:  # noqa: BLE001 - never echo driver details
            logger.error(
                "migration_lock_timeout timeout_seconds=%d error=%s",
                timeout_seconds,
                type(exc).__name__,
            )
            return 1

        try:
            command.upgrade(config, "head")
        except Exception as exc:  # noqa: BLE001 - alembic already logged the cause
            logger.error("migration_failed error=%s", type(exc).__name__)
            return 1
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_KEY})

    logger.info("migrations_at_head")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
