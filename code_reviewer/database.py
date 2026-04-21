"""Database engine and session helpers."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from code_reviewer.config import settings

engine = create_async_engine(settings.database_url, echo=False, pool_size=5, max_overflow=10)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def create_fresh_engine():
    """Create a new engine instance for isolated task execution."""
    return create_async_engine(settings.database_url, echo=False, pool_size=2, max_overflow=0)


async def get_session() -> AsyncSession:  # type: ignore[misc]
    """Yield an async DB session (for FastAPI dependency injection)."""
    async with async_session() as session:
        yield session


async def close_engine() -> None:
    """Dispose engine — call between asyncio.run() calls to prevent loop conflicts."""
    await engine.dispose()
