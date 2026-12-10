"""SQLAlchemy async engine, declarative base and session factory."""

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import settings


def _build_database_url(raw_url: str) -> str:
    """Normalize the driver and disable the prepared-statement cache for PgBouncer.

    Supabase hands out plain ``postgresql://`` URLs; SQLAlchemy needs the async
    driver prefix, so it is added when missing.
    """
    if raw_url.startswith("postgres://"):
        raw_url = "postgresql+asyncpg://" + raw_url[len("postgres://") :]
    elif raw_url.startswith("postgresql://"):
        raw_url = "postgresql+asyncpg://" + raw_url[len("postgresql://") :]

    if not raw_url.startswith("postgresql+asyncpg"):
        return raw_url
    if "prepared_statement_cache_size" in raw_url:
        return raw_url
    separator = "&" if "?" in raw_url else "?"
    return f"{raw_url}{separator}prepared_statement_cache_size=0"


class Base(DeclarativeBase):
    """Declarative base shared by all ORM models."""


_database_url = _build_database_url(settings.database_url)

_connect_args: dict[str, object] = {}
if _database_url.startswith("postgresql+asyncpg"):
    # asyncpg-level statement cache, also incompatible with transaction pooling.
    _connect_args["statement_cache_size"] = 0

database_engine: AsyncEngine = create_async_engine(
    url=_database_url,
    # Supabase transaction pooler (PgBouncer) expects transaction pooling,
    # for which SQLAlchemy recommends NullPool.
    poolclass=NullPool,
    pool_pre_ping=True,
    echo=settings.database_echo,
    connect_args=_connect_args,
)

async_session_factory = async_sessionmaker(
    bind=database_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)
