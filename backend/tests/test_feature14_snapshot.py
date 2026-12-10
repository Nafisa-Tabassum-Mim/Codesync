import asyncio

from app.services.room_doc import RoomDoc
from app.services.room_persistence import load_snapshot, save_snapshot


class MemorySession:
    def __init__(self):
        self.rows = {}
        self.commits = 0

    async def get(self, model, room_id):
        return self.rows.get(room_id)

    def add(self, row):
        self.rows[row.room_id] = row

    async def commit(self):
        self.commits += 1


def test_snapshot_can_be_loaded_into_new_yjs_document():
    original = RoomDoc()
    original.seed("python", "print('saved')\n")
    restored = RoomDoc()
    restored.apply(original.full_state())
    assert restored.content == original.content
    assert restored.language == "python"


def test_database_service_creates_and_updates_snapshot():
    async def run():
        session = MemorySession()
        assert await load_snapshot(session, 7) is None
        await save_snapshot(session, 7, b"first")
        assert await load_snapshot(session, 7) == b"first"
        await save_snapshot(session, 7, b"second")
        assert await load_snapshot(session, 7) == b"second"
        assert session.commits == 2
        assert len(session.rows) == 1
    asyncio.run(run())
