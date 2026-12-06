"""
CP-15R/S/V/X & CP-16 Regression Tests:
- Fail-closed missing CA handling at connect-args vs startup validation
- Multi-provider HTTPS email request builder (Resend, Postmark, Brevo, SendGrid)
- Adaptive relevance qualification & polysemous hard-negative filtering (while preserving cp11_default)
- Synthetic loader safety guard against non-synthetic creator rows
- Authorized 50-to-500 pilot CLI fail-closed approval enforcement, idempotency, & TTL purge
"""
from __future__ import annotations

import json
import ssl
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
from sqlalchemy import func, select, text as sa_text

from app.config import Settings, settings
from app.database import _build_connect_args
from app.models.campaign import Campaign
from app.models.influencer import CreatorProvenanceRecord, EmailOutbox, Influencer
from app.models.user import User
from app.services.ai import set_embedding_override
from app.services.email_service import (
    build_https_email_request,
    send_password_reset_email,
    send_verification_email,
    set_test_email_sink,
)
from app.services.ingestion_v2 import PersistedIngestionPipeline, YouTubeDataApiV3FixtureAdapter
from app.services.matching import MatchingOrchestrator
from app.services.relevance import adaptive_profile_relevance, profile_relevance
from app.services.vector_sync import enqueue_vector_outbox, sync_influencer_vector
from engineering.utilities.run_authorized_pilot_v2 import (
    _load_jsonl_records,
    execute_pilot,
    summarize_pilot_records,
)
from engineering.validation.load_staging_synthetic_catalogue import _guard_synthetic_only


def test_missing_ca_file_builds_fail_closed_ssl_context_and_fails_startup_validation(tmp_path: Path):
    missing_ca = tmp_path / "missing-supabase-ca.pem"
    cargs = _build_connect_args(
        "postgresql+asyncpg://mi_runtime_user:pass@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
        "verify-full",
        search_path="public,extensions",
        statement_cache_size=0,
        root_cert=str(missing_ca),
    )
    ctx = cargs["ssl"]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    assert ctx.get_ca_certs() == []  # Never silently falls back to system CAs

    staging_cfg = Settings(
        ENVIRONMENT="staging",
        JWT_SECRET_KEY="a" * 40,
        DATABASE_URL="postgresql+asyncpg://u:p@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
        DATABASE_SSL_MODE="verify-full",
        DATABASE_SSL_ROOT_CERT=str(missing_ca),
        SQL_ECHO=False,
        COOKIE_SECURE=True,
        CSRF_ENABLED=True,
        RATE_LIMIT_ENABLED=True,
        REQUIRE_EMAIL_VERIFICATION=True,
        EMAIL_TRANSPORT="https_api",
        EMAIL_API_URL="https://api.resend.com/emails",
        EMAIL_API_KEY="re_test_key",
        SMTP_FROM_EMAIL="no-reply@matchinfluence.app",
        FRONTEND_URL="https://matchinfluence-staging.onrender.com",
        ALLOWED_ORIGINS="https://matchinfluence-staging.onrender.com",
        VECTOR_BACKEND="pgvector",
        EMBEDDING_BACKEND="onnx",
        STAGING_ACCESS_TOKEN="b" * 43,
        RECAPTCHA_ENABLED=True,
        RECAPTCHA_SITE_KEY="site-key",
        RECAPTCHA_SECRET_KEY="secret-key",
    )
    with pytest.raises(RuntimeError, match="DATABASE_SSL_ROOT_CERT"):
        staging_cfg.validate_production_startup()


