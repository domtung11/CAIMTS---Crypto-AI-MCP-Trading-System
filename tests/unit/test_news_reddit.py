"""Unit tests for Reddit clients + providers (respx-mocked).

Covers both OAuth2 (RedditClient/RedditProvider) and keyless
(KeylessRedditClient/KeylessRedditProvider) paths.  The keyless tier
is the architectural default — OAuth2 is a premium fallthrough when
credentials happen to be set.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
import pytest
import respx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.news.cache import TTLCache
from caimts.mcp_servers.news.reddit import (
    API_BASE,
    PUBLIC_API_BASE,
    TOKEN_URL,
    KeylessRedditClient,
    KeylessRedditProvider,
    RedditAuthError,
    RedditAuthErrorProvider,
    RedditClient,
    RedditHTTPError,
    RedditProvider,
    RedditRateLimitedError,
    build_reddit_or_stub,
    extract_topics,
)
from caimts.mcp_servers.news.sentiment import KeywordMatcher, SentimentScorer

_FIXTURE = json.loads(
    Path("tests/fixtures/reddit_cryptocurrency_hot_sample.json").read_text(encoding="utf-8")
)
_SUB = "cryptocurrency"
_HOT_URL = f"{API_BASE}/r/{_SUB}/hot"
_KEYLESS_HOT_URL = f"{PUBLIC_API_BASE}/r/{_SUB}/hot.json"


def _matcher() -> KeywordMatcher:
    return KeywordMatcher(
        {
            "BTC": ["bitcoin", "btc"],
            "ETH": ["ethereum", "eth", "ether"],
            "SOL": ["solana", "sol"],
        }
    )


def _make_client(
    bucket: TokenBucket | None = None,
    cache: TTLCache | None = None,
) -> RedditClient:
    return RedditClient(
        client_id="cid",
        client_secret="csec",
        user_agent="test-agent",
        http=httpx.Client(timeout=5.0),
        bucket=bucket or TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=cache or TTLCache(default_ttl=300),
    )


# ---------- construction / creds ------------------------------------------


def test_client_raises_when_creds_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    with pytest.raises(RedditAuthError):
        RedditClient()


def test_build_reddit_or_stub_returns_keyless_when_no_creds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When OAuth2 creds are missing, falls through to keyless provider."""
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    matcher = _matcher()
    scorer = SentimentScorer()
    provider = build_reddit_or_stub(
        subreddits=["cryptocurrency"],
        keyword_matcher=matcher,
        scorer=scorer,
    )
    assert isinstance(provider, KeylessRedditProvider)
    # Keyless provider works with the public API — verify it returns
    # structured results (not null-with-reason) when given a mock.
    with respx.mock() as mock:
        mock.get(_KEYLESS_HOT_URL).respond(200, json=_FIXTURE)
        result = provider.get_social_sentiment("BTC", 24 * 365 * 10)
    assert result.value is not None
    assert -1.0 <= result.value["score"] <= 1.0
    assert result.value["sample_count"] >= 1


def test_build_reddit_or_stub_returns_real_when_creds_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("REDDIT_CLIENT_ID", "cid")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "csec")
    monkeypatch.setenv("REDDIT_USER_AGENT", "ua")
    matcher = _matcher()
    scorer = SentimentScorer()
    provider = build_reddit_or_stub(["cryptocurrency"], matcher, scorer)
    # Live provider is `RedditProvider`, not the stub.
    assert isinstance(provider, RedditProvider)


# ---------- token lifecycle ------------------------------------------------


def test_ensure_token_fetches_once_within_validity() -> None:
    client = _make_client()
    with respx.mock() as mock:
        route = mock.post(TOKEN_URL).respond(
            200, json={"access_token": "tok-123", "expires_in": 3600}
        )
        client.ensure_token()
        client.ensure_token()
        assert route.call_count == 1


def test_ensure_token_refreshes_when_close_to_expiry() -> None:
    client = _make_client()
    with respx.mock() as mock:
        route = mock.post(TOKEN_URL).respond(
            200, json={"access_token": "tok-a", "expires_in": 3600}
        )
        client.ensure_token()
        # Simulate clock advancing so `expiry - now <= SKEW (60s)`.
        # The client stores expiry in monotonic time; rewind it manually.
        client._token_expiry_monotonic = time.monotonic() + 30.0  # noqa: SLF001
        route.respond(200, json={"access_token": "tok-b", "expires_in": 3600})
        token = client.ensure_token()
        assert token == "tok-b"
        assert route.call_count == 2


def test_ensure_token_401_raises_auth_error() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(401)
        with pytest.raises(RedditAuthError):
            client.ensure_token()


def test_ensure_token_429_raises_rate_limited() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(429)
        with pytest.raises(RedditRateLimitedError):
            client.ensure_token()


