#!/usr/bin/env python3
"""
Render Free (0.1 CPU / 512 MiB) Full-Application Benchmark
with Supabase-Style `extensions` Schema, Least-Privilege Runtime Role, and
`statement_cache_size=0` (Supavisor/PgBouncer compatibility).

Measures across 50 and 500 clearly labeled synthetic creators:
  - Cold container startup readiness (`GET /health/ready`)
  - Cold `/match` latency (ONNX FP32 model load + first match)
  - Warm and repeated `/match` latency and SQL counts at N = 50 and 500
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
import math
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

import psycopg2
from psycopg2.extras import execute_values

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from engineering.validation.synthetic_catalogue import generate_synthetic_catalogue

DEFAULT_OUTPUT = REPO_ROOT / "docs" / "evidence" / "v2" / "render_cpu_benchmark.json"
DOCKER_CONTEXT = "desktop-linux"
PGVECTOR_IMAGE = "pgvector/pgvector:0.8.1-pg16"
LW_IMAGE = "matchinfluence-lightweight:cp14c"
BENCH_SIZES = (50, 500)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _docker(args: list[str], check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "--context", DOCKER_CONTEXT, *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", input=input_text)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Docker failed: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return proc


def _container_stats(container: str) -> dict[str, Any]:
    paths = ("memory.current", "memory.peak", "memory.max", "memory.stat", "memory.events", "cpu.stat", "cpu.max")
    output = _docker([
        "exec", container, "sh", "-c",
        "for f do printf '\\n%s\\n' \"$f\"; cat \"/sys/fs/cgroup/$f\"; done; "
        "printf '\\nprocess\\n'; cat /proc/1/status", "sh", *paths,
    ]).stdout.strip().split("\n\n")
    fields = dict(section.split("\n", 1) for section in output)
    memory = dict(line.split() for line in fields["memory.stat"].splitlines())
    process = dict(line.split(":", 1) for line in fields["process"].splitlines())
    result = {
        "current_mib": round(int(fields["memory.current"]) / 2**20, 2),
        "peak_mib": round(int(fields["memory.peak"]) / 2**20, 2),
        "limit_mib": round(int(fields["memory.max"]) / 2**20, 2),
        "cpu_max": fields["cpu.max"].strip(),
        "process_threads": int(process["Threads"]),
        "process_rss_mib": round(int(process["VmRSS"].split()[0]) / 1024, 2),
        "process_high_water_mib": round(int(process["VmHWM"].split()[0]) / 1024, 2),
        "process_anonymous_rss_mib": round(int(process["RssAnon"].split()[0]) / 1024, 2),
        "memory_events": {key: int(value) for key, value in map(str.split, fields["memory.events"].splitlines())},
        "cpu_stats": {key: int(value) for key, value in map(str.split, fields["cpu.stat"].splitlines())},
    }
    for field in ("anon", "file", "inactive_file", "kernel"):
        result[f"{field}_mib"] = round(int(memory[field]) / 2**20, 2)
    return result


def _runtime_sql(pg_name: str) -> dict[str, int]:
    output = _docker([
        "exec", pg_name, "psql", "-U", "postgres", "-d", "staging_supabase", "-At", "-c",
        "SELECT json_object_agg(query, calls) FROM pg_stat_statements "
        "WHERE userid = 'mi_runtime_user'::regrole::oid",
    ]).stdout.strip()
    return json.loads(output) if output else {}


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


def _precompute_creators(image: str) -> dict[str, tuple[str, list[float]]]:
    creators = {
        c.id: {"platform": c.platform, "bio": c.bio, "niche_tags": c.niche_tags}
        for size in BENCH_SIZES for c in generate_synthetic_catalogue(size)
    }
    script = """
import json
import os
import sys
from pathlib import Path

from app.config import settings
from app.models.influencer import Influencer
from app.services.ai import AIEngine
from app.services.vector_sync import build_semantic_document

embeddings = {}
for creator_id, profile in json.load(sys.stdin).items():
    document = build_semantic_document(Influencer(**profile))
    if document not in embeddings:
        embeddings[document] = AIEngine._get_embedding_sync(document)
    print(json.dumps((creator_id, document, embeddings[document])))

