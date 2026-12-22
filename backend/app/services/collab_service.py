import asyncio
import json
import uuid
import logging
from dataclasses import dataclass, field

from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionLocal
from app.models.room import Room, RoomMember
from app.models.room_removed_member import RoomRemovedMember
from app.models.user import User
from app.services.room_doc import RoomDoc
from app.services.room_generation import get_generation
from app.services.room_persistence import load_snapshot, save_snapshot
from app.services.room_lifecycle import touch_room_activity

LANGUAGES = {"python", "javascript", "typescript", "java"}
MAX_UPDATE_BYTES = 1_000_000  # one Yjs update (binary frame)
MAX_SNIPPET_CHARS = 50_000  # starter code sent with seed / language switch
MAX_MESSAGE_CHARS = 400_000  # JSON text frames
MAX_CLIENTS_PER_ROOM = 20
AUTOSAVE_DELAY = 2
logger = logging.getLogger(__name__)


class RoomNotFound(Exception):
    pass


class RoomForbidden(Exception):
    pass


class RoomFull(Exception):
    pass


async def authorize(db: AsyncSession, user: User, slug: str) -> Room:
    """Return the room if the user owns it or has joined it."""
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise RoomNotFound()
    if room.owner_id == user.id:
        return room
    member_id = await db.scalar(
        select(RoomMember.id).where(
            RoomMember.room_id == room.id, RoomMember.user_id == user.id
        )
    )
    if member_id is None:
        raise RoomForbidden()
    removed = await db.scalar(
        select(RoomRemovedMember.id).where(
            RoomRemovedMember.room_id == room.id,
            RoomRemovedMember.user_id == user.id,
        )
    )
    if removed is not None:
        raise RoomForbidden()
    return room


@dataclass(eq=False)
class Client:
    ws: WebSocket
    user_id: int
    name: str
    role: str = "editor"
    email: str = ""


@dataclass
class RoomState:
    doc: RoomDoc = field(default_factory=RoomDoc)
    clients: list[Client] = field(default_factory=list)
    generation: str = field(default_factory=lambda: uuid.uuid4().hex)
    restoring: bool = False
    room_id: int | None = None
    dirty: bool = False
    revision: int = 0
    save_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class CollabHub:
    def __init__(self) -> None:
        self._rooms: dict[str, RoomState] = {}
        self._load_lock = asyncio.Lock()
        self._save_tasks: dict[str, asyncio.Task] = {}

    async def ensure_loaded(self, slug: str, room_id: int) -> RoomState:
        async with self._load_lock:
            state = self._rooms.get(slug)
            if state is not None:
                return state
            async with SessionLocal() as db:
                saved = await load_snapshot(db, room_id)
                # Feature 9: the stored generation, so a restart keeps it and
                # browsers merge their offline edits instead of dropping them
                generation = await get_generation(db, room_id)
                await db.commit()
            doc = RoomDoc()
            if saved:
                doc.apply(saved)
            state = RoomState(doc=doc, room_id=room_id, generation=generation)
            self._rooms[slug] = state
            return state

    def mark_dirty(self, slug: str) -> None:
        state = self._rooms.get(slug)
        if state is None or state.room_id is None:
            return
        state.dirty = True
        state.revision += 1
        task = self._save_tasks.get(slug)
        if task is None or task.done():
            self._save_tasks[slug] = asyncio.create_task(self._autosave(slug))

    async def _autosave(self, slug: str) -> None:
        while True:
            await asyncio.sleep(AUTOSAVE_DELAY)
            state = self._rooms.get(slug)
            if state is None or not state.dirty:
                return
            await self.flush_room(slug)
            if not state.dirty:
                return

    async def flush_room(self, slug: str) -> bool:
        state = self._rooms.get(slug)
        if state is None or state.room_id is None or not state.dirty:
            return True
        async with state.save_lock:
            if not state.dirty:
                return True
            revision = state.revision
            snapshot = state.doc.full_state()
            try:
                async with SessionLocal() as db:
                    await save_snapshot(db, state.room_id, snapshot)
                    await touch_room_activity(db, state.room_id)
                    await db.commit()
            except Exception:
                logger.exception("Unable to save room %s", slug)
                return False
            if state.revision == revision:
                state.dirty = False
            return True

    async def shutdown(self) -> None:
        for slug in list(self._rooms):
            await self.flush_room(slug)
        tasks = list(self._save_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def join(self, slug: str, client: Client) -> RoomState:
        state = self._rooms.setdefault(slug, RoomState())
        if len(state.clients) >= MAX_CLIENTS_PER_ROOM:
            raise RoomFull()
        state.clients.append(client)
        return state

    def leave(self, slug: str, client: Client) -> None:
        state = self._rooms.get(slug)
        if state and client in state.clients:
            state.clients.remove(client)

    async def kick(self, slug: str, user) -> None:
        """Close all open WebSocket tabs for `user` in room `slug` with code 4403."""
        state = self._rooms.get(slug)
        if not state:
            return
        user_id = getattr(user, "id", user)
        targets = [c for c in list(state.clients) if c.user_id == user_id]
        for client in targets:
            self.leave(slug, client)
            try:
                await client.ws.close(code=4403)
            except Exception:
                pass

    async def set_role(self, slug: str, user, role: str) -> None:
        """Update `user`'s role on all open WebSocket tabs for `slug` immediately."""
        state = self._rooms.get(slug)
        if not state:
            return
        user_id = getattr(user, "id", user)
        for client in list(state.clients):
            if client.user_id == user_id:
                client.role = role
                try:
                    await client.ws.send_json({"type": "role", "role": role})
                except Exception:
                    pass

    async def notify_user(self, slug: str, user, message: dict) -> None:
        """Send a room-specific real-time event only to one authenticated user."""
        state = self._rooms.get(slug)
        if not state:
            return
        user_id = getattr(user, "id", user)
        payload = json.dumps(message)
        for client in list(state.clients):
            if client.user_id == user_id:
                try:
                    await client.ws.send_text(payload)
                except Exception:
                    self.leave(slug, client)

    async def _send_all(self, slug: str, send, exclude: Client | None) -> None:
        state = self._rooms.get(slug)
        if not state:
            return
        targets = [c for c in state.clients if c is not exclude]
        results = await asyncio.gather(
            *(send(c.ws) for c in targets), return_exceptions=True
        )
        for client, result in zip(targets, results):
            if isinstance(result, Exception):
                self.leave(slug, client)

    async def broadcast(self, slug: str, message: dict, exclude: Client | None = None):
        payload = json.dumps(message)
        await self._send_all(slug, lambda ws: ws.send_text(payload), exclude)

    async def broadcast_bytes(self, slug: str, data: bytes, exclude: Client | None = None):
        """Yjs updates travel as binary frames."""
        await self._send_all(slug, lambda ws: ws.send_bytes(data), exclude)

    def online_user_ids(self, slug: str) -> set[int]:
        state = self._rooms.get(slug)
        if not state:
            return set()
        return {c.user_id for c in state.clients}

    async def broadcast_presence(self, slug: str) -> None:
        state = self._rooms.get(slug)
        if not state:
            return
        await self.broadcast(
            slug,
            {
                "type": "presence",
                "count": len(state.clients),
                "users": sorted({c.name for c in state.clients}),
                "user_ids": sorted({c.user_id for c in state.clients}),
            },
        )


hub = CollabHub()