def test_multi_provider_https_email_request_builder():
    url, headers, payload = build_https_email_request(
        "tester@example.com",
        "Verify email",
        "Hello token",
        api_url="https://api.resend.com/emails",
        api_key="re_key",
        from_email="no-reply@matchinfluence.app",
    )
    assert url == "https://api.resend.com/emails"
    assert headers["Authorization"] == "Bearer re_key"
    assert payload == {
        "from": "no-reply@matchinfluence.app",
        "to": ["tester@example.com"],
        "subject": "Verify email",
        "text": "Hello token",
    }

    _, pm_headers, pm_payload = build_https_email_request(
        "tester@example.com",
        "Verify email",
        "Hello token",
        api_url="https://api.postmarkapp.com/email",
        api_key="pm_tok",
        from_email="MatchInfluence <no-reply@matchinfluence.app>",
    )
    assert pm_headers["X-Postmark-Server-Token"] == "pm_tok"
    assert pm_payload["TextBody"] == "Hello token"
    assert pm_payload["To"] == "tester@example.com"

    _, br_headers, br_payload = build_https_email_request(
        "tester@example.com",
        "Verify email",
        "Hello token",
        api_url="https://api.brevo.com/v3/smtp/email",
        api_key="xkeysib_123",
        from_email="MatchInfluence <no-reply@matchinfluence.app>",
    )
    assert br_headers["api-key"] == "xkeysib_123"
    assert br_payload["sender"] == {"name": "MatchInfluence", "email": "no-reply@matchinfluence.app"}
    assert br_payload["textContent"] == "Hello token"

    _, sg_headers, sg_payload = build_https_email_request(
        "tester@example.com",
        "Reset password",
        "Reset body",
        api_url="https://api.sendgrid.com/v3/mail/send",
        api_key="SG.123",
        from_email="no-reply@matchinfluence.app",
    )
    assert sg_headers["Authorization"] == "Bearer SG.123"
    assert sg_payload["personalizations"] == [{"to": [{"email": "tester@example.com"}]}]
    assert sg_payload["content"] == [{"type": "text/plain", "value": "Reset body"}]


@pytest.mark.asyncio
async def test_auth_outbox_scrubs_sensitive_links_on_send(db_session):
    captured = []

    async def _sink(to_email, subject, body, metadata):
        captured.append((to_email, subject, body, metadata))

    set_test_email_sink(_sink)
    try:
        ok1 = await send_verification_email("user1@example.com", "verify-tok-1", db=db_session)
        ok2 = await send_password_reset_email("user1@example.com", "reset-tok-1", db=db_session)
        assert ok1 is True and ok2 is True
        assert len(captured) == 2

        rows = (await db_session.execute(select(EmailOutbox).order_by(EmailOutbox.created_at.asc()))).scalars().all()
        assert len(rows) == 2
        assert all(r.status == "sent" and r.body_text is None for r in rows)
    finally:
        set_test_email_sink(None)


def test_adaptive_profile_relevance_blocks_polysemous_hard_negatives():
    # Single-word overlap ('keyboard' / 'garments' / 'solar') without semantic context corroboration must be rejected
    assert adaptive_profile_relevance(
        "mechanical keyboard repair",
        "Sampling mechanical keyboard clicks as percussion loops in electronic music",
        [],
        "",
        0.26,
        0.18,
    ) is None
    assert adaptive_profile_relevance(
        "garment mending",
        "Sterile surgical garments and hospital linen repair for medical clinics",
        ["garments"],
        "",
        0.29,
        0.21,
    ) is None
    assert adaptive_profile_relevance(
        "portable solar power",
        "Telescopic solar flare photography and deep-space astrophysics lectures",
        ["solar"],
        "",
        0.27,
        0.19,
    ) is None

    # Genuine multi-term / corroborated paraphrase passes cleanly
    matched = adaptive_profile_relevance(
        "mechanical keyboard repair",
        "Restores dead PCBs, desolders tactile keyboard switches and tunes stabilizers",
        ["keyboard", "repair"],
        "",
        0.41,
        0.39,
    )
    assert matched == ("keyboard", "repair")

    # Zero-overlap paraphrase passes via semantic_floor when context is strong
    assert adaptive_profile_relevance(
        "garment mending",
        "Teaches hand-stitching techniques that rescue frayed knitwear and vintage denim",
        ["sewing", "sustainability"],
        "",
        0.49,
        0.44,
    ) == ()

    # Legacy profile_relevance remains intact for cp11_default backwards compatibility
    assert profile_relevance(
        "car-free rail trips",
        "Rail freight timetables for industrial cargo shipment",
        [],
        "",
        0.26,
    ) == ("rail",)
    # Whereas adaptive_profile_relevance blocks that single-word polysemous overlap at low context_cosine
    assert adaptive_profile_relevance(
        "car-free rail trips",
        "Rail freight timetables for industrial cargo shipment",
        [],
        "",
        0.26,
        0.21,
    ) is None


