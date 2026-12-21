"""Feature 13f: the activity feed.

Who changed which file (edited, added, renamed, deleted), language switches and
version saves/restores are stored in room_events; "created the room" and
"joined" come from rooms and room_members. Runs are not recorded. Only people in
a room see its events.
"""
import asyncio
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401  (registers tables)
from app.controllers import room_event_controller
from app.controllers.room_controller import router as room_router
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room, RoomMember
from app.models.room_activity import RoomActivity, utcnow
from app.models.room_event import RoomEvent
from app.models.user import User
from app.services import edit_activity, room_events
from app.services.collab_service import hub
from app.services.room_doc import RoomDoc
from app.services.room_expiration import cleanup_inactive_rooms

T0 = datetime(2026, 12, 1, 9, 0, 0)


def yjs_state(text):
    doc = RoomDoc()
    doc.seed("python", text)
    return doc.full_state()


async def setup():
    """Owner (1) has rooms "Alpha" and "Beta"; Member (2) joined Alpha; Outsider (3) is in neither."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add_all([
            User(id=1, name="Owner", email="o@test.com", password_hash="x"),
            User(id=2, name="Member", email="m@test.com", password_hash="x"),
            User(id=3, name="Outsider", email="x@test.com", password_hash="x"),
        ])
        await db.commit()
        db.add_all([
            Room(id=1, slug="alpha-room", name="Alpha", owner_id=1, created_at=T0),
            Room(id=2, slug="beta-room", name="Beta", owner_id=1, created_at=T0 + timedelta(minutes=1)),
            Room(id=3, slug="other-room", name="Other", owner_id=3, created_at=T0),
        ])
        await db.commit()
        db.add(RoomMember(room_id=1, user_id=2, joined_at=T0 + timedelta(minutes=2)))
        await db.commit()

    app = FastAPI()
    app.include_router(room_event_controller.router)
    app.include_router(room_router)
    current = {"id": 1}

    async def override_db():
        async with sessions() as db:
            yield db

    async def override_user():
        async with sessions() as db:
            user = await db.get(User, current["id"])
            if user is None:
                raise HTTPException(401)
            return user

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return engine, sessions, app, current


async def add_event(sessions, room_id, user_id, kind, detail, minutes):
    async with sessions() as db:
        await room_events.record_event(db, room_id, user_id, kind, detail)
        event = (await db.scalars(select(RoomEvent).order_by(RoomEvent.id.desc()).limit(1))).one()
        event.created_at = T0 + timedelta(minutes=minutes)
        await db.commit()


async def get(app, url):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(url)


def test_feed_lists_every_kind_newest_first_with_room_names():
    async def run():
        engine, sessions, app, current = await setup()
        try:
            await add_event(sessions, 1, 2, "edited", {"file": "main.py"}, 3)
            await add_event(sessions, 1, 1, "language", {"from": "python", "to": "java"}, 4)
            await add_event(sessions, 2, 1, "version_saved", {"version": 7}, 5)
            await add_event(sessions, 1, 1, "version_restored", {"version": 7}, 6)

            response = await get(app, "/api/activity")
            assert response.status_code == 200
            feed = response.json()
            kinds = [(i["kind"], i["room"]["name"], i["user"]["name"]) for i in feed["items"]]
            assert kinds == [
                ("version_restored", "Alpha", "Owner"),
                ("version_saved", "Beta", "Owner"),
                ("language", "Alpha", "Owner"),
                ("edited", "Alpha", "Member"),
                ("joined", "Alpha", "Member"),
                ("created", "Beta", "Owner"),
                ("created", "Alpha", "Owner"),
            ]
            first = feed["items"][0]
            assert first["user"]["isYou"] is True
            assert first["detail"] == {"version": 7}
            assert first["at"].startswith("2026-12-01T09:06:00")
            assert feed["items"][3]["detail"] == {"file": "main.py"}
            assert feed["items"][3]["user"]["isYou"] is False
            # the room filter lists only rooms the user is in, by name
            assert feed["rooms"] == [{"slug": "alpha-room", "name": "Alpha"}, {"slug": "beta-room", "name": "Beta"}]
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_members_see_their_rooms_only_and_outsiders_see_nothing():
    async def run():
        engine, sessions, app, current = await setup()
        try:
            await add_event(sessions, 2, 1, "version_saved", {"version": 1}, 3)  # Beta: member not in it
            await add_event(sessions, 3, 3, "file_created", {"file": "a.py"}, 4)  # Other: outsider's room

            current["id"] = 2
            feed = (await get(app, "/api/activity")).json()
            assert {i["room"]["name"] for i in feed["items"]} == {"Alpha"}
            assert [r["name"] for r in feed["rooms"]] == ["Alpha"]

            current["id"] = 3
            feed = (await get(app, "/api/activity")).json()
            assert {i["room"]["name"] for i in feed["items"]} == {"Other"}
            # another room's feed looks like a missing room
            assert (await get(app, "/api/activity?room=alpha-room")).status_code == 404
            assert (await get(app, "/api/activity?room=no-such-room")).status_code == 404
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_room_filter_shows_one_room():
    async def run():
        engine, sessions, app, current = await setup()
        try:
            await add_event(sessions, 1, 1, "edited", {"file": "main.py"}, 3)
            await add_event(sessions, 2, 1, "file_deleted", {"file": "old.py"}, 4)
            feed = (await get(app, "/api/activity?room=beta-room")).json()
            assert [(i["kind"], i["room"]["slug"]) for i in feed["items"]] == [
                ("file_deleted", "beta-room"),
                ("created", "beta-room"),
            ]
            assert (await get(app, "/api/activity?limit=2")).json()["items"][0]["detail"]["file"] == "old.py"
            assert len((await get(app, "/api/activity?limit=2")).json()["items"]) == 2
            assert (await get(app, "/api/activity?limit=0")).status_code == 422
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_event_details_keep_only_short_known_fields():
    detail = room_events.clean_detail("edited", {"file": "x" * 500, "content": "secret code"})
    assert detail == {"file": "x" * room_events.MAX_FILE_NAME}
    assert room_events.clean_detail("file_renamed", {"from": "a.py", "to": "b.py", "x": 1}) == {"from": "a.py", "to": "b.py"}
    assert room_events.clean_detail("file_deleted", {"file": 7}) == {}
    assert room_events.clean_detail("language", {"from": "python", "to": "java", "x": 1}) == {"from": "python", "to": "java"}
    assert room_events.clean_detail("version_saved", {"version": "7; drop"}) == {}
    with pytest.raises(ValueError):
        asyncio.run(room_events.record_event(None, 1, 1, "chat", {}))
    with pytest.raises(ValueError):  # runs are no longer recorded
        asyncio.run(room_events.record_event(None, 1, 1, "run", {}))


def test_only_the_newest_events_of_a_room_are_kept(monkeypatch):
    async def run():
        engine, sessions, app, current = await setup()
        monkeypatch.setattr(room_events, "MAX_EVENTS_PER_ROOM", 3)
        try:
            for i in range(5):
                await add_event(sessions, 1, 1, "version_saved", {"version": i}, i)
            await add_event(sessions, 2, 1, "version_saved", {"version": 99}, 9)  # other room untouched
            async with sessions() as db:
                kept = (await db.scalars(
                    select(RoomEvent.detail).where(RoomEvent.room_id == 1).order_by(RoomEvent.id)
                )).all()
                assert [d["version"] for d in kept] == [2, 3, 4]
                assert await db.scalar(select(func.count()).where(RoomEvent.room_id == 2)) == 1
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_saving_and_restoring_a_version_go_into_the_feed():
    async def run():
        engine, sessions, app, current = await setup()
        try:
            async with sessions() as db:
                from app.models.room_snapshot import RoomSnapshot
                db.add(RoomSnapshot(room_id=1, state=yjs_state("print('v1')")))
                await db.commit()
            with patch.dict(hub._rooms, {}, clear=False):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    saved = (await client.post("/api/rooms/1/versions")).json()
                    async with sessions() as db:
                        snapshot = await db.get(RoomSnapshot, 1)
                        snapshot.state = yjs_state("print('v2')")
                        await db.commit()
                    restored = await client.post(f"/api/rooms/1/versions/{saved['id']}/restore")
                    assert restored.status_code == 200 and restored.json()["restored"] is True
            feed = (await get(app, "/api/activity?room=alpha-room")).json()["items"]
            stored = [(i["kind"], i["detail"]) for i in feed if i["kind"].startswith("version")]
            assert stored == [
                ("version_restored", {"version": saved["id"]}),
                ("version_saved", {"version": saved["id"]}),
            ]
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_typing_in_one_file_is_one_row_that_moves_up():
    async def run():
        engine, sessions, app, current = await setup()
        try:
            for _ in range(3):  # three bursts of typing in main.py
                await room_events.record_event_safely(sessions, 1, 2, "edited", {"file": "main.py"})
            await room_events.record_event_safely(sessions, 1, 2, "edited", {"file": "utils.py"})
            await room_events.record_event_safely(sessions, 1, 1, "edited", {"file": "main.py"})  # someone else
            await room_events.record_event_safely(sessions, 1, 2, "edited", {"file": "main.py"})  # back to main.py
            feed = (await get(app, "/api/activity?room=alpha-room")).json()["items"]
            edits = [(i["user"]["name"], i["detail"]["file"]) for i in feed if i["kind"] == "edited"]
            assert edits == [("Member", "main.py"), ("Owner", "main.py"), ("Member", "utils.py")]

            # after a long break, the next edit is a new row
            async with sessions() as db:
                for event in (await db.scalars(select(RoomEvent))).all():
                    event.created_at -= room_events.EDIT_SESSION + timedelta(minutes=1)
                await db.commit()
            await room_events.record_event_safely(sessions, 1, 2, "edited", {"file": "main.py"})
            feed = (await get(app, "/api/activity?room=alpha-room")).json()["items"]
            assert len([i for i in feed if i["kind"] == "edited"]) == 4
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_old_run_rows_are_not_shown():
    async def run():
        engine, sessions, app, current = await setup()
        try:
            async with sessions() as db:  # written by the old version of the worker
                db.add(RoomEvent(room_id=1, user_id=2, kind="run", detail={"file": "main.py", "verdict": "ok"}))
                await db.commit()
            feed = (await get(app, "/api/activity")).json()["items"]
            assert "run" not in {i["kind"] for i in feed}
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_changes_from_the_room_socket_go_into_the_feed(monkeypatch):
    async def run():
        engine, sessions, app, current = await setup()
        monkeypatch.setattr(edit_activity, "_last_written", {})
        try:
            changes = [("edited", "main.py"), ("file_created", "utils.py"),
                       ("file_renamed", "utils.py", "helpers.py"), ("file_deleted", "old.py")]
            await edit_activity.record_changes(sessions, 1, 2, changes, now=100.0)
            # typing again a few seconds later writes nothing new
            await edit_activity.record_changes(sessions, 1, 2, [("edited", "main.py")], now=105.0)
            async with sessions() as db:
                assert await db.scalar(select(func.count()).select_from(RoomEvent)) == 4
            feed = (await get(app, "/api/activity?room=alpha-room")).json()["items"]
            stored = sorted((i["kind"], tuple(sorted(i["detail"].items()))) for i in feed if i["kind"] not in ("joined", "created"))
            assert stored == [
                ("edited", (("file", "main.py"),)),
                ("file_created", (("file", "utils.py"),)),
                ("file_deleted", (("file", "old.py"),)),
                ("file_renamed", (("from", "utils.py"), ("to", "helpers.py"))),
            ]
            assert {i["user"]["name"] for i in feed if i["kind"] == "edited"} == {"Member"}
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_a_broken_database_never_breaks_the_room():
    def broken_sessions():
        raise RuntimeError("database is down")

    asyncio.run(room_events.record_event_safely(broken_sessions, 1, 2, "edited", {"file": "main.py"}))
    # logs the problem, raises nothing


def test_an_expired_room_loses_its_events():
    async def run():
        engine, sessions, app, current = await setup()
        try:
            await add_event(sessions, 1, 1, "edited", {"file": "main.py"}, 3)
            async with sessions() as db:
                db.add(RoomActivity(room_id=1, last_active_at=utcnow() - timedelta(days=120)))
                await db.commit()
                await cleanup_inactive_rooms(db, inactive_days=90, apply=True, only_slug="alpha-room")
            async with sessions() as db:
                assert await db.scalar(select(func.count()).select_from(RoomEvent)) == 0
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_the_room_document_says_which_files_a_person_changed():
    from pycrdt import Doc, Map, Text

    server = RoomDoc()
    server.seed("python", "print(1)")
    client = Doc()
    client.apply_update(server.full_state())
    files, main = client.get("workspaceFiles", type=Map), client.get("text", type=Text)

    def send():
        return server.apply_tracked(client.get_update(server.doc.get_state()))[1]

    main.insert(0, "# hi\n")
    assert send() == [("edited", "main.py")]
    with client.transaction():  # a new file with code in it is "added", not also "edited"
        files["f1"] = Map({"name": "a.py", "folderId": None, "content": Text("x = 1")})
    assert send() == [("file_created", "a.py")]
    files["f1"]["content"].insert(0, "y = 2\n")
    assert send() == [("edited", "a.py")]
    files["f1"]["name"] = "b.py"
    assert send() == [("file_renamed", "a.py", "b.py")]
    files["f1"]["folderId"] = "some-folder"  # moving a file is not reported
    assert send() == []
    del files["f1"]
    assert send() == [("file_deleted", "b.py")]
    assert server.apply_tracked(client.get_update())[1] == []  # a repeat changes nothing

    # loading a saved room or restoring a version is not anyone's edit
    loaded = RoomDoc()
    loaded.apply(server.full_state())
    server.set_language("java", None)
    assert loaded._changes is None and server._changes is None
