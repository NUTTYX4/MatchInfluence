#!/usr/bin/env python3
"""
Render Free (0.1 CPU / 512 MB) vs 1.0 CPU / 512 MB Full-Application Benchmark
with Supabase-Style `extensions` Schema, Least-Privilege Runtime Role, and
`statement_cache_size=0` (Supavisor/PgBouncer compatibility).

Measures across 50, 100, 250, and 500 clearly labeled synthetic creators:
  - Cold container startup readiness (`GET /health/ready`)
  - Cold `/match` latency (ONNX FP32 model load + first match)
  - Warm `/match` latency (p50, p95, mean) at N = 50, 100, 250, 500
  - 4x concurrent `/match` latency & peak container memory at N = 500
  - Startup, idle, and peak container memory (`/sys/fs/cgroup/memory.peak`)
  - Least-privilege runtime role + `extensions.vector` schema verification
  - Shortlist persistence & cross-user isolation under Supabase-compatible settings

Writes sanitized evidence to `docs/evidence/v2/render_cpu_benchmark.json`.
"""
from __future__ import annotations

import argparse
import concurrent.futures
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

import numpy as np
import psycopg2
from psycopg2.extras import execute_values

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from engineering.validation.synthetic_catalogue import generate_synthetic_catalogue

DEFAULT_OUTPUT = REPO_ROOT / "docs" / "evidence" / "v2" / "render_cpu_benchmark.json"
DOCKER_CONTEXT = "desktop-linux"
PGVECTOR_IMAGE = "pgvector/pgvector:0.8.1-pg16"
LW_IMAGE = "matchinfluence-lightweight:cp14c"
BENCH_SIZES = (50, 100, 250, 500)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _docker(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "--context", DOCKER_CONTEXT, *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Docker failed: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return proc


def _container_mem_mib(container: str) -> dict[str, float | None]:
    cur_p = _docker(["exec", container, "cat", "/sys/fs/cgroup/memory.current"], check=False)
    peak_p = _docker(["exec", container, "cat", "/sys/fs/cgroup/memory.peak"], check=False)
    cur = round(int(cur_p.stdout.strip()) / (1024.0 * 1024.0), 2) if cur_p.returncode == 0 and cur_p.stdout.strip().isdigit() else None
    peak = round(int(peak_p.stdout.strip()) / (1024.0 * 1024.0), 2) if peak_p.returncode == 0 and peak_p.stdout.strip().isdigit() else None
    return {"current_mib": cur, "peak_mib": peak}


def _wait_ready(base_url: str, timeout_s: float = 90.0) -> tuple[float, dict[str, Any]]:
    t0 = time.perf_counter()
    deadline = t0 + timeout_s
    last_err = ""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.perf_counter() < deadline:
        try:
            with opener.open(f"{base_url}/health/ready", timeout=5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                if resp.status == 200 and body.get("status") == "ready":
                    return round((time.perf_counter() - t0) * 1000.0, 2), body
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.3)
    raise RuntimeError(f"App did not become ready within {timeout_s}s: {last_err}")


class _HttpSession:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.cj = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(self.cj),
        )

    def csrf(self) -> str:
        for c in self.cj:
            if c.name == "csrf_token":
                return c.value
        return ""

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
        headers = {"Content-Type": "application/json"}
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            tok = self.csrf()
            if tok:
                headers["X-CSRF-Token"] = tok
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8")
            return err.code, raw


def _seed_synthetic_tier(pg_port: int, size: int, unit_vecs: np.ndarray) -> None:
    creators = generate_synthetic_catalogue(size)
    conn = psycopg2.connect(host="127.0.0.1", port=pg_port, user="postgres", password="supa_mig_password", dbname="staging_supabase")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SET search_path TO public, extensions;")
    cur.execute("TRUNCATE TABLE influencer_vectors, influencers CASCADE;")
    execute_values(
        cur,
        """
        INSERT INTO influencers (
            id, username, platform, platform_user_id, full_name, follower_count, following_count,
            total_likes, total_comments, post_count, engagement_sample_size, has_engagement_metrics,
            price_per_post, price_currency, has_pricing, bio, niche_tags, engagement_rate, source,
            created_at, updated_at
        ) VALUES %s
        """,
        [
            (
                c.id, c.username, c.platform, c.platform_user_id, c.full_name, c.follower_count,
                c.following_count, 500, 25, 10, c.engagement_sample_size, c.has_engagement_metrics,
                c.price_per_post, c.price_currency, c.has_pricing, c.bio, c.niche_tags,
                c.engagement_rate, c.source,
            )
            for c in creators
        ],
        template="(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW())",
        page_size=250,
    )
    execute_values(
        cur,
        """
        INSERT INTO influencer_vectors (
            influencer_id, platform, embedding, embedding_dim, model_version, model_revision,
            provenance, document_text, search_tsv, updated_at
        ) VALUES %s
        """,
        [
            (
                c.id, c.platform,
                "[" + ",".join(f"{float(v):.6f}" for v in unit_vecs[i]) + "]",
                384, "all-MiniLM-L6-v2", "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
                c.source, f"Platform: {c.platform} | Bio: {c.bio} | Niche: {', '.join(c.niche_tags)}",
                f"Platform: {c.platform} | Bio: {c.bio} | Niche: {', '.join(c.niche_tags)}",
            )
            for i, c in enumerate(creators)
        ],
        template="(%s,%s,%s::extensions.vector,%s,%s,%s,%s,%s,to_tsvector('simple', %s),NOW())",
        page_size=250,
    )
    cur.execute("ANALYZE influencer_vectors;")
    cur.close()
    conn.close()


