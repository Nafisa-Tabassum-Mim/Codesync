import json
import logging
import uuid
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.database import SessionLocal
from app.services import access_service, auth_service, chat_service, collab_service, edit_activity, room_events
from app.services.collab_service import Client, hub
from app.services.room_doc import EMPTY_UPDATE, InvalidUpdate
from app.services.room_lifecycle import touch_room_activity
from app.services.voice_service import VoiceProblem, voice_rooms

logger = logging.getLogger(__name__)
router = APIRouter(tags=["collaboration"])

UNAUTHENTICATED = 4401
FORBIDDEN = 4403
NOT_FOUND = 4404
ROOM_FULL = 4409
ORIGIN_REJECTED = 1008
LOOPBACK_HOSTS = {"localhost", "127.0.0.1"}

# one stable color per user, so a person has the same color on every screen
CURSOR_COLORS = [
    "#f97316", "#38bdf8", "#a78bfa", "#34d399", "#f472b6",
    "#facc15", "#fb7185", "#2dd4bf", "#818cf8", "#a3e635",
]
MAX_AWARENESS_CHARS = 20_000


def color_for(user_id: int) -> str:
    return CURSOR_COLORS[user_id % len(CURSOR_COLORS)]


def _is_allowed_origin(websocket: WebSocket) -> bool:
    origin = websocket.headers.get("origin")
    if not origin:
        return False
    if origin in settings.CORS_ORIGINS:
        return True
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    # Allow Vite/dev proxies running on another loopback port when Origin matches Host
    host = websocket.headers.get("host")
    return (
        parsed.scheme in {"http", "https"}
        and parsed.hostname in LOOPBACK_HOSTS
        and bool(host)
        and parsed.netloc == host
    )


