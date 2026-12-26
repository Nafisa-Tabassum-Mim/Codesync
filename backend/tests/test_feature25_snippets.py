"""Feature 25: Snippet Library tests."""
import asyncio

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401
from app.controllers import snippet_controller
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.user import User


def _run(coro):
    return asyncio.run(coro)


async def _make_app():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        u1 = User(name="Alice", email="alice@example.com", password_hash="x")
        u2 = User(name="Bob", email="bob@example.com", password_hash="x")
        db.add_all([u1, u2])
        await db.commit()
        await db.refresh(u1)
        await db.refresh(u2)

    app = FastAPI()
    app.include_router(snippet_controller.router)

    current = {"user": u1}

    async def override_db():
        async with Session() as db:
            yield db

    def override_user():
        return current["user"]

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return app, engine, u1, u2, current


def test_snippet_crud_and_privacy():
    async def scenario():
        app, engine, u1, u2, current = await _make_app()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # Save
                r = await client.post(
                    "/api/snippets",
                    json={"title": "Binary Search", "language": "python", "code": "def bs(): pass"},
                )
                assert r.status_code == 201
                s1 = r.json()
                assert s1["title"] == "Binary Search"
                assert s1["language"] == "python"
                assert s1["code"] == "def bs(): pass"

                # List
                r = await client.get("/api/snippets")
                assert r.status_code == 200
                assert len(r.json()) == 1

                # Edit
                r = await client.patch(
                    f"/api/snippets/{s1['id']}",
                    json={"title": "BS Updated", "code": "def bs(a): return -1"},
                )
                assert r.status_code == 200
                assert r.json()["title"] == "BS Updated"
                assert r.json()["code"] == "def bs(a): return -1"

                # Another user cannot see, edit, or delete (404)
                current["user"] = u2
                r = await client.get("/api/snippets")
                assert r.status_code == 200
                assert r.json() == []

                r = await client.patch(f"/api/snippets/{s1['id']}", json={"title": "Hacked"})
                assert r.status_code == 404

                r = await client.delete(f"/api/snippets/{s1['id']}")
                assert r.status_code == 404

                # Owner can delete
                current["user"] = u1
                r = await client.delete(f"/api/snippets/{s1['id']}")
                assert r.status_code == 204

                r = await client.get("/api/snippets")
                assert r.json() == []
        finally:
            await engine.dispose()

    _run(scenario())


def test_snippet_search_and_language_filter():
    async def scenario():
        app, engine, _, _, _ = await _make_app()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                await client.post("/api/snippets", json={"title": "Quick Sort", "language": "python", "code": "def qs(): pass"})
                await client.post("/api/snippets", json={"title": "Merge Sort", "language": "javascript", "code": "function ms() {}"})
                await client.post("/api/snippets", json={"title": "Debounce", "language": "javascript", "code": "const d = () => {}"})

                r = await client.get("/api/snippets", params={"q": "sort"})
                assert r.status_code == 200
                assert {s["title"] for s in r.json()} == {"Quick Sort", "Merge Sort"}

                r = await client.get("/api/snippets", params={"language": "javascript"})
                assert r.status_code == 200
                assert {s["title"] for s in r.json()} == {"Merge Sort", "Debounce"}

                r = await client.get("/api/snippets", params={"q": "sort", "language": "python"})
                assert r.status_code == 200
                assert [s["title"] for s in r.json()] == ["Quick Sort"]
        finally:
            await engine.dispose()

    _run(scenario())


def test_snippet_limits_and_validation():
    async def scenario():
        app, engine, _, _, _ = await _make_app()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # Blank title -> "Untitled"
                r = await client.post("/api/snippets", json={"title": "   ", "language": "python", "code": "x = 1"})
                assert r.status_code == 201
                assert r.json()["title"] == "Untitled"

                # Title > 80 chars -> 422
                r = await client.post("/api/snippets", json={"title": "a" * 81, "language": "python", "code": "x = 1"})
                assert r.status_code == 422

                # Code > 20,000 chars -> 422
                r = await client.post("/api/snippets", json={"title": "Big", "language": "python", "code": "x" * 20_001})
                assert r.status_code == 422

                # Empty code -> 422
                r = await client.post("/api/snippets", json={"title": "Empty", "language": "python", "code": ""})
                assert r.status_code == 422

                # Max 100 snippets per user (we already created 1)
                for i in range(99):
                    r = await client.post("/api/snippets", json={"title": f"S{i}", "language": "python", "code": "pass"})
                    assert r.status_code == 201

                # 101st -> 409
                r = await client.post("/api/snippets", json={"title": "Overflow", "language": "python", "code": "pass"})
                assert r.status_code == 409
        finally:
            await engine.dispose()

    _run(scenario())
