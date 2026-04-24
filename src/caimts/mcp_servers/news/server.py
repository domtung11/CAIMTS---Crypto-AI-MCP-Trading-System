"""News & Sentiment MCP server (stdio, STORY-005).

Exposes three tools backed by a composite provider chain:

- `get_recent_news(symbol, hours, include_reddit)` — RSS (+ optional
  Reddit) editorial items, keyword-filtered to `symbol`.
- `get_social_sentiment(symbol, window_hours)` — VADER-scored aggregate
  across Reddit hot posts filtered to `symbol`.
- `get_trending_topics(window_hours)` — repeating title tokens from the
  Reddit hot feed + the latest alternative.me Fear & Greed reading.

Envelope shapes mirror `caimts.mcp_servers.onchain.server`:

- success:        `{"status": "ok", "data": ..., "provider": "<name>"}`
- structured miss:`{"status": "ok", "data": null, "reason": "<code>",
                   "provider": "<name>"}`
- bucket drain:   `{"status": "rate_limited", "retry_after": 1.0}`
- bad argument:   `{"status": "error", "reason": "<code>"}`

Misses return `status: "ok"` with null data + a reason so the analyst
treats them as an explicit data gap (per FR-007) rather than a
transport failure.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

import caimts.common.env  # noqa: F401 — side effect: load .env into os.environ
from caimts.common.progress import emit
from caimts.mcp_servers.news.config import NewsConfig, load_news_config
from caimts.mcp_servers.news.fear_greed import FearGreedProvider
from caimts.mcp_servers.news.provider import (
    CompositeNewsProvider,
    NewsProvider,
    NewsResult,
)
from caimts.mcp_servers.news.reddit import build_reddit_or_stub
from caimts.mcp_servers.news.rss import RSSClient, RSSProvider
from caimts.mcp_servers.news.sentiment import KeywordMatcher, SentimentScorer

mcp = FastMCP("caimts-news")

_provider: NewsProvider | None = None
_config: NewsConfig | None = None


# ---------- shared helpers ------------------------------------------------


def _get_config() -> NewsConfig:
    global _config
    if _config is None:
        _config = load_news_config()
    return _config


def _get_provider() -> NewsProvider:
    """Return the lazily-constructed composite provider.

    Built on first access so import-time cost stays low and Reddit auth
    status is evaluated at runtime rather than module load.
    """
    global _provider
    if _provider is None:
        cfg = _get_config()
        matcher = KeywordMatcher(cfg.asset_keywords)
        scorer = SentimentScorer()
        rss_client = RSSClient()
        rss_provider = RSSProvider(
            client=rss_client,
            feeds=[(f.name, f.url) for f in cfg.rss_feeds],
            keyword_matcher=matcher,
        )
        reddit_provider = build_reddit_or_stub(
            subreddits=cfg.subreddits,
            keyword_matcher=matcher,
            scorer=scorer,
        )
        feargreed_provider = FearGreedProvider()
        _provider = CompositeNewsProvider(
            [rss_provider, reddit_provider, feargreed_provider]
        )
    return _provider


def _envelope(result: NewsResult) -> dict[str, Any]:
    if result.value is None:
        return {
            "status": "ok",
            "data": None,
            "reason": result.reason,
            "provider": result.provider,
        }
    return {"status": "ok", "data": result.value, "provider": result.provider}


def _invalid(reason: str) -> dict[str, Any]:
    return {"status": "error", "reason": reason}


def _rate_limited(retry_after: float = 1.0) -> dict[str, Any]:
    return {"status": "rate_limited", "retry_after": retry_after}


# ---------- Trending-topics merging -------------------------------------


def _merge_trending(
    reddit_result: NewsResult, feargreed_result: NewsResult
) -> NewsResult:
    """Combine the Reddit subreddit topics with the Fear & Greed reading.

    Both providers partially populate `get_trending_topics`: Reddit owns
    `top_subreddit_topics`, Fear & Greed owns the fear/greed block.
    When both miss we return the Reddit miss (it's the primary tool).
    When only one misses the other's fields populate and the missing
    block gets `reason`/`null` — the analyst still sees half the data.
    """
    reddit_topics: list[Any] = []
    if reddit_result.value is not None:
        reddit_topics = list(reddit_result.value.get("top_subreddit_topics", []))

    fg_value: int | None = None
    fg_category: str | None = None
    fg_reason: str | None = None
    fg_timestamp_unix: int | None = None
    if feargreed_result.value is not None:
        fg_value = feargreed_result.value.get("fear_greed_index")
        fg_category = feargreed_result.value.get("fear_greed_category")
        fg_timestamp_unix = feargreed_result.value.get("fear_greed_timestamp_unix")
    else:
        fg_reason = feargreed_result.reason

    if reddit_result.value is None and feargreed_result.value is None:
        return NewsResult(
            value=None,
            reason=reddit_result.reason or "no_data",
            provider="composite",
        )

    data: dict[str, Any] = {
        "top_subreddit_topics": reddit_topics,
        "fear_greed_index": fg_value,
        "fear_greed_category": fg_category,
        "fear_greed_reason": fg_reason,
    }
    if fg_timestamp_unix is not None:
        data["fear_greed_timestamp_unix"] = fg_timestamp_unix
    if reddit_result.value is None:
        data["subreddit_topics_reason"] = reddit_result.reason
    return NewsResult(value=data, reason=None, provider="composite")


# ---------- tools -------------------------------------------------------


@mcp.tool()
def get_recent_news(
    symbol: str, hours: int = 24, include_reddit: bool = False
) -> dict[str, Any]:
    """Return recent RSS news items mentioning `symbol` within the last `hours`.

    Sources: 5 crypto-specific RSS feeds (configured in
    `config/news.yaml`). Each item: ``{source, timestamp, headline, url,
    summary}``. Within-run content-hash dedup. Per-feed failure
    isolation — one broken URL doesn't fail the whole call.

    `include_reddit` (default False) folds Reddit posts into the result
    alongside RSS — off by default to match the sprint-plan AC that
    `get_recent_news` returns editorial items only.

    Returns ``{status: ok, data: null, reason: no_keywords, provider: config}``
    for symbols not in `config/news.yaml` asset_keywords so the analyst
    sees the gap instead of silently empty output.
    """
    emit(
        "news",
        f"get_recent_news {symbol} hours={hours} include_reddit={include_reddit}",
    )
    if hours <= 0:
        return _invalid("invalid_window")
    try:
        result = _get_provider().get_recent_news(symbol, hours, include_reddit)
    except Exception as exc:  # noqa: BLE001
        return _invalid(type(exc).__name__)
    return _envelope(result)


@mcp.tool()
def get_social_sentiment(symbol: str, window_hours: int = 24) -> dict[str, Any]:
    """VADER-aggregated sentiment for `symbol` over the last `window_hours`.

    Samples Reddit's ``/r/{sub}/hot`` listings across the configured
    subreddits (default: r/cryptocurrency, r/bitcoin, r/cryptomarkets)
    and filters posts by the symbol's keyword list. Returns
    ``{score ∈ [-1.0, 1.0], sample_count, sample_posts[]}``. Each
    `sample_posts` entry excludes the Reddit author handle — permalink
    is enough for analyst follow-up, and archiving handles into the
    forward-test corpus is unnecessary PII.

    Returns null-with-reason ``reddit_auth_missing`` if Reddit creds are
    unset; ``no_keywords`` if the symbol isn't in `config/news.yaml`;
    ``no_matching_posts`` if no hot post in the window mentions the
    symbol. Bucket drain / upstream 429 returns a `rate_limited`
    envelope.
    """
    emit("news", f"get_social_sentiment {symbol} window_hours={window_hours}")
    if window_hours <= 0:
        return _invalid("invalid_window")
    try:
        result = _get_provider().get_social_sentiment(symbol, window_hours)
    except Exception as exc:  # noqa: BLE001
        return _invalid(type(exc).__name__)
    if result.reason == "rate_limited":
        return _rate_limited()
    return _envelope(result)


@mcp.tool()
def get_trending_topics(window_hours: int = 24) -> dict[str, Any]:
    """Market-wide trending data over the last `window_hours`.

    Returns ``{top_subreddit_topics[], fear_greed_index, fear_greed_category,
    fear_greed_reason}``. Topics are the most-repeated title tokens
    across the Reddit hot feed (stopword-filtered, >=3 chars). Fear &
    Greed comes from alternative.me (keyless, 15-min cached).

    Either sub-panel can degrade independently — a down Fear & Greed
    endpoint leaves topics populated (and vice-versa). Both missing →
    null-with-reason.
    """
    emit("news", f"get_trending_topics window_hours={window_hours}")
    if window_hours <= 0:
        return _invalid("invalid_window")

    provider = _get_provider()
    try:
        # Query providers by identity rather than delegating to the
        # composite — we want both sub-panels so the server can merge
        # them, even if one or both miss.
        reddit_result = _call_reddit_trending(provider, window_hours)
        feargreed_result = _call_feargreed_trending(provider, window_hours)
    except Exception as exc:  # noqa: BLE001
        return _invalid(type(exc).__name__)

    if reddit_result.reason == "rate_limited":
        return _rate_limited()

    merged = _merge_trending(reddit_result, feargreed_result)
    return _envelope(merged)


def _call_reddit_trending(provider: NewsProvider, window_hours: int) -> NewsResult:
    """Call get_trending_topics on the Reddit-capable provider.

    When the provider is a CompositeNewsProvider (the normal case),
    reach into the provider list and call the first non-FearGreed
    provider. Tests can install a simple fake provider as well — in
    that case we fall through to the composite's `get_trending_topics`.
    """
    if isinstance(provider, CompositeNewsProvider):
        for inner in provider._providers:  # noqa: SLF001 — intra-module composition
            if type(inner).__name__ != "FearGreedProvider":
                return inner.get_trending_topics(window_hours)
    return provider.get_trending_topics(window_hours)


def _call_feargreed_trending(provider: NewsProvider, window_hours: int) -> NewsResult:
    """Call get_trending_topics on the Fear-and-Greed provider specifically."""
    if isinstance(provider, CompositeNewsProvider):
        for inner in provider._providers:  # noqa: SLF001
            if type(inner).__name__ == "FearGreedProvider":
                return inner.get_trending_topics(window_hours)
    return NewsResult(value=None, reason="no_coverage", provider="feargreed")


def main() -> None:
    """Run the stdio MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