@router.websocket("/api/ws/rooms/{slug}")
async def room_socket(websocket: WebSocket, slug: str):
    # CORS does not cover WebSockets, so check the Origin header yourself
    if not _is_allowed_origin(websocket):
        logger.warning(
            "Rejected WebSocket for room %s due to origin=%r host=%r",
            slug,
            websocket.headers.get("origin"),
            websocket.headers.get("host"),
        )
        await websocket.close(code=ORIGIN_REJECTED)
        return
    await websocket.accept()
    user_id = websocket.session.get("user_id")
    if not user_id:
        await websocket.close(code=UNAUTHENTICATED)
        return
    async with SessionLocal() as db:
        user = await auth_service.get_user_by_id(db, user_id)
        if user is None:
            await websocket.close(code=UNAUTHENTICATED)
            return
        try:
            room = await collab_service.authorize(db, user, slug)
        except collab_service.RoomNotFound:
            await websocket.close(code=NOT_FOUND)
            return
        except collab_service.RoomForbidden:
            await websocket.close(code=FORBIDDEN)
            return
        await touch_room_activity(db, room.id)
        await db.commit()
        role = await access_service.get_user_role(db, room, user.id)
        client = Client(
            ws=websocket,
            user_id=user.id,
            name=user.name,
            role=role,
            email=user.email.strip().lower(),
        )
        conn = uuid.uuid4().hex  # unique id for this connection (one per tab)
        me = {
            "id": user.id,
            "name": user.name,
            "color": color_for(user.id),
            "conn": conn,
            "role": role,
        }
    await hub.ensure_loaded(slug, room.id)
    try:
        state = hub.join(slug, client)
    except collab_service.RoomFull:
        await websocket.close(code=ROOM_FULL)
        return

    doc = state.doc
    try:
        # "you" tells this client its own name and color for its live cursor
        await websocket.send_json({"type": "init", "you": me, "generation": state.generation})
        # 1) everything the room has so far, 2) then tell the client it is caught up
        await websocket.send_bytes(doc.full_state())
        await websocket.send_json({"type": "synced"})
        await websocket.send_json(voice_rooms.state(slug))
        await hub.broadcast_presence(slug)

        while True:
            try:
                message = await websocket.receive()
            except WebSocketDisconnect:
                break
            if message["type"] == "websocket.disconnect":
                break
            if state.restoring or hub._rooms.get(slug) is not state:
                await websocket.close(code=4001)
                break

            # ---- binary frame: a Yjs update (typing, or full state on reconnect)
            data = message.get("bytes")
            if data is not None:
                if client.role == "viewer":
                    continue
                if len(data) > collab_service.MAX_UPDATE_BYTES:
                    await websocket.close(code=1009)
                    break
                try:
                    news, changes = doc.apply_tracked(data)
                except InvalidUpdate:
                    continue
                if news != EMPTY_UPDATE:  # duplicates are not re-broadcast
                    hub.mark_dirty(slug)
                    await hub.broadcast_bytes(slug, news, exclude=client)
                    # Feature 13f: who changed which file goes into the activity feed
                    if changes:
                        await edit_activity.record_changes(SessionLocal, room.id, client.user_id, changes)
                continue

            # ---- text frame: JSON control messages
            raw = message.get("text")
            if raw is None:
                continue
            if len(raw) > collab_service.MAX_MESSAGE_CHARS:
                await websocket.close(code=1009)
                break
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            kind = msg.get("type")

            if kind in ('voice_state_request', 'voice_join', 'voice_leave', 'voice_mute', 'voice_signal'):
                if kind == 'voice_state_request':
                    await websocket.send_json(voice_rooms.state(slug))
                elif kind == 'voice_join':
                    result = voice_rooms.join(slug, conn, user.id, user.name, socket=websocket)
                    await websocket.send_json(result)
                    if result['type'] == 'voice_joined':
                        await hub.broadcast(slug, voice_rooms.state(slug))
                elif kind == 'voice_leave':
                    if voice_rooms.leave(slug, conn):
                        await hub.broadcast(slug, voice_rooms.state(slug))
                elif kind == 'voice_mute':
                    if voice_rooms.mute(slug, conn, msg.get('muted')):
                        await hub.broadcast(slug, voice_rooms.state(slug))
                else:
                    try:
                        target, payload = voice_rooms.signal(
                            slug, conn, msg.get('to'), msg.get('signal')
                        )
                    except VoiceProblem:
                        continue
                    target_socket = voice_rooms.socket_for(slug, target)
                    if target_socket is not None:
                        try:
                            await target_socket.send_json(payload)
                        except RuntimeError:
                            pass
                continue

            if kind == "awareness":  # live cursors and selections
                update = msg.get("update")
                if not isinstance(update, str) or len(update) > MAX_AWARENESS_CHARS:
                    continue
                await hub.broadcast(
                    slug, {"type": "awareness", "update": update}, exclude=client
                )
                continue

            if kind == "output":  # relay run results to everyone else
                output = msg.get("output")
                if not isinstance(output, str) or len(output) > 200_000:
                    continue
                await hub.broadcast(
                    slug,
                    {
                        "type": "output",
                        "output": output,
                        "isError": bool(msg.get("isError")),
                        "user": client.name,
                    },
                    exclude=client,
                )
                continue

            if kind == "chat":
                client_id = msg.get("clientId")
                try:
                    async with SessionLocal() as db:
                        saved_msg = await chat_service.save_message(
                            db, room.id, client.user_id, msg.get("text"), user_name=client.name
                        )
                except chat_service.ChatRateLimited as exc:
                    await websocket.send_json(
                        {"type": "chat_error", "error": str(exc), "clientId": client_id}
                    )
                    continue
                except chat_service.ChatValidationError as exc:
                    await websocket.send_json(
                        {"type": "chat_error", "error": str(exc), "clientId": client_id}
                    )
                    continue
                except Exception:
                    logger.exception("Failed to save chat message in room %s", slug)
                    await websocket.send_json(
                        {
                            "type": "chat_error",
                            "error": "Could not send message. Please try again.",
                            "clientId": client_id,
                        }
                    )
                    continue
                payload = {"type": "chat", "message": saved_msg}
                if isinstance(client_id, str) and len(client_id) <= 64:
                    payload["clientId"] = client_id
                await hub.broadcast(slug, payload)
                continue

            if kind in ("seed", "language"):
                if client.role == "viewer":
                    continue
                language, snippet = msg.get("language"), msg.get("snippet")
                # a language switch may omit the snippet (keep the code as it is)
                snippet_ok = (snippet is None and kind == "language") or (
                    isinstance(snippet, str)
                    and len(snippet) <= collab_service.MAX_SNIPPET_CHARS
                )
                if language not in collab_service.LANGUAGES or not snippet_ok:
                    continue
                previous = doc.language
                # the server decides the order, so two people clicking at once
                # (or two people opening an empty room) cannot clash
                news = (
                    doc.seed(language, snippet)
                    if kind == "seed"
                    else doc.set_language(language, snippet)
                )
                if news != EMPTY_UPDATE:
                    hub.mark_dirty(slug)
                    await hub.broadcast_bytes(slug, news)  # everyone, sender included
                    # Feature 13f: a real switch goes into the activity feed
                    if kind == "language" and previous and previous != language:
                        await room_events.record_event_safely(
                            SessionLocal, room.id, client.user_id, room_events.LANGUAGE,
                            {"from": previous, "to": language},
                        )
    except WebSocketDisconnect:
        pass
    finally:
        if voice_rooms.leave(slug, conn):
            await hub.broadcast(slug, voice_rooms.state(slug))
        hub.leave(slug, client)
        current = hub._rooms.get(slug)
        if current is state:
            if not current.clients:
                await hub.flush_room(slug)
            # tell the others to remove this connection's cursor right away
            await hub.broadcast(slug, {"type": "left", "conn": conn})
            await hub.broadcast_presence(slug)