"""M5: the advisory-locked migration entry point resolves its Alembic config.

The lock itself is only meaningful against a real PostgreSQL server and is not
exercised here (that would run migrations): these tests cover the config
resolution the entrypoint depends on, so a broken script_location fails in CI
instead of at container start.
"""

from pathlib import Path

from app import migrate


def test_alembic_config_resolves_the_script_directory():
    config = migrate.alembic_config()
    location = Path(config.get_main_option("script_location"))

    assert location.is_dir()
    assert (location / "env.py").is_file()
    assert (location / "versions").is_dir()


def test_lock_key_is_a_stable_application_constant():
    assert migrate.LOCK_KEY == 0x534F554C
