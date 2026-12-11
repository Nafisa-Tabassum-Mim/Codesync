"""RoomEvent (Feature 13f): one line of a room's activity feed.

Only the important things are stored: a run and its result, a language change,
a version saved or restored. "Joined the room" and "created the room" are not
stored here, because room_members.joined_at and rooms.created_at already hold
them; the feed reads those directly.
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RoomEvent(Base):
    __tablename__ = "room_events"
    __table_args__ = (Index("ix_room_events_room_time", "room_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(20))  # run, language, version_saved, version_restored
    detail: Mapped[dict] = mapped_column(JSON, default=dict)  # small, e.g. {"file": "main.py", "verdict": "ok"}
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