def test_ensure_token_missing_access_token_in_body() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"expires_in": 3600})
        with pytest.raises(RedditAuthError, match="missing_access_token"):
            client.ensure_token()


# ---------- fetch_subreddit_hot --------------------------------------------


def test_fetch_subreddit_hot_happy_path() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        mock.get(_HOT_URL).respond(200, json=_FIXTURE)
        posts = client.fetch_subreddit_hot(_SUB)
    # Empty-title post filtered out — 4 with titles.
    assert len(posts) == 4
    assert posts[0]["permalink"].startswith("https://reddit.com/")


def test_fetch_subreddit_hot_cached() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        route = mock.get(_HOT_URL).respond(200, json=_FIXTURE)
        client.fetch_subreddit_hot(_SUB)
        client.fetch_subreddit_hot(_SUB)
        assert route.call_count == 1


def test_fetch_subreddit_hot_rate_limited_bucket() -> None:
    bucket = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=3600)
    bucket.acquire()
    client = _make_client(bucket=bucket)
    # No token fetch needed — we drain before acquire on the listing.
    # We still need a token though; set it manually.
    client._access_token = "tok"  # noqa: SLF001
    client._token_expiry_monotonic = time.monotonic() + 3600  # noqa: SLF001
    with pytest.raises(RedditRateLimitedError):
        client.fetch_subreddit_hot(_SUB)


def test_fetch_subreddit_hot_upstream_429() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        mock.get(_HOT_URL).respond(429)
        with pytest.raises(RedditRateLimitedError):
            client.fetch_subreddit_hot(_SUB)


def test_fetch_subreddit_hot_401_flushes_token() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        mock.get(_HOT_URL).respond(401)
        with pytest.raises(RedditAuthError):
            client.fetch_subreddit_hot(_SUB)
    assert client._access_token is None  # noqa: SLF001


def test_fetch_subreddit_hot_5xx_http_error() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        mock.get(_HOT_URL).respond(503)
        with pytest.raises(RedditHTTPError):
            client.fetch_subreddit_hot(_SUB)


# ---------- extract_topics --------------------------------------------------


def test_extract_topics_counts_repeated_tokens() -> None:
    posts = [
        {"title": "Bitcoin breaking out", "permalink": "https://x/1"},
        {"title": "Bitcoin ETF approval", "permalink": "https://x/2"},
        {"title": "Solana ecosystem", "permalink": "https://x/3"},
    ]
    topics = extract_topics(posts, top_n=5)
    tokens = {t["topic"]: t["mentions"] for t in topics}
    assert tokens.get("bitcoin", 0) == 2


def test_extract_topics_filters_stopwords() -> None:
    posts = [
        {"title": "the quick brown fox", "permalink": "p1"},
        {"title": "the lazy dog", "permalink": "p2"},
    ]
    topics = extract_topics(posts, top_n=5)
    assert not any(t["topic"] == "the" for t in topics)


def test_extract_topics_respects_top_n() -> None:
    posts = [{"title": f"unique{i}", "permalink": f"p{i}"} for i in range(20)]
    topics = extract_topics(posts, top_n=3)
    assert len(topics) <= 3


# ---------- provider --------------------------------------------------------


def _provider() -> RedditProvider:
    client = _make_client()
    return RedditProvider(
        client=client,
        subreddits=[_SUB],
        keyword_matcher=_matcher(),
        scorer=SentimentScorer(),
    )


def test_provider_social_sentiment_success() -> None:
    provider = _provider()
    # Swap cache so freshly-fetched posts pass cutoff regardless of wall clock.
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        mock.get(_HOT_URL).respond(200, json=_FIXTURE)
        result = provider.get_social_sentiment("BTC", 24 * 365 * 10)
    assert result.value is not None
    data = result.value
    assert -1.0 <= data["score"] <= 1.0
    assert data["sample_count"] >= 1
    for post in data["sample_posts"]:
        assert "author" not in post  # privacy: no Reddit usernames


def test_provider_social_sentiment_no_keywords() -> None:
    provider = _provider()
    result = provider.get_social_sentiment("UNKNOWN", 24)
    assert result.value is None
    assert result.reason == "no_keywords"
    assert result.provider == "config"


def test_provider_social_sentiment_rate_limited() -> None:
    bucket = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=3600)
    bucket.acquire()
    client = _make_client(bucket=bucket)
    client._access_token = "tok"  # noqa: SLF001
    client._token_expiry_monotonic = time.monotonic() + 3600  # noqa: SLF001
    provider = RedditProvider(
        client=client,
        subreddits=[_SUB],
        keyword_matcher=_matcher(),
        scorer=SentimentScorer(),
    )
    result = provider.get_social_sentiment("BTC", 24)
    assert result.value is None
    assert result.reason == "rate_limited"


def test_provider_recent_news_include_reddit_false_returns_no_coverage() -> None:
    provider = _provider()
    result = provider.get_recent_news("BTC", 24, include_reddit=False)
    assert result.reason == "no_coverage"


