"""Read-only preflight for the Windows local startup command."""

import argparse
import asyncio
import importlib.util
from urllib.parse import urlsplit


async def verify_database(settings):
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy.engine import make_url

    from app.database import engine

    url = make_url(settings.DATABASE_URL)
    if url.drivername != "postgresql+asyncpg" or url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Set DATABASE_URL to the local PostgreSQL database before starting.")

    try:
        async with asyncio.timeout(8):
            async with engine.connect() as connection:
                current = await connection.run_sync(
                    lambda sync: MigrationContext.configure(sync).get_current_heads()
                )
    finally:
        await engine.dispose()

    heads = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
    if set(current) != set(heads):
        raise SystemExit("Local PostgreSQL is reachable, but its Alembic revision differs from head. Review migrations before running alembic upgrade head.")
    print("Local PostgreSQL is reachable and at Alembic head.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frontend-origin", required=True)
    args = parser.parse_args()
    for module in ("fastapi", "uvicorn", "pydantic_settings", "sqlalchemy", "asyncpg", "alembic", "chromadb", "sentence_transformers"):
        if importlib.util.find_spec(module) is None:
            raise SystemExit(f"Missing Python dependency: {module}. Install requirements.lock in .venv.")
    try:
        from app.config import settings

        if settings.ENVIRONMENT != "development":
            raise SystemExit("Local startup requires ENVIRONMENT=development.")
        if settings.FRONTEND_URL.rstrip("/") != args.frontend_origin:
            raise SystemExit(f"Set FRONTEND_URL to {args.frontend_origin} for this startup mode.")
        if settings.effective_cookie_secure or settings.COOKIE_SAMESITE == "none":
            raise SystemExit("Local HTTP requires COOKIE_SECURE=false and COOKIE_SAMESITE=lax or strict.")
        if not settings.CSRF_ENABLED or not settings.RATE_LIMIT_ENABLED:
            raise SystemExit("Local acceptance requires CSRF and rate limiting to be enabled.")
        if settings.ENABLE_BACKGROUND_INGESTION or settings.AUTO_CREATE_LOCAL_DB:
            raise SystemExit("Disable background ingestion and automatic database creation for local acceptance.")
        if urlsplit(args.frontend_origin).port == 5173 and args.frontend_origin not in settings.allowed_origins_list:
            raise SystemExit("Add http://localhost:5173 to ALLOWED_ORIGINS for Vite development.")
        asyncio.run(verify_database(settings))
    except Exception as exc:
        raise SystemExit(f"Local configuration or PostgreSQL preflight failed ({type(exc).__name__}). Check .env and the local service.") from None


if __name__ == "__main__":
    main()