@pytest.mark.asyncio
async def test_adaptive_qualified_matching_preserves_missing_pricing_and_cp11_compatibility(db_session, monkeypatch):
    async def _vec_fn(text: str):
        t = text.lower()
        if "keyboard repair" in t or "solder" in t or "pcb" in t or "tactile switches" in t:
            return [0.97, 0.24] + [0.0] * 382
        if "percussion" in t or "electronic music" in t:
            return [0.0, 1.0] + [0.0] * 382
        return [0.0, 0.0, 1.0] + [0.0] * 381

    set_embedding_override(_vec_fn)
    monkeypatch.setattr(settings, "VECTOR_BACKEND", "chroma")
    try:
        user = User(
            id=uuid.uuid4(),
            email="adaptive_tester@example.com",
            hashed_password="!not-a-login-password",
            full_name="Adaptive Tester",
            is_email_verified=True,
        )
        good_creator = Influencer(
            id=uuid.uuid4(),
            username="pcb_restorer",
            platform="youtube",
            platform_user_id="UC_GOOD_PCB",
            bio="Restores dead PCBs, desolders tactile switches, and fixes mechanical keyboards",
            niche_tags=["keyboard", "repair"],
            follower_count=45000,
            has_engagement_metrics=False,
            has_pricing=False,
            price_per_post=None,
            price_currency=None,
        )
        hard_neg = Influencer(
            id=uuid.uuid4(),
            username="percussion_loops",
            platform="youtube",
            platform_user_id="UC_HN_MUSIC",
            bio="Sampling keyboard clicks as percussion loops in electronic music",
            niche_tags=["music"],
            follower_count=90000,
            has_engagement_metrics=False,
            has_pricing=False,
            price_per_post=None,
            price_currency=None,
        )
        camp = Campaign(
            id=uuid.uuid4(),
            owner_id=user.id,
            niche="mechanical keyboard repair",
            audience="enthusiasts fixing switches and soldering boards",
            budget=25000.0,
            currency="INR",
            target_reach=20000,
            platforms=["youtube"],
            platform_mode="required",
            brief_text="Find creators who repair keyboards and switches",
        )
        db_session.add_all([user, good_creator, hard_neg, camp])
        await db_session.flush()
        for inf in (good_creator, hard_neg):
            await enqueue_vector_outbox(db_session, inf.id)
            assert await sync_influencer_vector(db_session, inf)
        await db_session.commit()

        req = SimpleNamespace(
            campaign_id=camp.id,
            num_results=10,
            include_explanations=False,
            idempotency_key=None,
            strict_budget=False,
        )
        monkeypatch.setattr(settings, "MATCHING_ALGORITHM", "adaptive_qualified")
        run, results = await MatchingOrchestrator.find_best_matches(db_session, req, user.id)
        assert run.ranking_algorithm_version == "adaptive_qualified:chroma"
        assert [r["username"] for r in results] == ["pcb_restorer"]
        item = results[0]
        assert item["pricing_available"] is False
        assert item["price_per_post"] is None
        assert item["budget_fit"] is None
        assert item["cpe"] is None
        assert item["relevance_score"] > 70
    finally:
        set_embedding_override(None)


