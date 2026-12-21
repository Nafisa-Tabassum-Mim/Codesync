"""Feature 13c: the Settings tab changes the user's name, email and password.

Changing the email or the password needs the current password, so someone at
an unlocked computer cannot take over the account.
"""
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models.user import User
from app.services.auth_service import get_user_by_email

MIN_NAME = 2
MAX_NAME = 100
MIN_PASSWORD = 8
MAX_PASSWORD = 128  # same rule as registering (schemas/user.py)

WRONG_PASSWORD = "Your current password is wrong"
EMAIL_TAKEN = "An account with this email already exists"


class WrongPassword(Exception):
    pass


class EmailTaken(Exception):
    pass


class InvalidChange(Exception):
    """A change that cannot be made; the message says why, for the user."""


async def change_name(db: AsyncSession, user: User, name: str) -> User:
    name = name.strip()
    if not MIN_NAME <= len(name) <= MAX_NAME:
        raise InvalidChange(f"Name must be {MIN_NAME} to {MAX_NAME} characters")
    user.name = name
    await db.commit()
    await db.refresh(user)
    return user


async def change_email(db: AsyncSession, user: User, email: str, password: str) -> User:
    if not verify_password(password, user.password_hash):
        raise WrongPassword()
    email = email.strip().lower()
    if email == user.email:
        raise InvalidChange("That is already your email")
    if await get_user_by_email(db, email) is not None:
        raise EmailTaken()
    user.email = email
    try:
        await db.commit()
    except IntegrityError:  # someone took it at the same moment
        await db.rollback()
        raise EmailTaken()
    await db.refresh(user)
    return user


async def change_password(
    db: AsyncSession, user: User, current: str, new: str, confirm: str
) -> None:
    if not verify_password(current, user.password_hash):
        raise WrongPassword()
    if not MIN_PASSWORD <= len(new) <= MAX_PASSWORD:
        raise InvalidChange(f"Password must be at least {MIN_PASSWORD} characters")
    if new != confirm:
        raise InvalidChange("The new passwords do not match")
    if new == current:
        raise InvalidChange("Choose a password that is different from your current one")
    user.password_hash = hash_password(new)
    await db.commit()
