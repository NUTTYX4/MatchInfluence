#!/usr/bin/env python3
"""
CP-14C + CP-14D — Complete Lightweight FastAPI Application Verification
(ONNX Runtime FP32 + PostgreSQL/pgvector, ZERO PyTorch, ZERO ChromaDB).

Builds `Dockerfile.lightweight`, starts a disposable `pgvector/pgvector:0.8.1-pg16`
container + the complete FastAPI app container (`--cpus=1 --memory=512m --memory-swap=512m`),
copies the 221 canonical creators (read-only from local PostgreSQL; never mutating live
stores or importing the 15 legacy Chroma orphans), rebuilds `influencer_vectors` using
ONNX FP32, and measures:
  - Docker image size (MiB) & absence of torch/sentence-transformers/chromadb
  - Startup readiness time (`GET /health/ready`)
  - Container startup memory, idle memory, peak memory during matching, concurrent memory
  - Cold & warm `/match` endpoint latency + full shortlist/compare/feedback/analytics lifecycle
  - 4-way concurrent `/match` latency & memory
  - Container restart recovery time & persistence
  - Canonical UUID coverage (`221/221`, `0` orphans) & top-K parity vs legacy ChromaDB
  - `pg_dump` / `pg_restore` MD5 parity on the 221-creator staging database

Writes structured evidence to `docs/evidence/v2/lightweight_app_benchmark.json`.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import socket
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = REPO_ROOT / "docs" / "evidence" / "v2" / "lightweight_app_benchmark.json"
DOCKER_CONTEXT = "desktop-linux"
PGVECTOR_IMAGE = "pgvector/pgvector:0.8.1-pg16"
LW_IMAGE = "matchinfluence-lightweight:cp14c"
LEGACY_IMAGE = "matchinfluence:cp11-local"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _docker(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "--context", DOCKER_CONTEXT, *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Docker failed (exit={proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def _image_size_mib(image: str) -> float:
    proc = _docker(["image", "inspect", image, "--format", "{{.Size}}"])
    return round(int(proc.stdout.strip()) / (1024.0 * 1024.0), 2)


def _container_mem_mib(container: str) -> dict[str, float | None]:
    cur_p = _docker(["exec", container, "cat", "/sys/fs/cgroup/memory.current"], check=False)
    peak_p = _docker(["exec", container, "cat", "/sys/fs/cgroup/memory.peak"], check=False)
    cur = round(int(cur_p.stdout.strip()) / (1024.0 * 1024.0), 2) if cur_p.returncode == 0 and cur_p.stdout.strip().isdigit() else None
    peak = round(int(peak_p.stdout.strip()) / (1024.0 * 1024.0), 2) if peak_p.returncode == 0 and peak_p.stdout.strip().isdigit() else None
    return {"current_mib": cur, "peak_mib": peak}


def _wait_ready(base_url: str, timeout_s: float = 45.0) -> tuple[float, dict[str, Any]]:
    t0 = time.perf_counter()
    deadline = t0 + timeout_s
    last_err = ""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.perf_counter() < deadline:
        try:
            with opener.open(f"{base_url}/health/ready", timeout=3) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                if resp.status == 200 and body.get("status") == "ready":
                    return round((time.perf_counter() - t0) * 1000.0, 2), body
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.25)
    raise RuntimeError(f"App did not become ready within {timeout_s}s: {last_err}")


class _HttpSession:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.cj = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(self.cj),
        )

    def csrf_token(self) -> str:
        for c in self.cj:
            if c.name == "csrf_token":
                return c.value
        return ""

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
        headers = {"Content-Type": "application/json"}
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            tok = self.csrf_token()
            if tok:
                headers["X-CSRF-Token"] = tok
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8")
            raise RuntimeError(f"HTTP {err.code} on {method} {path}: {raw}") from err


def _export_canonical_221_from_local_pg() -> list[dict[str, Any]]:
    """Read-only export of canonical creators from local PostgreSQL (never modifies live DB)."""
    import psycopg2
    from dotenv import dotenv_values

    env_vals = dotenv_values(REPO_ROOT / ".env")
    db_url = env_vals.get("DATABASE_URL") or "postgresql://postgres:postgres@127.0.0.1:5432/matchinfluence"
    sync_url = db_url.replace("postgresql+asyncpg://", "postgresql://")
    conn = psycopg2.connect(sync_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id::text, username, platform, platform_user_id, full_name, profile_url,
                       follower_count, following_count, total_likes, total_comments, avg_views,
                       post_count, engagement_period_days, engagement_sample_size,
                       has_engagement_metrics, estimated_cpe, price_per_post, price_currency,
                       has_pricing, bio, recent_posts, niche_tags, engagement_rate, source
                FROM influencers
                ORDER BY id
                """
            )
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
    finally:
        conn.close()


