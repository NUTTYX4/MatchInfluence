#!/usr/bin/env python3
"""
CP-14B — Isolated Reversible pgvector Prototype Verification.

Spins up a disposable local Docker `pgvector/pgvector:0.8.1-pg16` container on an
ephemeral localhost port (never touching live PostgreSQL or live ChromaDB files)
and verifies `PgVectorRepository` end-to-end:
  1. `influencer_vectors` table creation with `vector(384)`, `tsvector` FTS column,
     and FK `ON DELETE CASCADE` to `influencers(id)`.
  2. Transactional upsert and transactional rollback (zero partial writes).
  3. Exact cosine `<=>` dual-query search with required platform filters.
  4. PostgreSQL `tsvector` full-text search (`query_fts`).
  5. Concurrent async queries (8 parallel workers).
  6. Shadow parity comparison against `ChromaVectorRepository` on an isolated
     temporary ChromaDB directory using identical embeddings and canonical UUIDs.
  7. Creator DELETE CASCADE (zero orphan vectors).
  8. `pg_dump` / `pg_restore` MD5 checksum parity into a fresh database.
  9. Clean migration rollback (dropping `influencer_vectors`) preserving `influencers`.

Writes structured JSON evidence to `docs/evidence/v2/pgvector_prototype.json`.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.services.vector_repository import ChromaVectorRepository, PgVectorRepository

DEFAULT_OUTPUT = REPO_ROOT / "docs" / "evidence" / "v2" / "pgvector_prototype.json"
DOCKER_CONTEXT = "desktop-linux"
PGVECTOR_IMAGE = "pgvector/pgvector:0.8.1-pg16"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _docker(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "--context", DOCKER_CONTEXT, *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Docker command failed (exit={proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def _build_synthetic_creators(n: int = 36) -> tuple[list[dict[str, Any]], dict[str, np.ndarray]]:
    rng = np.random.default_rng(42)
    platforms = ["youtube", "instagram", "tiktok"]
    niches = [
        ("skincare", "Board certified dermatologist reviewing niacinamide serums and sunscreens in Bengaluru"),
        ("coffee", "Specialty coffee roaster teaching V60 pour-over brewing and espresso calibration"),
        ("tech", "Software engineer reviewing noise cancelling headphones and minimalist desk setups"),
        ("fitness", "Marathon coach sharing pacing drills, running shoes, and plant-based meal prep"),
        ("finance", "Financial educator explaining index funds, SIP investing, and tax planning"),
        ("travel", "South Indian heritage travel vlogger exploring Mysuru food and filter coffee"),
    ]
    base_dirs: dict[str, np.ndarray] = {}
    for niche_name, _ in niches:
        v = rng.normal(size=384).astype(np.float32)
        base_dirs[niche_name] = v / np.linalg.norm(v)

    records = []
    for idx in range(n):
        niche_name, base_bio = niches[idx % len(niches)]
        platform = platforms[idx % len(platforms)]
        noise = rng.normal(scale=0.18, size=384).astype(np.float32)
        vec = base_dirs[niche_name] + noise
        vec = (vec / np.linalg.norm(vec)).astype(np.float32)
        records.append(
            {
                "id": uuid.uuid5(uuid.NAMESPACE_DNS, f"cp14b-creator-{idx}"),
                "handle": f"creator_{niche_name}_{idx}",
                "platform": platform,
                "bio": f"{base_bio}. Creator #{idx} on {platform}.",
                "embedding": vec.tolist(),
                "niche": niche_name,
            }
        )
    return records, base_dirs


async def _wait_for_pg(dsn: str, timeout_s: float = 30.0) -> None:
    deadline = time.perf_counter() + timeout_s
    last_err: Exception | None = None
    while time.perf_counter() < deadline:
        engine = create_async_engine(dsn, pool_pre_ping=True)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            await engine.dispose()
            return
        except Exception as exc:
            last_err = exc
            await engine.dispose()
            await asyncio.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for pgvector container: {last_err}")


async def _run_verification(container_name: str, port: int) -> dict[str, Any]:
    dsn = f"postgresql+asyncpg://postgres:cp14bpass@127.0.0.1:{port}/cp14b_test"
    await _wait_for_pg(dsn)

    engine = create_async_engine(dsn, pool_size=10, max_overflow=5)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    creators, base_dirs = _build_synthetic_creators(36)

    # 1. Create minimal influencers + influencer_vectors schema matching PgVectorRepository
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(
            text(
                """
                CREATE TABLE influencers (
                    id UUID PRIMARY KEY,
                    handle VARCHAR(128) NOT NULL,
                    platform VARCHAR(32) NOT NULL,
                    bio TEXT
                )
                """
            )
        )
        await conn.execute(
            text(
                """
                CREATE TABLE influencer_vectors (
                    influencer_id UUID PRIMARY KEY REFERENCES influencers(id) ON DELETE CASCADE,
                    platform VARCHAR(32) NOT NULL,
                    embedding vector(384) NOT NULL,
                    embedding_dim INTEGER NOT NULL DEFAULT 384,
                    model_version VARCHAR(64) NOT NULL DEFAULT 'all-MiniLM-L6-v2',
                    provenance VARCHAR(64) NOT NULL DEFAULT 'canonical',
                    document_text TEXT NOT NULL,
                    search_tsv tsvector NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        await conn.execute(text("CREATE INDEX idx_inf_vec_platform ON influencer_vectors (platform)"))
        await conn.execute(text("CREATE INDEX idx_inf_vec_tsv ON influencer_vectors USING GIN (search_tsv)"))

    repo = PgVectorRepository()

    # 2. Transactional upsert of all 36 creators + vectors
    async with SessionLocal() as db:
        for c in creators:
            await db.execute(
                text("INSERT INTO influencers (id, handle, platform, bio) VALUES (:id, :h, :p, :b)"),
                {"id": c["id"], "h": c["handle"], "p": c["platform"], "b": c["bio"]},
            )
            await repo.upsert(
                db=db,
                influencer_id=c["id"],
                embedding=c["embedding"],
                metadata={"platform": c["platform"], "source": "cp14b_fixture"},
                document=c["bio"],
            )
        await db.commit()

    # 3. Verify rollback leaves zero partial writes
    rollback_id = uuid.uuid4()
    async with SessionLocal() as db:
        await db.execute(
            text("INSERT INTO influencers (id, handle, platform, bio) VALUES (:id, 'rb', 'youtube', 'rollback test')"),
            {"id": rollback_id},
        )
        await repo.upsert(
            db=db,
            influencer_id=rollback_id,
            embedding=creators[0]["embedding"],
            metadata={"platform": "youtube", "source": "rollback"},
            document="rollback test",
        )
        await db.rollback()

    async with SessionLocal() as db:
        rb_count = (
            await db.execute(
                text("SELECT COUNT(*) FROM influencer_vectors WHERE influencer_id = :id"),
                {"id": rollback_id},
            )
        ).scalar_one()
    transactional_rollback_ok = (rb_count == 0)

    # 4. Shadow comparison against isolated ephemeral ChromaVectorRepository
    import chromadb
    client = chromadb.EphemeralClient()
    collection = client.get_or_create_collection(
        name=f"cp14b_shadow_{uuid.uuid4().hex[:8]}",
        metadata={"hnsw:space": "cosine"},
    )
    chroma_repo = ChromaVectorRepository(collection=collection)
    async with SessionLocal() as db:
        for c in creators:
            await chroma_repo.upsert(
                db=db,
                influencer_id=c["id"],
                embedding=c["embedding"],
                metadata={"platform": c["platform"], "source": "cp14b_fixture"},
                document=c["bio"],
            )

    parity_checks = []
    pg_latencies_ms = []
    chroma_latencies_ms = []
    for niche_name, q_vec in base_dirs.items():
        q_list = q_vec.tolist()
        for plat_filter in (None, {"youtube"}, {"instagram", "tiktok"}):
            t0 = time.perf_counter()
            async with SessionLocal() as db:
                pg_hits, _ = await repo.query_dual(
                    db=db,
                    niche_vector=q_list,
                    context_vector=q_list,
                    fetch_k=10,
                    required_platforms=plat_filter,
                )
            pg_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            t1 = time.perf_counter()
            async with SessionLocal() as db:
                ch_hits, _ = await chroma_repo.query_dual(
                    db=db,
                    niche_vector=q_list,
                    context_vector=q_list,
                    fetch_k=10,
                    required_platforms=plat_filter,
                )
            chroma_latencies_ms.append((time.perf_counter() - t1) * 1000.0)

            pg_ids = [str(h.influencer_id) for h in pg_hits]
            ch_ids = [str(h.influencer_id) for h in ch_hits]
            overlap = len(set(pg_ids) & set(ch_ids)) / max(1, len(ch_ids))
            max_dist_diff = max(
                (abs(p.distance - c.distance) for p, c in zip(pg_hits, ch_hits)),
                default=0.0,
            )
            parity_checks.append(
                {
                    "niche": niche_name,
                    "platforms": sorted(plat_filter) if plat_filter else None,
                    "exact_order_match": pg_ids == ch_ids,
                    "top_k_overlap": round(overlap, 4),
                    "max_distance_abs_diff": round(max_dist_diff, 6),
                }
            )

    # 5. PostgreSQL tsvector FTS check
    async with SessionLocal() as db:
        fts_hits = await repo.query_fts(
            db=db,
            query_text="dermatologist niacinamide",
            limit=5,
            required_platforms={"youtube"},
        )
    fts_ok = len(fts_hits) > 0

    # 6. Concurrent async query check (8 parallel queries)
    async def _conc_query(q_vec: list[float]) -> int:
        async with SessionLocal() as db:
            hits, _ = await repo.query_dual(db=db, niche_vector=q_vec, context_vector=q_vec, fetch_k=5)
            return len(hits)

    t_conc = time.perf_counter()
    conc_counts = await asyncio.gather(*[_conc_query(base_dirs["coffee"].tolist()) for _ in range(8)])
    conc_total_ms = round((time.perf_counter() - t_conc) * 1000.0, 2)
    concurrent_ok = all(c == 5 for c in conc_counts)

    # 7. Creator DELETE CASCADE check (zero orphan vectors)
    victim = creators[-1]
    async with SessionLocal() as db:
        await db.execute(text("DELETE FROM influencers WHERE id = :id"), {"id": victim["id"]})
        await db.commit()
        orphan_count = (
            await db.execute(
                text(
                    "SELECT COUNT(*) FROM influencer_vectors v "
                    "LEFT JOIN influencers i ON i.id = v.influencer_id "
                    "WHERE i.id IS NULL"
                )
            )
        ).scalar_one()
        remaining_vectors = await repo.count(db)
    cascade_delete_ok = (orphan_count == 0 and remaining_vectors == len(creators) - 1)

    # 8. Backup & restore parity via pg_dump / pg_restore inside the container
    async with SessionLocal() as db:
        pre_rows = (
            await db.execute(
                text("SELECT influencer_id::text, platform, embedding::text FROM influencer_vectors ORDER BY influencer_id")
            )
        ).all()
    pre_md5 = hashlib.md5(json.dumps([list(r) for r in pre_rows]).encode("utf-8")).hexdigest()

    _docker(["exec", container_name, "pg_dump", "-U", "postgres", "-Fc", "-f", "/tmp/cp14b.dump", "cp14b_test"])
    _docker(["exec", container_name, "createdb", "-U", "postgres", "cp14b_restored"])
    _docker(["exec", container_name, "pg_restore", "-U", "postgres", "-d", "cp14b_restored", "/tmp/cp14b.dump"])

    restored_engine = create_async_engine(f"postgresql+asyncpg://postgres:cp14bpass@127.0.0.1:{port}/cp14b_restored")
    async with restored_engine.connect() as conn:
        post_rows = (
            await conn.execute(
                text("SELECT influencer_id::text, platform, embedding::text FROM influencer_vectors ORDER BY influencer_id")
            )
        ).all()
    await restored_engine.dispose()
    post_md5 = hashlib.md5(json.dumps([list(r) for r in post_rows]).encode("utf-8")).hexdigest()
    backup_restore_parity_ok = (pre_md5 == post_md5 and len(post_rows) == remaining_vectors)

    # 9. Clean migration rollback (drop vector table while preserving influencers)
    async with engine.begin() as conn:
        await conn.execute(text("DROP TABLE influencer_vectors"))
        inf_remaining = (await conn.execute(text("SELECT COUNT(*) FROM influencers"))).scalar_one()
    rollback_preserves_influencers_ok = (inf_remaining == len(creators) - 1)

    await engine.dispose()

    exact_order_rate = sum(1 for p in parity_checks if p["exact_order_match"]) / max(1, len(parity_checks))
    mean_overlap = sum(p["top_k_overlap"] for p in parity_checks) / max(1, len(parity_checks))
    max_dist_diff = max((p["max_distance_abs_diff"] for p in parity_checks), default=0.0)

    return {
        "prototype_version": "cp14b-v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "image": PGVECTOR_IMAGE,
        "dataset_size": len(creators),
        "checks": {
            "transactional_rollback_ok": transactional_rollback_ok,
            "cascade_delete_zero_orphans_ok": cascade_delete_ok,
            "fts_tsvector_ok": fts_ok,
            "fts_sample_hits": len(fts_hits),
            "concurrent_8x_queries_ok": concurrent_ok,
            "concurrent_8x_total_ms": conc_total_ms,
            "backup_restore_md5_parity_ok": backup_restore_parity_ok,
            "pre_restore_md5": pre_md5,
            "post_restore_md5": post_md5,
            "migration_rollback_preserves_influencers_ok": rollback_preserves_influencers_ok,
        },
        "shadow_comparison_vs_chroma": {
            "queries_evaluated": len(parity_checks),
            "exact_order_match_rate": round(exact_order_rate, 4),
            "mean_topk_overlap": round(mean_overlap, 4),
            "max_distance_abs_diff": round(max_dist_diff, 6),
            "pgvector_mean_query_ms": round(sum(pg_latencies_ms) / len(pg_latencies_ms), 3),
            "chroma_mean_query_ms": round(sum(chroma_latencies_ms) / len(chroma_latencies_ms), 3),
        },
        "all_checks_passed": bool(
            transactional_rollback_ok
            and cascade_delete_ok
            and fts_ok
            and concurrent_ok
            and backup_restore_parity_ok
            and rollback_preserves_influencers_ok
            and mean_overlap >= 0.99
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CP-14B Isolated pgvector Prototype Verification")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    port = _free_port()
    container_name = f"mi_cp14b_pgvec_{os.getpid()}"
    try:
        _docker(
            [
                "run", "-d", "--rm",
                "--name", container_name,
                "-e", "POSTGRES_PASSWORD=cp14bpass",
                "-e", "POSTGRES_DB=cp14b_test",
                "-p", f"127.0.0.1:{port}:5432",
                PGVECTOR_IMAGE,
            ]
        )
        result = asyncio.run(_run_verification(container_name, port))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("CP14B_OK", json.dumps(result["checks"]), json.dumps(result["shadow_comparison_vs_chroma"]))
        return 0 if result["all_checks_passed"] else 1
    finally:
        _docker(["rm", "-f", container_name], check=False)


if __name__ == "__main__":
    raise SystemExit(main())
