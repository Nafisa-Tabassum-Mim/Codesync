"""Feature 20: deletes the accounts the load test made, and no others.

From backend/: python -m tests.loadtest.cleanup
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
