import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.controllers import invite_join_controller
from app.models.room import Room, RoomMember
from app.models.user import User
from app.schemas.invite_join import InviteLinkJoinRequest
from app.services import invite_join_service
from app.services.invite_join_service import (
    INVALID_INVITE_MESSAGE,
    InvalidOrExpiredInviteError,
    parse_invite_link_slug,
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


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("http://localhost:5173/room/abc123_XYZ", "abc123_XYZ"),
        ("https://codesync.app/room/room-slug-9/?ref=share#top", "room-slug-9"),
        ("/room/valid_slug_1", "valid_slug_1"),
        ("direct_slug_99", "direct_slug_99"),
    ],
)
def test_parse_invite_link_slug_valid(raw, expected):
    assert parse_invite_link_slug(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "https://codesync.app/dashboard",
        "ftp://localhost:5173/room/abc123",
        "/other/abc123",
        "../../etc/passwd",
        "ab",
        "bad slug with spaces",
    ],
)
def test_parse_invite_link_slug_invalid_raises_friendly_message(bad):
    with pytest.raises(InvalidOrExpiredInviteError) as exc:
        parse_invite_link_slug(bad)
    assert str(exc.value) == INVALID_INVITE_MESSAGE


def test_join_room_via_invite_link_adds_shared_member():
    user = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    now = datetime(2026, 11, 30, 10, 0, 0)
    room = Room(
        id=5,
        slug="invite-slug-123",
        name="Python Collab",
        language="python",
        owner_id=1,
        created_at=now,
    )

    db = AsyncMock()
    db.add = MagicMock()
    db.execute = AsyncMock(
        side_effect=[
            _Result([(room, "Mim")]),
            _Result([(5, 1)]),
            _Result([(5, "Room notes")]),
        ]
    )
    db.scalar = AsyncMock(return_value=None)
    db.scalars = AsyncMock(return_value=_Result(["Zabin"]))

    async def fake_refresh(obj):
        obj.joined_at = now + timedelta(minutes=2)

    db.refresh = AsyncMock(side_effect=fake_refresh)

    with patch(
        "app.services.invite_join_service.access_service.admit",
        new=AsyncMock(return_value=("viewer", True)),
    ) as admit:
        joined = _run(
            invite_join_service.join_room_via_invite_link(
                db,
                user,
                "http://localhost:5173/room/invite-slug-123?invite=view-secret",
            )
        )

    assert admit.await_args.kwargs["invite"] == "view-secret"
    assert db.add.called
    assert db.commit.called
    assert joined["slug"] == "invite-slug-123"
    assert joined["name"] == "Python Collab"
    assert joined["is_owner"] is False
    assert joined["member_count"] == 2
    assert joined["members"] == ["Mim", "Zabin"]


def test_join_room_via_invite_link_expired_or_missing_room():
    user = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    db = AsyncMock()
    db.execute = AsyncMock(return_value=_Result([]))

    payload = InviteLinkJoinRequest(invite_link="http://localhost:5173/room/expired_slug")
    with pytest.raises(HTTPException) as exc:
        _run(invite_join_controller.join_room_via_invite(payload, user=user, db=db))
    assert exc.value.status_code == 404
    assert exc.value.detail == INVALID_INVITE_MESSAGE


def test_get_recently_joined_rooms_returns_latest_first():
    user = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    now = datetime(2026, 11, 30, 12, 0, 0)
    r_new = Room(id=1, slug="room-new", name="Newest", language="javascript", owner_id=1, created_at=now - timedelta(days=1))
    r_old = Room(id=2, slug="room-old", name="Older", language="python", owner_id=3, created_at=now - timedelta(days=2))

    db = AsyncMock()
    db.execute = AsyncMock(
        side_effect=[
            _Result([(r_new, now, "Mim"), (r_old, now - timedelta(hours=3), "Dania")]),
            _Result([(1, 2), (2, 1)]),
            _Result([(1, "First room note"), (2, "")]),
        ]
    )

    res = _run(invite_join_service.get_recently_joined_rooms(db, user, limit=5))
    assert res["total"] == 2
    assert [item["slug"] for item in res["items"]] == ["room-new", "room-old"]
    assert res["items"][0]["member_count"] == 3
