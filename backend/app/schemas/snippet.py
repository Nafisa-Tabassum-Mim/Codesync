from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

MAX_TITLE_CHARS = 80
MAX_LANGUAGE_CHARS = 40
MAX_CODE_CHARS = 20_000


def _normalize_title(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) > MAX_TITLE_CHARS:
        raise ValueError(f"Title must be at most {MAX_TITLE_CHARS} characters")
    return cleaned or "Untitled"


def _normalize_language(value: str) -> str:
    cleaned = value.strip().lower()
    if len(cleaned) > MAX_LANGUAGE_CHARS:
        raise ValueError(f"Language must be at most {MAX_LANGUAGE_CHARS} characters")
    return cleaned or "plaintext"


def _validate_code(value: str) -> str:
    if not value or len(value) == 0:
        raise ValueError("Code cannot be empty")
    if len(value) > MAX_CODE_CHARS:
        raise ValueError(f"Code must be at most {MAX_CODE_CHARS} characters")
    return value


class CreateSnippetRequest(BaseModel):
    title: str = ""
    language: str = "plaintext"
    code: str

    @field_validator("title")
    @classmethod
    def check_title(cls, v: str) -> str:
        return _normalize_title(v)

    @field_validator("language")
    @classmethod
    def check_language(cls, v: str) -> str:
        return _normalize_language(v)

    @field_validator("code")
    @classmethod
    def check_code(cls, v: str) -> str:
        return _validate_code(v)


class UpdateSnippetRequest(BaseModel):
    title: str | None = None
    language: str | None = None
    code: str | None = None

    @field_validator("title")
    @classmethod
    def check_title(cls, v: str | None) -> str | None:
        return None if v is None else _normalize_title(v)

    @field_validator("language")
    @classmethod
    def check_language(cls, v: str | None) -> str | None:
        return None if v is None else _normalize_language(v)

    @field_validator("code")
    @classmethod
    def check_code(cls, v: str | None) -> str | None:
        return None if v is None else _validate_code(v)


class SnippetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    language: str
    code: str
    created_at: datetime
    updated_at: datetime