def test_provider_recent_news_include_reddit_true() -> None:
    provider = _provider()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        mock.get(_HOT_URL).respond(200, json=_FIXTURE)
        result = provider.get_recent_news("BTC", 24 * 365 * 10, include_reddit=True)
    assert result.value is not None
    assert any("bitcoin" in (r["headline"] + r["summary"]).lower() for r in result.value)


def test_provider_trending_topics_success() -> None:
    provider = _provider()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        mock.get(_HOT_URL).respond(200, json=_FIXTURE)
        result = provider.get_trending_topics(24 * 365 * 10)
    assert result.value is not None
    assert "top_subreddit_topics" in result.value
    # Fear & Greed block is null here — this provider doesn't own it.
    assert result.value["fear_greed_index"] is None


def test_provider_trending_topics_http_error_all_subs() -> None:
    provider = _provider()
    with respx.mock() as mock:
        mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "expires_in": 3600})
        mock.get(_HOT_URL).respond(500)
        result = provider.get_trending_topics(24)
    assert result.value is None
    assert result.reason == "http_error"


def test_stub_provider_always_returns_reddit_auth_missing() -> None:
    stub = RedditAuthErrorProvider()
    for result in (
        stub.get_recent_news("BTC", 24),
        stub.get_social_sentiment("BTC", 24),
        stub.get_trending_topics(24),
    ):
        assert result.value is None
        assert result.reason == "reddit_auth_missing"
        assert result.provider == "reddit"


# ---------- keyless client ---------------------------------------------------


def _make_keyless_client(cache: TTLCache | None = None) -> KeylessRedditClient:
    return KeylessRedditClient(
        http=httpx.Client(timeout=5.0),
        cache=cache or TTLCache(default_ttl=300),
    )


def test_keyless_fetch_subreddit_hot_happy_path() -> None:
    client = _make_keyless_client()
    with respx.mock() as mock:
        mock.get(_KEYLESS_HOT_URL).respond(200, json=_FIXTURE)
        posts = client.fetch_subreddit_hot(_SUB)
    assert len(posts) == 4
    assert posts[0]["permalink"].startswith("https://reddit.com/")


def test_keyless_fetch_subreddit_hot_cached() -> None:
    client = _make_keyless_client()
    with respx.mock() as mock:
        route = mock.get(_KEYLESS_HOT_URL).respond(200, json=_FIXTURE)
        client.fetch_subreddit_hot(_SUB)
        client.fetch_subreddit_hot(_SUB)
        assert route.call_count == 1


def test_keyless_fetch_subreddit_hot_upstream_429() -> None:
    client = _make_keyless_client()
    with respx.mock() as mock:
        mock.get(_KEYLESS_HOT_URL).respond(429)
        with pytest.raises(RedditRateLimitedError):
            client.fetch_subreddit_hot(_SUB)


def test_keyless_fetch_subreddit_hot_5xx_http_error() -> None:
    client = _make_keyless_client()
    with respx.mock() as mock:
        mock.get(_KEYLESS_HOT_URL).respond(503)
        with pytest.raises(RedditHTTPError):
            client.fetch_subreddit_hot(_SUB)


# ---------- keyless provider -------------------------------------------------


def _keyless_provider() -> KeylessRedditProvider:
    client = _make_keyless_client()
    return KeylessRedditProvider(
        client=client,
        subreddits=[_SUB],
        keyword_matcher=_matcher(),
        scorer=SentimentScorer(),
    )


def test_keyless_provider_social_sentiment_success() -> None:
    provider = _keyless_provider()
    with respx.mock() as mock:
        mock.get(_KEYLESS_HOT_URL).respond(200, json=_FIXTURE)
        result = provider.get_social_sentiment("BTC", 24 * 365 * 10)
    assert result.value is not None
    data = result.value
    assert -1.0 <= data["score"] <= 1.0
    assert data["sample_count"] >= 1


def test_keyless_provider_social_sentiment_no_keywords() -> None:
    provider = _keyless_provider()
    result = provider.get_social_sentiment("UNKNOWN", 24)
    assert result.value is None
    assert result.reason == "no_keywords"


def test_keyless_provider_trending_topics_success() -> None:
    provider = _keyless_provider()
    with respx.mock() as mock:
        mock.get(_KEYLESS_HOT_URL).respond(200, json=_FIXTURE)
        result = provider.get_trending_topics(24 * 365 * 10)
    assert result.value is not None
    assert "top_subreddit_topics" in result.value


def test_keyless_provider_trending_topics_http_error() -> None:
    provider = _keyless_provider()
    with respx.mock() as mock:
        mock.get(_KEYLESS_HOT_URL).respond(500)
        result = provider.get_trending_topics(24)
    assert result.value is None
    assert result.reason == "http_error"
