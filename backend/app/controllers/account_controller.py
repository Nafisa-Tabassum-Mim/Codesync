"""Feature 13c: Settings tab routes (name, email, password)."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.account import ChangeEmailRequest, ChangeNameRequest, ChangePasswordRequest
from app.schemas.user import UserResponse
from app.services import account_service

router = APIRouter(prefix="/api/account", tags=["account"])


@router.patch("/name", response_model=UserResponse)
async def change_name(
    data: ChangeNameRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await account_service.change_name(db, user, data.name)
    except account_service.InvalidChange as exc:
        raise HTTPException(400, str(exc))


@router.patch("/email", response_model=UserResponse)
async def change_email(
    data: ChangeEmailRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await account_service.change_email(db, user, data.email, data.password)
    except account_service.WrongPassword:
        raise HTTPException(400, account_service.WRONG_PASSWORD)
    except account_service.EmailTaken:
        raise HTTPException(409, account_service.EMAIL_TAKEN)
    except account_service.InvalidChange as exc:
        raise HTTPException(400, str(exc))


@router.patch("/password", status_code=204)
async def change_password(
    data: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await account_service.change_password(
            db, user, data.current_password, data.new_password, data.confirm_password
        )
    except account_service.WrongPassword:
        raise HTTPException(400, account_service.WRONG_PASSWORD)
    except account_service.InvalidChange as exc:
        raise HTTPException(400, str(exc))
    return Response(status_code=204)
