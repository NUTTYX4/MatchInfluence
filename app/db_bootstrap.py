import asyncio
import logging
import re

import asyncpg
from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

_SAFE_DB_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,63}$")


async def ensure_database_exists(database_url: str) -> None:
    """
    Local development helper ONLY: ensures the target PostgreSQL database exists.
    Never call unconditionally in managed production environments where the
    application role lacks CREATEDB privileges.
    """
    if not database_url:
        raise ValueError("DATABASE_URL is not set")

    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        return

    database_name = url.database
    if not database_name:
        return
    if not _SAFE_DB_NAME_RE.match(database_name):
        raise ValueError("Unsafe PostgreSQL database identifier.")

    maintenance_url = url.set(database="postgres")
    connection = await asyncpg.connect(
        host=maintenance_url.host or "localhost",
        port=maintenance_url.port or 5432,
        user=maintenance_url.username,
        password=maintenance_url.password,
        database=maintenance_url.database,
    )
    try:
        exists = await connection.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1",
            database_name,
        )
        if not exists:
            logger.info("Creating local PostgreSQL database '%s'", database_name)
            await connection.execute(f'CREATE DATABASE "{database_name}"')
    finally:
        await connection.close()


def ensure_database_exists_sync(database_url: str) -> None:
    asyncio.run(ensure_database_exists(database_url))
