"""Feature 13c: what the Settings tab sends."""
from pydantic import BaseModel, EmailStr, Field


class ChangeNameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class ChangeEmailRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)