@pytest.mark.asyncio
async def test_synthetic_loader_refuses_non_synthetic_creators(db_session):
    db_session.add(
        Influencer(
            id=uuid.uuid4(),
            username="real_creator_legacy",
            platform="youtube",
            platform_user_id="UC_REAL_12345",
            bio="Real creator record",
            follower_count=10000,
        )
    )
    await db_session.commit()
    with pytest.raises(RuntimeError, match="Safety abort"):
        await _guard_synthetic_only(db_session)


@pytest.mark.asyncio
async def test_authorized_pilot_cli_requires_approval_and_executes_idempotent_ttl(db_session, tmp_path: Path, monkeypatch):
    jsonl = tmp_path / "pilot_youtube.jsonl"
    now = datetime.now(timezone.utc)
    rows = [
        {
            "id": f"UC_PILOT_{i}",
            "snippet": {
                "customUrl": f"@pilot_{domain}_{i}",
                "title": f"Pilot {domain.title()} Creator {i}",
                "description": f"Authorized creator covering {domain} workflows and reviews.",
            },
            "topicCategory": domain,
            "statistics": {"subscriberCount": 25000 + i * 100},
            "recent_videos": [{"viewCount": 12000, "likeCount": 800, "commentCount": 60}],
        }
        for i, domain in enumerate(["technology", "fashion", "food", "education", "travel"] * 10)
    ]
    jsonl.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

    # 1. Fail-closed CLI check without --admin-approval-ref
    proc = subprocess.run(
        [
            sys.executable,
            "engineering/utilities/run_authorized_pilot_v2.py",
            "--provider",
            "youtube_data_api_v3",
            "--input-jsonl",
            str(jsonl),
        ],
        cwd=str(Path(__file__).resolve().parent.parent),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2
    assert "--admin-approval-ref is required" in proc.stderr

    # 2. Direct function fail-closed check
    with pytest.raises(ValueError, match="FAIL-CLOSED"):
        await execute_pilot(
            SimpleNamespace(
                admin_approval_ref="   ",
                provider="youtube_data_api_v3",
                input_jsonl=jsonl,
                stage=50,
                quota_units_per_record=1,
                daily_quota_limit=500,
                vector_backend="chroma",
                skip_vectors=True,
                purge_expired=False,
            )
        )

    # 3. 5-domain balance & idempotent ingestion + TTL expiry purge
    recs = _load_jsonl_records(jsonl, "youtube_data_api_v3", 50)
    summary = summarize_pilot_records(recs, 50)
    assert summary["balanced_across_5_domains"] is True
    assert summary["unique_creators"] == 50

    monkeypatch.setattr(settings, "VECTOR_BACKEND", "chroma")
    pipe = PersistedIngestionPipeline(max_retries=1)
    sample = recs[:5]
    first = await pipe.import_batch(db_session, provider_name="youtube_data_api_v3", records=sample, sync_vectors=False)
    second = await pipe.import_batch(db_session, provider_name="youtube_data_api_v3", records=sample, sync_vectors=False)
    assert first.records_accepted == 5
    assert second.records_accepted == 5

    total_inf = int((await db_session.execute(select(func.count()).select_from(Influencer))).scalar() or 0)
    assert total_inf == 5  # Idempotent update without duplicate rows

    # Force 1 provenance record past expiry and verify TTL purge
    first_prov = (await db_session.execute(select(CreatorProvenanceRecord).limit(1))).scalar_one()
    first_prov.expires_at = now - timedelta(days=1)
    await db_session.commit()

    purged = await pipe.propagate_expired_deletions(db_session, now=now)
    assert purged["expired_provenance_removed"] == 1
    assert purged["vectors_deleted"] == 1


@pytest.mark.asyncio
async def test_supabase_supavisor_identity_parsing_and_role_separation(monkeypatch):
    from engineering.deployment import init_supabase_staging as supa_init

    assert supa_init.parse_db_identity(
        "postgresql+asyncpg://postgres.kwvvccntkfwksfzekjem:secret@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres"
    ) == ("postgres", "kwvvccntkfwksfzekjem")
    assert supa_init.parse_db_identity(
        "postgresql+asyncpg://mi_runtime.kwvvccntkfwksfzekjem:pw%40123@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres"
    ) == ("mi_runtime", "kwvvccntkfwksfzekjem")
    assert supa_init.parse_role_spec("mi_runtime.kwvvccntkfwksfzekjem") == ("mi_runtime", "kwvvccntkfwksfzekjem")
    assert supa_init.parse_role_spec("mi_runtime") == ("mi_runtime", None)
    assert supa_init.parse_db_identity(
        "postgresql+asyncpg://postgres:pw@db.kwvvccntkfwksfzekjem.supabase.co:5432/postgres"
    ) == ("postgres", "kwvvccntkfwksfzekjem")
    assert supa_init._read_explicit_win_generic_cred("MatchInfluence/__nonexistent_test_target__") is None

    # Role separation must reject using the privileged migration role as runtime role
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+asyncpg://postgres.kwvvccntkfwksfzekjem:secret@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres",
    )
    monkeypatch.setenv(
        "RUNTIME_DATABASE_URL",
        "postgresql+asyncpg://postgres.kwvvccntkfwksfzekjem:secret@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres",
    )
    with pytest.raises(RuntimeError, match="separate least-privilege role"):
        await supa_init.run_cli(
            SimpleNamespace(check_only=True, apply=False, allow_existing_data=False, allow_local_host=False, expected_project_ref=None, out_json=None)
        )


