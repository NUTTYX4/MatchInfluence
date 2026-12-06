"""
Reversible vector repository abstraction (CP-14B / CP-14D).

Supports:
- VECTOR_BACKEND=chroma   (default; lazily imports ChromaDB, preserves legacy storage)
- VECTOR_BACKEND=pgvector (canonical `influencer_vectors` table in PostgreSQL; runs
                           without importing or installing ChromaDB)
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Optional, Protocol, Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_chroma_collection
from app.services.ai import validate_embedding


@dataclass(frozen=True)
class VectorNeighbor:
    influencer_id: uuid.UUID
    distance: float  # Cosine distance in [0.0, 2.0] (similarity = 1.0 - distance)


class VectorRepository(Protocol):
    backend_name: str

    async def count(self, db: AsyncSession) -> int: ...

    async def list_ids(self, db: AsyncSession) -> set[str]: ...

    async def query_dual(
        self,
        db: AsyncSession,
        niche_vector: Sequence[float],
        context_vector: Sequence[float],
        fetch_k: int,
        required_platforms: Optional[set[str]] = None,
    ) -> tuple[list[VectorNeighbor], dict[str, float]]: ...

    async def get_embeddings(
        self,
        db: AsyncSession,
        influencer_ids: Sequence[uuid.UUID],
    ) -> dict[str, list[float]]: ...

    async def query_fts(
        self,
        db: AsyncSession,
        query_text: str,
        limit: int = 24,
        required_platforms: Optional[set[str]] = None,
    ) -> list[tuple[uuid.UUID, float]]: ...

    async def upsert(
        self,
        db: AsyncSession,
        influencer_id: uuid.UUID,
        embedding: Sequence[float],
        metadata: dict[str, Any],
        document: str,
        model_version: Optional[str] = None,
        model_revision: Optional[str] = None,
    ) -> None: ...

    async def delete(self, db: AsyncSession, influencer_id: uuid.UUID) -> None: ...

    async def delete_many(self, db: AsyncSession, influencer_ids: Sequence[str]) -> int: ...


def _cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na < 1e-12 or nb < 1e-12:
        return 0.0
    return float(dot / (na * nb))


class ChromaVectorRepository:
    backend_name = "chroma"

    def __init__(self, collection: Any = None):
        self._collection = collection

    def _get_col(self) -> Any:
        return self._collection if self._collection is not None else get_chroma_collection()

    async def count(self, db: AsyncSession) -> int:
        col = self._get_col()
        return int(col.count())

    async def list_ids(self, db: AsyncSession) -> set[str]:
        col = self._get_col()
        existing = col.get(include=[])
        return set(existing.get("ids") or [])

    async def query_dual(
        self,
        db: AsyncSession,
        niche_vector: Sequence[float],
        context_vector: Sequence[float],
        fetch_k: int,
        required_platforms: Optional[set[str]] = None,
    ) -> tuple[list[VectorNeighbor], dict[str, float]]:
        valid_niche = validate_embedding(list(niche_vector))
        valid_ctx = validate_embedding(list(context_vector))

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
            query_embeddings=[valid_niche, valid_ctx],
            n_results=fetch_k,
            include=["distances", "embeddings"],
            **options,
        )
        ids_list = (res.get("ids") or [[]])[0]
        distances_list = (res.get("distances") or [[]])[0]
        embs_list = (res.get("embeddings") or [[]])[0]
        context_ids = (res.get("ids") or [[], []])[1] if len(res.get("ids") or []) > 1 else []
        context_dists = (res.get("distances") or [[], []])[1] if len(res.get("distances") or []) > 1 else []

        neighbors: list[VectorNeighbor] = []
        context_cosines: dict[str, float] = {
            str(raw_id): 1.0 - float(dist)
            for raw_id, dist in zip(context_ids, context_dists)
        }

        for idx, (raw_id, dist) in enumerate(zip(ids_list, distances_list)):
            try:
                uid = uuid.UUID(str(raw_id))
            except (ValueError, TypeError):
                continue
            neighbors.append(VectorNeighbor(influencer_id=uid, distance=float(dist)))
            # CP-14D parity fix: compute exact context cosine for niche candidates not in context top-K
            if str(uid) not in context_cosines and embs_list is not None and idx < len(embs_list):
                emb = embs_list[idx]
                if emb is not None and len(emb) == len(valid_ctx):
                    context_cosines[str(uid)] = _cosine_similarity(emb, valid_ctx)

        return neighbors, context_cosines

    async def get_embeddings(
        self,
        db: AsyncSession,
        influencer_ids: Sequence[uuid.UUID],
    ) -> dict[str, list[float]]:
        if not influencer_ids:
            return {}
        col = self._get_col()
        res = col.get(ids=[str(u) for u in influencer_ids], include=["embeddings"])
        out: dict[str, list[float]] = {}
        ids = res.get("ids") or []
        embs = res.get("embeddings")
        if embs is None:
            return out
        for raw_id, emb in zip(ids, embs):
            if emb is not None:
                out[str(raw_id)] = [float(x) for x in emb]
        return out

    async def query_fts(
        self,
        db: AsyncSession,
        query_text: str,
        limit: int = 24,
        required_platforms: Optional[set[str]] = None,
    ) -> list[tuple[uuid.UUID, float]]:
        # ChromaDB does not maintain a PostgreSQL tsvector index; matching.py falls back to SQL/token lexical scoring.
        return []

    async def upsert(
        self,
        db: AsyncSession,
        influencer_id: uuid.UUID,
        embedding: Sequence[float],
        metadata: dict[str, Any],
        document: str,
        model_version: Optional[str] = None,
        model_revision: Optional[str] = None,
    ) -> None:
        valid_vec = validate_embedding(list(embedding))
        col = self._get_col()
        enriched_meta = {
            **metadata,
            "model_version": model_version or settings.EMBEDDING_MODEL_NAME,
            "model_revision": model_revision or settings.EMBEDDING_MODEL_REVISION,
        }
        col.upsert(
            ids=[str(influencer_id)],
            embeddings=[valid_vec],
            metadatas=[enriched_meta],
            documents=[document],
        )

    async def delete(self, db: AsyncSession, influencer_id: uuid.UUID) -> None:
        col = self._get_col()
        col.delete(ids=[str(influencer_id)])

    async def delete_many(self, db: AsyncSession, influencer_ids: Sequence[str]) -> int:
        if not influencer_ids:
            return 0
        col = self._get_col()
        col.delete(ids=list(influencer_ids))
        return len(influencer_ids)


def _vector_literal(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(v):.8f}" for v in vec) + "]"


def _parse_vector_text(raw: str) -> list[float]:
    stripped = (raw or "").strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        stripped = stripped[1:-1]
    if not stripped:
        return []
    return [float(part) for part in stripped.split(",")]


class PgVectorRepository:
    """
    Reversible PostgreSQL + pgvector exact cosine (`<=>`) repository (CP-14B / CP-14D).
    Operates on canonical `influencer_vectors` table linked by FK `ON DELETE CASCADE`
    to `influencers(id)` so orphan vectors are impossible.
    """

    backend_name = "pgvector"

    async def count(self, db: AsyncSession) -> int:
        res = await db.execute(text("SELECT count(*) FROM influencer_vectors"))
        return int(res.scalar() or 0)

    async def list_ids(self, db: AsyncSession) -> set[str]:
        rows = (await db.execute(text("SELECT influencer_id::text FROM influencer_vectors"))).all()
        return {str(r[0]) for r in rows}

    async def query_dual(
        self,
        db: AsyncSession,
        niche_vector: Sequence[float],
        context_vector: Sequence[float],
        fetch_k: int,
        required_platforms: Optional[set[str]] = None,
    ) -> tuple[list[VectorNeighbor], dict[str, float]]:
        valid_niche = validate_embedding(list(niche_vector))
        valid_ctx = validate_embedding(list(context_vector))

        niche_lit = _vector_literal(valid_niche)
        context_lit = _vector_literal(valid_ctx)

        clauses = ["embedding_dim = :dim", "model_version = :model_version"]
        params: dict[str, Any] = {
            "niche_vec": niche_lit,
            "context_vec": context_lit,
            "fetch_k": int(fetch_k),
            "dim": settings.EMBEDDING_DIM,
            "model_version": settings.EMBEDDING_MODEL_NAME,
        }
        if required_platforms:
            clauses.append("lower(platform) = ANY(:platforms)")
            params["platforms"] = sorted(p.lower() for p in required_platforms)

        where_clause = "WHERE " + " AND ".join(clauses)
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

    async def get_embeddings(
        self,
        db: AsyncSession,
        influencer_ids: Sequence[uuid.UUID],
    ) -> dict[str, list[float]]:
        if not influencer_ids:
            return {}
        rows = (
            await db.execute(
                text(
                    "SELECT influencer_id::text, embedding::text "
                    "FROM influencer_vectors WHERE influencer_id = ANY(:ids)"
                ),
                {"ids": list(influencer_ids)},
            )
        ).all()
        return {str(r[0]): _parse_vector_text(str(r[1])) for r in rows}

    async def query_fts(
        self,
        db: AsyncSession,
        query_text: str,
        limit: int = 24,
        required_platforms: Optional[set[str]] = None,
    ) -> list[tuple[uuid.UUID, float]]:
        cleaned = (query_text or "").strip()
        if not cleaned:
            return []
        where_extra = "AND lower(platform) = ANY(:platforms)" if required_platforms else ""
        params: dict[str, Any] = {"q": cleaned, "lim": int(limit)}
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
        model_version: Optional[str] = None,
        model_revision: Optional[str] = None,
    ) -> None:
        valid_vec = validate_embedding(list(embedding))
        platform = str(metadata.get("platform") or "").strip().lower()
        provenance = str(metadata.get("source") or "canonical")
        eff_model = model_version or settings.EMBEDDING_MODEL_NAME
        eff_rev = model_revision or settings.EMBEDDING_MODEL_REVISION
        sql = text(
            """
            INSERT INTO influencer_vectors
                (influencer_id, platform, embedding, embedding_dim, model_version, model_revision,
                 provenance, document_text, search_tsv, updated_at)
            VALUES
                (:uid, :platform, CAST(:vec AS vector), :dim, :model_version, :model_revision,
                 :provenance, :doc, to_tsvector('simple', coalesce(:doc, '')), NOW())
            ON CONFLICT (influencer_id) DO UPDATE SET
                platform = EXCLUDED.platform,
                embedding = EXCLUDED.embedding,
                embedding_dim = EXCLUDED.embedding_dim,
                model_version = EXCLUDED.model_version,
                model_revision = EXCLUDED.model_revision,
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
                "vec": _vector_literal(valid_vec),
                "dim": len(valid_vec),
                "model_version": eff_model,
                "model_revision": eff_rev,
                "provenance": provenance,
                "doc": document,
            },
        )

    async def delete(self, db: AsyncSession, influencer_id: uuid.UUID) -> None:
        await db.execute(
            text("DELETE FROM influencer_vectors WHERE influencer_id = :uid"),
            {"uid": influencer_id},
        )

    async def delete_many(self, db: AsyncSession, influencer_ids: Sequence[str]) -> int:
        if not influencer_ids:
            return 0
        uuids = [uuid.UUID(str(i)) for i in influencer_ids]
        res = await db.execute(
            text("DELETE FROM influencer_vectors WHERE influencer_id = ANY(:ids)"),
            {"ids": uuids},
        )
        return int(res.rowcount or 0)


def get_vector_repository() -> VectorRepository:
    if settings.VECTOR_BACKEND == "pgvector":
        return PgVectorRepository()
    return ChromaVectorRepository()
