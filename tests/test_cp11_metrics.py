import pytest

from app.services.scoring import ScoringEngine


def test_views_do_not_estimate_engagements():
    assert ScoringEngine.calculate_cpe(500, ScoringEngine.calculate_metrics(10000, 0, None, None)["expected_engagements"]) is None


def test_engagement_uses_sample_average_and_keeps_measured_zero():
    metrics = ScoringEngine.calculate_metrics(1000, 0, 90, 10, sample_size=5)
    assert metrics["er"] == 2.0
    assert metrics["expected_engagements"] == 20.0
    assert metrics["ffr"] is None
    assert ScoringEngine.calculate_cpe(500, expected_engagements=20) == 25
    zeros = ScoringEngine.calculate_metrics(1000, 0, 0, 0, sample_size=3)
    assert zeros["er"] == 0.0
    assert zeros["engagement_available"] is True
    assert zeros["clr"] is None


@pytest.mark.parametrize("likes, comments, sample_size", [(90, 10, None), (None, 10, 5), (90, None, 5)])
def test_incomplete_engagement_samples_are_unknown(likes, comments, sample_size):
    metrics = ScoringEngine.calculate_metrics(1000, 0, likes, comments, sample_size=sample_size)
    assert metrics["engagement_available"] is False
    assert metrics["expected_engagements"] is None


def test_missing_followers_are_neutral_even_with_views():
    assert ScoringEngine.evaluate_reach_fit(0, 5000) == (None, 0.5)
    assert ScoringEngine.evaluate_reach_fit(1000, 5000) == (False, 0.2)
    assert ScoringEngine.calculate_authenticity(None, None, None, "youtube", False) == 0.5
