from pydantic import BaseModel


class SetPasswordRequest(BaseModel):
    password: str | None = None


class ChangeRoleRequest(BaseModel):
    role: str


class ApprovalRequest(BaseModel):
    require_approval: bool
