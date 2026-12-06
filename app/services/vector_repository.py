"""
Reversible vector repository abstraction (CP-14B).

Supports:
- VECTOR_BACKEND=chroma (default, preserves existing ChromaDB storage & vectors)
- VECTOR_BACKEND=pgvector (prototype exact cosine `<=>` search + PostgreSQL tsvector FTS)
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, List, Optional, Protocol, Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_chroma_collection


@dataclass(frozen=True)
class VectorNeighbor:
    influencer_id: uuid.UUID
    distance: float  # Cosine distance in [0.0, 2.0] (similarity = 1.0 - distance)


class VectorRepository(Protocol):
    backend_name: str

    async def count(self, db: AsyncSession) -> int: ...

    async def query_dual(
        self,
        db: AsyncSession,
        niche_vector: Sequence[float],
        context_vector: Sequence[float],
        fetch_k: int,
        required_platforms: Optional[set[str]] = None,
    ) -> tuple[list[VectorNeighbor], dict[str, float]]: ...

    async def upsert(
        self,
        db: AsyncSession,
        influencer_id: uuid.UUID,
        embedding: Sequence[float],
        metadata: dict[str, Any],
        document: str,
        model_version: str = "all-MiniLM-L6-v2",
    ) -> None: ...

    async def delete(self, db: AsyncSession, influencer_id: uuid.UUID) -> None: ...


class ChromaVectorRepository:
    backend_name = "chroma"

    def __init__(self, collection: Any = None):
        self._collection = collection

    def _get_col(self) -> Any:
        return self._collection if self._collection is not None else get_chroma_collection()

    async def count(self, db: AsyncSession) -> int:
        col = self._get_col()
        return int(col.count())

    async def query_dual(
        self,
        db: AsyncSession,
        niche_vector: Sequence[float],
        context_vector: Sequence[float],
        fetch_k: int,
        required_platforms: Optional[set[str]] = None,
    ) -> tuple[list[VectorNeighbor], dict[str, float]]:
        col = self._get_col()
        options: dict[str, Any] = {}
        if required_platforms:
            options["where"] = {
                "platform": {
                    "$in": sorted(
                        required_platforms
                        | {p.title() for p in required_platforms}
                        | {"YouTube" for p in required_platforms if p == "youtube"}
                    )
                }
            }
        res = col.query(
            query_embeddings=[list(niche_vector), list(context_vector)],
            n_results=fetch_k,
            include=["distances"],
            **options,
        )
        ids_list = (res.get("ids") or [[]])[0]
        distances_list = (res.get("distances") or [[]])[0]
        context_ids = (res.get("ids") or [[], []])[1] if len(res.get("ids") or []) > 1 else []
        context_dists = (res.get("distances") or [[], []])[1] if len(res.get("distances") or []) > 1 else []

        neighbors: list[VectorNeighbor] = []
        for raw_id, dist in zip(ids_list, distances_list):
            try:
                neighbors.append(VectorNeighbor(influencer_id=uuid.UUID(str(raw_id)), distance=float(dist)))
            except (ValueError, TypeError):
                continue

        context_cosines = {
            str(raw_id): 1.0 - float(dist)
            for raw_id, dist in zip(context_ids, context_dists)
        }
        return neighbors, context_cosines

    async def upsert(
        self,
        db: AsyncSession,
        influencer_id: uuid.UUID,
        embedding: Sequence[float],
        metadata: dict[str, Any],
        document: str,
        model_version: str = "all-MiniLM-L6-v2",
    ) -> None:
        col = self._get_col()
        col.upsert(
            ids=[str(influencer_id)],
            embeddings=[list(embedding)],
            metadatas=[metadata],
            documents=[document],
        )

    async def delete(self, db: AsyncSession, influencer_id: uuid.UUID) -> None:
        col = self._get_col()
        col.delete(ids=[str(influencer_id)])


def _vector_literal(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(v):.8f}" for v in vec) + "]"


class PgVectorRepository:
    """
    Reversible PostgreSQL + pgvector exact cosine (`<=>`) repository (CP-14B).
    Operates on dedicated `influencer_vectors` table linked by FK to `influencers(id)`
    so creator deletion cascades cleanly and orphan vectors are impossible.
    """

    backend_name = "pgvector"

    async def count(self, db: AsyncSession) -> int:
        res = await db.execute(text("SELECT count(*) FROM influencer_vectors"))
        return int(res.scalar() or 0)

    async def query_dual(
        self,
        db: AsyncSession,
        niche_vector: Sequence[float],
        context_vector: Sequence[float],
        fetch_k: int,
        required_platforms: Optional[set[str]] = None,
    ) -> tuple[list[VectorNeighbor], dict[str, float]]:
        niche_lit = _vector_literal(niche_vector)
        context_lit = _vector_literal(context_vector)

        where_clause = ""
        params: dict[str, Any] = {
            "niche_vec": niche_lit,
            "context_vec": context_lit,
            "fetch_k": int(fetch_k),
        }
        if required_platforms:
            where_clause = "WHERE lower(platform) = ANY(:platforms)"
            params["platforms"] = sorted(p.lower() for p in required_platforms)

        sql = text(
            f"""
            SELECT influencer_id,
                   (embedding <=> CAST(:niche_vec AS vector)) AS niche_dist,
                   (embedding <=> CAST(:context_vec AS vector)) AS context_dist
            FROM influencer_vectors
            {where_clause}
            ORDER BY niche_dist ASC, influencer_id ASC
            LIMIT :fetch_k
            """
        )
        rows = (await db.execute(sql, params)).all()
        neighbors: list[VectorNeighbor] = []
        context_cosines: dict[str, float] = {}
        for row in rows:
            uid = row[0] if isinstance(row[0], uuid.UUID) else uuid.UUID(str(row[0]))
            neighbors.append(VectorNeighbor(influencer_id=uid, distance=float(row[1])))
            context_cosines[str(uid)] = 1.0 - float(row[2])
        return neighbors, context_cosines

    async def query_fts(
        self,
        db: AsyncSession,
        query_text: str,
        limit: int = 24,
        required_platforms: Optional[set[str]] = None,
    ) -> list[tuple[uuid.UUID, float]]:
        where_extra = "AND lower(platform) = ANY(:platforms)" if required_platforms else ""
        params: dict[str, Any] = {"q": query_text, "lim": int(limit)}
        if required_platforms:
            params["platforms"] = sorted(p.lower() for p in required_platforms)

        sql = text(
            f"""
            SELECT influencer_id,
                   ts_rank_cd(search_tsv, websearch_to_tsquery('simple', :q)) AS rank_score
            FROM influencer_vectors
            WHERE search_tsv @@ websearch_to_tsquery('simple', :q)
            {where_extra}
            ORDER BY rank_score DESC, influencer_id ASC
            LIMIT :lim
            """
        )
        rows = (await db.execute(sql, params)).all()
        return [
            (r[0] if isinstance(r[0], uuid.UUID) else uuid.UUID(str(r[0])), float(r[1]))
            for r in rows
        ]

    async def upsert(
        self,
        db: AsyncSession,
        influencer_id: uuid.UUID,
        embedding: Sequence[float],
        metadata: dict[str, Any],
        document: str,
        model_version: str = "all-MiniLM-L6-v2",
    ) -> None:
        platform = str(metadata.get("platform") or "").strip().lower()
        provenance = str(metadata.get("source") or "canonical")
        sql = text(
            """
            INSERT INTO influencer_vectors
                (influencer_id, platform, embedding, embedding_dim, model_version, provenance, document_text, search_tsv, updated_at)
            VALUES
                (:uid, :platform, CAST(:vec AS vector), :dim, :model_version, :provenance, :doc,
                 to_tsvector('simple', coalesce(:doc, '')), NOW())
            ON CONFLICT (influencer_id) DO UPDATE SET
                platform = EXCLUDED.platform,
                embedding = EXCLUDED.embedding,
                embedding_dim = EXCLUDED.embedding_dim,
                model_version = EXCLUDED.model_version,
                provenance = EXCLUDED.provenance,
                document_text = EXCLUDED.document_text,
                search_tsv = EXCLUDED.search_tsv,
                updated_at = NOW()
            """
        )
        await db.execute(
            sql,
            {
                "uid": influencer_id,
                "platform": platform,
                "vec": _vector_literal(embedding),
                "dim": len(embedding),
                "model_version": model_version,
                "provenance": provenance,
                "doc": document,
            },
        )

    async def delete(self, db: AsyncSession, influencer_id: uuid.UUID) -> None:
        await db.execute(
            text("DELETE FROM influencer_vectors WHERE influencer_id = :uid"),
            {"uid": influencer_id},
        )


def get_vector_repository(backend_override: Optional[str] = None) -> VectorRepository:
    selected = (backend_override or settings.VECTOR_BACKEND or "chroma").strip().lower()
    if selected == "pgvector":
        return PgVectorRepository()
    return ChromaVectorRepository()
