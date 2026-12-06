#!/usr/bin/env python3
"""
CP-15R — Hosted Supabase Staging Initializer, RLS Hardening & Read-Back Auditor.

Safely initializes a hosted Supabase PostgreSQL 17 + pgvector 0.8.x database using a
privileged migration connection (never embedded in runtime config) and verifies:
  - R1: Supavisor IPv4 session pooler (:5432), verify-full TLS, statement_cache_size=0, search_path=public,extensions
  - R3: extensions.vector extension, Alembic head (f6a7b8c9d0e1), 18 public tables, vector(384), indexes, constraints
  - R4: Revoked PUBLIC/anon/authenticated table grants, RLS enabled on all 18 tables, least-privilege runtime role

Environment Variables (secrets NEVER passed via CLI flags):
  MIGRATION_DATABASE_URL        Required privileged PostgreSQL URL (session pooler :5432)
  RUNTIME_DATABASE_URL          Optional runtime DML-only PostgreSQL URL for privilege verification
  RUNTIME_DB_ROLE               Optional runtime role name (auto-inferred from RUNTIME_DATABASE_URL if unset)
  DATABASE_SSL_MODE             Default: verify-full
  DATABASE_SSL_ROOT_CERT        Optional path to Supabase Root CA certificate PEM
  DATABASE_SEARCH_PATH          Default: public,extensions
  DATABASE_STATEMENT_CACHE_SIZE Default: 0
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import ssl as ssl_lib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import asyncpg

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

EXPECTED_ALEMBIC_HEAD = "f6a7b8c9d0e1"
DML_TABLES = (
    "users",
    "oauth_identities",
    "user_sessions",
    "auth_tokens",
    "email_outbox",
    "influencers",
    "influencer_metric_logs",
    "influencer_vectors",
    "vector_sync_outbox",
    "ingestion_jobs",
    "ingestion_provider_quotas",
    "creator_provenance_records",
    "campaigns",
    "match_runs",
    "match_results",
    "campaign_shortlist_items",
    "recommendation_feedback",
)
EXPECTED_TABLES = ("alembic_version", *DML_TABLES)
_ROLE_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _normalize_asyncpg_dsn(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgresql+asyncpg://"):
        return "postgresql://" + url[len("postgresql+asyncpg://"):]
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def _sanitize_dsn(raw_url: str) -> dict[str, Any]:
    parsed = urlparse(_normalize_asyncpg_dsn(raw_url))
    return {
        "scheme": parsed.scheme,
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "database": parsed.path.lstrip("/") or "postgres",
        "username": parsed.username,
    }


def _build_ssl_context(ssl_mode: str, root_cert: str | None) -> Any:
    mode = (ssl_mode or "verify-full").strip().lower()
    if mode == "disable":
        return False
    if mode not in {"require", "verify-ca", "verify-full"}:
        raise ValueError(f"Unsupported DATABASE_SSL_MODE: {ssl_mode}")
    if root_cert:
        cert_path = Path(root_cert)
        if not cert_path.is_file():
            raise FileNotFoundError(f"DATABASE_SSL_ROOT_CERT file does not exist: {root_cert}")
        ctx = ssl_lib.create_default_context(cafile=str(cert_path))
    else:
        ctx = ssl_lib.create_default_context()
    ctx.check_hostname = mode != "verify-ca"
    return ctx


async def _connect(raw_url: str, *, ssl_mode: str, root_cert: str | None, search_path: str, cache_size: int) -> asyncpg.Connection:
    dsn = _normalize_asyncpg_dsn(raw_url)
    ssl_arg = _build_ssl_context(ssl_mode, root_cert)
    return await asyncpg.connect(
        dsn=dsn,
        ssl=ssl_arg,
        statement_cache_size=max(0, int(cache_size)),
        server_settings={"search_path": search_path},
        timeout=15.0,
    )


def _extract_tls_info(conn: asyncpg.Connection) -> dict[str, Any]:
    proto = getattr(conn, "_protocol", None)
    transport = getattr(proto, "_transport", None) if proto else None
    ssl_obj = transport.get_extra_info("ssl_object") if transport else None
    if ssl_obj is None:
        return {"tls_active": False}
    cipher = ssl_obj.cipher()
    return {
        "tls_active": True,
        "tls_version": ssl_obj.version(),
        "cipher_name": cipher[0] if cipher else None,
        "cipher_bits": cipher[2] if cipher and len(cipher) > 2 else None,
    }


def _validated_role(name: str | None) -> str | None:
    if not name or not name.strip():
        return None
    clean = name.strip()
    if not _ROLE_RE.match(clean):
        raise ValueError(f"Invalid SQL role identifier: {clean!r}")
    return clean


async def _inspect_state(
    conn: asyncpg.Connection,
    *,
    runtime_role: str | None,
) -> dict[str, Any]:
    server_version = await conn.fetchval("SHOW server_version")
    current_user = await conn.fetchval("SELECT current_user")
    search_path = await conn.fetchval("SHOW search_path")

    avail_vec = await conn.fetchrow(
        "SELECT name, default_version, installed_version FROM pg_available_extensions WHERE name = 'vector'"
    )
    inst_vec = await conn.fetchrow(
        """
        SELECT e.extname, e.extversion, n.nspname AS schema_name
        FROM pg_extension e
        JOIN pg_namespace n ON n.oid = e.extnamespace
        WHERE e.extname = 'vector'
        """
    )

    public_tables = [
        r["tablename"]
        for r in await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        )
    ]

    alembic_rev = None
    if "alembic_version" in public_tables:
        alembic_rev = await conn.fetchval("SELECT version_num FROM public.alembic_version LIMIT 1")

    non_synth_count = 0
    total_influencers = 0
    if "influencers" in public_tables:
        total_influencers = int(await conn.fetchval("SELECT count(*) FROM public.influencers") or 0)
        non_synth_count = int(
            await conn.fetchval(
                "SELECT count(*) FROM public.influencers "
                "WHERE platform_user_id IS NULL OR platform_user_id NOT LIKE 'SYNTH_%'"
            )
            or 0
        )

    vector_type = None
    vector_indexes: list[str] = []
    vector_constraints: list[str] = []
    if "influencer_vectors" in public_tables:
        vector_type = await conn.fetchval(
            """
            SELECT format_type(a.atttypid, a.atttypmod)
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname = 'influencer_vectors' AND a.attname = 'embedding'
            """
        )
        vector_indexes = [
            r["indexname"]
            for r in await conn.fetch(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'influencer_vectors' ORDER BY indexname"
            )
        ]
        vector_constraints = [
            r["conname"]
            for r in await conn.fetch(
                """
                SELECT con.conname
                FROM pg_constraint con
                JOIN pg_class c ON c.oid = con.conrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = 'influencer_vectors'
                ORDER BY con.conname
                """
            )
        ]

    rls_status = {
        r["relname"]: bool(r["relrowsecurity"])
        for r in await conn.fetch(
            """
            SELECT c.relname, c.relrowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r'
            ORDER BY c.relname
            """
        )
    }

    anon_grants: list[dict[str, str]] = []
    if public_tables:
        rows = await conn.fetch(
            """
            SELECT grantee, table_name, privilege_type
            FROM information_schema.table_privileges
            WHERE table_schema = 'public' AND grantee IN ('PUBLIC', 'anon', 'authenticated')
            ORDER BY grantee, table_name, privilege_type
            """
        )
        anon_grants = [dict(r) for r in rows]

    roles_present = [
        r["rolname"]
        for r in await conn.fetch(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY($1::text[]) ORDER BY rolname",
            ["anon", "authenticated", *( [runtime_role] if runtime_role else [] )],
        )
    ]

    anon_blocked = None
    if "anon" in roles_present and "users" in public_tables:
        tx = conn.transaction()
        await tx.start()
        try:
            await conn.execute("SET LOCAL ROLE anon")
            try:
                await conn.fetchval("SELECT count(*) FROM public.users")
                anon_blocked = False
            except asyncpg.InsufficientPrivilegeError:
                anon_blocked = True
        finally:
            await tx.rollback()

    return {
        "server_version": server_version,
        "current_user": current_user,
        "search_path": search_path,
        "tls": _extract_tls_info(conn),
        "pg_available_vector": dict(avail_vec) if avail_vec else None,
        "pg_installed_vector": dict(inst_vec) if inst_vec else None,
        "public_table_count": len(public_tables),
        "public_tables": public_tables,
        "missing_expected_tables": [t for t in EXPECTED_TABLES if t not in public_tables],
        "alembic_version": alembic_rev,
        "alembic_head_matches": alembic_rev == EXPECTED_ALEMBIC_HEAD,
        "influencers_total": total_influencers,
        "non_synthetic_influencers": non_synth_count,
        "influencer_vectors_embedding_type": vector_type,
        "influencer_vectors_indexes": vector_indexes,
        "influencer_vectors_constraints": vector_constraints,
        "rls_enabled_all_expected": all(rls_status.get(t, False) for t in EXPECTED_TABLES) if all(t in public_tables for t in EXPECTED_TABLES) else False,
        "rls_by_table": rls_status,
        "public_or_data_api_grants_count": len(anon_grants),
        "anon_role_read_blocked": anon_blocked,
        "roles_present": roles_present,
    }


async def _apply_hardening_and_grants(
    conn: asyncpg.Connection,
    *,
    runtime_role: str | None,
) -> dict[str, Any]:
    actions: list[str] = []
    roles = [
        r["rolname"]
        for r in await conn.fetch(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY($1::text[])",
            ["anon", "authenticated", *( [runtime_role] if runtime_role else [] )],
        )
    ]
    role_set = set(roles)

    await conn.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC")
    await conn.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC")
    await conn.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC")
    await conn.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC")
    actions.append("revoked_public_table_and_sequence_privileges")

    for api_role in ("anon", "authenticated"):
        if api_role in role_set:
            await conn.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM "{api_role}"')
            await conn.execute(f'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM "{api_role}"')
            await conn.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM "{api_role}"')
            await conn.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM "{api_role}"')
            actions.append(f"revoked_{api_role}_table_and_sequence_privileges")

    for tbl in EXPECTED_TABLES:
        await conn.execute(f'ALTER TABLE public."{tbl}" ENABLE ROW LEVEL SECURITY')
    actions.append(f"enabled_rls_on_{len(EXPECTED_TABLES)}_tables")

    if runtime_role and runtime_role in role_set:
        await conn.execute(f'REVOKE CREATE ON SCHEMA public FROM "{runtime_role}"')
        await conn.execute(f'GRANT USAGE ON SCHEMA public, extensions TO "{runtime_role}"')
        await conn.execute(f'GRANT SELECT ON TABLE public.alembic_version TO "{runtime_role}"')
        await conn.execute(f'REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.alembic_version FROM "{runtime_role}"')
        await conn.execute(f'DROP POLICY IF EXISTS mi_runtime_select ON public.alembic_version')
        await conn.execute(
            f'CREATE POLICY mi_runtime_select ON public.alembic_version '
            f'FOR SELECT TO "{runtime_role}" USING (true)'
        )
        for tbl in DML_TABLES:
            await conn.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public."{tbl}" TO "{runtime_role}"')
            await conn.execute(f'DROP POLICY IF EXISTS mi_runtime_dml ON public."{tbl}"')
            await conn.execute(
                f'CREATE POLICY mi_runtime_dml ON public."{tbl}" '
                f'FOR ALL TO "{runtime_role}" USING (true) WITH CHECK (true)'
            )
        await conn.execute(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{runtime_role}"')
        actions.append(f"configured_least_privilege_for_{runtime_role}")
    elif runtime_role:
        actions.append(f"runtime_role_not_found:{runtime_role}")

    return {"actions": actions}


async def _verify_runtime_connection(
    runtime_url: str,
    *,
    ssl_mode: str,
    root_cert: str | None,
    search_path: str,
    cache_size: int,
) -> dict[str, Any]:
    rconn = await _connect(
        runtime_url,
        ssl_mode=ssl_mode,
        root_cert=root_cert,
        search_path=search_path,
        cache_size=cache_size,
    )
    try:
        select_ok = await rconn.fetchval("SELECT 1") == 1
        vec_count = int(await rconn.fetchval("SELECT count(*) FROM public.influencer_vectors") or 0)
        ddl_blocked = False
        try:
            await rconn.execute("CREATE TABLE public._mi_ddl_probe (id integer)")
        except asyncpg.InsufficientPrivilegeError:
            ddl_blocked = True
        else:
            await rconn.execute("DROP TABLE IF EXISTS public._mi_ddl_probe")

        alembic_write_blocked = False
        try:
            await rconn.execute("DELETE FROM public.alembic_version")
        except asyncpg.InsufficientPrivilegeError:
            alembic_write_blocked = True

        return {
            "sanitized_target": _sanitize_dsn(runtime_url),
            "tls": _extract_tls_info(rconn),
            "select_1_ok": select_ok,
            "vector_table_readable": vec_count >= 0,
            "vector_count": vec_count,
            "ddl_blocked": ddl_blocked,
            "alembic_version_write_blocked": alembic_write_blocked,
        }
    finally:
        await rconn.close()


async def run_cli(args: argparse.Namespace) -> dict[str, Any]:
    migration_url = (os.getenv("MIGRATION_DATABASE_URL") or "").strip()
    if not migration_url:
        raise RuntimeError("MIGRATION_DATABASE_URL environment variable is required.")

    runtime_url = (os.getenv("RUNTIME_DATABASE_URL") or "").strip() or None
    runtime_role = _validated_role(os.getenv("RUNTIME_DB_ROLE"))
    if runtime_role is None and runtime_url:
        runtime_role = _validated_role(urlparse(_normalize_asyncpg_dsn(runtime_url)).username)

    ssl_mode = (os.getenv("DATABASE_SSL_MODE") or "verify-full").strip().lower()
    root_cert = (os.getenv("DATABASE_SSL_ROOT_CERT") or "").strip() or None
    search_path = (os.getenv("DATABASE_SEARCH_PATH") or "public,extensions").strip()
    cache_size = int(os.getenv("DATABASE_STATEMENT_CACHE_SIZE") or "0")

    target_info = _sanitize_dsn(migration_url)
    host = (target_info.get("host") or "").lower()
    session_pooler_port_ok = (not host.endswith(".pooler.supabase.com")) or target_info.get("port") == 5432
    if not session_pooler_port_ok:
        raise RuntimeError(
            f"Supabase Supavisor session pooler requires port 5432, got {target_info.get('port')}."
        )

    conn = await _connect(
        migration_url,
        ssl_mode=ssl_mode,
        root_cert=root_cert,
        search_path=search_path,
        cache_size=cache_size,
    )
    try:
        pre_state = await _inspect_state(conn, runtime_role=runtime_role)
        if pre_state["non_synthetic_influencers"] > 0 and not args.allow_existing_data:
            raise RuntimeError(
                f"Refusing to mutate database containing {pre_state['non_synthetic_influencers']} non-synthetic creators "
                "(pass --allow-existing-data only if explicitly intended)."
            )

        apply_report: dict[str, Any] = {"mode": "apply" if args.apply else "check_only"}
        if args.apply:
            await conn.execute("CREATE SCHEMA IF NOT EXISTS extensions")
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions")
            await conn.close()

            alembic_env = dict(os.environ)
            alembic_env["MIGRATION_DATABASE_URL"] = migration_url
            alembic_env["DATABASE_URL"] = migration_url
            alembic_env["DATABASE_SSL_MODE"] = ssl_mode
            alembic_env["DATABASE_SEARCH_PATH"] = search_path
            alembic_env["DATABASE_STATEMENT_CACHE_SIZE"] = str(cache_size)
            if root_cert:
                alembic_env["DATABASE_SSL_ROOT_CERT"] = root_cert
            proc = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=str(REPO_ROOT),
                env=alembic_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if proc.returncode != 0:
                raise RuntimeError(f"Alembic upgrade head failed (exit {proc.returncode}):\n{proc.stdout}\n{proc.stderr}")

            conn = await _connect(
                migration_url,
                ssl_mode=ssl_mode,
                root_cert=root_cert,
                search_path=search_path,
                cache_size=cache_size,
            )
            hardening = await _apply_hardening_and_grants(conn, runtime_role=runtime_role)
            apply_report["alembic_upgrade_exit_code"] = proc.returncode
            apply_report.update(hardening)

        post_state = await _inspect_state(conn, runtime_role=runtime_role)
    finally:
        await conn.close()

    runtime_check: dict[str, Any] | None = None
    if runtime_url:
        runtime_check = await _verify_runtime_connection(
            runtime_url,
            ssl_mode=ssl_mode,
            root_cert=root_cert,
            search_path=search_path,
            cache_size=cache_size,
        )

    return {
        "script": "init_supabase_staging.py",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "apply" if args.apply else "check_only",
        "migration_target": target_info,
        "ssl_mode": ssl_mode,
        "root_cert_configured": bool(root_cert),
        "session_pooler_port_ok": session_pooler_port_ok,
        "statement_cache_size": cache_size,
        "pre_state": pre_state,
        "apply_report": apply_report,
        "post_state": post_state,
        "runtime_role_verification": runtime_check,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CP-15R Supabase staging schema initializer and security auditor")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="Inspect connectivity, TLS, extensions, tables, and RLS without mutating")
    mode.add_argument("--apply", action="store_true", help="Enable pgvector, run alembic upgrade head, and apply least-privilege + RLS")
    parser.add_argument("--allow-existing-data", action="store_true", help="Allow running even if non-synthetic influencers exist")
    parser.add_argument("--out-json", type=Path, default=None, help="Write sanitized verification report JSON")
    args = parser.parse_args()

    report = asyncio.run(run_cli(args))
    payload = json.dumps(report, indent=2)
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