def test_staging_target_validation_rejects_ambiguous_endpoints():
    from engineering.deployment import init_supabase_staging as supa_init

    ref = "kwvvccntkfwksfzekjem"
    pooler = "aws-0-ap-southeast-2.pooler.supabase.com"
    validate = supa_init._validate_target_url
    validate(f"postgresql+asyncpg://postgres.{ref}:test@{pooler}:5432/postgres", expected_ref=ref, allow_local=False)
    validate(f"postgresql://mi_runtime:test@db.{ref}.supabase.co:5432/postgres", expected_ref=ref, allow_local=False)
    validate("postgresql://postgres:test@127.0.0.1:5432/rehearsal", expected_ref="", allow_local=True)

    invalid = [
        f"postgresql://postgres.{ref}:test@unrelated.example.com:5432/postgres",
        f"postgresql://postgres.{ref}:test@{pooler}:6543/postgres",
        f"postgresql://postgres.{ref}:test@{pooler}:5432/other",
        f"postgresql://postgres.{ref}:test@{pooler}:5432/postgres?host=unrelated.example.com",
        f"postgresql://postgres.otherproject123:test@db.{ref}.supabase.co:5432/postgres",
        f"postgresql://postgres.{ref}:test@db.otherproject123.supabase.co:5432/postgres",
        f"postgresql://postgres:test@{pooler}:5432/postgres",
    ]
    for url in invalid:
        with pytest.raises(RuntimeError):
            validate(url, expected_ref=ref, allow_local=False)
    with pytest.raises(RuntimeError):
        validate("postgresql://postgres:test@localhost:5432/rehearsal?host=unrelated.example.com", expected_ref="", allow_local=True)


