from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RoomGeneration(Base):
    """Feature 9: which "copy" of a room's document browsers should have.

    It changes only when a version is restored (Feature 15), never on a server
    restart. A browser that kept offline edits compares it with the one it saw
    last: the same -> its edits are merged in; different -> the room was restored
    while it was away, so its old copy must not be merged back.
    """

    __tablename__ = "room_generations"

    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True
    )
    generation: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )
