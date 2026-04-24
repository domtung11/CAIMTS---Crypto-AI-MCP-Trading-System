"""Tool-level tests for the News MCP server.

Installs a fake `NewsProvider` on the server's lazy singleton so every
code path — success, null-with-reason, rate-limit, invalid arg — is
exercised through the `@mcp.tool()` functions themselves.
"""

from __future__ import annotations

from typing import Any

import pytest

from caimts.mcp_servers.news import server as news_server
from caimts.mcp_servers.news.provider import NewsResult


class _FakeProvider:
    """Records every call and lets tests set canned return values."""

    name = "composite"

    def __init__(self) -> None:
        self.responses: dict[str, NewsResult] = {}
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def set(self, tool: str, result: NewsResult) -> None:
        self.responses[tool] = result

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        self.calls.append(("news", (symbol, hours, include_reddit)))
        return self.responses.get("news", NewsResult(None, "no_coverage", "fake"))

    def get_social_sentiment(
        self, symbol: str, window_hours: int = 24
    ) -> NewsResult:
        self.calls.append(("sentiment", (symbol, window_hours)))
        return self.responses.get("sentiment", NewsResult(None, "no_coverage", "fake"))

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        self.calls.append(("trending", (window_hours,)))
        return self.responses.get("trending", NewsResult(None, "no_coverage", "fake"))


@pytest.fixture(autouse=True)
def reset_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(news_server, "_provider", None)
    monkeypatch.setattr(news_server, "_config", None)


def _install(monkeypatch: pytest.MonkeyPatch, fake: _FakeProvider) -> None:
    monkeypatch.setattr(news_server, "_provider", fake)


# ---------- get_recent_news --------------------------------------------------


def test_get_recent_news_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    fake.set("news", NewsResult(value=[{"headline": "BTC up"}], reason=None, provider="rss"))
    _install(monkeypatch, fake)
    out = news_server.get_recent_news("BTC", 24)
    assert out == {
        "status": "ok",
        "data": [{"headline": "BTC up"}],
        "provider": "rss",
    }


