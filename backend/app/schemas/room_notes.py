from datetime import datetime, timezone

from pydantic import BaseModel, Field, field_validator


class UpdateRoomDescriptionRequest(BaseModel):
    description: str = Field(default="", max_length=1000)

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str) -> str:
        return value.strip()


class RoomInfoWithDescriptionResponse(BaseModel):
    id: int
    slug: str
    name: str
    language: str
    owner_name: str
    is_owner: bool
    can_edit: bool
    member_count: int
    members: list[str] = []
    description: str = ""
    created_at: datetime
    joined_at: datetime | None = None
    updated_at: datetime | None = None

    @field_validator("created_at", "joined_at", "updated_at")
    @classmethod
    def ensure_utc(cls, value):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
