"""Async SQLAlchemy engine and session factory."""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


_settings = get_settings()
_url = _settings.database_url or "postgresql+asyncpg://localhost/placeholder"

_engine_kwargs: dict = {"pool_pre_ping": True, "echo": False}

if _url.startswith("postgresql+asyncpg"):
    # statement_cache_size=0 keeps us compatible with transaction-mode poolers
    # (e.g. Supabase's pgbouncer), which don't support prepared statements.
    _engine_kwargs["connect_args"] = {"statement_cache_size": 0}

if _settings.is_production:
    # On serverless (Vercel), each invocation is short-lived; don't hold a
    # process-local pool open across invocations — let the external pooler
    # manage connections.
    _engine_kwargs["poolclass"] = NullPool
    _engine_kwargs.pop("pool_pre_ping", None)

engine = create_async_engine(_url, **_engine_kwargs)

SessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session
