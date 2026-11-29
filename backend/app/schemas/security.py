from typing import Literal

from pydantic import BaseModel, Field

Language = Literal["python", "javascript", "typescript", "java"]


class ProtectedExecuteRequest(BaseModel):
    language: str = Field(min_length=1, max_length=30)
    sourceCode: str = Field(default="")
    filename: str | None = Field(default=None, max_length=64)
    stdin: str = Field(default="")


class ValidationIssue(BaseModel):
    code: str
    message: str
    severity: Literal["error", "warning"] = "error"
    pattern: str | None = None


class CodeValidationResponse(BaseModel):
    valid: bool
    code_chars: int
    code_bytes: int
    line_count: int
    max_chars: int
    max_bytes: int
    max_lines: int
    issues: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []


class RateLimitStatusResponse(BaseModel):
    limit_per_minute: int
    limit_per_hour: int
    remaining_minute: int
    remaining_hour: int
    reset_seconds: int
    cooldown_seconds: float
    active_executions: int
    max_concurrent: int


class ProtectedRunResult(BaseModel):
    stdout: str
    stderr: str
    output: str
    code: int
    truncated: bool = False
    terminated_reason: str = "completed"
    output_bytes: int = 0


class ProtectedExecuteResponse(BaseModel):
    language: str
    run: ProtectedRunResult
    rate_limit: RateLimitStatusResponse
    warnings: list[ValidationIssue] = []
