"""Store explicit currency, platform intent and campaign revisions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("campaigns", sa.Column("currency", sa.String(3)))
    op.add_column("campaigns", sa.Column("platform_mode", sa.String(12), server_default="any", nullable=False))
    op.add_column("campaigns", sa.Column("platforms", postgresql.ARRAY(sa.String(12)), server_default="{}", nullable=False))
    op.add_column("campaigns", sa.Column("location", sa.String(200)))
    op.add_column("campaigns", sa.Column("revision", sa.Integer(), server_default="1", nullable=False))
    op.add_column("influencers", sa.Column("price_currency", sa.String(3)))
    op.add_column("match_runs", sa.Column("campaign_revision", sa.Integer(), server_default="1", nullable=False))
    op.create_check_constraint("ck_campaign_currency", "campaigns", "currency IN ('INR', 'USD', 'EUR', 'GBP')")
    op.create_check_constraint("ck_creator_price_currency", "influencers", "price_currency IN ('INR', 'USD', 'EUR', 'GBP')")


def downgrade():
    op.drop_constraint("ck_creator_price_currency", "influencers", type_="check")
    op.drop_constraint("ck_campaign_currency", "campaigns", type_="check")
    op.drop_column("match_runs", "campaign_revision")
    op.drop_column("influencers", "price_currency")
    for field in ("revision", "location", "platforms", "platform_mode", "currency"):
        op.drop_column("campaigns", field)
