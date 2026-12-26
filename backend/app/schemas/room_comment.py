from datetime import datetime
from pydantic import BaseModel, Field


class NewLineComment(BaseModel):
    file_id: str = Field(min_length=1, max_length=160)
    line: int = Field(ge=1)
    anchor: str = Field(min_length=1, max_length=8192)
    line_text: str = Field(max_length=1000)
    text: str = Field(min_length=1, max_length=1000)


class NewReply(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ResolveComment(BaseModel):
    resolved: bool


class CommentItem(BaseModel):
    id: int
    room_id: int
    file_id: str
    line: int
    anchor: str
    line_text: str
    author_id: int
    author_name: str
    text: str
    resolved: bool
    reply_to: int | None
    created_at: datetime
