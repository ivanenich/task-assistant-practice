from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from task_assistant.models import Base


def build_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(database_url, future=True)


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        await _run_lightweight_migrations(connection)


async def _run_lightweight_migrations(connection) -> None:  # type: ignore[no-untyped-def]
    if connection.dialect.name != "sqlite":
        return

    result = await connection.exec_driver_sql("PRAGMA table_info(user_sessions)")
    existing_columns = {row[1] for row in result.fetchall()}

    if "pending_input" not in existing_columns:
        await connection.exec_driver_sql(
            "ALTER TABLE user_sessions ADD COLUMN pending_input TEXT"
        )
    if "pending_transcript_text" not in existing_columns:
        await connection.exec_driver_sql(
            "ALTER TABLE user_sessions ADD COLUMN pending_transcript_text TEXT"
        )
