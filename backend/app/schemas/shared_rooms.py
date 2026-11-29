from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SortOrder = Literal["recent", "name", "members", "created"]


def _ensure_utc(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)
    return v


class JoinByInviteLinkRequest(BaseModel):
    invite_link: str = Field(min_length=1, max_length=512)

    @field_validator("invite_link")
    @classmethod
    def clean_link(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Invite link or room code cannot be empty")
        return cleaned


class SharedRoomMemberInfo(BaseModel):
    name: str
    role: Literal["owner", "member"]
    joined_at: datetime | None = None

    @field_validator("joined_at")
    @classmethod
    def as_utc(cls, v):
        return _ensure_utc(v)


class SharedRoomItem(BaseModel):
    id: int
    slug: str
    name: str
    language: str
    owner_name: str
    is_owner: bool
    member_count: int
    members: list[str] = []
    created_at: datetime
    joined_at: datetime | None = None
    last_accessed_at: datetime | None = None
    invite_path: str

    @field_validator("created_at", "joined_at", "last_accessed_at")
    @classmethod
    def as_utc(cls, v):
        return _ensure_utc(v)


class SharedRoomsListResponse(BaseModel):
    items: list[SharedRoomItem]
    total: int
    filtered_count: int
    query: str = ""
    language: str = "all"
    sort_by: SortOrder = "recent"


class RecentlyJoinedRoomsResponse(BaseModel):
    items: list[SharedRoomItem]
    total: int


class SharedActivityItem(BaseModel):
    id: str
    room_id: int
    room_slug: str
    room_name: str
    language: str
    actor_name: str
    action: str
    detail: str | None = None
    timestamp: datetime

    @field_validator("timestamp")
    @classmethod
    def as_utc(cls, v):
        return _ensure_utc(v)


class SharedActivityResponse(BaseModel):
    items: list[SharedActivityItem]
    total: int


class RoomInformationResponse(BaseModel):
    id: int
    slug: str
    name: str
    language: str
    owner_name: str
    is_owner: bool
    member_count: int
    members: list[SharedRoomMemberInfo]
    created_at: datetime
    joined_at: datetime | None = None
    last_accessed_at: datetime | None = None
    invite_path: str
    recent_activity: list[SharedActivityItem] = []

    @field_validator("created_at", "joined_at", "last_accessed_at")
    @classmethod
    def as_utc(cls, v):
        return _ensure_utc(v)