def test_get_recent_news_no_keywords(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    fake.set("news", NewsResult(None, "no_keywords", "config"))
    _install(monkeypatch, fake)
    out = news_server.get_recent_news("XYZ", 24)
    assert out["status"] == "ok"
    assert out["data"] is None
    assert out["reason"] == "no_keywords"
    assert out["provider"] == "config"


def test_get_recent_news_invalid_window(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    _install(monkeypatch, fake)
    assert news_server.get_recent_news("BTC", 0) == {
        "status": "error",
        "reason": "invalid_window",
    }
    assert news_server.get_recent_news("BTC", -5) == {
        "status": "error",
        "reason": "invalid_window",
    }
    # Neither should have hit the provider.
    assert fake.calls == []


def test_get_recent_news_forwards_include_reddit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    fake.set("news", NewsResult([], None, "rss"))
    _install(monkeypatch, fake)
    news_server.get_recent_news("BTC", 24, include_reddit=True)
    assert fake.calls[-1] == ("news", ("BTC", 24, True))


# ---------- get_social_sentiment --------------------------------------------


def test_get_social_sentiment_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    fake.set(
        "sentiment",
        NewsResult(
            {"score": 0.3, "sample_count": 12, "sample_posts": []},
            None,
            "reddit",
        ),
    )
    _install(monkeypatch, fake)
    out = news_server.get_social_sentiment("BTC", 24)
    assert out["status"] == "ok"
    assert out["provider"] == "reddit"
    assert out["data"]["score"] == 0.3


def test_get_social_sentiment_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    fake.set("sentiment", NewsResult(None, "rate_limited", "reddit"))
    _install(monkeypatch, fake)
    out = news_server.get_social_sentiment("BTC", 24)
    assert out == {"status": "rate_limited", "retry_after": 1.0}


def test_get_social_sentiment_reddit_auth_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    fake.set("sentiment", NewsResult(None, "reddit_auth_missing", "reddit"))
    _install(monkeypatch, fake)
    out = news_server.get_social_sentiment("BTC", 24)
    assert out["reason"] == "reddit_auth_missing"
    assert out["provider"] == "reddit"
    assert out["data"] is None


def test_get_social_sentiment_invalid_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    _install(monkeypatch, fake)
    assert news_server.get_social_sentiment("BTC", 0)["reason"] == "invalid_window"


# ---------- get_trending_topics ---------------------------------------------


def test_get_trending_topics_merges_subpanels_via_composite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Use the real CompositeNewsProvider with two fake inner providers
    # so the server's sub-panel merging path runs.
    from caimts.mcp_servers.news.provider import CompositeNewsProvider

    class _InnerRSS:
        name = "rss"

        def get_recent_news(
            self, symbol: str, hours: int = 24, include_reddit: bool = False
        ) -> NewsResult:
            return NewsResult([], None, self.name)

        def get_social_sentiment(
            self, symbol: str, window_hours: int = 24
        ) -> NewsResult:
            return NewsResult(None, "no_coverage", self.name)

        def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
            return NewsResult(
                {"top_subreddit_topics": [{"topic": "bitcoin", "mentions": 5}]},
                None,
                "reddit",
            )

    class FearGreedProvider:
        name = "feargreed"

        def get_recent_news(
            self, symbol: str, hours: int = 24, include_reddit: bool = False
        ) -> NewsResult:
            return NewsResult(None, "no_coverage", self.name)

        def get_social_sentiment(
            self, symbol: str, window_hours: int = 24
        ) -> NewsResult:
            return NewsResult(None, "no_coverage", self.name)

        def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
            return NewsResult(
                {
                    "top_subreddit_topics": [],
                    "fear_greed_index": 42,
                    "fear_greed_category": "Fear",
                    "fear_greed_reason": None,
                    "fear_greed_timestamp_unix": 1745481600,
                },
                None,
                self.name,
            )

    comp = CompositeNewsProvider([_InnerRSS(), FearGreedProvider()])
    monkeypatch.setattr(news_server, "_provider", comp)
    out = news_server.get_trending_topics(24)
    assert out["status"] == "ok"
    assert out["provider"] == "composite"
    assert out["data"]["fear_greed_index"] == 42
    assert out["data"]["top_subreddit_topics"] == [
        {"topic": "bitcoin", "mentions": 5}
    ]


def test_get_trending_topics_fallback_on_fake_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the installed provider isn't a Composite, the server routes
    its `get_trending_topics` into the Reddit sub-panel only; the Fear
    & Greed branch reports `no_coverage`."""
    fake = _FakeProvider()
    fake.set(
        "trending",
        NewsResult(
            {
                "top_subreddit_topics": [{"topic": "bitcoin", "mentions": 3}],
                "fear_greed_index": 50,
            },
            None,
            "composite",
        ),
    )
    _install(monkeypatch, fake)
    out = news_server.get_trending_topics(24)
    assert out["status"] == "ok"
    # Subreddit topics pass through from the fake's result.
    assert out["data"]["top_subreddit_topics"] == [
        {"topic": "bitcoin", "mentions": 3}
    ]
    # Fear & Greed sub-panel reports `no_coverage` — the fake provider
    # can't stand in for a real Fear & Greed provider via this path.
    assert out["data"]["fear_greed_index"] is None
    assert out["data"]["fear_greed_reason"] == "no_coverage"


def test_get_trending_topics_invalid_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    _install(monkeypatch, fake)
    assert news_server.get_trending_topics(0)["reason"] == "invalid_window"


# ---------- helpers ---------------------------------------------------------


def test_envelope_success_shape() -> None:
    out = news_server._envelope(NewsResult([1, 2], None, "rss"))  # noqa: SLF001
    assert out == {"status": "ok", "data": [1, 2], "provider": "rss"}


def test_envelope_miss_shape() -> None:
    out = news_server._envelope(NewsResult(None, "rate_limited", "reddit"))  # noqa: SLF001
    assert out == {
        "status": "ok",
        "data": None,
        "reason": "rate_limited",
        "provider": "reddit",
    }


def test_invalid_shape() -> None:
    assert news_server._invalid("bad")["reason"] == "bad"  # noqa: SLF001


def test_rate_limited_shape() -> None:
    assert news_server._rate_limited()["retry_after"] == 1.0  # noqa: SLF001