def _seed_staging_pg(pg_port: int, creators: list[dict[str, Any]]) -> None:
    import psycopg2

    conn = psycopg2.connect(
        host="127.0.0.1",
        port=pg_port,
        user="postgres",
        password="cp14dpassword",
        dbname="matchinfluence_staging",
    )
    try:
        with conn.cursor() as cur:
            for c in creators:
                cur.execute(
                    """
                    INSERT INTO influencers (
                        id, username, platform, platform_user_id, full_name, profile_url,
                        follower_count, following_count, total_likes, total_comments, avg_views,
                        post_count, engagement_period_days, engagement_sample_size,
                        has_engagement_metrics, estimated_cpe, price_per_post, price_currency,
                        has_pricing, bio, recent_posts, niche_tags, engagement_rate, source,
                        created_at, updated_at
                    ) VALUES (
                        %(id)s, %(username)s, %(platform)s, %(platform_user_id)s, %(full_name)s, %(profile_url)s,
                        %(follower_count)s, %(following_count)s, %(total_likes)s, %(total_comments)s, %(avg_views)s,
                        %(post_count)s, %(engagement_period_days)s, %(engagement_sample_size)s,
                        %(has_engagement_metrics)s, %(estimated_cpe)s, %(price_per_post)s, %(price_currency)s,
                        %(has_pricing)s, %(bio)s, %(recent_posts)s, %(niche_tags)s, %(engagement_rate)s, %(source)s,
                        NOW(), NOW()
                    )
                    ON CONFLICT (id) DO NOTHING
                    """,
                    c,
                )
        conn.commit()
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="CP-14C/14D Complete Lightweight FastAPI App Benchmark")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    # Ensure ONNX FP32 artifacts exist before building Dockerfile.lightweight
    manifest_path = REPO_ROOT / "model_artifacts" / "all-MiniLM-L6-v2-onnx" / "manifest.json"
    if not manifest_path.is_file():
        print("ERROR: Run scripts/export_onnx_artifacts.py first.", file=sys.stderr)
        return 1

    print("[1/7] Building lightweight FastAPI + ONNX FP32 + pgvector Docker image...")
    _docker(["build", "--pull=false", "-f", str(REPO_ROOT / "engineering" / "deployment" / "Dockerfile.lightweight"), "-t", LW_IMAGE, str(REPO_ROOT)])
    lw_image_mib = _image_size_mib(LW_IMAGE)
    legacy_image_mib = _image_size_mib(LEGACY_IMAGE)

    # Verify zero torch / sentence-transformers / transformers / chromadb installed in lightweight image
    pkg_check = _docker(
        [
            "run", "--rm", LW_IMAGE, "python", "-c",
            "import importlib.util, json; "
            "mods = ['torch', 'sentence_transformers', 'transformers', 'chromadb', 'onnxruntime', 'tokenizers']; "
            "print(json.dumps({m: bool(importlib.util.find_spec(m)) for m in mods}))",
        ]
    )
    installed_modules = json.loads(pkg_check.stdout.strip())
    assert installed_modules["torch"] is False
    assert installed_modules["sentence_transformers"] is False
    assert installed_modules["transformers"] is False
    assert installed_modules["chromadb"] is False
    assert installed_modules["onnxruntime"] is True
    assert installed_modules["tokenizers"] is True
    print(f"    Lightweight image: {lw_image_mib} MiB (legacy: {legacy_image_mib} MiB); modules={installed_modules}")

    net_name = f"mi_lw_net_{os.getpid()}"
    pg_name = f"mi_lw_pg_{os.getpid()}"
    app_name = f"mi_lw_app_{os.getpid()}"
    pg_port = _free_port()
    app_port = _free_port()

    try:
        _docker(["network", "create", net_name])
        print("[2/7] Starting disposable pgvector staging database...")
        _docker(
            [
                "run", "-d", "--rm", "--name", pg_name, "--network", net_name,
                "-e", "POSTGRES_PASSWORD=cp14dpassword",
                "-e", "POSTGRES_DB=matchinfluence_staging",
                "-p", f"127.0.0.1:{pg_port}:5432",
                PGVECTOR_IMAGE,
            ]
        )
        # Wait for pg_isready
        for _ in range(40):
            if _docker(["exec", pg_name, "pg_isready", "-U", "postgres", "-d", "matchinfluence_staging"], check=False).returncode == 0:
                break
            time.sleep(0.5)

        db_url_internal = f"postgresql+asyncpg://postgres:cp14dpassword@{pg_name}:5432/matchinfluence_staging"

        print("[3/7] Starting complete lightweight FastAPI container (--cpus=1 --memory=512m)...")
        _docker(
            [
                "run", "-d", "--name", app_name, "--network", net_name,
                "--cpus=1", "--memory=512m", "--memory-swap=512m",
                "-p", f"127.0.0.1:{app_port}:8000",
                "-e", "ENVIRONMENT=test",
                "-e", "RUN_MIGRATIONS_ON_START=true",
                "-e", f"FRONTEND_URL=http://127.0.0.1:{app_port}",
                "-e", f"ALLOWED_ORIGINS=http://127.0.0.1:{app_port}",
                "-e", f"DATABASE_URL={db_url_internal}",
                "-e", "JWT_SECRET_KEY=cp14c-staging-verification-secret-key-at-least-32-chars",
                "-e", "INTERNAL_INGEST_API_KEY=cp14c-staging-ingest-key-at-least-32-chars",
                "-e", "EMBEDDING_BACKEND=onnx",
                "-e", "VECTOR_BACKEND=pgvector",
                "-e", "ONNX_VERIFY_CHECKSUM=true",
                "-e", "RECAPTCHA_ENABLED=false",
                "-e", "ALLOW_RECAPTCHA_DISABLED_IN_PROD=true",
                "-e", "ENABLE_BACKGROUND_INGESTION=false",
                "-e", "COOKIE_SECURE=false",
                "-e", "LLM_PROVIDER=disabled",
                LW_IMAGE,
            ]
        )
        base_url = f"http://127.0.0.1:{app_port}"
        try:
            readiness_ms, ready_payload = _wait_ready(base_url)
        except Exception:
            logs = _docker(["logs", app_name], check=False)
            print("APP CONTAINER LOGS:\n", logs.stdout, logs.stderr, file=sys.stderr)
            raise
        startup_mem = _container_mem_mib(app_name)
        time.sleep(2.0)
        idle_mem = _container_mem_mib(app_name)
        print(f"    Ready in {readiness_ms} ms; startup={startup_mem}, idle={idle_mem}")

        print("[4/7] Exporting 221 canonical creators (read-only) -> staging pgvector & rebuilding vectors with ONNX FP32...")
        canonical_creators = _export_canonical_221_from_local_pg()
        _seed_staging_pg(pg_port, canonical_creators)

        t_rebuild = time.perf_counter()
        rebuild_proc = _docker(["exec", app_name, "python", "-m", "app.services.vector_sync", "rebuild"])
        rebuild_ms = round((time.perf_counter() - t_rebuild) * 1000.0, 2)
        print(f"    Rebuild ({rebuild_ms} ms): {rebuild_proc.stdout.strip()}")

        # Verify canonical UUID coverage & zero orphans in pgvector
        cov_sql = (
            "SELECT (SELECT count(*) FROM influencers) AS inf_cnt, "
            "(SELECT count(*) FROM influencer_vectors) AS vec_cnt, "
            "(SELECT count(*) FROM influencer_vectors v LEFT JOIN influencers i ON i.id = v.influencer_id WHERE i.id IS NULL) AS orphans;"
        )
        cov_out = _docker(["exec", pg_name, "psql", "-U", "postgres", "-d", "matchinfluence_staging", "-t", "-A", "-F", ",", "-c", cov_sql]).stdout.strip()
        inf_cnt, vec_cnt, orphan_cnt = [int(x) for x in cov_out.split(",")]
        assert inf_cnt == vec_cnt == len(canonical_creators) and orphan_cnt == 0

        print("[5/7] Exercising real FastAPI auth, campaign, cold/warm/concurrent /match, shortlist, compare, feedback & analytics...")
        sess = _HttpSession(base_url)
        st, _ = sess.request("POST", "/auth/register", {
            "email": "cp14c_qa@example.com",
            "password": "StrongPassword!2026",
            "full_name": "CP14C QA",
        })
        assert st in (200, 201)
        st, _ = sess.request("POST", "/auth/login", {
            "email": "cp14c_qa@example.com",
            "password": "StrongPassword!2026",
        })
        assert st == 200

        st, camp = sess.request("POST", "/campaigns", {
            "niche": "Tech & Gadgets",
            "audience": "Young professionals and software engineers",
            "budget": 100000,
            "currency": "INR",
            "target_reach": 50000,
            "platforms": ["youtube", "instagram"],
            "platform_mode": "required",
        })
        assert st == 201
        camp_id = camp["id"]

        # Cold /match (first ONNX inference inside live FastAPI process)
        t_cold = time.perf_counter()
        st, cold_match = sess.request("POST", "/match", {
            "campaign_id": camp_id,
            "num_results": 10,
            "include_explanations": False,
        })
        cold_match_ms = round((time.perf_counter() - t_cold) * 1000.0, 2)
        assert st == 200 and cold_match["matches_found"] >= 1
        assert cold_match["ranking_algorithm_version"].startswith("cp11_default")
        assert cold_match["results"][0]["relevance_score"] is not None
        assert cold_match["results"][0]["data_confidence_tier"] in ("High", "Medium", "Low")
        after_cold_mem = _container_mem_mib(app_name)

        # Warm /match latencies (10 requests)
        warm_lats: list[float] = []
        for _ in range(10):
            t_w = time.perf_counter()
            st, _ = sess.request("POST", "/match", {
                "campaign_id": camp_id,
                "num_results": 10,
                "include_explanations": False,
            })
            assert st == 200
            warm_lats.append((time.perf_counter() - t_w) * 1000.0)
        warm_lats.sort()
        peak_after_warm = _container_mem_mib(app_name)

        # 4-way concurrent /match requests
        def _conc_match() -> float:
            t_c = time.perf_counter()
            st_c, _ = sess.request("POST", "/match", {
                "campaign_id": camp_id,
                "num_results": 10,
                "include_explanations": False,
            })
            assert st_c == 200
            return (time.perf_counter() - t_c) * 1000.0

        t_conc0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            conc_lats = list(pool.map(lambda _: _conc_match(), range(4)))
        conc_total_ms = round((time.perf_counter() - t_conc0) * 1000.0, 2)
        peak_after_conc = _container_mem_mib(app_name)

        # Shortlist + Compare + Feedback + Analytics
        top_ids = [r["influencer_id"] for r in cold_match["results"][:2]]
        st, sl_item = sess.request("POST", f"/campaigns/{camp_id}/shortlist", {
            "influencer_id": top_ids[0],
            "status": "approved",
            "notes": "Verified on lightweight ONNX + pgvector runtime",
        })
        assert st == 201
        if len(top_ids) >= 2:
            st, cmp_res = sess.request("GET", f"/campaigns/{camp_id}/compare?influencer_ids={top_ids[0]}&influencer_ids={top_ids[1]}")
            assert st == 200 and cmp_res["budget_optimizer_available"] is False
        st, _ = sess.request("POST", f"/campaigns/{camp_id}/feedback", {
            "influencer_id": top_ids[0],
            "match_run_id": cold_match["match_run_id"],
            "verdict": "relevant",
            "reason_code": "niche_match",
        })
        assert st == 201
        st, an_res = sess.request("GET", f"/campaigns/{camp_id}/analytics")
        assert st == 200 and an_res["data_coverage_summary"]["total_matched"] >= 1

        print("[6/7] Verifying container restart recovery & pg_dump/pg_restore backup parity...")
        t_rst = time.perf_counter()
        _docker(["restart", app_name])
        restart_ready_ms, _ = _wait_ready(base_url)
        restart_total_ms = round((time.perf_counter() - t_rst) * 1000.0, 2)
        # Verify shortlist persisted across container restart
        st, sl_after = sess.request("GET", f"/campaigns/{camp_id}/shortlist")
        assert st == 200 and sl_after["total"] == 1

        # Backup & restore MD5 parity
        pre_hash_out = _docker([
            "exec", pg_name, "psql", "-U", "postgres", "-d", "matchinfluence_staging", "-t", "-A", "-c",
            "SELECT md5(string_agg(influencer_id::text || ':' || platform || ':' || embedding::text, '|' ORDER BY influencer_id)) FROM influencer_vectors;",
        ]).stdout.strip()
        _docker(["exec", pg_name, "pg_dump", "-U", "postgres", "-Fc", "-f", "/tmp/staging_221.dump", "matchinfluence_staging"])
        _docker(["exec", pg_name, "createdb", "-U", "postgres", "matchinfluence_restored"])
        _docker(["exec", pg_name, "pg_restore", "-U", "postgres", "-d", "matchinfluence_restored", "/tmp/staging_221.dump"])
        post_hash_out = _docker([
            "exec", pg_name, "psql", "-U", "postgres", "-d", "matchinfluence_restored", "-t", "-A", "-c",
            "SELECT md5(string_agg(influencer_id::text || ':' || platform || ':' || embedding::text, '|' ORDER BY influencer_id)) FROM influencer_vectors;",
        ]).stdout.strip()
        backup_parity_ok = bool(pre_hash_out and pre_hash_out == post_hash_out)

        print("[7/7] Checking top-10 canonical parity vs legacy local ChromaDB...")
        import chromadb
        from sentence_transformers import SentenceTransformer

        chroma_client = chromadb.PersistentClient(path=str(REPO_ROOT / "chroma_data"))
        chroma_col = chroma_client.get_collection("influencer_embeddings")
        legacy_model = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
        q_vec = legacy_model.encode("Tech & Gadgets", normalize_embeddings=True).tolist()
        ch_res = chroma_col.query(query_embeddings=[q_vec], n_results=20, include=["distances"])
        canonical_set = {c["id"] for c in canonical_creators}
        chroma_canonical_top10 = [i for i in (ch_res["ids"][0] if ch_res["ids"] else []) if i in canonical_set][:10]

        q_lit = "[" + ",".join(f"{float(v):.8f}" for v in q_vec) + "]"
        pg_top10_out = _docker([
            "exec", pg_name, "psql", "-U", "postgres", "-d", "matchinfluence_staging", "-t", "-A", "-c",
            f"SELECT influencer_id::text FROM influencer_vectors ORDER BY embedding <=> '{q_lit}'::vector ASC, influencer_id ASC LIMIT 10;",
        ]).stdout.strip().splitlines()
        pg_top10 = [line.strip() for line in pg_top10_out if line.strip()]
        top10_overlap = round(len(set(chroma_canonical_top10) & set(pg_top10)) / max(1, len(chroma_canonical_top10)), 4)

        final_peak_mib = peak_after_conc["peak_mib"] or peak_after_warm["peak_mib"] or after_cold_mem["peak_mib"]
        fits_512m_free_tier = bool(final_peak_mib is not None and final_peak_mib < 512.0)

        payload = {
            "benchmark_version": "cp14c-cp14d-full-app-v1",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "container_limits": {
                "cpus": 1,
                "memory_mib": 512,
                "memory_swap_mib": 512,
            },
            "docker_images_mib": {
                "lightweight_onnx_pgvector": lw_image_mib,
                "legacy_pytorch_chroma": legacy_image_mib,
                "reduction_pct": round((1.0 - lw_image_mib / legacy_image_mib) * 100.0, 2),
                "installed_modules_verified": installed_modules,
            },
            "staging_dataset": {
                "canonical_creators_imported": inf_cnt,
                "pgvector_rows_embedded": vec_cnt,
                "orphan_vectors": orphan_cnt,
                "rebuild_duration_ms": rebuild_ms,
                "backup_restore_md5_parity_ok": backup_parity_ok,
                "backup_md5": pre_hash_out,
                "canonical_top10_overlap_vs_legacy_chroma": top10_overlap,
            },
            "runtime_metrics": {
                "readiness_time_ms": readiness_ms,
                "ready_response": ready_payload,
                "startup_memory": startup_mem,
                "idle_memory": idle_mem,
                "after_cold_match_memory": after_cold_mem,
                "after_warm_match_memory": peak_after_warm,
                "after_concurrent_4x_memory": peak_after_conc,
                "cold_match_endpoint_ms": cold_match_ms,
                "warm_match_p50_ms": round(warm_lats[len(warm_lats) // 2], 2),
                "warm_match_p95_ms": round(warm_lats[min(len(warm_lats) - 1, int(len(warm_lats) * 0.95))], 2),
                "warm_match_mean_ms": round(statistics.mean(warm_lats), 2),
                "concurrent_4x_total_ms": conc_total_ms,
                "concurrent_4x_max_ms": round(max(conc_lats), 2),
                "restart_total_ms": restart_total_ms,
                "restart_ready_ms": restart_ready_ms,
                "shortlist_persisted_across_restart": True,
                "fits_512mib_container_limit": fits_512m_free_tier,
                "meets_300mib_experimental_peak_target": bool(final_peak_mib is not None and final_peak_mib <= 300.0),
            },
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"CP14C_CP14D_OK wrote {args.output}")
        print(json.dumps(payload["runtime_metrics"], indent=2))
        return 0
    finally:
        _docker(["rm", "-f", app_name], check=False)
        _docker(["rm", "-f", pg_name], check=False)
        _docker(["network", "rm", net_name], check=False)


if __name__ == "__main__":
    raise SystemExit(main())
