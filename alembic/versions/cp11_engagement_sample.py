"""Preserve measured post counts for engagement estimates."""

import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("influencers", sa.Column("engagement_sample_size", sa.Integer(), nullable=True))
    op.add_column("match_results", sa.Column("explanation_source", sa.String(15), nullable=True))
    op.create_check_constraint(
        "ck_creator_engagement_sample_positive", "influencers", "engagement_sample_size > 0"
    )


def downgrade():
    op.drop_column("match_results", "explanation_source")
    op.drop_constraint("ck_creator_engagement_sample_positive", "influencers", type_="check")
    op.drop_column("influencers", "engagement_sample_size")
