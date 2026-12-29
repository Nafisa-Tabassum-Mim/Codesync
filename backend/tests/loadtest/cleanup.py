"""Feature 20: delete the throwaway accounts the load test makes.

The load test deletes its own accounts when it finishes. This also clears ones
left over from earlier runs (or a run that was stopped half way):

    cd backend
    ./venv/Scripts/python.exe -m tests.loadtest.cleanup

Only accounts whose email has the exact load-test shape are touched,
loadtest-<14 digits>-<6 letters/digits>-<number>@example.com, so accounts
people made by hand are never deleted. Deleting an account also deletes its
rooms, memberships and activity (ON DELETE CASCADE).

It works on the database in backend/.env, so run it on the machine whose
database the load test used.
"""
from __future__ import annotations

import asyncio
import re
import sys

from sqlalchemy import delete, select

LOADTEST_EMAIL = re.compile(r"^loadtest-\d{14}-[0-9a-f]{6}-\d{1,2}@example\.com$")


def is_loadtest_email(email: str) -> bool:
    return bool(LOADTEST_EMAIL.match(email or ""))


async def delete_loadtest_accounts(db, emails: list[str] | None = None) -> int:
    """Delete load-test accounts (the given emails, or every one if None). Commits."""
    from app.models.user import User

    query = select(User.id, User.email).where(User.email.like("loadtest-%@example.com"))
    if emails is not None:
        query = query.where(User.email.in_(emails))
    rows = (await db.execute(query)).all()
    ids = [user_id for user_id, email in rows if is_loadtest_email(email)]
    if ids:
        await db.execute(delete(User).where(User.id.in_(ids)))
        await db.commit()
    return len(ids)


async def delete_accounts(emails: list[str] | None = None) -> int:
    """Same, with the app's own database connection (foreign keys on)."""
    from app.core.database import SessionLocal, engine

    try:
        async with SessionLocal() as db:
            return await delete_loadtest_accounts(db, emails)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    removed = asyncio.run(delete_accounts())
    print(f"Deleted {removed} load-test account(s).")
    sys.exit(0)