@pytest.mark.asyncio
async def test_runtime_permission_probe_is_nondestructive_even_if_misconfigured():
    from engineering.deployment import init_supabase_staging as supa_init

    dsn = supa_init._normalize_asyncpg_dsn(settings.DATABASE_URL)
    conn = await asyncpg.connect(dsn=dsn, ssl=False)
    created_alembic = False
    try:
        has_alembic = bool(await conn.fetchval("SELECT to_regclass('public.alembic_version') IS NOT NULL"))
        if not has_alembic:
            await conn.execute("CREATE TABLE public.alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
            await conn.execute("INSERT INTO public.alembic_version (version_num) VALUES ('__cp15_probe_keep__')")
            created_alembic = True

        before_rows = [
            r["version_num"]
            for r in await conn.fetch("SELECT version_num FROM public.alembic_version ORDER BY version_num")
        ]
        assert len(before_rows) >= 1

        # Deliberately pass privileged DSN as runtime_url to simulate accidental over-privileged grants.
        probe = await supa_init._verify_runtime_connection(
            settings.DATABASE_URL,
            ssl_mode="disable",
            root_cert=None,
            search_path="public,extensions",
            cache_size=0,
        )
        assert probe["ddl_blocked"] is False
        assert probe["alembic_version_write_blocked"] is False
        assert await conn.fetchval("SELECT to_regclass('public._mi_ddl_probe')") is None
        after_rows = [
            r["version_num"]
            for r in await conn.fetch("SELECT version_num FROM public.alembic_version ORDER BY version_num")
        ]
        assert after_rows == before_rows
    finally:
        if created_alembic:
            await conn.execute("DROP TABLE IF EXISTS public.alembic_version")
        await conn.close()


@pytest.mark.asyncio
async def test_hardening_preserves_unrelated_tables_and_enforces_explicit_target_identity(monkeypatch, tmp_path: Path):
    from engineering.deployment import init_supabase_staging as supa_init

    dummy_ca = tmp_path / "dummy-ca.pem"
    dummy_ca.write_text("dummy", encoding="utf-8")

    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+asyncpg://postgres.kwvvccntkfwksfzekjem:secret@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres",
    )
    monkeypatch.setenv(
        "RUNTIME_DATABASE_URL",
        "postgresql+asyncpg://mi_runtime.kwvvccntkfwksfzekjem:rtpw@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres",
    )
    monkeypatch.setenv("DATABASE_SSL_ROOT_CERT", str(dummy_ca))
    monkeypatch.setenv("DATABASE_SSL_MODE", "verify-full")
    monkeypatch.delenv("EXPECTED_SUPABASE_PROJECT_REF", raising=False)

    # 1. Explicit target project ref is mandatory for hosted targets (no hardcoded fallback)
    with pytest.raises(RuntimeError, match="Explicit verified target identity is required"):
        await supa_init.run_cli(
            SimpleNamespace(check_only=True, apply=False, allow_existing_data=False, allow_local_host=False, expected_project_ref=None, out_json=None)
        )

    # 2. --allow-local-host must reject non-loopback targets
    with pytest.raises(RuntimeError, match="loopback"):
        await supa_init.run_cli(
            SimpleNamespace(check_only=True, apply=False, allow_existing_data=False, allow_local_host=True, expected_project_ref=None, out_json=None)
        )

    # 3. Weakened SSL mode must be rejected for hosted targets
    monkeypatch.setenv("DATABASE_SSL_MODE", "require")
    with pytest.raises(RuntimeError, match="DATABASE_SSL_MODE=verify-full"):
        await supa_init.run_cli(
            SimpleNamespace(
                check_only=True,
                apply=False,
                allow_existing_data=False,
                allow_local_host=False,
                expected_project_ref="kwvvccntkfwksfzekjem",
                out_json=None,
            )
        )

    # 4. Schema hardening SQL must never use schema-wide ALL TABLES / ALL SEQUENCES / ALTER DEFAULT PRIVILEGES
    executed_sql: list[str] = []

    class _FakeConn:
        async def fetchval(self, sql, *args):
            if "pg_roles" in sql:
                return 1
            return None

        async def fetch(self, sql, *args):
            if "FROM pg_roles" in sql:
                return [{"rolname": "anon"}, {"rolname": "authenticated"}, {"rolname": "mi_runtime"}]
            if "FROM pg_depend" in sql:
                return [{"sequence_name": "influencer_metric_logs_id_seq"}]
            return []

        async def execute(self, sql, *args):
            executed_sql.append(sql)

    report = await supa_init._apply_hardening_and_grants(
        _FakeConn(),
        runtime_role="mi_runtime",
        runtime_password="pw",
    )
    joined_sql = "\n".join(executed_sql)
    assert "ALL TABLES IN SCHEMA" not in joined_sql
    assert "ALL SEQUENCES IN SCHEMA" not in joined_sql
    assert "ALTER DEFAULT PRIVILEGES" not in joined_sql
    for tbl in supa_init.EXPECTED_TABLES:
        assert f'REVOKE ALL ON TABLE public."{tbl}" FROM PUBLIC' in joined_sql
        assert f'ALTER TABLE public."{tbl}" ENABLE ROW LEVEL SECURITY' in joined_sql
    assert 'GRANT USAGE, SELECT ON SEQUENCE public."influencer_metric_logs_id_seq" TO "mi_runtime"' in joined_sql
    assert report["scoped_tables"] == list(supa_init.EXPECTED_TABLES)
    assert report["scoped_sequences"] == ["influencer_metric_logs_id_seq"]


