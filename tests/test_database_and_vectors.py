import os
import uuid
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database import get_chroma_collection
from app.models.influencer import Influencer, VectorSyncOutbox
from app.services.ai import validate_embedding
from app.services.data_service import DataIngestionService
from app.services.vector_sync import rebuild_vector_index, reconcile_pending_vectors


def _unit_vec(seed: float = 1.0) -> list[float]:
    val = seed / (384.0 ** 0.5)
    return [val] * 384


def test_config_precedence_and_production_startup_validation(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("ENVIRONMENT=development\nJWT_SECRET_KEY=from_dotenv_secret_value_1234567890\n")
    monkeypatch.setenv("JWT_SECRET_KEY", "from_os_env_wins_over_dotenv_1234567890")
    s = Settings(_env_file=str(env_file))
    assert s.JWT_SECRET_KEY == "from_os_env_wins_over_dotenv_1234567890"

    # Production startup rejects weak/missing secret & localhost DB
    bad_prod = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        JWT_SECRET_KEY="short",
        DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/db",
    )
    with pytest.raises(RuntimeError):
        bad_prod.validate_production_startup()


def test_embedding_validation_rejects_zero_and_wrong_dimension():
    with pytest.raises(ValueError):
        validate_embedding([0.0] * 384)
    with pytest.raises(ValueError):
        validate_embedding([1.0] * 10)
    with pytest.raises(ValueError):
        validate_embedding([float("nan")] * 384)
    assert len(validate_embedding(_unit_vec())) == 384


@pytest.mark.asyncio
async def test_platform_scoped_identity_and_price_preservation(client, db_session: AsyncSession):
    # Same handle on YouTube and Instagram coexist without collision
    yt = await DataIngestionService.save_influencer(
        db_session,
        {
            "username": "techcreator",
            "platform": "youtube",
            "platform_user_id": "UC1234567890123456789012",
            "follower_count": 100000,
            "has_engagement_metrics": False,
            "price_per_post": 1500.0,
            "bio": "YouTube tech reviews",
            "source": "youtube_api",
        },
        _unit_vec(1.0),
    )
    ig = await DataIngestionService.save_influencer(
        db_session,
        {
            "username": "techcreator",
            "platform": "instagram",
            "platform_user_id": "ig-98765",
            "follower_count": 80000,
            "total_likes": 3200,
            "total_comments": 200,
            "has_engagement_metrics": True,
            "price_per_post": 900.0,
            "bio": "Instagram tech reels",
            "source": "apify_instagram",
        },
        _unit_vec(2.0),
    )
    assert yt.id != ig.id

    # Refresh WITHOUT pricing MUST preserve known price_per_post (1500.0)
    refreshed = await DataIngestionService.save_influencer(
        db_session,
        {
            "username": "techcreator",
            "platform": "youtube",
            "platform_user_id": "UC1234567890123456789012",
            "follower_count": 120000,
            "has_engagement_metrics": False,
            "price_per_post": None,
            "bio": "Updated YouTube tech reviews",
            "source": "youtube_api",
        },
        _unit_vec(1.5),
        force_refresh=True,
    )
    assert refreshed.id == yt.id
    assert refreshed.follower_count == 120000
    assert refreshed.price_per_post == 1500.0
    assert refreshed.has_pricing is True


@pytest.mark.asyncio
async def test_vector_outbox_failure_reconciliation_and_rebuild(client, db_session: AsyncSession):
    # Simulate ChromaDB failure during initial ingestion
    with patch("app.services.vector_sync.upsert_vector_to_chroma", side_effect=RuntimeError("chroma down")):
        inf = await DataIngestionService.save_influencer(
            db_session,
            {
                "username": "outbox_creator",
                "platform": "instagram",
                "follower_count": 50000,
                "total_likes": 2000,
                "total_comments": 100,
                "bio": "Fitness coaching",
                "source": "test",
            },
            _unit_vec(),
        )

    outbox = (
        await db_session.execute(select(VectorSyncOutbox).where(VectorSyncOutbox.influencer_id == inf.id))
    ).scalar_one()
    assert outbox.status == "failed"
    assert "chroma down" in (outbox.last_error or "")

    # Reconcile recovers outbox to synced and populates ChromaDB
    rec = await reconcile_pending_vectors(db_session)
    assert rec["synced"] == 1
    assert rec["failed"] == 0

    await db_session.refresh(outbox)
    assert outbox.status == "synced"

    # Inject a stale ID into ChromaDB, then rebuild -> stale ID purged
    col = get_chroma_collection()
    stale_id = str(uuid.uuid4())
    col.upsert(ids=[stale_id], embeddings=[_unit_vec()], documents=["stale"])
    assert stale_id in col.get(include=[])["ids"]

    rebuilt = await rebuild_vector_index(db_session)
    assert rebuilt["stale_removed"] == 1
    assert rebuilt["synced"] == 1
    assert stale_id not in col.get(include=[])["ids"]
