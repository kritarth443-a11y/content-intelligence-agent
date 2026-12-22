from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import time

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.domain.health import DependencyCheck, DependencyState


class DatabaseManager:
    """Manages SQLAlchemy 2.0 async engine lifecycle and health probes."""

    def __init__(self, settings: Settings) -> None:
        self._timeout_seconds = settings.db_ping_timeout_seconds
        statement_timeout = int(getattr(settings, "db_statement_timeout_ms", 15000))
        self._engine: AsyncEngine = create_async_engine(
            settings.database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_recycle=1800,
            pool_pre_ping=True,
            connect_args={"server_settings": {"statement_timeout": str(statement_timeout)}},
        )
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self._engine,
            expire_on_commit=False,
            autoflush=False,
        )

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self._session_factory() as db_session:
            yield db_session

    async def ping(self) -> DependencyCheck:
        started = time.perf_counter()
        try:
            async def _execute_probe() -> None:
                async with self._engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))

            await asyncio.wait_for(_execute_probe(), timeout=self._timeout_seconds)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return DependencyCheck(status=DependencyState.UP, latency_ms=elapsed_ms)
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return DependencyCheck(
                status=DependencyState.DOWN,
                latency_ms=elapsed_ms,
                detail=f"Database readiness check failed: {type(exc).__name__}",
            )

    async def dispose(self) -> None:
        await self._engine.dispose()
