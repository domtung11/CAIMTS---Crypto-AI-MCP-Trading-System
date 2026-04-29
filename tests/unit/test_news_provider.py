"""Unit tests for the NewsProvider composite wiring."""

from __future__ import annotations

import pytest

from caimts.mcp_servers.news.provider import (
    CompositeNewsProvider,
    NewsResult,
    NullNewsProvider,
)


class _Fake:
    """Tiny provider stub: hand-crafted return values per method."""

    def __init__(
        self,
        name: str,
        news: NewsResult,
        sentiment: NewsResult,
        trending: NewsResult,
    ) -> None:
        self.name = name
        self._news = news
        self._sentiment = sentiment
        self._trending = trending

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        return self._news

    def get_social_sentiment(self, symbol: str, window_hours: int = 24) -> NewsResult:
        return self._sentiment

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        return self._trending


def _miss(name: str, reason: str = "no_coverage") -> NewsResult:
    return NewsResult(value=None, reason=reason, provider=name)


def _hit(name: str, value: object) -> NewsResult:
    return NewsResult(value=value, reason=None, provider=name)


# ---------- NullNewsProvider -----------------------------------------------


def test_null_provider_always_misses() -> None:
    null = NullNewsProvider()
    for res in (
        null.get_recent_news("BTC", 24),
        null.get_social_sentiment("BTC", 24),
        null.get_trending_topics(24),
    ):
        assert res.value is None
        assert res.reason == "no_coverage"
        assert res.provider == "null"


# ---------- CompositeNewsProvider ------------------------------------------


def test_composite_returns_first_hit() -> None:
    a = _Fake("a", _hit("a", [1, 2, 3]), _miss("a"), _miss("a"))
    b = _Fake("b", _hit("b", [4, 5]), _miss("b"), _miss("b"))
    comp = CompositeNewsProvider([a, b])
    result = comp.get_recent_news("BTC", 24)
    assert result.value == [1, 2, 3]
    assert result.provider == "a"


def test_composite_falls_through_misses() -> None:
    a = _Fake("a", _miss("a"), _miss("a"), _miss("a"))
    b = _Fake("b", _hit("b", ["hit"]), _miss("b"), _miss("b"))
    comp = CompositeNewsProvider([a, b])
    result = comp.get_recent_news("BTC", 24)
    assert result.value == ["hit"]
    assert result.provider == "b"


def test_composite_returns_last_miss_when_all_miss() -> None:
    a = _Fake(
        "a",
        _miss("a", "first_reason"),
        _miss("a"),
        _miss("a"),
    )
    b = _Fake(
        "b",
        _miss("b", "second_reason"),
        _miss("b"),
        _miss("b"),
    )
    comp = CompositeNewsProvider([a, b])
    result = comp.get_recent_news("BTC", 24)
    assert result.value is None
    # Composite returns the LAST attempted miss so the caller sees a
    # real reason code from a real attempt.
    assert result.reason == "second_reason"
    assert result.provider == "b"


def test_composite_requires_non_empty_providers() -> None:
    with pytest.raises(ValueError, match=">=1 provider"):
        CompositeNewsProvider([])


def test_composite_routes_different_methods_independently() -> None:
    rss = _Fake(
        "rss",
        _hit("rss", ["news"]),
        _miss("rss"),
        _miss("rss"),
    )
    reddit = _Fake(
        "reddit",
        _miss("reddit"),
        _hit("reddit", {"score": 0.3}),
        _hit("reddit", {"topics": []}),
    )
    fear_greed = _Fake(
        "feargreed",
        _miss("feargreed"),
        _miss("feargreed"),
        _hit("feargreed", {"fng": 50}),
    )
    comp = CompositeNewsProvider([rss, reddit, fear_greed])
    assert comp.get_recent_news("BTC", 24).provider == "rss"
    assert comp.get_social_sentiment("BTC", 24).provider == "reddit"
    # Reddit's trending hit first, so it wins ahead of Fear & Greed.
    # (In the real server we route them separately so both populate.)
    assert comp.get_trending_topics(24).provider == "reddit"
