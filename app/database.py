import logging
import ssl as ssl_lib
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

logger = logging.getLogger(__name__)


def _build_connect_args(
    database_url: str,
    ssl_mode: Optional[str],
    *,
    search_path: Optional[str] = None,
    statement_cache_size: Optional[int] = None,
    root_cert: Optional[str] = None,
) -> dict[str, Any]:
    if not database_url.startswith("postgresql+asyncpg://"):
        return {}
    args: dict[str, Any] = {}
    if ssl_mode:
        mode = ssl_mode.strip().lower()
        if mode == "disable":
            args["ssl"] = False
        elif mode in {"require", "verify-ca", "verify-full"}:
            if root_cert:
                if Path(root_cert).is_file():
                    ctx = ssl_lib.create_default_context(cafile=root_cert)
                else:
                    # Defer error reporting to startup validation without trusting default system CAs.
                    ctx = ssl_lib.SSLContext(ssl_lib.PROTOCOL_TLS_CLIENT)
                    ctx.verify_mode = ssl_lib.CERT_REQUIRED
            else:
                ctx = ssl_lib.create_default_context()
            ctx.check_hostname = mode != "verify-ca"
            args["ssl"] = ctx
        else:
            raise ValueError(f"Unsupported PostgreSQL SSL mode: {mode}")
    if statement_cache_size is not None:
        args["statement_cache_size"] = max(0, int(statement_cache_size))
    if search_path and search_path.strip():
        args["server_settings"] = {"search_path": search_path.strip()}
    return args


def create_app_engine(database_url: Optional[str] = None, ssl_mode: Optional[str] = None) -> AsyncEngine:
    url = database_url or settings.DATABASE_URL
    effective_ssl = ssl_mode if ssl_mode is not None else settings.DATABASE_SSL_MODE
    kwargs: dict[str, Any] = {
        "echo": settings.SQL_ECHO,
        "pool_pre_ping": True,
    }
    if url.startswith("postgresql+asyncpg://"):
        kwargs["pool_size"] = settings.DB_POOL_SIZE
        kwargs["max_overflow"] = settings.DB_MAX_OVERFLOW
        kwargs["pool_recycle"] = settings.DB_POOL_RECYCLE_SECONDS
        kwargs["pool_timeout"] = settings.DB_POOL_TIMEOUT_SECONDS
        connect_args = _build_connect_args(
            url,
            effective_ssl,
            search_path=settings.DATABASE_SEARCH_PATH,
            statement_cache_size=settings.DATABASE_STATEMENT_CACHE_SIZE,
            root_cert=settings.DATABASE_SSL_ROOT_CERT,
        )
        connect_args["timeout"] = settings.DB_CONNECT_TIMEOUT_SECONDS
        connect_args["command_timeout"] = settings.DB_COMMAND_TIMEOUT_SECONDS
        kwargs["connect_args"] = connect_args
    return create_async_engine(url, **kwargs)


engine = create_app_engine()

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


# ==========================================
# Lazy ChromaDB Initialization
# ==========================================

_chroma_client: Any = None
_chroma_collection: Any = None
_chroma_path_override: Optional[str] = None


def configure_chroma_path(path: Optional[str]) -> None:
    """Override ChromaDB storage path (primarily for isolated tests) and reset cached handles."""
    global _chroma_client, _chroma_collection, _chroma_path_override
    _chroma_path_override = path
    _chroma_client = None
    _chroma_collection = None


def get_chroma_collection():
    global _chroma_client, _chroma_collection
    if _chroma_collection is None:
        import chromadb

        target_path = _chroma_path_override or settings.CHROMA_DB_PATH
        _chroma_client = chromadb.PersistentClient(path=target_path)
        _chroma_collection = _chroma_client.get_or_create_collection(
            name="influencer_embeddings",
            metadata={"hnsw:space": "cosine"},
        )
    return _chroma_collection


async def check_db_health() -> tuple[bool, str]:
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:
        logger.error("PostgreSQL readiness check failed: %s", exc)
        return False, "unavailable"


def check_chroma_health() -> tuple[bool, str]:
    try:
        col = get_chroma_collection()
        _ = col.count()
        return True, "ok"
    except Exception as exc:
        logger.error("ChromaDB readiness check failed: %s", exc)
        return False, "unavailable"


async def check_pgvector_health() -> tuple[bool, str]:
    try:
        async with AsyncSessionLocal() as session:
            ext_ok = (
                await session.execute(
                    text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                )
            ).scalar()
            if not ext_ok:
                return False, "extension_missing"
            await session.execute(text("SELECT count(*) FROM influencer_vectors"))
        return True, "ok"
    except Exception as exc:
        logger.error("pgvector readiness check failed: %s", exc)
        return False, "unavailable"


async def check_vector_health() -> tuple[bool, str]:
    """Check health of the configured VECTOR_BACKEND without importing ChromaDB in pgvector mode."""
    if settings.VECTOR_BACKEND == "pgvector":
        return await check_pgvector_health()
    return check_chroma_health()
