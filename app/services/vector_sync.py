import asyncio
import logging
import sys
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.models.campaign  # noqa: F401 - register MatchResult mapper for standalone CLI
import app.models.user  # noqa: F401 - register User mapper for standalone CLI
from app.config import settings
from app.database import AsyncSessionLocal
from app.models.influencer import Influencer, VectorSyncOutbox
from app.services.ai import AIEngine, validate_embedding
from app.services.vector_repository import get_vector_repository

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def build_semantic_document(influencer: Influencer) -> str:
    tags = ", ".join(influencer.niche_tags or [])
    parts = [
        f"Platform: {influencer.platform}",
        f"Bio: {influencer.bio or ''}",
        f"Niche: {tags}",
        f"Recent Posts: {influencer.recent_posts or ''}",
    ]
    return " | ".join(p for p in parts if p.strip()).strip()


def upsert_vector_to_chroma(influencer: Influencer, embedding: List[float]) -> None:
    """Chroma-specific upsert helper (used only when VECTOR_BACKEND=chroma)."""
    from app.database import get_chroma_collection

    valid_vec = validate_embedding(embedding)
    col = get_chroma_collection()
    doc = build_semantic_document(influencer)
    col.upsert(
        ids=[str(influencer.id)],
        embeddings=[valid_vec],
        documents=[doc],
        metadatas=[
            {
                "username": influencer.username,
                "platform": influencer.platform,
                "niche_tags": ",".join(influencer.niche_tags or []),
                "model_version": settings.EMBEDDING_MODEL_NAME,
                "model_revision": settings.EMBEDDING_MODEL_REVISION,
            }
        ],
    )


async def upsert_vector_to_store(
    db: AsyncSession,
    influencer: Influencer,
    embedding: List[float],
) -> None:
    """Upsert a validated creator embedding into the configured VECTOR_BACKEND."""
    valid_vec = validate_embedding(embedding)
    if settings.VECTOR_BACKEND == "chroma":
        upsert_vector_to_chroma(influencer, valid_vec)
        return
    repo = get_vector_repository()
    doc = build_semantic_document(influencer)
    await repo.upsert(
        db=db,
        influencer_id=influencer.id,
        embedding=valid_vec,
        metadata={
            "username": influencer.username,
            "platform": influencer.platform,
            "niche_tags": ",".join(influencer.niche_tags or []),
            "source": influencer.source or "canonical",
        },
        document=doc,
        model_version=settings.EMBEDDING_MODEL_NAME,
        model_revision=settings.EMBEDDING_MODEL_REVISION,
    )


async def delete_influencer_vector(db: AsyncSession, influencer_id: uuid.UUID) -> None:
    """Delete a creator's vector from the configured VECTOR_BACKEND."""
    repo = get_vector_repository()
    await repo.delete(db, influencer_id)


async def enqueue_vector_outbox(db: AsyncSession, influencer_id: uuid.UUID) -> VectorSyncOutbox:
    res = await db.execute(
        select(VectorSyncOutbox).where(VectorSyncOutbox.influencer_id == influencer_id)
    )
    row = res.scalar_one_or_none()
    now = _utcnow()
    if row is None:
        row = VectorSyncOutbox(
            id=uuid.uuid4(),
            influencer_id=influencer_id,
            status="pending",
            attempts=0,
            last_error=None,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.status = "pending"
        row.last_error = None
        row.updated_at = now
    await db.flush()
    return row


async def sync_influencer_vector(
    db: AsyncSession,
    influencer: Influencer,
    embedding: Optional[List[float]] = None,
) -> bool:
    """
    Sync an influencer vector to the configured VECTOR_BACKEND (ChromaDB or pgvector)
    and update the outbox row. PostgreSQL remains the source of truth; failures are
    recorded cleanly in `vector_sync_outbox`.
    """
    inf_id = influencer.id
    res = await db.execute(
        select(VectorSyncOutbox).where(VectorSyncOutbox.influencer_id == inf_id)
    )
    outbox = res.scalar_one_or_none()
    if outbox is None:
        outbox = await enqueue_vector_outbox(db, inf_id)

    now = _utcnow()
    try:
        vec = embedding if embedding is not None else await AIEngine.get_embedding(build_semantic_document(influencer))
        async with db.begin_nested():
            await upsert_vector_to_store(db, influencer, vec)
        outbox.status = "synced"
        outbox.attempts = (outbox.attempts or 0) + 1
        outbox.last_error = None
        outbox.updated_at = now
        await db.commit()
        return True
    except Exception as exc:
        logger.error("Vector sync failed for influencer %s: %s", inf_id, exc)
        outbox.status = "failed"
        outbox.attempts = (outbox.attempts or 0) + 1
        outbox.last_error = str(exc)[:1000]
        outbox.updated_at = now
        await db.commit()
        return False


async def reconcile_pending_vectors(db: AsyncSession, limit: int = 100) -> dict:
    """Retry all pending or failed outbox items through the active VECTOR_BACKEND."""
    res = await db.execute(
        select(VectorSyncOutbox)
        .where(VectorSyncOutbox.status.in_(["pending", "failed"]))
        .order_by(VectorSyncOutbox.updated_at.asc())
        .limit(limit)
    )
    rows = res.scalars().all()
    synced = 0
    failed = 0

    for row in rows:
        inf_res = await db.execute(select(Influencer).where(Influencer.id == row.influencer_id))
        inf = inf_res.scalar_one_or_none()
        if not inf:
            continue
        ok = await sync_influencer_vector(db, inf)
        if ok:
            synced += 1
        else:
            failed += 1

    return {"processed": len(rows), "synced": synced, "failed": failed}


async def rebuild_vector_index(db: AsyncSession) -> dict:
    """
    Rebuild the configured VECTOR_BACKEND from PostgreSQL (source of truth)
    and purge stale/orphan vector IDs.
    """
    res = await db.execute(select(Influencer))
    influencers = res.scalars().all()
    valid_ids = {str(inf.id) for inf in influencers}

    repo = get_vector_repository()
    existing_ids = await repo.list_ids(db)
    stale_ids = list(existing_ids - valid_ids)
    if stale_ids:
        await repo.delete_many(db, stale_ids)
        await db.commit()

    synced = 0
    failed = 0
    for inf in influencers:
        await enqueue_vector_outbox(db, inf.id)
        await db.commit()
        if await sync_influencer_vector(db, inf):
            synced += 1
        else:
            failed += 1

    return {
        "backend": repo.backend_name,
        "total_influencers": len(influencers),
        "stale_removed": len(stale_ids),
        "synced": synced,
        "failed": failed,
    }


async def _cli_main(command: str) -> int:
    async with AsyncSessionLocal() as db:
        if command == "reconcile":
            result = await reconcile_pending_vectors(db)
        elif command == "rebuild":
            result = await rebuild_vector_index(db)
        else:
            print(f"Unknown command: {command}. Use 'reconcile' or 'rebuild'.")
            return 2
    print(result)
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    raise SystemExit(asyncio.run(_cli_main(cmd)))
