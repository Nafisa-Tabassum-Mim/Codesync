import asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.middleware.sessions import SessionMiddleware

from app import models  # noqa: F401
from app.controllers import auth_controller
from app.core.database import Base, get_db


def _run(coro):
    return asyncio.run(coro)


def test_signup_signin_and_session_persistence():
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        Session = async_sessionmaker(engine, expire_on_commit=False)

        app = FastAPI()
        app.add_middleware(SessionMiddleware, secret_key="test-secret")
        app.include_router(auth_controller.router)

        async def override_db():
            async with Session() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                signup = await client.post(
                    "/api/auth/register",
                    json={
                        "name": "Test User",
                        "email": "Test@Example.com",
                        "password": "secure-pass-123",
                    },
                )
                assert signup.status_code == 201, signup.text
                assert signup.json()["email"] == "test@example.com"

                current = await client.get("/api/auth/me")
                assert current.status_code == 200
                assert current.json()["id"] == signup.json()["id"]

                await client.post("/api/auth/logout")
                assert (await client.get("/api/auth/me")).status_code == 401

                signin = await client.post(
                    "/api/auth/login",
                    json={
                        "email": "TEST@example.com",
                        "password": "secure-pass-123",
                    },
                )
                assert signin.status_code == 200, signin.text
                assert signin.json()["email"] == "test@example.com"
                assert (await client.get("/api/auth/me")).status_code == 200

                duplicate = await client.post(
                    "/api/auth/register",
                    json={
                        "name": "Other User",
                        "email": "test@example.com",
                        "password": "secure-pass-123",
                    },
                )
                assert duplicate.status_code == 409
        finally:
            await engine.dispose()

    _run(scenario())
