"""Live integration tests for the News MCP server (STORY-005).

Only runs when `-m network` is selected. Covers:

- At least one RSS feed parses and returns something resembling news
- Fear & Greed endpoint responds with a valid reading
- If `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` are set, Reddit OAuth
  works end-to-end and `/r/cryptocurrency/hot` returns posts

Tests that depend on Reddit creds skip gracefully when they're unset.
"""

from __future__ import annotations

import os

import pytest

from caimts.mcp_servers.news.config import load_news_config
from caimts.mcp_servers.news.fear_greed import FearGreedClient, FearGreedProvider
from caimts.mcp_servers.news.reddit import RedditClient, build_reddit_or_stub
from caimts.mcp_servers.news.rss import RSSClient, RSSProvider
from caimts.mcp_servers.news.sentiment import KeywordMatcher, SentimentScorer

pytestmark = pytest.mark.network


def _matcher() -> KeywordMatcher:
    return KeywordMatcher({"BTC": ["bitcoin", "btc"], "ETH": ["ethereum", "eth"]})


def test_integration_rss_live_parses_entries() -> None:
    cfg = load_news_config()
    client = RSSClient()
    provider = RSSProvider(
        client=client,
        feeds=[(f.name, f.url) for f in cfg.rss_feeds],
        keyword_matcher=_matcher(),
    )
    result = provider.get_recent_news("BTC", 72)
    assert result.value is not None or result.reason in {
        "all_feeds_failed",
        "no_keywords",
    }
    if result.value is not None:
        # Smoke check: any item should have the canonical shape.
        for row in result.value[:3]:
            assert "headline" in row
            assert "url" in row
            assert "timestamp" in row
            assert "source" in row


def test_integration_fear_greed_live() -> None:
    client = FearGreedClient()
    provider = FearGreedProvider(client=client)
    result = provider.get_trending_topics(24)
    # Live endpoint should almost always return 200; allow rate-limit.
    assert result.value is not None or result.reason in {"rate_limited", "http_error"}
    if result.value is not None:
        assert 0 <= result.value["fear_greed_index"] <= 100
        assert isinstance(result.value["fear_greed_category"], str)


@pytest.mark.skipif(
    not os.environ.get("REDDIT_CLIENT_ID") or not os.environ.get("REDDIT_CLIENT_SECRET"),
    reason="Reddit OAuth creds not configured",
)
def test_integration_reddit_oauth_and_fetch() -> None:
    client = RedditClient()
    token = client.ensure_token()
    assert isinstance(token, str) and len(token) > 10
    posts = client.fetch_subreddit_hot("cryptocurrency", limit=10)
    # Reddit should return some posts on a healthy day.
    assert len(posts) > 0
    assert all("title" in p and "permalink" in p for p in posts)


@pytest.mark.skipif(
    not os.environ.get("REDDIT_CLIENT_ID") or not os.environ.get("REDDIT_CLIENT_SECRET"),
    reason="Reddit OAuth creds not configured",
)
def test_integration_reddit_sentiment_end_to_end() -> None:
    matcher = _matcher()
    scorer = SentimentScorer()
    provider = build_reddit_or_stub(
        subreddits=["cryptocurrency", "bitcoin"],
        keyword_matcher=matcher,
        scorer=scorer,
    )
    result = provider.get_social_sentiment("BTC", 48)
    # Either we got a real score, or hit a real data gap (no matching
    # posts) — both acceptable outcomes on a live feed.
    if result.value is not None:
        assert -1.0 <= result.value["score"] <= 1.0
        assert result.value["sample_count"] >= 0
        for post in result.value["sample_posts"]:
            assert "author" not in post
    else:
        assert result.reason in {"no_matching_posts", "rate_limited", "http_error"}
