import hashlib
import os
import subprocess
import sys
from pathlib import Path
from typing import List

import asyncpg
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Force safe test settings BEFORE importing app modules
TEST_DB_NAME = "matchinfluence_test_ci"
BASE_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    f"postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/{TEST_DB_NAME}",
)
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = BASE_DB_URL
os.environ["JWT_SECRET_KEY"] = "test-suite-jwt-secret-key-at-least-32-chars-0001"
os.environ["INTERNAL_INGEST_API_KEY"] = "test-internal-ingest-key-32-chars-minimum"
os.environ["RECAPTCHA_ENABLED"] = "false"
os.environ["ENABLE_BACKGROUND_INGESTION"] = "false"
os.environ["SQL_ECHO"] = "false"
os.environ["LLM_PROVIDER"] = "disabled"
os.environ["LLM_MATCH_EXPLANATIONS_ENABLED"] = "false"
# Test cases opt into provider policies explicitly. Local .env values must not
# require real verification or disallow the synthetic Microsoft tenant.
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"
os.environ["MICROSOFT_ALLOWED_TENANT_IDS"] = ""
os.environ["GOOGLE_OAUTH_ENABLED"] = "false"
os.environ["MICROSOFT_OAUTH_ENABLED"] = "false"
os.environ["COOKIE_SECURE"] = "false"

from app.config import settings
from app.core.security import rate_limiter
from app.database import configure_chroma_path, get_db
from app.main import app
from app.services.ai import set_embedding_override
from app.services.email_service import set_test_email_sink
from app.services.oidc_service import set_oidc_test_overrides


async def _ensure_test_db() -> None:
    url = make_url(BASE_DB_URL)
    conn = await asyncpg.connect(
        host=url.host or "127.0.0.1",
        port=url.port or 5432,
        user=url.username or "postgres",
        password=url.password or "postgres",
        database="postgres",
    )
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{url.database}"')
    finally:
        await conn.close()


def _deterministic_embedding(text_input: str) -> List[float]:
    """Deterministic unit-norm 384-dim embedding for offline tests."""
    digest = hashlib.sha256(text_input.encode("utf-8")).digest()
    vals = []
    for i in range(384):
        b = digest[i % len(digest)]
        vals.append(((b / 255.0) * 2.0) - 1.0)
    norm = sum(v * v for v in vals) ** 0.5
    return [v / norm for v in vals]


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    import asyncio

    asyncio.run(_ensure_test_db())
    # Run real Alembic upgrade head on the isolated test database
    env = os.environ.copy()
    env["DATABASE_URL"] = BASE_DB_URL
    env["AUTO_CREATE_LOCAL_DB"] = "false"
    res = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(Path(__file__).resolve().parent.parent),
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Alembic upgrade head failed:\n{res.stdout}\n{res.stderr}"


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine(BASE_DB_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)

    async with session_factory() as session:
        # Clean all tables between tests
        await session.execute(
            text(
                "TRUNCATE TABLE creator_provenance_records, ingestion_provider_quotas, "
                "recommendation_feedback, campaign_shortlist_items, "
                "match_results, match_runs, campaigns, vector_sync_outbox, "
                "influencer_metric_logs, influencers, ingestion_jobs, email_outbox, "
                "oauth_identities, auth_tokens, user_sessions, users RESTART IDENTITY CASCADE"
            )
        )
        await session.commit()

    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession, tmp_path: Path):
    chroma_dir = str(tmp_path / "chroma")
    configure_chroma_path(chroma_dir)
    rate_limiter.reset()

    async def _embed(txt: str) -> List[float]:
        return _deterministic_embedding(txt)

    set_embedding_override(_embed)

    sent_emails: list[dict] = []

    async def _capture_email(to_email: str, subject: str, body: str, metadata: dict) -> None:
        sent_emails.append({"to": to_email, "subject": subject, "body": body, "metadata": metadata})

    set_test_email_sink(_capture_email)
    set_oidc_test_overrides(None, None)

    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        ac.sent_emails = sent_emails  # type: ignore[attr-defined]
        yield ac

    app.dependency_overrides.clear()
    set_test_email_sink(None)
    set_oidc_test_overrides(None, None)
    set_embedding_override(None)
    configure_chroma_path(None)
    settings.RECAPTCHA_ENABLED = False
    settings.RATE_LIMIT_ENABLED = True
    settings.CSRF_ENABLED = True
    settings.ENABLE_BACKGROUND_INGESTION = False
    settings.GOOGLE_OAUTH_ENABLED = False
    settings.MICROSOFT_OAUTH_ENABLED = False
    settings.ALLOW_VERIFIED_EMAIL_AUTO_LINK = False
    settings.SESSION_IDLE_TIMEOUT_MINUTES = 1440