@pytest.mark.asyncio
async def test_campaigns_matching_context_version_tracks_catalogue_and_algorithm_changes(
    client,
    db_session,
    monkeypatch,
):
    seed_id = uuid.uuid4()
    db_session.add(
        Influencer(
            id=seed_id,
            username=f"ctx_creator_{seed_id.hex[:8]}",
            platform="youtube",
            platform_user_id=f"SYNTH_{seed_id.hex[:8]}",
            follower_count=120000,
            engagement_rate=4.2,
            bio="Tech & developer tooling reviews",
            niche_tags=["tech", "saas"],
            price_per_post=500.0,
            price_currency="USD",
            has_pricing=True,
            source="synthetic_v2",
        )
    )
    await db_session.flush()

    email = f"ctx_{uuid.uuid4().hex[:8]}@example.com"
    password = "StrongPassword123"
    reg = await client.post("/auth/register", json={"email": email, "password": password})
    assert reg.status_code == 201
    log = await client.post("/auth/login", json={"email": email, "password": password})
    assert log.status_code == 200
    csrf = {"X-CSRF-Token": client.cookies.get("csrf_token") or ""}

    camp = await client.post(
        "/campaigns",
        json={"niche": "tech", "audience": "developers", "budget": 1000, "currency": "USD", "target_reach": 50000},
        headers=csrf,
    )
    assert camp.status_code == 201
    camp_id = camp.json()["id"]

    res1 = await client.get("/campaigns")
    assert res1.status_code == 200
    ctx1 = res1.json().get("matching_context_version")
    assert isinstance(ctx1, str) and len(ctx1) == 16

    monkeypatch.setattr(settings, "MATCHING_ALGORITHM", "adaptive_qualified")
    res2 = await client.get("/campaigns")
    assert res2.status_code == 200
    ctx2 = res2.json().get("matching_context_version")
    assert ctx2 and ctx2 != ctx1

    monkeypatch.setattr(settings, "MATCHING_ALGORITHM", "cp11_default")
    extra_id = uuid.uuid4()
    db_session.add(
        Influencer(
            id=extra_id,
            username=f"ctx_creator2_{extra_id.hex[:8]}",
            platform="youtube",
            platform_user_id=f"SYNTH_{extra_id.hex[:8]}",
            follower_count=90000,
            engagement_rate=3.8,
            bio="Cloud infrastructure tutorials",
            niche_tags=["cloud", "devops"],
            price_per_post=450.0,
            price_currency="USD",
            has_pricing=True,
            source="synthetic_v2",
        )
    )
    await db_session.flush()

    res3 = await client.get("/campaigns")
    assert res3.status_code == 200
    ctx3 = res3.json().get("matching_context_version")
    assert ctx3 and ctx3 != ctx1

    match_res = await client.post(
        "/match",
        json={"campaign_id": camp_id, "num_results": 5, "include_explanations": False},
        headers=csrf,
    )
    assert match_res.status_code == 200
    assert match_res.json().get("matching_context_version") == ctx3
