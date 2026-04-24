"""Unit tests for SentimentScorer — VADER wiring + crypto-slang booster."""

from __future__ import annotations

from caimts.mcp_servers.news.sentiment import (
    CRYPTO_LEXICON_BOOSTER,
    SentimentScorer,
)


def _scorer() -> SentimentScorer:
    return SentimentScorer()


# ---------- scalar scoring --------------------------------------------------


def test_positive_text_scores_positive() -> None:
    s = _scorer().score("This is amazing, great news!")
    assert s > 0.5


def test_negative_text_scores_negative() -> None:
    s = _scorer().score("This is terrible, awful, a disaster.")
    assert s < -0.5


def test_empty_text_scores_zero() -> None:
    assert _scorer().score("") == 0.0
    assert _scorer().score("   ") == 0.0


def test_score_is_bounded() -> None:
    s = _scorer()
    for text in (
        "good",
        "bad",
        "" * 0,
        "I love it so much, amazing incredible wonderful",
        "I hate it so much, awful terrible horrible",
    ):
        score = s.score(text)
        assert -1.0 <= score <= 1.0


# ---------- crypto-slang booster -------------------------------------------


def test_rekt_is_negative_after_booster() -> None:
    # Without the booster, VADER doesn't know "rekt".
    s = _scorer().score("Portfolio got rekt last night.")
    assert s < 0


def test_moon_is_positive_after_booster() -> None:
    s = _scorer().score("ETH will moon this week!")
    assert s > 0


def test_rug_is_negative() -> None:
    s = _scorer().score("Looks like another rug pull.")
    assert s < 0


def test_wagmi_is_positive() -> None:
    s = _scorer().score("WAGMI, stay strong!")
    assert s > 0


def test_crypto_booster_keys_have_numeric_values() -> None:
    """Every booster entry must be a float (defensive check)."""
    for word, val in CRYPTO_LEXICON_BOOSTER.items():
        assert isinstance(word, str) and word  # non-empty string
        assert isinstance(val, (int, float))
        assert -4.0 <= val <= 4.0


def test_custom_booster_overrides_default() -> None:
    custom = {"coolword": 3.5}
    s = SentimentScorer(booster=custom).score("This is a coolword thing.")
    assert s > 0


# ---------- aggregate ------------------------------------------------------


def test_aggregate_empty_returns_zero() -> None:
    assert _scorer().aggregate([]) == 0.0


def test_aggregate_single_text_equals_single_score() -> None:
    s = _scorer()
    single = s.score("Amazing, great, wonderful!")
    mean = s.aggregate(["Amazing, great, wonderful!"])
    assert abs(single - mean) < 0.01  # within rounding


def test_aggregate_is_mean_rounded_to_3dp() -> None:
    s = _scorer()
    texts = ["good", "bad", "excellent", "awful"]
    mean = s.aggregate(texts)
    assert -1.0 <= mean <= 1.0
    # Verify rounding: result has at most 3 decimal places.
    assert round(mean, 3) == mean


def test_aggregate_mixed_sentiment_is_near_zero() -> None:
    s = _scorer()
    # 50/50 mix of positive/negative should center near zero.
    texts = ["great wonderful", "awful terrible"] * 5
    mean = s.aggregate(texts)
    assert abs(mean) < 0.2


# ---------- determinism -----------------------------------------------------


def test_same_text_scores_consistently() -> None:
    s = _scorer()
    text = "BTC just mooned, wagmi!"
    a = s.score(text)
    b = s.score(text)
    assert a == b
