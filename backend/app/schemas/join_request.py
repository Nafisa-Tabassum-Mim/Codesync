from pydantic import BaseModel


class ReviewJoinRequest(BaseModel):
    reason: str | None = None
