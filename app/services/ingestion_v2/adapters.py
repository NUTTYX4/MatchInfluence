"""
CP-12B — Permitted Provider Adapters (Mocked / Synthetic Fixture Implementations).

Implements normalized adapters for:
- YouTube Data API v3 (channels + recent video engagement sample, 30-day TTL)
- Instagram Graph API (authorized professional accounts with OAuth consent_reference)
- First-Party Creator Portal (creator self-onboarding with verified rate cards)

Zero live network scraping is performed.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.services.ingestion_v2.compliance import DEFAULT_YOUTUBE_TTL_DAYS
from app.services.ingestion_v2.interfaces import (
    FieldPermissionPolicy,
    NormalizedCreatorRecord,
    ProvenanceMetadata,
)
from app.services.ingestion_v2.normalizer import normalize_utf8_text


class YouTubeDataApiV3FixtureAdapter:
    """Normalizes official YouTube Data API v3 channel + recent-video fixtures."""

    provider_name = "youtube_data_api_v3"
    platform = "youtube"

    @staticmethod
    def normalize(raw_channel: dict[str, Any], *, collected_at: datetime | None = None) -> NormalizedCreatorRecord:
        ts = collected_at or datetime.now(timezone.utc)
        snippet = raw_channel.get("snippet") or {}
        stats = raw_channel.get("statistics") or {}
        recent_videos = raw_channel.get("recent_videos") or []

        subs = int(stats.get("subscriberCount") or 0)
        avg_views: int | None = None
        engagement_rate: float | None = None

        if recent_videos:
            views_list = [int(v.get("viewCount") or 0) for v in recent_videos if v.get("viewCount") is not None]
            if views_list:
                avg_views = int(round(sum(views_list) / len(views_list)))
            # Compute observed engagement rate strictly from actual sampled likes + comments
            sampled_interactions = [
                int(v["likeCount"]) + int(v["commentCount"])
                for v in recent_videos
                if v.get("likeCount") is not None and v.get("commentCount") is not None
            ]
            if sampled_interactions and subs > 0:
                avg_inter = sum(sampled_interactions) / len(sampled_interactions)
                engagement_rate = round(min(100.0, (avg_inter / subs) * 100.0), 4)

        return NormalizedCreatorRecord(
            platform="youtube",
            platform_user_id=str(raw_channel["id"]),
            handle=normalize_utf8_text(snippet.get("customUrl") or snippet.get("title") or str(raw_channel["id"]), 100),
            display_name=normalize_utf8_text(snippet.get("title") or "", 200),
            bio=normalize_utf8_text(snippet.get("description") or "", 2000),
            category=normalize_utf8_text(raw_channel.get("topicCategory") or "", 64) or None,
            followers=subs,
            avg_views=avg_views,
            engagement_rate=engagement_rate,
            provenance=ProvenanceMetadata(
                source_provider="youtube_data_api_v3",
                source_type="official_api",
                collected_at=ts,
                expires_at=ts + timedelta(days=DEFAULT_YOUTUBE_TTL_DAYS),
                deletion_policy="refresh_or_delete_within_30d",
                field_permissions=FieldPermissionPolicy(
                    allow_public_profile=True,
                    allow_engagement_metrics=True,
                    allow_contact_info=False,
                    allow_pricing_data=False,
                    allow_audience_demographics=False,
                    allow_derivative_embeddings=True,
                ),
            ),
        )


class InstagramGraphApiFixtureAdapter:
    """Normalizes authorized Instagram Graph API professional-account fixtures."""

    provider_name = "instagram_graph_api"
    platform = "instagram"

    @staticmethod
    def normalize(
        raw_account: dict[str, Any],
        *,
        consent_reference: str,
        collected_at: datetime | None = None,
    ) -> NormalizedCreatorRecord:
        ts = collected_at or datetime.now(timezone.utc)
        followers = int(raw_account.get("followers_count") or 0)
        media = raw_account.get("media") or []
        engagement_rate: float | None = None
        if media and followers > 0:
            inter = [
                int(m["like_count"]) + int(m["comments_count"])
                for m in media
                if m.get("like_count") is not None and m.get("comments_count") is not None
            ]
            if inter:
                engagement_rate = round(min(100.0, ((sum(inter) / len(inter)) / followers) * 100.0), 4)

        return NormalizedCreatorRecord(
            platform="instagram",
            platform_user_id=str(raw_account["id"]),
            handle=normalize_utf8_text(raw_account.get("username") or "", 100),
            display_name=normalize_utf8_text(raw_account.get("name") or raw_account.get("username") or "", 200),
            bio=normalize_utf8_text(raw_account.get("biography") or "", 2000),
            category=normalize_utf8_text(raw_account.get("category") or "", 64) or None,
            followers=followers,
            engagement_rate=engagement_rate,
            provenance=ProvenanceMetadata(
                source_provider="instagram_graph_api",
                source_type="official_api",
                collected_at=ts,
                expires_at=ts + timedelta(days=30),
                deletion_policy="refresh_or_delete_on_token_revoke",
                consent_reference=consent_reference,
                field_permissions=FieldPermissionPolicy(
                    allow_public_profile=True,
                    allow_engagement_metrics=True,
                    allow_contact_info=False,
                    allow_pricing_data=False,
                    allow_audience_demographics=True,
                    allow_derivative_embeddings=True,
                ),
            ),
        )


class FirstPartyCreatorPortalAdapter:
    """Normalizes creator self-onboarding submissions including verified rate cards."""

    provider_name = "first_party_creator_portal"
    platform = "first_party"

    @staticmethod
    def normalize(
        raw_submission: dict[str, Any],
        *,
        collected_at: datetime | None = None,
    ) -> NormalizedCreatorRecord:
        ts = collected_at or datetime.now(timezone.utc)
        rate_minor = raw_submission.get("verified_rate_minor_units")
        rate_currency = raw_submission.get("rate_currency")
        return NormalizedCreatorRecord(
            platform=raw_submission.get("platform", "youtube"),
            platform_user_id=str(raw_submission["platform_user_id"]),
            handle=normalize_utf8_text(raw_submission.get("handle") or "", 100),
            display_name=normalize_utf8_text(raw_submission.get("display_name") or "", 200),
            bio=normalize_utf8_text(raw_submission.get("bio") or "", 2000),
            category=normalize_utf8_text(raw_submission.get("category") or "", 64) or None,
            followers=int(raw_submission.get("followers") or 0),
            engagement_rate=raw_submission.get("engagement_rate"),
            verified_rate_minor_units=int(rate_minor) if rate_minor is not None else None,
            rate_currency=str(rate_currency).upper() if rate_currency else None,
            provenance=ProvenanceMetadata(
                source_provider="first_party_creator_portal",
                source_type="first_party_opt_in",
                collected_at=ts,
                expires_at=ts + timedelta(days=180),
                deletion_policy="delete_on_creator_request",
                consent_reference=str(raw_submission.get("consent_reference") or ""),
                field_permissions=FieldPermissionPolicy(
                    allow_public_profile=True,
                    allow_engagement_metrics=True,
                    allow_contact_info=bool(raw_submission.get("allow_contact_info", False)),
                    allow_pricing_data=bool(rate_minor is not None),
                    allow_audience_demographics=True,
                    allow_derivative_embeddings=True,
                ),
            ),
        )
