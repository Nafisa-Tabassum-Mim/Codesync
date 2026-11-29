import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.controllers import shared_rooms_controller
from app.models.room import Room, RoomMember
from app.models.user import User
from app.schemas.shared_rooms import JoinByInviteLinkRequest
from app.services import shared_rooms_service
from app.services.shared_rooms_service import (
    InvalidInviteLinkError,
    OwnerCannotLeaveError,
    SharedRoomForbiddenError,
    SharedRoomNotFoundError,
    extract_room_slug,
)


def _run(coro):
    return asyncio.run(coro)


# ---- 1. Invite Link Parsing ----

@pytest.mark.parametrize(
    "raw,expected",
    [
        ("http://localhost:5173/room/abc123_XYZ-9", "abc123_XYZ-9"),
        ("https://codesync.app/room/my-room-slug/?ref=invite#top", "my-room-slug"),
        ("/room/room_9988", "room_9988"),
        ("plain_slug_123", "plain_slug_123"),
    ],
)
def test_extract_room_slug_valid(raw, expected):
    assert extract_room_slug(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "https://codesync.app/dashboard",
        "ftp://codesync.app/room/abc123",
        "/other/abc123",
        "../../etc/passwd",
        "ab",  # too short
        "bad slug with spaces",
    ],
)
def test_extract_room_slug_invalid(bad):
    with pytest.raises(InvalidInviteLinkError):
        extract_room_slug(bad)


# ---- 2. Shared Rooms List Filtering, Sorting, Room Info, Activity & Leave ----

class _ScalarResult:
    def __init__(self, values):
        self._values = values

    def scalars(self):
        return self

    def all(self):
        return list(self._values)

    def first(self):
        return self._values[0] if self._values else None


def test_list_enhanced_shared_rooms_filters_and_sorts():
    user = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    now = datetime(2026, 11, 20, 12, 0, 0)

    r1 = Room(id=10, slug="slug-alpha", name="Alpha Python", language="python", owner_id=1, created_at=now - timedelta(days=3))
    r2 = Room(id=11, slug="slug-beta", name="Beta JS", language="javascript", owner_id=3, created_at=now - timedelta(days=1))
    r3 = Room(id=12, slug="slug-gamma", name="Gamma Py", language="python", owner_id=1, created_at=now - timedelta(days=2))

    rows = [
        (r1, now - timedelta(hours=5), "Mim"),
        (r2, now - timedelta(hours=1), "Sarida"),
        (r3, now - timedelta(hours=3), "Mim"),
    ]

    db = AsyncMock()
    db.execute = AsyncMock(return_value=_ScalarResult(rows))

    with (
        patch.object(
            shared_rooms_service,
            "_member_counts_and_names",
            AsyncMock(return_value=({10: 4, 11: 1, 12: 2}, {10: ["Zabin"], 11: ["Zabin"], 12: ["Zabin"]})),
        ),
        patch.object(
            shared_rooms_service,
            "_last_access_by_room",
            AsyncMock(return_value={}),
        ),
    ):
        # Filter by language + query
        filtered = _run(
            shared_rooms_service.list_enhanced_shared_rooms(
                db, user, q="mim", language="python", sort_by="members"
            )
        )
        assert filtered["total"] == 3
        assert filtered["filtered_count"] == 2
        assert [item["slug"] for item in filtered["items"]] == ["slug-alpha", "slug-gamma"]

        # Sort by name
        by_name = _run(
            shared_rooms_service.list_enhanced_shared_rooms(
                db, user, q="", language="all", sort_by="name"
            )
        )
        assert [item["name"] for item in by_name["items"]] == [
            "Alpha Python",
            "Beta JS",
            "Gamma Py",
        ]

        # Recently joined returns newest first
        recent = _run(shared_rooms_service.list_recently_joined_rooms(db, user, limit=2))
        assert len(recent["items"]) == 2
        assert recent["items"][0]["slug"] == "slug-beta"


def test_get_room_information_access_control_and_members():
    owner = User(id=1, name="Mim", email="mim@example.com", password_hash="x")
    member_user = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    outsider = User(id=99, name="Outsider", email="out@example.com", password_hash="x")

    now = datetime(2026, 11, 20, 12, 0, 0)
    room = Room(id=10, slug="room-xyz", name="Algo Room", language="python", owner_id=1, created_at=now)
    membership = RoomMember(id=5, room_id=10, user_id=2, joined_at=now + timedelta(minutes=5))

    # Missing room -> 404
    db_missing = AsyncMock()
    db_missing.execute = AsyncMock(return_value=_ScalarResult([]))
    with pytest.raises(SharedRoomNotFoundError):
        _run(shared_rooms_service.get_room_information(db_missing, owner, "missing"))

    # Outsider -> 403
    db_forbidden = AsyncMock()
    db_forbidden.execute = AsyncMock(return_value=_ScalarResult([(room, "Mim")]))
    db_forbidden.scalar = AsyncMock(return_value=None)
    with pytest.raises(SharedRoomForbiddenError):
        _run(shared_rooms_service.get_room_information(db_forbidden, outsider, "room-xyz"))

    # Member -> returns full Room Information
    db_ok = AsyncMock()
    db_ok.execute = AsyncMock(
        side_effect=[
            _ScalarResult([(room, "Mim")]),
            _ScalarResult([("Zabin", membership.joined_at)]),
            _ScalarResult([]),  # _last_access_by_room
            _ScalarResult([]),  # SharedRoomActivity log rows
        ]
    )
    db_ok.scalar = AsyncMock(return_value=membership)

    info = _run(shared_rooms_service.get_room_information(db_ok, member_user, "room-xyz"))
    assert info["slug"] == "room-xyz"
    assert info["member_count"] == 2
    assert info["members"][0]["role"] == "owner"
    assert info["members"][1]["name"] == "Zabin"
    assert info["members"][1]["role"] == "member"
    assert len(info["recent_activity"]) >= 2  # created + joined


def test_leave_shared_room_blocks_owner_and_allows_member():
    owner = User(id=1, name="Mim", email="mim@example.com", password_hash="x")
    member = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    room = Room(id=10, slug="room-xyz", name="Algo Room", language="python", owner_id=1)
    membership = RoomMember(id=5, room_id=10, user_id=2)

    db_owner = AsyncMock()
    db_owner.scalar = AsyncMock(return_value=room)
    with pytest.raises(OwnerCannotLeaveError):
        _run(shared_rooms_service.leave_shared_room(db_owner, owner, "room-xyz"))

    db_member = AsyncMock()
    db_member.add = MagicMock()
    db_member.scalar = AsyncMock(side_effect=[room, membership])
    _run(shared_rooms_service.leave_shared_room(db_member, member, "room-xyz"))
    assert db_member.delete.called


def test_controller_join_by_invite_link_rejects_bad_link():
    user = User(id=2, name="Zabin", email="zabin@example.com", password_hash="x")
    db = AsyncMock()
    payload = JoinByInviteLinkRequest(invite_link="https://evil.com/not-a-room")
    with pytest.raises(HTTPException) as exc:
        _run(shared_rooms_controller.join_room_by_invite_link(payload, user=user, db=db))
    assert exc.value.status_code == 400