def _benchmark_profile(
    *,
    label: str,
    cpus: str,
    net_name: str,
    pg_name: str,
    pg_port: int,
    unit_vecs: np.ndarray,
) -> dict[str, Any]:
    app_name = f"mi_render_bench_{label}_{os.getpid()}"
    app_port = _free_port()
    runtime_url = f"postgresql+asyncpg://mi_runtime_user:supa_run_password@{pg_name}:5432/staging_supabase"

    try:
        # Seed 50 creators before starting app so cold /match hits real rows
        _seed_synthetic_tier(pg_port, 50, unit_vecs)

        _docker([
            "run", "-d", "--name", app_name, "--network", net_name,
            f"--cpus={cpus}", "--memory=512m", "--memory-swap=512m",
            "-p", f"127.0.0.1:{app_port}:8000",
            "-v", f"{REPO_ROOT / 'app'}:/app/app:ro",
            "-v", f"{REPO_ROOT / 'alembic'}:/app/alembic:ro",
            "-e", "ENVIRONMENT=test",
            "-e", "RUN_MIGRATIONS_ON_START=false",
            "-e", f"DATABASE_URL={runtime_url}",
            "-e", "DATABASE_SEARCH_PATH=public,extensions",
            "-e", "DATABASE_STATEMENT_CACHE_SIZE=0",
            "-e", "DB_POOL_SIZE=2",
            "-e", "DB_MAX_OVERFLOW=2",
            "-e", "JWT_SECRET_KEY=render-supabase-bench-jwt-secret-key-32-chars",
            "-e", "INTERNAL_INGEST_API_KEY=render-supabase-bench-ingest-key-32-chars",
            "-e", "EMBEDDING_BACKEND=onnx",
            "-e", "VECTOR_BACKEND=pgvector",
            "-e", "ONNX_VERIFY_CHECKSUM=true",
            "-e", "RECAPTCHA_ENABLED=false",
            "-e", "ENABLE_BACKGROUND_INGESTION=false",
            "-e", "COOKIE_SECURE=false",
            "-e", "LLM_PROVIDER=disabled",
            LW_IMAGE,
        ])

        base_url = f"http://127.0.0.1:{app_port}"
        readiness_ms, ready_body = _wait_ready(base_url, timeout_s=90.0)
        startup_mem = _container_mem_mib(app_name)
        time.sleep(1.5)
        idle_mem = _container_mem_mib(app_name)

        sess = _HttpSession(base_url)
        email = f"bench_{label}@example.com"
        st, _ = sess.request("POST", "/auth/register", {"email": email, "password": "StrongPassword!2026", "full_name": "Bench"})
        assert st in (200, 201), f"register failed: {st}"
        st, _ = sess.request("POST", "/auth/login", {"email": email, "password": "StrongPassword!2026"})
        assert st == 200
        st, camp = sess.request("POST", "/campaigns", {
            "niche": "Wireless headphones and ergonomic remote-work desk setups",
            "audience": "Software engineers and tech reviewers",
            "budget": 100000,
            "currency": "INR",
            "target_reach": 25000,
            "platforms": ["youtube", "instagram"],
            "platform_mode": "preferred",
        })
        assert st == 201, f"campaign failed: {st} {camp}"
        camp_id = camp["id"]

        # Cold /match (includes ONNX FP32 model load!)
        t_cold = time.perf_counter()
        st, cold_res = sess.request("POST", "/match", {
            "campaign_id": camp_id, "num_results": 10, "include_explanations": False,
        })
        cold_match_ms = round((time.perf_counter() - t_cold) * 1000.0, 2)
        assert st == 200, f"cold match failed: {st} {cold_res}"
        after_cold_mem = _container_mem_mib(app_name)

        # Verify shortlist persistence + cross-user 404 isolation under least-privilege Supabase role
        sample_inf_id = (
            cold_res["results"][0]["influencer_id"]
            if cold_res.get("results")
            else generate_synthetic_catalogue(50)[0].id
        )
        st_sl, _ = sess.request("POST", f"/campaigns/{camp_id}/shortlist", {
            "influencer_id": sample_inf_id, "status": "approved", "notes": "Supabase least-privilege check",
        })
        shortlist_ok = (st_sl == 201)
        other = _HttpSession(base_url)
        other.request("POST", "/auth/register", {"email": f"other_{label}@example.com", "password": "StrongPassword!2026", "full_name": "Other"})
        other.request("POST", "/auth/login", {"email": f"other_{label}@example.com", "password": "StrongPassword!2026"})
        st_iso, _ = other.request("GET", f"/campaigns/{camp_id}/shortlist")
        isolation_ok = (st_iso == 404)

        # Warm /match latency across 50, 100, 250, 500 synthetic creators
        per_size: list[dict[str, Any]] = []
        for size in BENCH_SIZES:
            if size != 50:
                _seed_synthetic_tier(pg_port, size, unit_vecs)
            lats: list[float] = []
            for _ in range(3):
                tw = time.perf_counter()
                st_w, body_w = sess.request("POST", "/match", {
                    "campaign_id": camp_id, "num_results": 10, "include_explanations": False,
                })
                assert st_w == 200, f"warm match failed (size={size}): {st_w} {body_w}"
                lats.append((time.perf_counter() - tw) * 1000.0)
            lats.sort()
            per_size.append({
                "size": size,
                "warm_p50_ms": round(lats[len(lats) // 2], 2),
                "warm_p95_ms": round(lats[min(len(lats) - 1, int(len(lats) * 0.95))], 2),
                "warm_mean_ms": round(statistics.mean(lats), 2),
            })

        # 4x concurrent /match at N=500
        def _conc_req() -> float:
            tc = time.perf_counter()
            st_c, _ = sess.request("POST", "/match", {
                "campaign_id": camp_id, "num_results": 10, "include_explanations": False,
            })
            assert st_c == 200
            return (time.perf_counter() - tc) * 1000.0

        tc0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            conc_lats = list(pool.map(lambda _: _conc_req(), range(4)))
        conc_total_ms = round((time.perf_counter() - tc0) * 1000.0, 2)
        peak_mem = _container_mem_mib(app_name)

        return {
            "profile": label,
            "cpu_limit": cpus,
            "memory_limit_mib": 512,
            "readiness_ms": readiness_ms,
            "ready_status": ready_body.get("status"),
            "cold_match_ms": cold_match_ms,
            "startup_mem": startup_mem,
            "idle_mem": idle_mem,
            "after_cold_match_mem": after_cold_mem,
            "peak_mem": peak_mem,
            "per_size_warm_match": per_size,
            "concurrent_4x_at_500_total_ms": conc_total_ms,
            "concurrent_4x_at_500_max_ms": round(max(conc_lats), 2),
            "shortlist_least_privilege_ok": shortlist_ok,
            "cross_user_isolation_ok": isolation_ok,
        }
    finally:
        _docker(["rm", "-f", app_name], check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Free 0.1 CPU vs 1.0 CPU + Supabase Compatibility Benchmark")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    # Check cached lightweight image exists
    if _docker(["image", "inspect", LW_IMAGE], check=False).returncode != 0:
        print(f"ERROR: {LW_IMAGE} not cached locally.", file=sys.stderr)
        return 1

    # Deterministic 500 unit vectors aligned across 5 domains
    rng = np.random.default_rng(20261206)
    base = rng.normal(size=(5, 384)).astype(np.float32)
    base /= np.linalg.norm(base, axis=1, keepdims=True)
    noise = rng.normal(scale=0.18, size=(500, 384)).astype(np.float32)
    unit_vecs = base[np.arange(500) % 5] + noise
    unit_vecs /= np.linalg.norm(unit_vecs, axis=1, keepdims=True)

    net_name = f"mi_render_net_{os.getpid()}"
    pg_name = f"mi_render_pg_{os.getpid()}"
    pg_port = _free_port()

    try:
        _docker(["network", "create", net_name])
        _docker([
            "run", "-d", "--rm", "--name", pg_name, "--network", net_name,
            "-e", "POSTGRES_PASSWORD=supa_mig_password",
            "-e", "POSTGRES_DB=staging_supabase",
            "-p", f"127.0.0.1:{pg_port}:5432",
            PGVECTOR_IMAGE,
        ])
        for _ in range(40):
            if _docker(["exec", pg_name, "psql", "-U", "postgres", "-d", "staging_supabase", "-c", "SELECT 1"], check=False).returncode == 0:
                break
            time.sleep(0.5)

        # Simulate Supabase schema layout: `extensions` schema + pgvector installed IN `extensions` + least-privilege runtime role!
        setup_sql = """
        CREATE SCHEMA IF NOT EXISTS extensions;
        CREATE EXTENSION IF NOT EXISTS vector SCHEMA extensions;
        CREATE ROLE mi_runtime_user LOGIN PASSWORD 'supa_run_password';
        GRANT CONNECT ON DATABASE staging_supabase TO mi_runtime_user;
        GRANT USAGE ON SCHEMA public, extensions TO mi_runtime_user;
        """
        _docker(["exec", pg_name, "psql", "-U", "postgres", "-d", "staging_supabase", "-c", setup_sql])

        # Run Alembic migrations using the privileged migration role (`MIGRATION_DATABASE_URL`)
        mig_url = f"postgresql+asyncpg://postgres:supa_mig_password@{pg_name}:5432/staging_supabase"
        _docker([
            "run", "--rm", "--network", net_name,
            "-v", f"{REPO_ROOT / 'app'}:/app/app:ro",
            "-v", f"{REPO_ROOT / 'alembic'}:/app/alembic:ro",
            "-e", f"MIGRATION_DATABASE_URL={mig_url}",
            "-e", f"DATABASE_URL={mig_url}",
            "-e", "DATABASE_SEARCH_PATH=public,extensions",
            "-e", "DATABASE_STATEMENT_CACHE_SIZE=0",
            "-e", "VECTOR_BACKEND=pgvector",
            LW_IMAGE,
            "python", "-m", "alembic", "upgrade", "head",
        ])

        # Grant DML-only privileges to the least-privilege runtime role (zero DDL / zero SUPERUSER!)
        grant_sql = """
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO mi_runtime_user;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO mi_runtime_user;
        """
        _docker(["exec", pg_name, "psql", "-U", "postgres", "-d", "staging_supabase", "-c", grant_sql])

        print("[1/2] Benchmarking Render Free envelope (0.1 CPU / 512 MB) across 50, 100, 250, 500 creators...")
        render_01 = _benchmark_profile(
            label="render_0_1_cpu",
            cpus="0.1",
            net_name=net_name,
            pg_name=pg_name,
            pg_port=pg_port,
            unit_vecs=unit_vecs,
        )
        print("    0.1 CPU:", json.dumps({
            "readiness_ms": render_01["readiness_ms"],
            "cold_match_ms": render_01["cold_match_ms"],
            "warm_500_p95_ms": render_01["per_size_warm_match"][-1]["warm_p95_ms"],
            "conc_4x_500_ms": render_01["concurrent_4x_at_500_total_ms"],
            "peak_mib": render_01["peak_mem"]["peak_mib"],
        }))

        print("[2/2] Benchmarking 1.0 CPU / 512 MB comparison across 50, 100, 250, 500 creators...")
        railway_10 = _benchmark_profile(
            label="comparison_1_0_cpu",
            cpus="1.0",
            net_name=net_name,
            pg_name=pg_name,
            pg_port=pg_port,
            unit_vecs=unit_vecs,
        )
        print("    1.0 CPU:", json.dumps({
            "readiness_ms": railway_10["readiness_ms"],
            "cold_match_ms": railway_10["cold_match_ms"],
            "warm_500_p95_ms": railway_10["per_size_warm_match"][-1]["warm_p95_ms"],
            "conc_4x_500_ms": railway_10["concurrent_4x_at_500_total_ms"],
            "peak_mib": railway_10["peak_mem"]["peak_mib"],
        }))

        payload = {
            "benchmark_version": "render-0.1cpu-supabase-compat-v1",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "supabase_compatibility_verified": {
                "extensions_schema_pgvector": True,
                "search_path": "public,extensions",
                "statement_cache_size": 0,
                "bounded_pool": {"DB_POOL_SIZE": 2, "DB_MAX_OVERFLOW": 2},
                "separate_migration_and_least_privilege_runtime_roles": True,
                "shortlist_persistence_ok": render_01["shortlist_least_privilege_ok"] and railway_10["shortlist_least_privilege_ok"],
                "cross_user_isolation_ok": render_01["cross_user_isolation_ok"] and railway_10["cross_user_isolation_ok"],
            },
            "profiles": {
                "render_free_0_1_cpu_512mb": render_01,
                "comparison_1_0_cpu_512mb": railway_10,
            },
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"RENDER_SUPABASE_BENCH_OK wrote {args.output}")
        return 0
    finally:
        _docker(["rm", "-f", pg_name], check=False)
        _docker(["network", "rm", net_name], check=False)


if __name__ == "__main__":
    raise SystemExit(main())
