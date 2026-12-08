"""M3: upload concurrency gate.

The gate is process-wide, so these tests drive it directly instead of trying to
hold a slot across HTTP requests: saturation returns 429 UPLOAD_BUSY rather than
queueing more memory, and the slot is always released.
"""

import asyncio

import pytest

from app.config import get_settings
from app.routers import datasets
from app.utils.errors import SoulyError


@pytest.fixture(autouse=True)
def _fresh_gate():
    datasets.reset_upload_slots()
    yield
    datasets.reset_upload_slots()


def _set_limit(value: int):
    settings = get_settings()
    previous = settings.max_concurrent_uploads
    settings.max_concurrent_uploads = value
    datasets.reset_upload_slots()
    return previous


def test_saturated_gate_fails_fast_with_retry_after():
    previous = _set_limit(1)
    try:
        async def scenario():
            async with datasets._upload_slot():
                with pytest.raises(SoulyError) as exc:
                    async with datasets._upload_slot():
                        pass
                assert exc.value.code == "UPLOAD_BUSY"
                assert exc.value.status_code == 429
                assert exc.value.headers["Retry-After"] == "10"

        asyncio.run(scenario())
    finally:
        get_settings().max_concurrent_uploads = previous


def test_slot_is_released_after_a_failed_ingestion():
    previous = _set_limit(1)

    async def scenario():
        with pytest.raises(RuntimeError):
            async with datasets._upload_slot():
                raise RuntimeError("parse failed")
        # The gate is free again: a second upload is accepted immediately.
        async with datasets._upload_slot():
            return True

    try:
        assert asyncio.run(scenario()) is True
    finally:
        get_settings().max_concurrent_uploads = previous