# This batch has already read the artifact. Advise Linux to drop only those
# clean pages so the first application load can charge them to its own cgroup.
with (Path(settings.ONNX_MODEL_DIR) / settings.ONNX_MODEL_FILENAME).open('rb') as model:
    os.posix_fadvise(model.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
"""
    output = _docker(["run", "--rm", "-i", "--network", "none", image, "python", "-c", script],
                     input_text=json.dumps(creators)).stdout
    return {creator_id: (document, vector) for creator_id, document, vector in map(json.loads, output.splitlines())}


def _seed_synthetic_tier(pg_port: int, size: int, embeddings: dict[str, tuple[str, list[float]]]) -> set[str]:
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
                json.dumps(embeddings[c.id][1]),
                384, "all-MiniLM-L6-v2", "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
                c.source, embeddings[c.id][0], embeddings[c.id][0],
            )
            for c in creators
        ],
        template="(%s,%s,%s::extensions.vector,%s,%s,%s,%s,%s,to_tsvector('simple', %s),NOW())",
        page_size=250,
    )
    cur.execute("ANALYZE influencer_vectors;")
    cur.close()
    conn.close()
    return {c.id for c in creators if c.domain == "technology_gadgets" and not c.is_hard_negative and c.platform == "youtube"}


def _benchmark_profile(
    *,
    label: str,
    cpus: str,
    net_name: str,
    pg_name: str,
    pg_port: int,
    embeddings: dict[str, tuple[str, list[float]]],
    image: str,
) -> dict[str, Any]:
    app_name = f"mi_render_bench_{label}_{os.getpid()}"
    app_port = _free_port()
    runtime_url = f"postgresql+asyncpg://mi_runtime_user:supa_run_password@{pg_name}:5432/staging_supabase"

    try:
        # Seed 50 creators before starting app so cold /match hits real rows
        relevant_ids = _seed_synthetic_tier(pg_port, 50, embeddings)

        _docker([
            "run", "-d", "--name", app_name, "--network", net_name,
            f"--cpus={cpus}", "--memory=512m", "--memory-swap=512m",
            "-p", f"127.0.0.1:{app_port}:8000",
            "-e", "ENVIRONMENT=test",
            "-e", "RUN_MIGRATIONS_ON_START=false",
            "-e", f"DATABASE_URL={runtime_url}",
            "-e", "DATABASE_SEARCH_PATH=public,extensions",
            "-e", "DATABASE_STATEMENT_CACHE_SIZE=0",
            "-e", "DB_POOL_SIZE=2",
            "-e", "DB_MAX_OVERFLOW=0",
            "-e", "DB_COMMAND_TIMEOUT_SECONDS=10",
            "-e", "DB_POOL_TIMEOUT_SECONDS=5",
            "-e", "DB_CONNECT_TIMEOUT_SECONDS=5",
            "-e", "JWT_SECRET_KEY=render-supabase-bench-jwt-secret-key-32-chars",
            "-e", "INTERNAL_INGEST_API_KEY=render-supabase-bench-ingest-key-32-chars",
            "-e", "EMBEDDING_BACKEND=onnx",
            "-e", "VECTOR_BACKEND=pgvector",
            "-e", "ONNX_VERIFY_CHECKSUM=true",
            "-e", "RECAPTCHA_ENABLED=false",
            "-e", "ENABLE_BACKGROUND_INGESTION=false",
            "-e", "COOKIE_SECURE=false",
            "-e", "LLM_PROVIDER=disabled",
            image,
        ])

        base_url = f"http://127.0.0.1:{app_port}"
        readiness_ms, ready_body = _wait_ready(base_url, timeout_s=90.0)
        startup_mem = _container_stats(app_name)
        time.sleep(1.5)
        idle_mem = _container_stats(app_name)

        sess = _HttpSession(base_url)
        email = f"bench_{label}@example.com"
        st, _ = sess.request("POST", "/auth/register", {"email": email, "password": "StrongPassword!2026", "full_name": "Bench"})
        assert st in (200, 201), f"register failed: {st}"
        st, _ = sess.request("POST", "/auth/login", {"email": email, "password": "StrongPassword!2026"})
        assert st == 200
        campaign_payload = {
            "niche": "Wireless headphones and ergonomic remote-work desk setups",
            "audience": "Software engineers and tech reviewers",
            "budget": 100000,
            "currency": "INR",
            "target_reach": 25000,
            "platforms": ["youtube"],
            "platform_mode": "required",
        }
        st, camp = sess.request("POST", "/campaigns", campaign_payload)
        assert st == 201, f"campaign failed: {st} {camp}"
        camp_id = camp["id"]

        # Cold /match (includes ONNX FP32 model load!)
        t_cold = time.perf_counter()
        st, cold_res = sess.request("POST", "/match", {
            "campaign_id": camp_id, "num_results": 10, "include_explanations": False,
        })
        cold_match_ms = round((time.perf_counter() - t_cold) * 1000.0, 2)
        assert st == 200, f"cold match failed: {st} {cold_res}"
        assert ready_body["embedding_runtime"]["loaded"] is False
        after_cold_mem = _container_stats(app_name)

        # Verify shortlist persistence + cross-user 404 isolation under least-privilege Supabase role
        assert cold_res["results"] and cold_res["results"][0]["influencer_id"] in relevant_ids
        sample_inf_id = cold_res["results"][0]["influencer_id"]
        st_sl, _ = sess.request("POST", f"/campaigns/{camp_id}/shortlist", {
            "influencer_id": sample_inf_id, "status": "approved", "notes": "Supabase least-privilege check",
        })
        shortlist_ok = (st_sl == 201)
        other = _HttpSession(base_url)
        other_login = {"email": f"other_{label}@example.com", "password": "StrongPassword!2026"}
        assert other.request("POST", "/auth/register", {**other_login, "full_name": "Other"})[0] == 201
        assert other.request("POST", "/auth/login", other_login)[0] == 200
        after_warm_auth = _container_stats(app_name)
        st_iso, _ = other.request("GET", f"/campaigns/{camp_id}/shortlist")
        isolation_ok = (st_iso == 404)

        def match(session: _HttpSession, campaign_id: str) -> tuple[float, list[dict[str, Any]]]:
            started = time.perf_counter()
            code, body = session.request("POST", "/match", {
                "campaign_id": campaign_id, "num_results": 10, "include_explanations": False,
            })
            elapsed = (time.perf_counter() - started) * 1000
            assert code == 200, f"match failed: {code} {body}"
            assert body["results"] and body["results"][0]["influencer_id"] in relevant_ids, body
            assert all(row["platform"] == "youtube" for row in body["results"])
            return elapsed, body["results"]

        # Compare unchanged briefs and newly confirmed briefs with ONNX already loaded.
        per_size: list[dict[str, Any]] = []
        current_campaign = camp_id
        for size in BENCH_SIZES:
            if size != 50:
                relevant_ids = _seed_synthetic_tier(pg_port, size, embeddings)
                # The original campaign's cached vectors must retrieve the replacement catalogue.
                _, refreshed = match(sess, camp_id)
                assert {row["influencer_id"] for row in refreshed}.isdisjoint(
                    row["influencer_id"] for row in cold_res["results"]
                )
            warm_lats = []
            for i in range(4):
                st, new_campaign = sess.request("POST", "/campaigns", {
                    **campaign_payload, "audience": f"{campaign_payload['audience']} cohort {i}",
                })
                assert st == 201, f"campaign creation failed: {st}"
                current_campaign = new_campaign["id"]
                elapsed, expected_results = match(sess, current_campaign)
                warm_lats.append(elapsed)

            before = _runtime_sql(pg_name)
            repeat_lats = []
            for _ in range(3):
                elapsed, results = match(sess, current_campaign)
                assert results == expected_results, "Unchanged brief returned different results"
                repeat_lats.append(elapsed)
            after = _runtime_sql(pg_name)
            statement_counts = {
                query: calls - before.get(query, 0)
                for query, calls in after.items() if calls > before.get(query, 0)
            }
            per_size.append({
                "size": size,
                "result_count": len(expected_results),
                "relevant_technology_creators": sum(row["influencer_id"] in relevant_ids for row in expected_results),
                "warm_samples_ms": [round(elapsed, 2) for elapsed in warm_lats],
                "warm_p50_ms": round(statistics.median(warm_lats), 2),
                "warm_p95_ms": round(sorted(warm_lats)[math.ceil(len(warm_lats) * 0.95) - 1], 2),
                "repeated_samples_ms": [round(elapsed, 2) for elapsed in repeat_lats],
                "repeated_p95_ms": round(max(repeat_lats), 2),
                "sql_calls_per_repeat": sum(statement_counts.values()) / len(repeat_lats),
                "sql_statement_counts_for_three_repeats": statement_counts,
            })

        # Edit the campaign to force real ONNX work in the four-way burst alongside login.
        code, edited = sess.request("PUT", f"/campaigns/{current_campaign}", {
            **campaign_payload,
            "confirmed": True,
            "audience": "Acoustics engineers, home office reviewers, and audio enthusiasts",
        })
        assert code == 200 and edited["revision"] == 2, f"edit failed: {code} {edited}"

        burst_campaigns = [current_campaign]
        for i in range(3):
            code, campaign = sess.request("POST", "/campaigns", {
                **campaign_payload, "audience": f"Headphone reviewers and workspace ergonomics testers {i}",
            })
            assert code == 201, f"burst campaign failed: {code}"
            burst_campaigns.append(campaign["id"])

        tc0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            matches = [pool.submit(match, sess, campaign_id) for campaign_id in burst_campaigns]
            login = pool.submit(other.request, "POST", "/auth/login", other_login)
            conc_lats = [pending.result()[0] for pending in matches]
            assert login.result()[0] == 200
        conc_total_ms = round((time.perf_counter() - tc0) * 1000.0, 2)
        peak_mem = _container_stats(app_name)

        # Tier changes replace rows in this disposable database. Create a shortlist at the final tier.
        shortlist_id = matches[0].result()[1][0]["influencer_id"]
        assert sess.request("POST", f"/campaigns/{current_campaign}/shortlist", {
            "influencer_id": shortlist_id, "status": "approved",
        })[0] == 201
        _docker(["restart", app_name])
        restart_ms, _ = _wait_ready(base_url)
        code, shortlist = sess.request("GET", f"/campaigns/{current_campaign}/shortlist")
        persisted = code == 200 and any(row["influencer_id"] == shortlist_id for row in shortlist["items"])
        match(sess, current_campaign)
        after_restart = _container_stats(app_name)
        assert shortlist_ok and isolation_ok and persisted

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
            "after_auth_with_loaded_onnx": after_warm_auth,
            "peak_mem": peak_mem,
            "per_size_warm_match": per_size,
            "concurrent_4x_at_500_total_ms": conc_total_ms,
            "concurrent_4x_at_500_max_ms": round(max(conc_lats), 2),
            "shortlist_least_privilege_ok": shortlist_ok,
            "cross_user_isolation_ok": isolation_ok,
            "restart_readiness_ms_after_docker_restart": restart_ms,
            "shortlist_persisted_across_restart": persisted,
            "post_restart_mem": after_restart,
        }
    except Exception:
        logs = _docker(["logs", "--tail", "35", app_name], check=False)
        print(logs.stderr or logs.stdout, file=sys.stderr)
        raise
    finally:
        _docker(["rm", "-f", app_name], check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Free 0.1 CPU / 512 MiB application benchmark")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--image", default=LW_IMAGE)
    args = parser.parse_args()

    # Check cached lightweight image exists
    image = _docker(["image", "inspect", "--format", "{{.Id}}", args.image], check=False)
    if image.returncode != 0:
        print(f"ERROR: {args.image} not cached locally.", file=sys.stderr)
        return 1

    print("Precomputing fixture creator vectors in an offline ONNX container...", flush=True)
    embeddings = _precompute_creators(args.image)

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
            "-c", "shared_preload_libraries=pg_stat_statements",
        ])
        for _ in range(40):
            if _docker(["exec", pg_name, "psql", "-U", "postgres", "-d", "staging_supabase", "-c", "SELECT 1"], check=False).returncode == 0:
                break
            time.sleep(0.5)

        # Simulate Supabase schema layout: `extensions` schema + pgvector installed IN `extensions` + least-privilege runtime role!
        setup_sql = """
        CREATE SCHEMA IF NOT EXISTS extensions;
        CREATE EXTENSION IF NOT EXISTS vector SCHEMA extensions;
        CREATE EXTENSION pg_stat_statements;
        CREATE ROLE mi_runtime_user LOGIN PASSWORD 'supa_run_password';
        GRANT CONNECT ON DATABASE staging_supabase TO mi_runtime_user;
        GRANT USAGE ON SCHEMA public, extensions TO mi_runtime_user;
        """
        _docker(["exec", pg_name, "psql", "-U", "postgres", "-d", "staging_supabase", "-c", setup_sql])

        # Run Alembic migrations using the privileged migration role (`MIGRATION_DATABASE_URL`)
        mig_url = f"postgresql+asyncpg://postgres:supa_mig_password@{pg_name}:5432/staging_supabase"
        _docker([
            "run", "--rm", "--network", net_name,
            "-e", f"MIGRATION_DATABASE_URL={mig_url}",
            "-e", f"DATABASE_URL={mig_url}",
            "-e", "DATABASE_SEARCH_PATH=public,extensions",
            "-e", "DATABASE_STATEMENT_CACHE_SIZE=0",
            "-e", "VECTOR_BACKEND=pgvector",
            args.image,
            "python", "-m", "alembic", "upgrade", "head",
        ])

        # Grant DML-only privileges to the least-privilege runtime role (zero DDL / zero SUPERUSER!)
        grant_sql = """
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO mi_runtime_user;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO mi_runtime_user;
        REVOKE ALL ON TABLE alembic_version FROM mi_runtime_user;
        """
        _docker(["exec", pg_name, "psql", "-U", "postgres", "-d", "staging_supabase", "-c", grant_sql])
        role_check = _docker([
            "exec", pg_name, "psql", "-U", "postgres", "-d", "staging_supabase", "-At", "-c",
            "SELECT NOT has_schema_privilege('mi_runtime_user', 'public', 'CREATE') AND "
            "NOT has_table_privilege('mi_runtime_user', 'alembic_version', 'INSERT, UPDATE, DELETE')",
        ]).stdout.strip()
        assert role_check == "t", "Runtime role can modify schema or migration metadata"

        print("Benchmarking the baked image at 0.1 CPU / 512 MiB with 50 and 500 synthetic creators...", flush=True)
        render_01 = _benchmark_profile(
            label="render_0_1_cpu",
            cpus="0.1",
            net_name=net_name,
            pg_name=pg_name,
            pg_port=pg_port,
            embeddings=embeddings,
            image=args.image,
        )
        baseline = json.loads(DEFAULT_OUTPUT.read_text(encoding="utf-8"))
        measured_peak = max(render_01["peak_mem"]["peak_mib"], render_01["post_restart_mem"]["peak_mib"])
        events = render_01["peak_mem"]["memory_events"], render_01["post_restart_mem"]["memory_events"]
        payload = {
            "benchmark_version": "render-0.1cpu-supabase-compat-v3",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "local_image_id": image.stdout.strip(),
            "workload": "Baked image; precomputed ONNX creator vectors. Advised Linux to drop model file pages after offline precompute.",
            "baseline_0d40d37": baseline.get("baseline_0d40d37", baseline["profiles"]),
            "local_supabase_compatibility": {
                "extensions_schema_pgvector": True,
                "search_path": "public,extensions",
                "statement_cache_size": 0,
                "bounded_pool": {"DB_POOL_SIZE": 2, "DB_MAX_OVERFLOW": 0},
                "separate_migration_and_least_privilege_runtime_roles": True,
                "shortlist_persistence_ok": render_01["shortlist_persisted_across_restart"],
                "cross_user_isolation_ok": render_01["cross_user_isolation_ok"],
            },
            "profiles": {
                "render_free_0_1_cpu_512mb": render_01,
            },
            "gate": {
                "peak_mib": measured_peak,
                "peak_at_most_350_mib": measured_peak <= 350,
                "no_oom_events": all(e["oom"] == e["oom_kill"] == 0 for e in events),
            },
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload["gate"]), f"wrote {args.output}")
        return 0 if payload["gate"]["peak_at_most_350_mib"] and payload["gate"]["no_oom_events"] else 1
    finally:
        _docker(["rm", "-f", pg_name], check=False)
        _docker(["network", "rm", net_name], check=False)


if __name__ == "__main__":
    raise SystemExit(main())
