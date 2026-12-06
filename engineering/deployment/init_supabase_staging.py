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
  RUNTIME_DB_ROLE               Optional runtime role name (auto-inferred from RUNTIME_DATABASE_URL if unset; supports role.project_ref)
  EXPECTED_SUPABASE_PROJECT_REF Required hosted Supabase project reference unless --expected-project-ref or --allow-local-host is set
  DATABASE_SSL_MODE             Default: verify-full
  DATABASE_SSL_ROOT_CERT        Optional path to Supabase Root CA certificate PEM
  DATABASE_SEARCH_PATH          Default: public,extensions
  DATABASE_STATEMENT_CACHE_SIZE Default: 0
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
from ctypes import wintypes
import ipaddress
import json
import os
import re
import ssl as ssl_lib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import asyncpg
from sqlalchemy import text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from app.database import _build_connect_args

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
_PROJECT_REF_RE = re.compile(r"^[a-z0-9]{10,32}$")
_DIRECT_HOST_RE = re.compile(r"^db\.([a-z0-9]{10,32})\.supabase\.co$")
DEFAULT_CA_PATH = REPO_ROOT / "tmp" / "supabase-ca.pem"
_APPROVED_CRED_TARGETS = (
    "MatchInfluence/MIGRATION_DATABASE_URL",
    "MatchInfluence/RUNTIME_DATABASE_URL",
    "MatchInfluence/DATABASE_URL",
)


def _read_explicit_win_generic_cred(target_name: str) -> str | None:
    """Read ONLY an explicitly named Windows Generic Credential without enumeration."""
    if sys.platform != "win32" or not target_name:
        return None

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", _FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    advapi32 = ctypes.windll.advapi32
    advapi32.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
    advapi32.CredReadW.restype = wintypes.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    advapi32.CredFree.restype = None

    cred_ptr = ctypes.POINTER(_CREDENTIALW)()
    ok = advapi32.CredReadW(target_name, 1, 0, ctypes.byref(cred_ptr))
    if not ok or not cred_ptr:
        return None
    try:
        size = int(cred_ptr.contents.CredentialBlobSize or 0)
        if size <= 0 or not cred_ptr.contents.CredentialBlob:
            return None
        raw = bytes(cred_ptr.contents.CredentialBlob[:size])
        try:
            text_val = raw.decode("utf-16-le").rstrip("\x00")
        except UnicodeDecodeError:
            text_val = raw.decode("utf-8", errors="ignore").rstrip("\x00")
        return text_val.strip() or None
    finally:
        advapi32.CredFree(cred_ptr)


