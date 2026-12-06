"""cp04_final_backend_hardening

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-06 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Absolute session-family expiry (CP4-01)
    op.add_column("user_sessions", sa.Column("family_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE user_sessions SET family_expires_at = expires_at WHERE family_expires_at IS NULL")
    op.alter_column("user_sessions", "family_expires_at", nullable=False)

    # 2. Recoverable email outbox body_text (CP4-05; cleared upon successful send)
    op.add_column("email_outbox", sa.Column("body_text", sa.Text(), nullable=True))

    # 3. Billable provider units accounting on ingestion_jobs (CP4-06)
    op.add_column("ingestion_jobs", sa.Column("billable_units_used", sa.Integer(), server_default="0", nullable=False))

    # 4. Data migration: upgrade legacy non-tenant-scoped Microsoft identities to `{tid}:{subject}` (CP4-04)
    op.execute(
        """
        UPDATE oauth_identities
        SET provider_subject = provider_tenant_id || ':' || provider_subject
        WHERE provider = 'microsoft'
          AND provider_tenant_id IS NOT NULL
          AND provider_tenant_id <> ''
          AND position(':' in provider_subject) = 0
        """
    )


def downgrade() -> None:
    op.drop_column("ingestion_jobs", "billable_units_used")
    op.drop_column("email_outbox", "body_text")
    op.drop_column("user_sessions", "family_expires_at")
