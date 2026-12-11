"""Alembic environment for the async PostgreSQL (Supabase) setup.

The database URL is read from ``SUPABASE_DB_URL`` / ``DATABASE_URL`` (or
from the project settings) and is always normalized to the
``postgresql+asyncpg://`` driver so that Alembic can talk to Supabase
with asyncpg.

All ORM models are imported so that they are registered on
``Base.metadata``, which is used as ``target_metadata`` by autogenerate.

Autogenerate is restricted to the ``public`` schema: Supabase creates
internal schemas (``auth``, ``storage``, ``realtime``, ``extensions``,
...) whose objects must never be touched by autogenerate.
"""

import asyncio
import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

# Make the application importable: the ``app`` package lives in the parent
# directory of the directory that contains this file.
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

config = context.config

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Import the ORM models (all of them) so that they are registered on
# Base.metadata.  The exact model names are the ``*Model`` classes
# defined in ``app.repositories.models``.
# ``_build_database_url`` normalizes plain ``postgres://`` URLs to the
# ``postgresql+asyncpg://`` driver (required by Supabase).
from app.core.database import Base, _build_database_url
from app.repositories.models import (
    AgentProfileModel,
    CareGuidelineModel,
    ConversationModel,
    MessageModel,
    SocialAdoptionAccountModel,
    ToolInvocationModel,
)

target_metadata = Base.metadata

# Schema that autogenerate is allowed to operate on.
SUPPORTED_SCHEMA = "public"


def _object_schema(object_):
    """Best-effort extraction of the schema an autogenerate object belongs to."""
    schema = getattr(object_, "schema", None)
    if schema is not None:
        return schema
    table = getattr(object_, "table", None)
    if table is not None:
        return table.schema
    columns = getattr(object_, "columns", None)
    if columns:
        for column in columns:
            column_table = getattr(column, "table", None)
            if column_table is not None:
                return column_table.schema
    return None


def include_object(object_, name, type_, reflected, compare_to):
    """Restrict autogenerate to the ``public`` schema.

    Supabase (and other hosted Postgres providers) create internal schemas
    (``auth``, ``storage``, ``realtime``, ``extensions``, ...) whose tables
    must never be dropped or altered by autogenerate.
    """
    if object_ is None:
        return False
    schema = _object_schema(object_)
    return schema is None or schema == SUPPORTED_SCHEMA


def _resolve_database_url() -> str:
    """Resolve the database URL from the environment / project settings.

    ``SUPABASE_DB_URL`` (or ``DATABASE_URL``) is preferred; otherwise the
    project settings are used.  The URL is normalized so that the
    ``postgresql+asyncpg`` driver is always used.
    """
    url = os.environ.get("SUPABASE_DB_URL") or os.environ.get("DATABASE_URL")
    if not url:
        # Fall back to the project settings (they read SUPABASE_DB_URL too).
        from app.core.config import settings

        url = settings.database_url
    if not url:
        raise RuntimeError(
            "No database URL configured: set SUPABASE_DB_URL or DATABASE_URL"
        )
    return _build_database_url(url)


def _connect_args(url: str) -> dict[str, object]:
    """asyncpg connect args required by the Supabase pooler."""
    if url.startswith("postgresql+asyncpg"):
        # asyncpg-level statement cache, also incompatible with the
        # transaction pooling used by the Supabase pooler.
        return {"statement_cache_size": 0}
    return {}


def _create_async_engine(url: str):
    """Create an async engine with NullPool.

    NullPool is required because the Supabase pooler (PgBouncer) expects
    transaction pooling, for which SQLAlchemy recommends NullPool.
    """
    return create_async_engine(
        url=url,
        poolclass=pool.NullPool,
        connect_args=_connect_args(url),
    )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL and not an Engine,
    though an Engine is acceptable here as well.  By skipping the
    Engine creation we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.
    """
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=False,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_schemas=False,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async engine (NullPool) and run the migrations on it."""
    url = _resolve_database_url()
    engine = _create_async_engine(url)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
