"""AiExplanation (Feature 26): one "Explain this error" request.

A row is written for every request that is sent to the AI service. The rows
are what the limits count: how many times one user asked in the last few
minutes, and how many requests the whole server made today (the free Groq
quota is shared by everyone). The code and the program output are NOT stored:
they are sent to the AI service once and then forgotten.
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AiExplanation(Base):
    __tablename__ = "ai_explanations"
    __table_args__ = (Index("ix_ai_explanations_user_time", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    language: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending, ok, failed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
