from typing import Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CampaignCreate(BaseModel):
    niche: str = Field(..., min_length=2, max_length=200)
    audience: str = Field(..., min_length=2, max_length=500)
    budget: float = Field(..., gt=0)
    target_reach: int = Field(..., gt=0)
    brief_text: Optional[str] = Field(default=None, max_length=4000)

    @field_validator("niche", "audience", mode="before")
    @classmethod
    def strip_text(cls, v: str) -> str:
        if isinstance(v, str):
            return v.strip()
        return v

    @property
    def effective_brief_text(self) -> str:
        if self.brief_text and self.brief_text.strip():
            return self.brief_text.strip()
        return f"Niche: {self.niche}. Audience: {self.audience}."


class CampaignResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    niche: str
    audience: str
    budget: float
    target_reach: int
    brief_text: Optional[str] = None


class CampaignListResponse(BaseModel):
    items: List[CampaignResponse]
    total: int
    limit: int
    offset: int


class MatchRunRequest(BaseModel):
    campaign_id: UUID
    num_results: int = Field(default=5, ge=1, le=50)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    strict_budget: bool = False
    include_explanations: bool = True


class MatchResultItem(BaseModel):
    rank: int
    influencer_id: str
    username: str
    platform: str
    follower_count: int
    engagement_rate: Optional[float] = None
    composite_score: int
    semantic_score: int
    authenticity_score: int
    cpe: Optional[float] = None
    price_per_post: Optional[float] = None
    budget_fit: Optional[bool] = None
    reach_fit: Optional[bool] = None
    pricing_available: bool
    engagement_available: bool
    explanation: Optional[str] = None


class MatchRunResponse(BaseModel):
    match_run_id: UUID
    campaign_id: UUID
    matches_found: int
    results: List[MatchResultItem]


class AnalyzeBriefRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=4000)


class AnalyzeBriefResponse(BaseModel):
    niche: Optional[str] = None
    audience: Optional[str] = None
    budget: Optional[float] = None
    target_reach: Optional[int] = None
    missing_fields: List[str] = Field(default_factory=list)
    suggestions: Dict[str, List[str]] = Field(default_factory=dict)
    is_complete: bool = False
    co_pilot_message: str = "I've got your brief. Let's start building your campaign."


class CampaignGenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=4000)
    confirmed: bool = False
    niche: Optional[str] = Field(default=None, min_length=2, max_length=200)
    audience: Optional[str] = Field(default=None, min_length=2, max_length=500)
    budget: Optional[float] = Field(default=None, gt=0)
    target_reach: Optional[int] = Field(default=None, gt=0)


class IngestRequest(BaseModel):
    target_id: str = Field(..., min_length=1, max_length=128)
    platform: str = Field(..., pattern="^(youtube|instagram)$")
    force_refresh: bool = False


class InfluencerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    platform: str
    platform_user_id: Optional[str] = None
    full_name: Optional[str] = None
    profile_url: Optional[str] = None
    follower_count: int
    following_count: int
    avg_views: Optional[int] = None
    post_count: int
    price_per_post: Optional[float] = None
    has_pricing: bool
    has_engagement_metrics: bool
    engagement_rate: Optional[float] = None
    bio: Optional[str] = None
    niche_tags: List[str] = Field(default_factory=list)


class InfluencerListResponse(BaseModel):
    items: List[InfluencerResponse]
    total: int
    limit: int
    offset: int
