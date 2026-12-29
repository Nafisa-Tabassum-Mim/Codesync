"""Feature 20: GET /api/stats and the numbers the load test reports."""
import asyncio
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.controllers import stats_controller
from app.dependencies import get_current_user
from app.services import stats_service
from app.services.collab_service import MAX_CLIENTS_PER_ROOM, CollabHub, RoomState
from tests.loadtest import room_load


class FakeQueue:
    def __init__(self, counts=None, broken=False):
        self.counts, self.broken = counts or {}, broken

    async def getJobCounts(self, *types):
        if self.broken:
            raise ConnectionError("redis is down")
        return {t: self.counts.get(t, 0) for t in types}


def hub_with(*room_sizes):
    hub = CollabHub()
    for i, size in enumerate(room_sizes):
        hub._rooms[f"room-{i}"] = RoomState(clients=[object()] * size)
    return hub


def test_room_numbers_count_only_rooms_someone_has_open():
    assert stats_service.room_stats(hub_with(3, 0, 20, 1)) == {
        "open": 3, "connections": 24, "largestRoom": 20, "maxPerRoom": MAX_CLIENTS_PER_ROOM,
    }
    assert stats_service.room_stats(hub_with()) == {
        "open": 0, "connections": 0, "largestRoom": 0, "maxPerRoom": MAX_CLIENTS_PER_ROOM,
    }


def test_run_numbers_and_a_queue_that_is_down():
    stats = asyncio.run(stats_service.queue_stats(FakeQueue({"waiting": 4, "prioritized": 1, "active": 2})))
    assert stats["available"] is True and stats["waiting"] == 5 and stats["running"] == 2
    assert asyncio.run(stats_service.queue_stats(FakeQueue(broken=True))) == {"available": False}


def make_app(user):
    app = FastAPI()
    app.include_router(stats_controller.router)

    async def current_user():
        if user is None:
            raise HTTPException(401, "Not logged in")
        return user

    app.dependency_overrides[get_current_user] = current_user
    return app


def get_stats(app):
    async def run():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.get("/api/stats")

    return asyncio.run(run())


def test_stats_need_a_login_and_show_counts_only(monkeypatch):
    monkeypatch.setattr(stats_controller, "hub", hub_with(2, 5))
    monkeypatch.setattr(stats_controller, "get_queue", lambda: FakeQueue({"waiting": 1}))
    assert get_stats(make_app(None)).status_code == 401

    response = get_stats(make_app(SimpleNamespace(id=1)))
    assert response.status_code == 200
    body = response.json()
    assert body["rooms"] == {"open": 2, "connections": 7, "largestRoom": 5, "maxPerRoom": MAX_CLIENTS_PER_ROOM}
    assert body["runs"]["waiting"] == 1 and body["runs"]["running"] == 0
    assert body["uptimeSeconds"] >= 0
    assert "room-0" not in response.text  # no room links


def test_percentiles_use_the_nearest_rank():
    values = list(range(1, 101))
    assert room_load.percentile(values, 0.5) == 50
    assert room_load.percentile(values, 0.95) == 95
    assert room_load.percentile([7.0], 0.95) == 7.0
    assert room_load.percentile([], 0.95) == 0.0


def test_edit_delays_count_every_receiver_and_spot_missing_ones():
    people = [SimpleNamespace(index=i, seen={}) for i in range(3)]
    sent = {1: (0, 10.0), 2: (1, 20.0)}
    people[1].seen[1], people[2].seen[1] = 10.010, 10.030  # edit 1 reached both others
    people[0].seen[2] = 20.005  # edit 2 never reached person 2
    report = room_load.edit_delays(people, sent)
    assert report["edits"] == 2 and report["missing"] == 1
    assert report["deliveries"]["count"] == 3
    assert report["reachEveryone"] == {"count": 1, "median": 30.0, "p95": 30.0, "max": 30.0}


def test_each_person_notices_edit_markers_as_they_arrive():
    from pycrdt import Doc, Text

    sender = Doc()
    text = sender.get("text", type=Text)
    person = room_load.Person(index=1, http=None)
    text.insert(0, "print(1)\n# [[e7]] typed by Load 1")
    person.doc.apply_update(sender.get_update())
    before = sender.get_state()
    text.insert(len(text), "\n# [[e8]] typed by Load 2")
    person.doc.apply_update(sender.get_update(before))
    assert set(person.seen) == {7, 8}


def test_the_defaults_fill_one_room():
    args = room_load.parse_args([])
    assert args.users == room_load.ROOM_LIMIT == MAX_CLIENTS_PER_ROOM
    assert args.runs == 10 and args.edits == 10


def test_cleanup_deletes_only_load_test_accounts_and_their_rooms():
    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app import models  # noqa: F401  (registers tables)
    from app.core.database import Base, enable_sqlite_foreign_keys
    from app.models.room import Room, RoomMember
    from app.models.user import User
    from tests.loadtest import cleanup

    run_a = [f"loadtest-20261218120000-abc123-{i}@example.com" for i in range(3)]
    old_run = "loadtest-20261201090000-0f0f0f-20@example.com"
    by_hand = [
        "dania@example.com",
        "loadtest-me@example.com",  # looks similar, but a person made it
        "loadtest-20261218120000-abc123-1@gmail.com",
    ]

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        enable_sqlite_foreign_keys(engine)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as db:
                for i, email in enumerate(run_a + [old_run] + by_hand, start=1):
                    db.add(User(id=i, name=f"U{i}", email=email, password_hash="x"))
                await db.commit()
                db.add(Room(id=1, slug="load-room", name="Load test", owner_id=1))
                db.add(Room(id=2, slug="my-room", name="Mine", owner_id=5))
                await db.commit()
                db.add_all([RoomMember(room_id=1, user_id=2), RoomMember(room_id=2, user_id=3)])
                await db.commit()

                # one run deletes only its own accounts
                assert await cleanup.delete_loadtest_accounts(db, run_a) == 3
                left = set((await db.scalars(select(User.email))).all())
                assert left == {old_run, *by_hand}
                assert (await db.scalars(select(Room.slug))).all() == ["my-room"]
                assert await db.scalar(select(func.count()).select_from(RoomMember)) == 0

                # the cleanup command clears what earlier runs left behind
                assert await cleanup.delete_loadtest_accounts(db) == 1
                assert set((await db.scalars(select(User.email))).all()) == set(by_hand)
                assert await cleanup.delete_loadtest_accounts(db) == 0
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_load_test_emails_match_the_cleanup_rule():
    from tests.loadtest import cleanup

    assert cleanup.is_loadtest_email(room_load.loadtest_email("20261218120000-abc123", 20))
    assert not cleanup.is_loadtest_email("loadtest-me@example.com")
    assert not cleanup.is_loadtest_email("")