def _normalize_asyncpg_dsn(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgresql+asyncpg://"):
        return "postgresql://" + url[len("postgresql+asyncpg://"):]
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def parse_role_spec(raw_role: str | None) -> tuple[str | None, str | None]:
    """Parse `(pg_role, project_ref)` from a bare PostgreSQL role or Supavisor `<role>.<project_ref>`."""
    if not raw_role or not raw_role.strip():
        return None, None
    clean = raw_role.strip()
    if "." in clean:
        pg_role, project_ref = clean.split(".", 1)
        clean_role = _validated_role(pg_role)
        clean_ref = project_ref.strip().lower()
        if not _PROJECT_REF_RE.match(clean_ref):
            raise ValueError(f"Invalid Supabase project ref in role specification: {clean_ref!r}")
        return clean_role, clean_ref
    return _validated_role(clean), None


def parse_db_identity(raw_url: str) -> tuple[str | None, str | None]:
    """Parse `(pg_role, project_ref)` from Supavisor `<role>.<project_ref>` usernames or `db.<ref>.supabase.co` hosts."""
    parsed = urlparse(_normalize_asyncpg_dsn(raw_url))
    username = unquote(parsed.username) if parsed.username else None
    pg_role, project_ref = parse_role_spec(username)
    if project_ref is None and parsed.hostname:
        m = _DIRECT_HOST_RE.match(parsed.hostname.strip().lower())
        if m:
            project_ref = m.group(1)
    return pg_role, project_ref


def _validate_target_url(raw_url: str, *, expected_ref: str, allow_local: bool) -> None:
    """Reject ambiguous or redirected connection targets before using credentials."""
    parsed = urlparse(_normalize_asyncpg_dsn(raw_url))
    if parsed.scheme != "postgresql" or not parsed.hostname or parsed.query or parsed.fragment:
        raise RuntimeError("Use a PostgreSQL URL with an explicit host and no query or fragment; configure TLS separately.")
    if allow_local:
        if not _is_loopback_host_url(raw_url):
            raise RuntimeError("Local rehearsal requires a loopback database URL.")
        return
    host = parsed.hostname.lower()
    role, username_ref = parse_role_spec(unquote(parsed.username) if parsed.username else None)
    if not role:
        raise RuntimeError("Hosted database URL must specify a PostgreSQL role.")
    if (parsed.port or 5432) != 5432:
        raise RuntimeError("Hosted Supabase connections require port 5432.")
    if parsed.path != "/postgres":
        raise RuntimeError("Hosted staging requires the explicitly selected postgres database.")
    if host.endswith(".pooler.supabase.com"):
        if username_ref != expected_ref:
            raise RuntimeError("Hosted pooler URL must contain the expected Supabase project ref in the username.")
    elif host == f"db.{expected_ref}.supabase.co":
        if username_ref is not None and username_ref != expected_ref:
            raise RuntimeError("Hosted direct database URL contains conflicting project references.")
    else:
        raise RuntimeError("Hosted database URL must use the verified Supabase pooler or direct project hostname.")


def _sanitize_dsn(raw_url: str) -> dict[str, Any]:
    parsed = urlparse(_normalize_asyncpg_dsn(raw_url))
    pg_role, project_ref = parse_db_identity(raw_url)
    return {
        "scheme": parsed.scheme,
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "database": parsed.path.lstrip("/") or "postgres",
        "role": pg_role,
        "project_ref": project_ref,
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
            WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname = ANY($1::text[])
            ORDER BY c.relname
            """,
            list(EXPECTED_TABLES),
        )
    }

    anon_grants: list[dict[str, str]] = []
    if public_tables:
        rows = await conn.fetch(
            """
            SELECT grantee, table_name, privilege_type
            FROM information_schema.table_privileges
            WHERE table_schema = 'public'
              AND table_name = ANY($1::text[])
              AND grantee IN ('PUBLIC', 'anon', 'authenticated')
            ORDER BY grantee, table_name, privilege_type
            """,
            list(EXPECTED_TABLES),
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
        "unrelated_public_tables": [t for t in public_tables if t not in EXPECTED_TABLES],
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


async def _ensure_runtime_role_exists(
    conn: asyncpg.Connection,
    *,
    runtime_role: str | None,
    runtime_password: str | None,
) -> list[str]:
    if not runtime_role:
        return []
    exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", runtime_role)
    if exists:
        return []
    if not runtime_password:
        raise RuntimeError(
            f"Runtime role '{runtime_role}' does not exist and no runtime password was provided "
            "(supply password inside RUNTIME_DATABASE_URL or RUNTIME_DB_PASSWORD)."
        )
    async with conn.transaction():
        await conn.fetchval("SELECT set_config('mi.runtime_role', $1, true)", runtime_role)
        await conn.fetchval("SELECT set_config('mi.runtime_pw', $1, true)", runtime_password)
        await conn.execute(
            """
            DO $$
            DECLARE
                r text := current_setting('mi.runtime_role');
                p text := current_setting('mi.runtime_pw');
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                    EXECUTE format(
                        'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD %L',
                        r, p
                    );
                END IF;
                EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), r);
            END
            $$;
            """
        )
    return [f"created_runtime_role:{runtime_role}"]


async def _get_app_owned_sequences(conn: asyncpg.Connection) -> list[str]:
    rows = await conn.fetch(
        """
        SELECT DISTINCT seq.relname AS sequence_name
        FROM pg_depend dep
        JOIN pg_class seq ON seq.oid = dep.objid
        JOIN pg_namespace seq_ns ON seq_ns.oid = seq.relnamespace
        JOIN pg_class tbl ON tbl.oid = dep.refobjid
        JOIN pg_namespace tbl_ns ON tbl_ns.oid = tbl.relnamespace
        WHERE seq.relkind = 'S'
          AND seq_ns.nspname = 'public'
          AND tbl_ns.nspname = 'public'
          AND tbl.relname = ANY($1::text[])
          AND dep.deptype IN ('a', 'i')
        ORDER BY seq.relname
        """,
        list(EXPECTED_TABLES),
    )
    return [r["sequence_name"] for r in rows]


async def _verify_migration_authority(
    conn: asyncpg.Connection,
    *,
    runtime_role: str | None,
) -> dict[str, Any]:
    row = await conn.fetchrow(
        """
        SELECT
            current_user AS role_name,
            has_database_privilege(current_user, current_database(), 'CREATE') AS db_create,
            has_schema_privilege(current_user, 'public', 'CREATE') AS public_create
        """
    )
    role_name = str(row["role_name"])
    db_create = bool(row["db_create"])
    public_create = bool(row["public_create"])
    if role_name in {"anon", "authenticated"} or (runtime_role and role_name == runtime_role):
        raise RuntimeError(
            f"Migration credential resolves to non-privileged role '{role_name}'; expected dedicated migration role."
        )
    if not db_create or not public_create:
        raise RuntimeError(
            f"Migration role '{role_name}' lacks required CREATE privileges "
            f"(db_create={db_create}, public_create={public_create})."
        )
    return {"role": role_name, "db_create": db_create, "public_create": public_create}


async def _apply_hardening_and_grants(
    conn: asyncpg.Connection,
    *,
    runtime_role: str | None,
    runtime_password: str | None = None,
) -> dict[str, Any]:
    actions: list[str] = []
    actions.extend(await _ensure_runtime_role_exists(conn, runtime_role=runtime_role, runtime_password=runtime_password))
    roles = [
        r["rolname"]
        for r in await conn.fetch(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY($1::text[])",
            ["anon", "authenticated", *( [runtime_role] if runtime_role else [] )],
        )
    ]
    role_set = set(roles)
    app_sequences = await _get_app_owned_sequences(conn)

    for tbl in EXPECTED_TABLES:
        await conn.execute(f'REVOKE ALL ON TABLE public."{tbl}" FROM PUBLIC')
    for seq in app_sequences:
        await conn.execute(f'REVOKE ALL ON SEQUENCE public."{seq}" FROM PUBLIC')
    actions.append(f"revoked_public_privileges_on_{len(EXPECTED_TABLES)}_tables_{len(app_sequences)}_sequences")

    for api_role in ("anon", "authenticated"):
        if api_role in role_set:
            for tbl in EXPECTED_TABLES:
                await conn.execute(f'REVOKE ALL ON TABLE public."{tbl}" FROM "{api_role}"')
            for seq in app_sequences:
                await conn.execute(f'REVOKE ALL ON SEQUENCE public."{seq}" FROM "{api_role}"')
            actions.append(f"revoked_{api_role}_privileges_on_{len(EXPECTED_TABLES)}_tables_{len(app_sequences)}_sequences")

    for tbl in EXPECTED_TABLES:
        await conn.execute(f'ALTER TABLE public."{tbl}" ENABLE ROW LEVEL SECURITY')
    actions.append(f"enabled_rls_on_{len(EXPECTED_TABLES)}_tables")

    if runtime_role and runtime_role in role_set:
        await conn.execute(f'REVOKE CREATE ON SCHEMA public FROM "{runtime_role}"')
        await conn.execute(f'GRANT USAGE ON SCHEMA public, extensions TO "{runtime_role}"')
        await conn.execute(f'GRANT SELECT ON TABLE public.alembic_version TO "{runtime_role}"')
        await conn.execute(f'REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.alembic_version FROM "{runtime_role}"')
        await conn.execute("DROP POLICY IF EXISTS mi_runtime_select ON public.alembic_version")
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
        for seq in app_sequences:
            await conn.execute(f'GRANT USAGE, SELECT ON SEQUENCE public."{seq}" TO "{runtime_role}"')
        actions.append(f"configured_least_privilege_for_{runtime_role}")
    elif runtime_role:
        actions.append(f"runtime_role_not_found:{runtime_role}")

    return {
        "actions": actions,
        "scoped_tables": list(EXPECTED_TABLES),
        "scoped_sequences": app_sequences,
    }


async def _verify_runtime_connection(
    runtime_url: str,
    *,
    ssl_mode: str,
    root_cert: str | None,
    search_path: str,
    cache_size: int,
    expected_runtime_role: str | None = None,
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
        runtime_current_user = str(await rconn.fetchval("SELECT current_user"))
        runtime_identity_matches = (
            runtime_current_user == expected_runtime_role if expected_runtime_role else None
        )

        has_vec_table = await rconn.fetchval("SELECT to_regclass('public.influencer_vectors') IS NOT NULL")
        vec_count = int(await rconn.fetchval("SELECT count(*) FROM public.influencer_vectors") or 0) if has_vec_table else -1

        schema_create_priv = bool(
            await rconn.fetchval("SELECT has_schema_privilege(current_user, 'public', 'CREATE')")
        )
        has_alembic_table = bool(
            await rconn.fetchval("SELECT to_regclass('public.alembic_version') IS NOT NULL")
        )
        alembic_privs: dict[str, bool] = {}
        if has_alembic_table:
            priv_row = await rconn.fetchrow(
                """
                SELECT
                    has_table_privilege(current_user, 'public.alembic_version', 'INSERT') AS can_insert,
                    has_table_privilege(current_user, 'public.alembic_version', 'UPDATE') AS can_update,
                    has_table_privilege(current_user, 'public.alembic_version', 'DELETE') AS can_delete,
                    has_table_privilege(current_user, 'public.alembic_version', 'TRUNCATE') AS can_truncate
                """
            )
            alembic_privs = {
                "alembic_version_insert": bool(priv_row["can_insert"]),
                "alembic_version_update": bool(priv_row["can_update"]),
                "alembic_version_delete": bool(priv_row["can_delete"]),
                "alembic_version_truncate": bool(priv_row["can_truncate"]),
            }

        ddl_probe_blocked = False
        alembic_insert_probe_blocked: bool | None = False if has_alembic_table else None
        outer_tx = rconn.transaction()
        await outer_tx.start()
        try:
            sp_ddl = rconn.transaction()
            await sp_ddl.start()
            try:
                await rconn.execute("CREATE TABLE public._mi_ddl_probe (id integer)")
                await sp_ddl.rollback()
                ddl_probe_blocked = False
            except asyncpg.InsufficientPrivilegeError:
                await sp_ddl.rollback()
                ddl_probe_blocked = True

            if has_alembic_table:
                sp_alembic = rconn.transaction()
                await sp_alembic.start()
                try:
                    await rconn.execute(
                        "INSERT INTO public.alembic_version (version_num) "
                        "VALUES ('__mi_probe_rollback_only__')"
                    )
                    await sp_alembic.rollback()
                    alembic_insert_probe_blocked = False
                except asyncpg.InsufficientPrivilegeError:
                    await sp_alembic.rollback()
                    alembic_insert_probe_blocked = True
        finally:
            await outer_tx.rollback()

        ddl_blocked = (not schema_create_priv) and ddl_probe_blocked
        alembic_write_blocked = (
            (not any(alembic_privs.values())) and bool(alembic_insert_probe_blocked)
            if has_alembic_table
            else None
        )

        sa_url = (
            runtime_url
            if runtime_url.startswith("postgresql+asyncpg://")
            else "postgresql+asyncpg://" + _normalize_asyncpg_dsn(runtime_url)[len("postgresql://"):]
        )
        cargs = _build_connect_args(
            sa_url,
            ssl_mode,
            search_path=search_path,
            statement_cache_size=cache_size,
            root_cert=root_cert,
        )
        cargs["timeout"] = 10.0
        cargs["command_timeout"] = 10.0
        pool_engine = create_async_engine(
            sa_url,
            pool_size=2,
            max_overflow=0,
            pool_pre_ping=True,
            pool_recycle=300,
            connect_args=cargs,
        )
        try:
            session_maker = async_sessionmaker(bind=pool_engine, expire_on_commit=False, class_=AsyncSession)

            async def _probe_session() -> tuple[int, int]:
                async with session_maker() as s:
                    one = int((await s.execute(sa_text("SELECT 1"))).scalar() or 0)
                    cnt = (
                        int((await s.execute(sa_text("SELECT count(*) FROM public.influencer_vectors"))).scalar() or 0)
                        if has_vec_table
                        else 0
                    )
                    return one, cnt

            r1, r2 = await asyncio.gather(_probe_session(), _probe_session())
            bounded_pool_concurrent_ok = (r1[0] == 1 and r2[0] == 1 and r1[1] >= 0 and r2[1] >= 0)
        finally:
            await pool_engine.dispose()

        return {
            "sanitized_target": _sanitize_dsn(runtime_url),
            "runtime_current_user": runtime_current_user,
            "expected_runtime_role": expected_runtime_role,
            "runtime_identity_matches": runtime_identity_matches,
            "tls": _extract_tls_info(rconn),
            "select_1_ok": select_ok,
            "vector_table_readable": vec_count >= 0,
            "vector_count": vec_count,
            "catalog_privileges": {"public_create": schema_create_priv, **alembic_privs},
            "ddl_blocked": ddl_blocked,
            "alembic_version_write_blocked": alembic_write_blocked,
            "bounded_pool_concurrent_ok": bounded_pool_concurrent_ok,
        }
    finally:
        await rconn.close()


def _is_local_host_url(raw_url: str) -> bool:
    host = (urlparse(_normalize_asyncpg_dsn(raw_url)).hostname or "").lower()
    return host in {"", "localhost", "127.0.0.1", "::1"}


def _is_loopback_host_url(raw_url: str) -> bool:
    host = (urlparse(_normalize_asyncpg_dsn(raw_url)).hostname or "").strip().lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


async def run_cli(args: argparse.Namespace) -> dict[str, Any]:
    migration_url = (
        (os.getenv("MIGRATION_DATABASE_URL") or "").strip()
        or (_read_explicit_win_generic_cred("MatchInfluence/MIGRATION_DATABASE_URL") or "")
    )
    if not migration_url:
        raise RuntimeError(
            "MIGRATION_DATABASE_URL environment variable (or Windows Credential Manager 'MatchInfluence/MIGRATION_DATABASE_URL') is required."
        )

    ssl_mode = (os.getenv("DATABASE_SSL_MODE") or "verify-full").strip().lower()
    allow_local = bool(getattr(args, "allow_local_host", False))
    if allow_local and not _is_loopback_host_url(migration_url):
        raise RuntimeError("--allow-local-host may only be used with loopback (localhost/127.0.0.1/::1) database URLs.")

    runtime_url = (
        (os.getenv("RUNTIME_DATABASE_URL") or "").strip()
        or (_read_explicit_win_generic_cred("MatchInfluence/RUNTIME_DATABASE_URL") or "")
    ) or None
    if not runtime_url:
        env_db = (os.getenv("DATABASE_URL") or "").strip()
        if env_db and (allow_local or not _is_local_host_url(env_db)):
            runtime_url = env_db
        else:
            cred_db = _read_explicit_win_generic_cred("MatchInfluence/DATABASE_URL") or ""
            if cred_db and (allow_local or not _is_local_host_url(cred_db)):
                runtime_url = cred_db

    if allow_local and runtime_url and not _is_loopback_host_url(runtime_url):
        raise RuntimeError("--allow-local-host may only be used with loopback runtime database URLs.")

    migration_role, migration_project_ref = parse_db_identity(migration_url)
    runtime_role, runtime_role_ref = parse_role_spec(os.getenv("RUNTIME_DB_ROLE"))
    runtime_project_ref: str | None = runtime_role_ref
    runtime_password: str | None = (os.getenv("RUNTIME_DB_PASSWORD") or "").strip() or None
    if runtime_url:
        parsed_rt = urlparse(_normalize_asyncpg_dsn(runtime_url))
        rt_role, rt_url_ref = parse_db_identity(runtime_url)
        if runtime_role and rt_role and runtime_role != rt_role:
            raise RuntimeError(
                f"RUNTIME_DB_ROLE '{runtime_role}' disagrees with runtime URL role '{rt_role}'."
            )
        if runtime_role is None:
            runtime_role = rt_role
        if runtime_role_ref and rt_url_ref and runtime_role_ref != rt_url_ref:
            raise RuntimeError(
                f"RUNTIME_DB_ROLE project ref '{runtime_role_ref}' disagrees with runtime URL ref '{rt_url_ref}'."
            )
        if rt_url_ref is not None:
            runtime_project_ref = rt_url_ref
        if runtime_password is None and parsed_rt.password:
            runtime_password = unquote(parsed_rt.password)

    if migration_role and runtime_role and runtime_role == migration_role:
        raise RuntimeError("Runtime role must be a separate least-privilege role, not the migration role.")

    root_cert = (os.getenv("DATABASE_SSL_ROOT_CERT") or "").strip() or None
    if not root_cert and ssl_mode != "disable" and DEFAULT_CA_PATH.is_file():
        root_cert = str(DEFAULT_CA_PATH)
    search_path = (os.getenv("DATABASE_SEARCH_PATH") or "public,extensions").strip()
    cache_size = int(os.getenv("DATABASE_STATEMENT_CACHE_SIZE") or "0")

    target_info = _sanitize_dsn(migration_url)
    host = (target_info.get("host") or "").lower()
    raw_expected_ref = (
        args.expected_project_ref
        if getattr(args, "expected_project_ref", None) is not None
        else os.getenv("EXPECTED_SUPABASE_PROJECT_REF")
    )
    expected_ref = raw_expected_ref.strip().lower() if raw_expected_ref and raw_expected_ref.strip() else ""

    if not allow_local:
        if ssl_mode != "verify-full":
            raise RuntimeError(
                f"Hosted execution requires DATABASE_SSL_MODE=verify-full, got '{ssl_mode}' "
                "(pass --allow-local-host only for local loopback rehearsals)."
            )
        if not root_cert or not Path(root_cert).is_file():
            raise RuntimeError(
                "Hosted execution requires an existing DATABASE_SSL_ROOT_CERT PEM file (or tmp/supabase-ca.pem)."
            )
        if not expected_ref:
            raise RuntimeError(
                "Explicit verified target identity is required: pass --expected-project-ref <ref> "
                "or set EXPECTED_SUPABASE_PROJECT_REF (no hardcoded default)."
            )

    if expected_ref:
        if not _PROJECT_REF_RE.match(expected_ref):
            raise RuntimeError(f"Invalid expected Supabase project ref: {expected_ref!r}")
        if migration_project_ref != expected_ref:
            raise RuntimeError(
                f"Target project ref mismatch for migration URL: expected '{expected_ref}', got '{migration_project_ref}'."
            )
        if runtime_url and (
            runtime_project_ref is not None
            or (urlparse(_normalize_asyncpg_dsn(runtime_url)).hostname or "").lower().endswith((".pooler.supabase.com", ".supabase.co"))
        ):
            if runtime_project_ref != expected_ref:
                raise RuntimeError(
                    f"Target project ref mismatch for runtime URL: expected '{expected_ref}', got '{runtime_project_ref}'."
                )

    session_pooler_port_ok = (not host.endswith(".pooler.supabase.com")) or target_info.get("port") == 5432
    if not session_pooler_port_ok:
        raise RuntimeError(
            f"Supabase Supavisor session pooler requires port 5432, got {target_info.get('port')}."
        )

    _validate_target_url(migration_url, expected_ref=expected_ref, allow_local=allow_local)
    if runtime_url:
        _validate_target_url(runtime_url, expected_ref=expected_ref, allow_local=allow_local)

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

        migration_authority = await _verify_migration_authority(conn, runtime_role=runtime_role)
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
            hardening = await _apply_hardening_and_grants(
                conn,
                runtime_role=runtime_role,
                runtime_password=runtime_password,
            )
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
            expected_runtime_role=runtime_role,
        )

    return {
        "script": "init_supabase_staging.py",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "apply" if args.apply else "check_only",
        "confirmed_project_ref": migration_project_ref or (expected_ref or None),
        "migration_target": target_info,
        "migration_authority": migration_authority,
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
    parser.add_argument("--allow-local-host", action="store_true", help="Allow loopback localhost rehearsals without remote project ref or verify-full")
    parser.add_argument(
        "--expected-project-ref",
        type=str,
        default=None,
        help="Verify Supabase project reference (or set EXPECTED_SUPABASE_PROJECT_REF)",
    )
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
