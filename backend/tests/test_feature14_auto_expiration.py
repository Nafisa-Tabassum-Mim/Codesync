import asyncio
from unittest.mock import AsyncMock, patch

from app.services.room_auto_expiration import (
    MAX_ROOMS_PER_CHECK,
    check_expired_rooms,
    expiration_enabled,
)


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False


def test_automatic_expiration_disabled_by_default():
    with patch.dict("os.environ", {}, clear=True):
        assert expiration_enabled() is False
    with patch.dict("os.environ", {"CODESYNC_AUTO_ROOM_EXPIRATION": "1"}):
        assert expiration_enabled() is True


def test_preview_never_deletes_and_skips_loaded_rooms():
    async def run():
        rows = [(1, "active", None), (2, "old", None)]
        with patch("app.services.room_auto_expiration.preview_inactive_rooms", new_callable=AsyncMock, return_value=rows), \
             patch("app.services.room_auto_expiration.cleanup_inactive_rooms", new_callable=AsyncMock) as cleanup:
            result = await check_expired_rooms(
                session_factory=FakeSession,
                loaded_slugs={"active"},
            )
            assert result == [(2, "old", None)]
            cleanup.assert_not_awaited()
    asyncio.run(run())


def test_run_only_deletes_eligible_rooms():
    async def run():
        rows = [(1, "in-use", None), (2, "old", None)]
        cleanup = AsyncMock(return_value=[(2, "old", None)])
        with patch("app.services.room_auto_expiration.preview_inactive_rooms", new_callable=AsyncMock, return_value=rows), \
             patch("app.services.room_auto_expiration.cleanup_inactive_rooms", cleanup), \
             patch("app.services.room_auto_expiration.hub") as fake_hub:
            fake_hub._rooms = {}
            result = await check_expired_rooms(
                apply=True,
                session_factory=FakeSession,
                loaded_slugs={"in-use"},
            )
            assert result == [(2, "old", None)]
            assert cleanup.await_count == 1
            assert cleanup.await_args.kwargs["only_slug"] == "old"
            assert cleanup.await_args.kwargs["inactive_days"] == 90
    asyncio.run(run())


def test_cleanup_batch_has_a_limit():
    async def run():
        rows = [(i, f"old-{i}", None) for i in range(MAX_ROOMS_PER_CHECK + 5)]
        with patch("app.services.room_auto_expiration.preview_inactive_rooms", new_callable=AsyncMock, return_value=rows):
            found = await check_expired_rooms(session_factory=FakeSession, loaded_slugs=set())
            assert len(found) == MAX_ROOMS_PER_CHECK
    asyncio.run(run())
