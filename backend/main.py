import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app import models  # noqa: F401  (registers tables)
from app.controllers import room_comments_controller
from app.controllers import auth_controller, execution_controller, collab_controller, invite_join_controller, room_controller, room_notes_controller
from app.controllers import room_event_controller
from app.controllers import account_controller
from app.controllers import stats_controller
from app.controllers import ai_controller
from app.core.config import settings
from app.core.request_size import RunRequestSizeLimit
from app.core.database import Base, SessionLocal, engine
from app.core.redis_client import close_redis

from app.controllers import auth_controller, execution_controller, room_controller


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)  # creates `users` table
    from app.services.room_lifecycle import initialize_room_activity
    async with SessionLocal() as db:
        await initialize_room_activity(db)
    from app.services.room_auto_expiration import expiration_enabled, expiration_worker
    expiration_stop = asyncio.Event()
    expiration_task = None
    if expiration_enabled():
        expiration_task = asyncio.create_task(expiration_worker(expiration_stop))
    try:
        yield
    finally:
        if expiration_task is not None:
            expiration_stop.set()
            await expiration_task
        from app.services.collab_service import hub
        await hub.shutdown()
        await close_redis()  # Feature 12: job queue connection
        await engine.dispose()


app = FastAPI(title="CodeSync API", lifespan=lifespan)

# Feature 13a: refuse oversized Run requests before reading them (innermost layer)
app.add_middleware(RunRequestSizeLimit)

# session first, CORS last, so CORS is the outermost layer
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SECRET_KEY,
    session_cookie="codesync_session",
    max_age=60 * 60 * 24 * 7,  # 7 days
    same_site="lax",
    https_only=settings.COOKIE_SECURE,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_controller.router)
app.include_router(execution_controller.router)
app.include_router(room_controller.router)
app.include_router(invite_join_controller.router)
app.include_router(room_notes_controller.router)
app.include_router(collab_controller.router)
app.include_router(room_comments_controller.router)
app.include_router(room_event_controller.router)  # Feature 13f: activity feed
app.include_router(account_controller.router)  # Feature 13c: settings tab
app.include_router(stats_controller.router)  # Feature 20: live server numbers
app.include_router(ai_controller.router)  # Feature 26: Explain this error
