from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


def enable_sqlite_foreign_keys(engine: AsyncEngine) -> None:
    """SQLite ignores foreign keys (and ON DELETE CASCADE) unless every connection
    turns them on. Without this, deleting a room left its members, activity and
    versions behind, and the next room could reuse its id and inherit them.
    MySQL always enforces them, so this changes nothing there."""
    if engine.dialect.name != "sqlite":
        return

    @event.listens_for(engine.sync_engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)
enable_sqlite_foreign_keys(engine)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def ensure_legacy_schema() -> None:
    """Additive startup migration for installations that predate the feature tables.

    Base.metadata.create_all creates brand-new tables, but SQLite does not add
    columns to existing tables. These guarded ALTER TABLE statements preserve
    existing rooms and members.
    """
    if engine.dialect.name != "sqlite":
        return
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync_conn: _ensure_sqlite_columns(sync_conn)
        )


def _ensure_sqlite_columns(sync_conn) -> None:
    def columns(table: str) -> set[str]:
        rows = sync_conn.execute(text(f"PRAGMA table_info({table})"))
        return {row[1] for row in rows}

    alterations = {
        "users": [
            ("email_verified", "ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 1"),
        ],
        "room_access": [
            ("require_approval", "ALTER TABLE room_access ADD COLUMN require_approval BOOLEAN NOT NULL DEFAULT 1"),
            ("created_at", "ALTER TABLE room_access ADD COLUMN created_at DATETIME"),
            ("updated_at", "ALTER TABLE room_access ADD COLUMN updated_at DATETIME"),
        ],
        "room_removed_members": [
            ("removed_by", "ALTER TABLE room_removed_members ADD COLUMN removed_by INTEGER"),
        ],
    }
    for table, statements in alterations.items():
        existing = columns(table)
        for column, statement in statements:
            if column not in existing:
                sync_conn.execute(text(statement))


class Base(DeclarativeBase):
    pass


async def get_db():
    async with SessionLocal() as session:
        yield session
