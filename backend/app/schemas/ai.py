"""Request and response bodies for Feature 26 (Explain this error)."""
from pydantic import BaseModel, Field


class ExplainRequest(BaseModel):
    language: str = Field(min_length=1, max_length=20)
    code: str = Field(min_length=1, max_length=50_000)  # the Run limit (execution_service.MAX_CODE)
    output: str = Field(default="", max_length=20_000)  # the failed run's output and message


class ExplainResponse(BaseModel):
    explanation: str
    model: str
    remaining: int  # requests this user has left in the current window
