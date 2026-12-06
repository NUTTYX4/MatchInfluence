"""CP-11C relevance/confidence separation & CP-13A persistent shortlists and feedback."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade():
    # CP-11C: Additive nullable columns preserving all historical campaigns & match runs
    op.add_column("match_runs", sa.Column("ranking_algorithm_version", sa.String(40), nullable=True))
    op.add_column("match_results", sa.Column("relevance_score", sa.Float(), nullable=True))
    op.add_column("match_results", sa.Column("data_confidence", sa.Float(), nullable=True))
    op.add_column("match_results", sa.Column("data_confidence_tier", sa.String(16), nullable=True))
    op.add_column("match_results", sa.Column("data_quality_reasons", postgresql.ARRAY(sa.Text()), nullable=True))
    op.add_column("match_results", sa.Column("recommendation_evidence", postgresql.ARRAY(sa.Text()), nullable=True))

    # CP-13A: Persistent campaign shortlists (user-isolated, future organization_id ready)
    op.create_table(
        "campaign_shortlist_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("influencer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("influencers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="shortlisted"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shortlist_campaign", "campaign_shortlist_items", ["campaign_id"])
    op.create_index("ix_shortlist_owner", "campaign_shortlist_items", ["owner_id"])
    op.create_index("uq_shortlist_campaign_influencer", "campaign_shortlist_items", ["campaign_id", "influencer_id"], unique=True)

    # CP-13A: Recommendation feedback for offline evaluation
    op.create_table(
        "recommendation_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("match_run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("match_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("influencer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("influencers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verdict", sa.String(24), nullable=False),
        sa.Column("reason_code", sa.String(48), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_feedback_campaign", "recommendation_feedback", ["campaign_id"])
    op.create_index("ix_feedback_owner", "recommendation_feedback", ["owner_id"])


def downgrade():
    op.drop_index("ix_feedback_owner", table_name="recommendation_feedback")
    op.drop_index("ix_feedback_campaign", table_name="recommendation_feedback")
    op.drop_table("recommendation_feedback")

    op.drop_index("uq_shortlist_campaign_influencer", table_name="campaign_shortlist_items")
    op.drop_index("ix_shortlist_owner", table_name="campaign_shortlist_items")
    op.drop_index("ix_shortlist_campaign", table_name="campaign_shortlist_items")
    op.drop_table("campaign_shortlist_items")

    op.drop_column("match_results", "recommendation_evidence")
    op.drop_column("match_results", "data_quality_reasons")
    op.drop_column("match_results", "data_confidence_tier")
    op.drop_column("match_results", "data_confidence")
    op.drop_column("match_results", "relevance_score")
    op.drop_column("match_runs", "ranking_algorithm_version")
