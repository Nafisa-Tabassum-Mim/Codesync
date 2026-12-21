"""Feature 13c: the Settings tab changes the name, the email and the password.

The email and the password need the current password. A new password needs at
least 8 characters (the same rule as registering) and is typed twice.
"""
import asyncio

import pytest
from fastapi import Depends, FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401  (registers tables)
from app.controllers import account_controller
from app.core.database import Base, get_db
from app.core.security import hash_password
from app.dependencies import get_current_user
from app.models.user import User
from app.services import auth_service

OLD = "Old-pass1"
NEW = "New-pass2!"


async def setup():
    """Dania (1) is logged in; Mim (2) owns m@test.com."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add_all([
            User(id=1, name="Dania", email="d@test.com", password_hash=hash_password(OLD)),
            User(id=2, name="Mim", email="m@test.com", password_hash=hash_password(OLD)),
        ])
        await db.commit()

    app = FastAPI()
    app.include_router(account_controller.router)

    async def override_db():
        async with sessions() as db:
            yield db

    # like the real get_current_user: the same database session as the route
    async def override_user(db=Depends(get_db)):
        user = await db.get(User, 1)
        if user is None:
            raise HTTPException(401)
        return user

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return engine, sessions, app


async def patch(app, url, body):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.patch(url, json=body)


async def user(sessions, user_id=1):
    async with sessions() as db:
        return await db.get(User, user_id)


def run(test):
    asyncio.run(test())


# ---------------------------------------------------------------- name

def test_name_changes_and_is_trimmed():
    async def go():
        engine, sessions, app = await setup()
        res = await patch(app, "/api/account/name", {"name": "  Dania S  "})
        assert res.status_code == 200
        assert res.json() == {"id": 1, "name": "Dania S", "email": "d@test.com"}
        assert (await user(sessions)).name == "Dania S"
        await engine.dispose()
    run(go)


@pytest.mark.parametrize("name", ["   ", "D", "x" * 101])
def test_bad_names_are_refused(name):
    async def go():
        engine, sessions, app = await setup()
        res = await patch(app, "/api/account/name", {"name": name})
        assert res.status_code in (400, 422)
        assert (await user(sessions)).name == "Dania"
        await engine.dispose()
    run(go)


# ---------------------------------------------------------------- email

def test_email_changes_with_the_right_password_and_works_for_login():
    async def go():
        engine, sessions, app = await setup()
        res = await patch(app, "/api/account/email", {"email": "New@Test.com", "password": OLD})
        assert res.status_code == 200
        assert res.json()["email"] == "new@test.com"
        async with sessions() as db:
            logged_in = await auth_service.authenticate_user(db, "new@test.com", OLD)
            assert logged_in.id == 1
            with pytest.raises(auth_service.InvalidCredentials):
                await auth_service.authenticate_user(db, "d@test.com", OLD)
        await engine.dispose()
    run(go)


def test_email_needs_the_current_password():
    async def go():
        engine, sessions, app = await setup()
        res = await patch(app, "/api/account/email", {"email": "new@test.com", "password": "nope"})
        assert res.status_code == 400
        assert res.json()["detail"] == "Your current password is wrong"
        assert (await user(sessions)).email == "d@test.com"
        await engine.dispose()
    run(go)


def test_an_email_someone_else_has_is_refused():
    async def go():
        engine, sessions, app = await setup()
        res = await patch(app, "/api/account/email", {"email": "M@test.com", "password": OLD})
        assert res.status_code == 409
        assert (await user(sessions)).email == "d@test.com"
        await engine.dispose()
    run(go)


def test_the_same_email_and_a_bad_address_are_refused():
    async def go():
        engine, sessions, app = await setup()
        same = await patch(app, "/api/account/email", {"email": "D@test.com", "password": OLD})
        assert same.status_code == 400
        assert same.json()["detail"] == "That is already your email"
        bad = await patch(app, "/api/account/email", {"email": "not-an-email", "password": OLD})
        assert bad.status_code == 422
        await engine.dispose()
    run(go)


# ---------------------------------------------------------------- password

def body(current=OLD, new=NEW, confirm=None):
    return {"current_password": current, "new_password": new,
            "confirm_password": new if confirm is None else confirm}


def test_password_changes_and_only_the_new_one_logs_in():
    async def go():
        engine, sessions, app = await setup()
        res = await patch(app, "/api/account/password", body())
        assert res.status_code == 204
        async with sessions() as db:
            assert (await auth_service.authenticate_user(db, "d@test.com", NEW)).id == 1
            with pytest.raises(auth_service.InvalidCredentials):
                await auth_service.authenticate_user(db, "d@test.com", OLD)
        await engine.dispose()
    run(go)


def test_password_change_needs_the_current_password():
    async def go():
        engine, sessions, app = await setup()
        res = await patch(app, "/api/account/password", body(current="Wrong-pass1"))
        assert res.status_code == 400
        assert res.json()["detail"] == "Your current password is wrong"
        await engine.dispose()
    run(go)


def test_a_short_password_is_refused_and_8_characters_is_enough():
    async def go():
        engine, sessions, app = await setup()
        short = await patch(app, "/api/account/password", body(new="Abc1234"))
        assert short.status_code == 400
        assert short.json()["detail"] == "Password must be at least 8 characters"
        async with sessions() as db:  # the old password still works
            assert (await auth_service.authenticate_user(db, "d@test.com", OLD)).id == 1
        res = await patch(app, "/api/account/password", body(new="password"))
        assert res.status_code == 204
        await engine.dispose()
    run(go)


def test_new_passwords_must_match_and_differ_from_the_old_one():
    async def go():
        engine, sessions, app = await setup()
        differ = await patch(app, "/api/account/password", body(confirm="New-pass3!"))
        assert differ.status_code == 400
        assert differ.json()["detail"] == "The new passwords do not match"
        same = await patch(app, "/api/account/password", body(new=OLD))
        assert same.status_code == 400
        assert "different" in same.json()["detail"]
        await engine.dispose()
    run(go)
