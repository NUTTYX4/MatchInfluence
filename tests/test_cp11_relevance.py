from types import SimpleNamespace

from app.services.matching import campaign_query
from app.services.relevance import profile_relevance


def test_only_confirmed_campaign_fields_are_embedded():
    campaign = SimpleNamespace(niche="Food", audience="Café customers", brief_text="Tech launch")
    assert campaign_query(campaign) == "Niche: Food. Audience: Café customers."


def test_qualification_requires_topical_evidence():
    assert profile_relevance("Travel and Lifestyle", "", [], "", 0.9) is None
    assert profile_relevance("Travel and Lifestyle", "", ["Fitness Lifestyle"], "", 0.39) is None
    assert profile_relevance("Food and Restaurants", "I review technology", [], "", 0.35) is None
    assert profile_relevance("Food and Restaurants", "", ["Food tours"], "", 0.35) == ("food",)
    assert profile_relevance("Cooking", "I teach culinary techniques", [], "", 0.52) == ()
