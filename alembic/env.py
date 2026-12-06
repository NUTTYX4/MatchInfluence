import asyncio
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.config import settings
from app.database import _build_connect_args
from app.db_bootstrap import ensure_database_exists
from app.models.influencer import Base
import app.models.campaign  # noqa: F401
import app.models.user  # noqa: F401

_EFFECTIVE_MIGRATION_URL = settings.MIGRATION_DATABASE_URL or settings.DATABASE_URL
config = context.config
config.set_main_option("sqlalchemy.url", _EFFECTIVE_MIGRATION_URL.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def _connect_args() -> dict:
    if settings.DATABASE_SSL_ROOT_CERT and not Path(settings.DATABASE_SSL_ROOT_CERT).is_file():
        raise RuntimeError(f"DATABASE_SSL_ROOT_CERT file does not exist: {settings.DATABASE_SSL_ROOT_CERT}")
    return _build_connect_args(
        _EFFECTIVE_MIGRATION_URL,
        settings.DATABASE_SSL_MODE,
        search_path=settings.DATABASE_SEARCH_PATH,
        statement_cache_size=settings.DATABASE_STATEMENT_CACHE_SIZE,
        root_cert=settings.DATABASE_SSL_ROOT_CERT,
    )


async def run_async_migrations() -> None:
    if settings.AUTO_CREATE_LOCAL_DB and not settings.is_production:
        await ensure_database_exists(_EFFECTIVE_MIGRATION_URL)

    ini_section = config.get_section(config.config_ini_section, {})
    ini_section["sqlalchemy.url"] = _EFFECTIVE_MIGRATION_URL
    connect_args = _connect_args()
    connectable = async_engine_from_config(
        ini_section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
