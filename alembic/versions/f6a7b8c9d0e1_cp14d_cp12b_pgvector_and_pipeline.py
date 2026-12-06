"""CP-14D pgvector canonical table & CP-12B persisted ingestion provenance and quota tables.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-06 20:30:00.000000
"""
from __future__ import annotations

import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()

    # 1. CP-14D: Canonical pgvector table (created whenever pgvector extension is available)
    has_vector_ext = bool(
        bind.execute(
            sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        ).scalar()
    )
    if has_vector_ext:
        op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS influencer_vectors (
                    influencer_id UUID PRIMARY KEY REFERENCES influencers(id) ON DELETE CASCADE,
                    platform VARCHAR(32) NOT NULL,
                    embedding vector(384) NOT NULL,
                    embedding_dim INTEGER NOT NULL DEFAULT 384,
                    model_version VARCHAR(64) NOT NULL DEFAULT 'all-MiniLM-L6-v2',
                    model_revision VARCHAR(64) NOT NULL DEFAULT '1110a243fdf4706b3f48f1d95db1a4f5529b4d41',
                    provenance VARCHAR(64) NOT NULL DEFAULT 'canonical',
                    document_text TEXT NOT NULL,
                    search_tsv tsvector NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_influencer_vectors_platform "
                "ON influencer_vectors (lower(platform))"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_influencer_vectors_model_version "
                "ON influencer_vectors (model_version, model_revision)"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_influencer_vectors_search_tsv "
                "ON influencer_vectors USING GIN (search_tsv)"
            )
        )
    elif os.getenv("VECTOR_BACKEND", "chroma").strip().lower() == "pgvector":
        raise RuntimeError(
            "VECTOR_BACKEND=pgvector is configured, but the PostgreSQL 'vector' extension is not installed."
        )

    # 2. CP-12B: Persistent atomic provider quota accounting
    op.create_table(
        "ingestion_provider_quotas",
        sa.Column("provider_name", sa.String(64), nullable=False),
        sa.Column("window_date", sa.Date(), nullable=False),
        sa.Column("daily_limit", sa.Integer(), nullable=False),
        sa.Column("used_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.PrimaryKeyConstraint("provider_name", "window_date", name="pk_ingestion_provider_quotas"),
        sa.CheckConstraint("daily_limit > 0", name="ck_quota_daily_limit_positive"),
        sa.CheckConstraint("used_units >= 0", name="ck_quota_used_units_nonneg"),
    )

    # 3. CP-12B: Persisted field-level provenance, retention TTL, and verified rate cards
    op.create_table(
        "creator_provenance_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "influencer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("influencers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_provider", sa.String(64), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deletion_policy", sa.String(64), nullable=False, server_default="delete_on_request"),
        sa.Column("consent_reference", sa.String(255), nullable=True),
        sa.Column("data_quality_status", sa.String(32), nullable=False, server_default="verified"),
        sa.Column("allow_public_profile", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("allow_engagement_metrics", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("allow_contact_info", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("allow_pricing_data", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("allow_audience_demographics", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("allow_derivative_embeddings", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("verified_rate_minor_units", sa.BigInteger(), nullable=True),
        sa.Column("verified_rate_currency", sa.String(3), nullable=True),
        sa.Column("rate_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rate_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index(
        "uq_creator_provenance_influencer_provider",
        "creator_provenance_records",
        ["influencer_id", "source_provider"],
        unique=True,
    )
    op.create_index(
        "ix_creator_provenance_expires_at",
        "creator_provenance_records",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_creator_provenance_expires_at", table_name="creator_provenance_records")
    op.drop_index("uq_creator_provenance_influencer_provider", table_name="creator_provenance_records")
    op.drop_table("creator_provenance_records")
    op.drop_table("ingestion_provider_quotas")
    # Drop only the table; NEVER drop the shared `vector` database extension on rollback.
    op.execute(sa.text("DROP TABLE IF EXISTS influencer_vectors"))
