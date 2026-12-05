import asyncio
import ssl as ssl_lib
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.config import settings
from app.db_bootstrap import ensure_database_exists
from app.models.influencer import Base
import app.models.campaign  # noqa: F401
import app.models.user  # noqa: F401

config = context.config
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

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
    if not settings.DATABASE_URL.startswith("postgresql+asyncpg://") or not settings.DATABASE_SSL_MODE:
        return {}
    mode = settings.DATABASE_SSL_MODE.strip().lower()
    if mode == "disable":
        return {"ssl": False}
    if mode == "require":
        ctx = ssl_lib.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl_lib.CERT_NONE
        return {"ssl": ctx}
    if mode in {"verify-ca", "verify-full"}:
        ctx = ssl_lib.create_default_context()
        ctx.check_hostname = mode == "verify-full"
        ctx.verify_mode = ssl_lib.CERT_REQUIRED
        return {"ssl": ctx}
    return {}


async def run_async_migrations() -> None:
    if settings.AUTO_CREATE_LOCAL_DB and not settings.is_production:
        await ensure_database_exists(settings.DATABASE_URL)

    ini_section = config.get_section(config.config_ini_section, {})
    ini_section["sqlalchemy.url"] = settings.DATABASE_URL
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
