import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.controllers import room_notes_controller
from app.models.room import Room, RoomMember
from app.models.room_note import RoomNote
from app.models.user import User
from app.schemas.room_notes import UpdateRoomDescriptionRequest
from app.services import room_notes_service
from app.services.room_notes_service import (
    RoomNoteForbiddenError,
    RoomNoteNotFoundError,
    is_room_editor,
)


def _run(coro):
    return asyncio.run(coro)


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


def test_is_room_editor_allows_owner_and_admin_only():
    owner = User(id=1, name="Mim", email="mim@example.com", password_hash="x")
    member = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    admin = SimpleNamespace(id=9, name="Admin", is_admin=True)
    room = Room(id=10, slug="room-1", name="Algo", language="python", owner_id=1)

    assert is_room_editor(room, owner) is True
    assert is_room_editor(room, admin) is True
    assert is_room_editor(room, member) is False


def test_description_validation_trims_and_rejects_over_1000_chars():
    req = UpdateRoomDescriptionRequest(description="  Setup instructions here  ")
    assert req.description == "Setup instructions here"

    with pytest.raises(ValidationError):
        UpdateRoomDescriptionRequest(description="a" * 1001)


def test_member_can_view_room_info_with_readonly_flag():
    member = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    now = datetime(2026, 11, 30, 12, 0, 0)
    room = Room(id=10, slug="room-1", name="Algo", language="python", owner_id=1, created_at=now)
    membership = RoomMember(id=3, room_id=10, user_id=2, joined_at=now)
    note = RoomNote(id=1, room_id=10, description="Line 1\nLine 2\nFull details", updated_at=now)

    db = AsyncMock()
    db.execute = AsyncMock(return_value=_Result([(room, "Mim")]))
    db.scalar = AsyncMock(side_effect=[membership, note])
    db.scalars = AsyncMock(return_value=_Result(["Zabin"]))

    info = _run(room_notes_service.get_room_info(db, member, "room-1"))
    assert info["description"] == "Line 1\nLine 2\nFull details"
    assert info["is_owner"] is False
    assert info["can_edit"] is False
    assert info["members"] == ["Mim", "Zabin"]


def test_outsider_cannot_view_room_info():
    outsider = User(id=99, name="Outsider", email="out@example.com", password_hash="x")
    room = Room(id=10, slug="room-1", name="Algo", language="python", owner_id=1)

    db = AsyncMock()
    db.execute = AsyncMock(return_value=_Result([(room, "Mim")]))
    db.scalar = AsyncMock(return_value=None)

    with pytest.raises(RoomNoteForbiddenError):
        _run(room_notes_service.get_room_info(db, outsider, "room-1"))


def test_non_owner_cannot_update_description_returns_403():
    member = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    room = Room(id=10, slug="room-1", name="Algo", language="python", owner_id=1)

    db = AsyncMock()
    db.execute = AsyncMock(return_value=_Result([(room, "Mim")]))

    payload = UpdateRoomDescriptionRequest(description="Hacked notes")
    with pytest.raises(HTTPException) as exc:
        _run(
            room_notes_controller.update_room_description(
                "room-1", payload, user=member, db=db
            )
        )
    assert exc.value.status_code == 403


def test_owner_can_update_description():
    owner = User(id=1, name="Mim", email="mim@example.com", password_hash="x")
    now = datetime(2026, 11, 30, 12, 0, 0)
    room = Room(id=10, slug="room-1", name="Algo", language="python", owner_id=1, created_at=now)
    saved_note = RoomNote(id=1, room_id=10, description="Updated room purpose", updated_at=now)

    db = AsyncMock()
    db.add = MagicMock()
    db.execute = AsyncMock(
        side_effect=[
            _Result([(room, "Mim")]),
            _Result([(room, "Mim")]),
        ]
    )
    db.scalar = AsyncMock(side_effect=[None, None, saved_note])
    db.scalars = AsyncMock(return_value=_Result([]))

    with patch.object(db, "refresh", AsyncMock()):
        info = _run(
            room_notes_service.update_room_description(
                db, owner, "room-1", "Updated room purpose"
            )
        )

    assert db.add.called
    assert db.commit.called
    assert info["description"] == "Updated room purpose"
    assert info["can_edit"] is True


def test_missing_room_returns_404():
    owner = User(id=1, name="Mim", email="mim@example.com", password_hash="x")
    db = AsyncMock()
    db.execute = AsyncMock(return_value=_Result([]))

    with pytest.raises(RoomNoteNotFoundError):
        _run(room_notes_service.get_room_info(db, owner, "no-such-room"))
