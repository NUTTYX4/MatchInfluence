"""production_hardening_schema

Revision ID: 9f4c2a1b8e30
Revises: b6ea8ede11c7
Create Date: 2026-12-06 00:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "9f4c2a1b8e30"
down_revision: Union[str, Sequence[str], None] = "b6ea8ede11c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- 1. Users table hardening columns ---
    op.add_column("users", sa.Column("is_email_verified", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("role", sa.String(length=32), server_default="user", nullable=False))
    op.add_column("users", sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False))
    op.add_column(
        "users",
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # --- 2. user_sessions ---
    op.create_table(
        "user_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=64), nullable=False),
        sa.Column("is_remember_me", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_index("ix_user_sessions_family_id", "user_sessions", ["family_id"])
    op.create_index("ix_user_sessions_refresh_token_hash", "user_sessions", ["refresh_token_hash"], unique=True)

    # --- 3. auth_tokens ---
    op.create_table(
        "auth_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_type", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_auth_tokens_user_id", "auth_tokens", ["user_id"])
    op.create_index("ix_auth_tokens_token_hash", "auth_tokens", ["token_hash"], unique=True)
    op.create_index("ix_auth_tokens_user_type", "auth_tokens", ["user_id", "token_type"])

    # --- 4. oauth_identities ---
    op.create_table(
        "oauth_identities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_subject", sa.String(length=255), nullable=False),
        sa.Column("provider_tenant_id", sa.String(length=128), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("email_verified", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("provider", "provider_subject", name="uq_oauth_provider_subject"),
    )
    op.create_index("ix_oauth_identities_user_id", "oauth_identities", ["user_id"])

    # --- 5. Influencers platform-scoped identities & metadata ---
    op.add_column("influencers", sa.Column("platform_user_id", sa.String(length=128), nullable=True))
    op.add_column("influencers", sa.Column("engagement_period_days", sa.Integer(), nullable=True))
    op.add_column("influencers", sa.Column("has_engagement_metrics", sa.Boolean(), server_default="true", nullable=False))
    op.add_column("influencers", sa.Column("has_pricing", sa.Boolean(), server_default="false", nullable=False))

    # Drop legacy global unique index/constraint on username if present, replace with (platform, username)
    op.execute("DROP INDEX IF EXISTS ix_influencers_username")
    op.execute("ALTER TABLE influencers DROP CONSTRAINT IF EXISTS influencers_username_key")
    op.create_index("ix_influencers_username", "influencers", ["username"], unique=False)
    op.create_index("ix_influencers_platform", "influencers", ["platform"], unique=False)
    op.create_unique_constraint("uq_influencers_platform_username", "influencers", ["platform", "username"])
    op.create_index(
        "uq_influencers_platform_user_id",
        "influencers",
        ["platform", "platform_user_id"],
        unique=True,
        postgresql_where=sa.text("platform_user_id IS NOT NULL"),
    )

    # Backfill has_pricing for existing rows that have a positive price_per_post
    op.execute("UPDATE influencers SET has_pricing = true WHERE price_per_post IS NOT NULL AND price_per_post > 0")

    # --- 6. vector_sync_outbox ---
    op.create_table(
        "vector_sync_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "influencer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("influencers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_vector_sync_outbox_influencer_id", "vector_sync_outbox", ["influencer_id"], unique=True)
    op.create_index("ix_vector_sync_outbox_status", "vector_sync_outbox", ["status"])

    # --- 7. ingestion_jobs ---
    op.create_table(
        "ingestion_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("trigger", sa.String(length=32), server_default="scheduled", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="running", nullable=False),
        sa.Column("profiles_attempted", sa.Integer(), server_default="0", nullable=False),
        sa.Column("profiles_refreshed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("profiles_discovered", sa.Integer(), server_default="0", nullable=False),
        sa.Column("profiles_failed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_ingestion_jobs_status", "ingestion_jobs", ["status"])
    op.create_index("ix_ingestion_jobs_started_at", "ingestion_jobs", ["started_at"])

    # --- 8. match_runs & match_results updates ---
    op.create_table(
        "match_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("num_requested", sa.Integer(), server_default="5", nullable=False),
        sa.Column("matches_found", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_match_runs_campaign_id", "match_runs", ["campaign_id"])
    op.create_index("ix_match_runs_owner_id", "match_runs", ["owner_id"])
    op.create_index("ix_match_runs_created_at", "match_runs", ["created_at"])
    op.create_index(
        "uq_match_runs_campaign_idempotency",
        "match_runs",
        ["campaign_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.add_column(
        "match_results",
        sa.Column("match_run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("match_runs.id", ondelete="CASCADE"), nullable=True),
    )
    op.add_column("match_results", sa.Column("budget_fit", sa.Boolean(), nullable=True))
    op.add_column("match_results", sa.Column("reach_fit", sa.Boolean(), nullable=True))
    op.add_column("match_results", sa.Column("pricing_available", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("match_results", sa.Column("engagement_available", sa.Boolean(), server_default="true", nullable=False))
    op.create_index("ix_match_results_match_run_id", "match_results", ["match_run_id"])
    op.create_index("ix_match_results_campaign_id", "match_results", ["campaign_id"])
    op.create_index("ix_match_results_influencer_id", "match_results", ["influencer_id"])
    op.create_index("ix_campaigns_owner_id", "campaigns", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_campaigns_owner_id", table_name="campaigns")
    op.drop_index("ix_match_results_influencer_id", table_name="match_results")
    op.drop_index("ix_match_results_campaign_id", table_name="match_results")
    op.drop_index("ix_match_results_match_run_id", table_name="match_results")
    op.drop_column("match_results", "engagement_available")
    op.drop_column("match_results", "pricing_available")
    op.drop_column("match_results", "reach_fit")
    op.drop_column("match_results", "budget_fit")
    op.drop_column("match_results", "match_run_id")

    op.drop_index("uq_match_runs_campaign_idempotency", table_name="match_runs")
    op.drop_index("ix_match_runs_created_at", table_name="match_runs")
    op.drop_index("ix_match_runs_owner_id", table_name="match_runs")
    op.drop_index("ix_match_runs_campaign_id", table_name="match_runs")
    op.drop_table("match_runs")

    op.drop_index("ix_ingestion_jobs_started_at", table_name="ingestion_jobs")
    op.drop_index("ix_ingestion_jobs_status", table_name="ingestion_jobs")
    op.drop_table("ingestion_jobs")

    op.drop_index("ix_vector_sync_outbox_status", table_name="vector_sync_outbox")
    op.drop_index("ix_vector_sync_outbox_influencer_id", table_name="vector_sync_outbox")
    op.drop_table("vector_sync_outbox")

    op.drop_index("uq_influencers_platform_user_id", table_name="influencers")
    op.drop_constraint("uq_influencers_platform_username", "influencers", type_="unique")
    op.drop_index("ix_influencers_platform", table_name="influencers")
    op.drop_index("ix_influencers_username", table_name="influencers")
    op.create_index("ix_influencers_username", "influencers", ["username"], unique=True)
    op.drop_column("influencers", "has_pricing")
    op.drop_column("influencers", "has_engagement_metrics")
    op.drop_column("influencers", "engagement_period_days")
    op.drop_column("influencers", "platform_user_id")

    op.drop_index("ix_oauth_identities_user_id", table_name="oauth_identities")
    op.drop_table("oauth_identities")

    op.drop_index("ix_auth_tokens_user_type", table_name="auth_tokens")
    op.drop_index("ix_auth_tokens_token_hash", table_name="auth_tokens")
    op.drop_index("ix_auth_tokens_user_id", table_name="auth_tokens")
    op.drop_table("auth_tokens")

    op.drop_index("ix_user_sessions_refresh_token_hash", table_name="user_sessions")
    op.drop_index("ix_user_sessions_family_id", table_name="user_sessions")
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_table("user_sessions")

    op.drop_column("users", "updated_at")
    op.drop_column("users", "is_active")
    op.drop_column("users", "role")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "is_email_verified")
