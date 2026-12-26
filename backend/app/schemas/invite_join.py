from datetime import datetime, timezone

from pydantic import BaseModel, Field, field_validator


class InviteLinkJoinRequest(BaseModel):
    invite_link: str = Field(min_length=1, max_length=512)
    invite: str | None = None
    password: str | None = None

    @field_validator("invite_link")
    @classmethod
    def strip_link(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Invite link cannot be empty")
        return cleaned


class InviteJoinRoomResponse(BaseModel):
    id: int
    slug: str
    name: str
    language: str
    owner_name: str
    is_owner: bool
    member_count: int
    description: str = ""
    created_at: datetime
    joined_at: datetime | None = None
    members: list[str] = []
    role: str = "editor"

    @field_validator("created_at", "joined_at")
    @classmethod
    def ensure_utc(cls, value):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class RecentlyJoinedListResponse(BaseModel):
    items: list[InviteJoinRoomResponse]
    total: int
