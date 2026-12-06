"""cp03_security_reliability

Revision ID: a1b2c3d4e5f6
Revises: 9f4c2a1b8e30
Create Date: 2026-12-06 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "9f4c2a1b8e30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Idle session tracking (EXT-04)
    op.add_column(
        "user_sessions",
        sa.Column("last_activity_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # 2. Provider request counting on ingestion jobs (EXT-08)
    op.add_column(
        "ingestion_jobs",
        sa.Column("provider_requests_made", sa.Integer(), server_default="0", nullable=False),
    )

    # 3. Persistent transactional email outbox (EXT-07)
    op.create_table(
        "email_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("recipient_email", sa.String(length=255), nullable=False),
        sa.Column("email_kind", sa.String(length=32), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_email_outbox_recipient_email", "email_outbox", ["recipient_email"])
    op.create_index("ix_email_outbox_status", "email_outbox", ["status"])


def downgrade() -> None:
    op.drop_index("ix_email_outbox_status", table_name="email_outbox")
    op.drop_index("ix_email_outbox_recipient_email", table_name="email_outbox")
    op.drop_table("email_outbox")
    op.drop_column("ingestion_jobs", "provider_requests_made")
    op.drop_column("user_sessions", "last_activity_at")
